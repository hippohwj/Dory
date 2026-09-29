# Application integration: concrete refund before and after AoD

This comparison is extracted from the current standalone **AoD_Refund_DAG_Demo.py**. The left side is `plain_refund_agent()`; the right side is `agent_driver()`. Both implement the same concrete refund task. Green marks application code added or changed for Runtime integration.

Case T42 has a nine-day delay. L1 recommends B=$400, SQL2 returns cumulative refunds X, and application code computes A=min(B,max(0,$500−X)). L2 generates a notification using L1’s analysis and A. All amounts in code are integer cents.

## Run and test

```bash
# Both versions are in this one self-contained Python file.
python3 AoD_Refund_DAG_Demo.py --plain
python3 AoD_Refund_DAG_Demo.py
python3 AoD_Refund_DAG_Demo.py --concurrent-refund 0
python3 AoD_Refund_DAG_Demo.py --test
```

Python 3.10+, SQLite 3.37+, standard library only. The model is a scripted stand-in. The source contains 15 embedded tests.

## What the method adds

Runtime records dependencies from the Ref arguments passed to each operation. Preparation and repair use live reads plus buffered local writes. Engine’s final transaction starts with an empty buffer and reconstructs the task with matching cached model responses; a miss releases the transaction and repairs that stage before retrying.

## 1. Change the task call sites

Read the call-site comparison first, then the required registration/checkpoint/resume additions. Call-site excerpts group each request builder with its model call for comparison; the complete driver preserves the exact execution and resume structure. SQL and business helper bodies are shared between the two versions.

### 1. Inputs: ordinary arguments become graph references

**LEFT · WITHOUT AoD**

```python
# Existing application arguments:
# task and config are dictionaries.
```

**RIGHT · WITH AoD**

```python
task_ref = rt.input(rt.spec["task"])
config = rt.input(rt.spec["config"])
```

Runtime receives the workflow specification from Engine. rt.input records the initial values and returns Refs. The function signature changes from plain_refund_agent(db, model, task, config) to agent_driver(rt, frame=None).

### 2. L0: Generate the handling plan

**LEFT · WITHOUT AoD**

```python
plan = model(plan_request(task, config))
```

**RIGHT · WITH AoD**

```python
request = rt.pure("plan_request@staged1", task_ref, config)
plan = rt.llm("refund.L0@1", request)
```

Split prompt construction from the model invocation. rt.pure records the prompt inputs; rt.llm uses a stable call slot and the complete request for exact reuse.

### 3. SQL1: Construct evidence for case T42

Shared SQL / calculation:

```sql
SELECT id, customer_id, complaint, delay_days
FROM cases WHERE id=?     -- parameter: plan["case_id"]
```

**LEFT · WITHOUT AoD**

```python
evidence = read_sql(db, case_query(plan))
```

**RIGHT · WITH AoD**

```python
evidence = rt.sql(
    rt.pure("case_query@staged1", plan))
```

case_query builds this exact SQL action. Wrapping that builder in rt.pure preserves the dependency on plan. rt.sql executes a fresh read against committed rows plus buffered local writes and returns a Ref.

### 4. SQL2: Read cumulative refunds X

Shared SQL / calculation:

```sql
SELECT COALESCE(SUM(amount_cents), 0) AS used_cents
FROM refunds WHERE customer_id=(
    SELECT customer_id FROM cases WHERE id=?
)                        -- parameter: plan["case_id"]
```

**LEFT · WITHOUT AoD**

```python
cumulative = read_sql(db, refunds_query(plan))
```

**RIGHT · WITH AoD**

```python
cumulative = rt.sql(
    rt.pure("refunds_query@staged1", plan))
```

This separate query is selected using the same plan. X is later passed to the refund calculation. SQL observations are not cached; each final attempt executes the query again.

### 5. L1: Analyze evidence and recommend B

**LEFT · WITHOUT AoD**

```python
analysis = model(analysis_request(evidence, config))
```

**RIGHT · WITH AoD**

```python
request = rt.pure("analysis_request@staged1", evidence, config)
analysis = rt.llm("refund.L1@1", request)
```

L1 receives only evidence and configuration. Do not introduce X or accumulated history into this prompt: an allowance change should not invalidate evidence-only analysis.

### 6. Calculate A = min(B, max(0, $500 - X))

Shared SQL / calculation:

```python
B = analysis["recommended_cents"]
X = cumulative["result"]["rows"][0]["used_cents"]
return min(B, max(0, CAP_CENTS - X))   # CAP_CENTS = 50_000
```

**LEFT · WITHOUT AoD**

```python
amount = refund_amount(analysis, cumulative)
```

**RIGHT · WITH AoD**

```python
amount = rt.pure("refund_amount@staged1", analysis, cumulative)
```

The deterministic formula is unchanged. Pass analysis and cumulative as Refs so the calculation records both parents. The registered helper receives resolved ordinary values.

### 7. L2: Generate the notification from analysis and A

**LEFT · WITHOUT AoD**

```python
notice = model(notice_request(analysis, amount, config))
```

**RIGHT · WITH AoD**

```python
request = rt.pure(
    "notice_request@staged1", analysis, amount, config)
notice = rt.llm("refund.L2@1", request)
```

The request uses the L1 analysis and the actual refund amount. Changing X without changing A leaves this request unchanged and can reuse L2 as well.

### 8. Build and stage the concrete refund, case, and outbox writes

**LEFT · WITHOUT AoD**

```python
result = refund_result(task, analysis, amount, notice)
commands = refund_writes(result)
return result, commands
```

**RIGHT · WITH AoD**

```python
result = rt.pure("refund_result@staged1",
                 task_ref, analysis, amount, notice)
commands = rt.pure("refund_writes@staged1", result)
with rt.control(commands):
    for index in range(len(commands.value)):
        command = rt.pure("select_write@staged1", commands, index)
        rt.sql(command)
return rt.output(result)
```

refund_writes still constructs the same SQL. rt.control records the decision controlling which writes execute. rt.sql buffers those writes; rt.output records the final result. The loop dispatches a bounded write list, not model turns.

### 9. Caller: Hand execution and publication to Engine

**LEFT · WITHOUT AoD**

```python
result, commands = plain_refund_agent(db, model, TASK, CONFIG)
commit_commands(db, commands)
```

**RIGHT · WITH AoD**

```python
engine, store, model, workflow = make_engine(db, model)
prepared = engine.prepare(workflow)
result = engine.finish(workflow)
```

The plain caller atomically installs its candidate writes without replaying earlier decisions. The AoD caller executes final replay under transaction protection with a new empty buffer, then publishes only that replay’s writes and commit receipt.

## 2. Add registration and continuation support

### A. ADD: Register deterministic helpers

**LEFT · WITHOUT AoD**

```python
def refund_amount(analysis, cumulative):
    B = analysis["recommended_cents"]
    X = cumulative["result"]["rows"][0]["used_cents"]
    return min(B, max(0, CAP_CENTS - X))
```

**RIGHT · WITH AoD**

```python
@pure_function("refund_amount@staged1")
def refund_amount(analysis, cumulative):
    B = analysis["recommended_cents"]
    X = cumulative["result"]["rows"][0]["used_cents"]
    return min(B, max(0, CAP_CENTS - X))
```

Add a versioned @pure_function decorator to each deterministic helper called through rt.pure. The helper body is unchanged (input validation is omitted on both sides here). The demo registers the prompt/query builders, refund_amount, refund_result, refund_writes, and select_write. A decorator registers the implementation; calling the helper directly still works in the plain baseline.

### B. ADD: Register the driver and restore its entry state

**LEFT · WITHOUT AoD**

```python
def plain_refund_agent(db, model, task, config):
    # Start at L0 on every invocation.
```

**RIGHT · WITH AoD**

```python
@workflow_driver("refund_stages@1")
def agent_driver(rt, frame=None):
    if frame is None:
        task_ref = rt.input(rt.spec["task"])
        config = rt.input(rt.spec["config"])
        request = rt.pure("plan_request@staged1", task_ref, config)
        stage = "L0"
    else:
        saved = rt.saved_values(frame)
        task_ref, config, request = saved["task"], saved["config"], saved["request"]
        stage = frame["stage"]
        if stage == "L1":
            cumulative = saved["cumulative"]
        elif stage == "L2":
            analysis, amount = saved["analysis"], saved["amount"]
        elif stage != "L0":
            raise ValueError("Unknown refund continuation")
```

This is the complete initialization/resume branch from the source. Ordinary execution creates input Refs and starts at L0. Repair restores named Refs and starts at the saved stage. In this prototype, application authors write these branches; Runtime does not automatically capture arbitrary Python stack frames.

### C. ADD: Save live values before each resumable model call

**LEFT · WITHOUT AoD**

```python
# Direct model calls need no resume record.
```

**RIGHT · WITH AoD**

```python
rt.checkpoint("L0", request, task=task_ref, config=config)

rt.checkpoint("L1", request, task=task_ref, config=config,
              cumulative=cumulative)

rt.checkpoint("L2", request, task=task_ref, config=config,
              analysis=analysis, amount=amount)
```

These calls occur immediately before the corresponding rt.llm invocation. A checkpoint saves the stage, request, and live Refs, while Engine retains their dependency closure and local write buffer. Checkpoint variables are retention roots, not additional LLM inputs. The full driver below shows their exact placement.

### D. ADD: Configure and construct the shared Engine once

**LEFT · WITHOUT AoD**

```python
model = RefundModel(db)
# The plain caller supplies db/model/task/config directly.
```

**RIGHT · WITH AoD**

```python
def make_spec():
    return {"id": TASK["workflow_id"], "code": CODE_VERSION,
            "driver": "refund_stages@1", "task": TASK, "config": CONFIG,
            "tables": ["cases", "customers", "refunds", "outbox"]}

def make_engine(db, model=None):
    model = model or RefundModel(db)
    spec, store = make_spec(), Store()
    store.register(spec)
    engine = Engine(store, db, model, check_refund_cap)
    return engine, store, model, spec["id"]
```

The workflow specification fixes the initial task, model configuration, code/driver versions, and allowed tables. The same Store must span preparation, failed validation, repair, and final commit. Keep this reusable setup outside the business stages.

| Resume point | Saved live values | Purpose |
| --- | --- | --- |
| L0 | task, config, request | Resume planning, then run SQL1 and SQL2. |
| L1 | task, config, request, cumulative | Resume analysis; keep X for the later A calculation. |
| L2 | task, config, request, analysis, amount | Resume notification; assemble the result and writes. |

At the L1 checkpoint, cumulative is saved because A will need it after L1 returns. L1 itself receives only the request built from evidence and configuration. **Keeping a value for continuation does not create a data edge to the LLM.** Consequently, changing X can leave L1 reusable.

## 3. Complete application functions

**LEFT · WITHOUT AoD**

```python
def plain_refund_agent(db, model, task, config):
    # L0 -> two concrete database reads.
    plan = model(plan_request(task, config))
    evidence = read_sql(db, case_query(plan))                  # SQL1
    cumulative = read_sql(db, refunds_query(plan))             # SQL2: X

    # SQL1 -> L1; L1 + SQL2 -> deterministic A.
    analysis = model(analysis_request(evidence, config))       # L1: B
    amount = refund_amount(analysis, cumulative)               # A

    # L1 + A -> L2. No accumulated conversation history.
    notice = model(notice_request(analysis, amount, config))   # L2
    result = refund_result(task, analysis, amount, notice)
    commands = refund_writes(result)
    return result, commands
```

**RIGHT · WITH AoD**

```python
@workflow_driver("refund_stages@1")
def agent_driver(rt, frame=None):
    if frame is None:
        task_ref = rt.input(rt.spec["task"])
        config = rt.input(rt.spec["config"])
        request = rt.pure("plan_request@staged1", task_ref, config)
        stage = "L0"
    else:
        saved = rt.saved_values(frame)
        task_ref, config, request = saved["task"], saved["config"], saved["request"]
        stage = frame["stage"]
        if stage == "L1":
            cumulative = saved["cumulative"]
        elif stage == "L2":
            analysis, amount = saved["analysis"], saved["amount"]
        elif stage != "L0":
            raise ValueError("Unknown refund continuation")

    if stage == "L0":
        rt.checkpoint("L0", request, task=task_ref, config=config)
        plan = rt.llm("refund.L0@1", request)
        evidence = rt.sql(rt.pure("case_query@staged1", plan))       # SQL1
        cumulative = rt.sql(rt.pure("refunds_query@staged1", plan)) # SQL2: X
        request = rt.pure("analysis_request@staged1", evidence, config)
        stage = "L1"

    if stage == "L1":
        rt.checkpoint("L1", request, task=task_ref, config=config,
                      cumulative=cumulative)
        analysis = rt.llm("refund.L1@1", request)                   # B
        amount = rt.pure("refund_amount@staged1", analysis, cumulative) # A
        request = rt.pure("notice_request@staged1", analysis, amount, config)
        stage = "L2"

    if stage == "L2":
        rt.checkpoint("L2", request, task=task_ref, config=config,
                      analysis=analysis, amount=amount)
        notice = rt.llm("refund.L2@1", request)
        result = rt.pure("refund_result@staged1", task_ref, analysis, amount, notice)
        commands = rt.pure("refund_writes@staged1", result)
        with rt.control(commands):
            for index in range(len(commands.value)):
                command = rt.pure("select_write@staged1", commands, index)
                rt.sql(command)   # Stage the concrete refund/case/outbox writes.
        return rt.output(result)
```

## 4. Concrete write commands (business logic unchanged)

```python
def refund_writes(result):
    workflow, case = result["workflow_id"], result["case_id"]
    amount, body = result["amount_cents"], result["notification"]
    commands = []
    if amount > 0:
        commands.append({"mode": "write", "label": "refund",
            "sql": "INSERT INTO refunds VALUES (?,?,?,?)",
            "params": [workflow + "/refund", case, result["customer_id"], amount]})
    return commands + [
        {"mode": "write", "label": "case_update",
         "sql": "UPDATE cases SET status=?, note=? WHERE id=?",
         "params": [result["status"], body, case]},
        {"mode": "write", "label": "notice",
         "sql": "INSERT INTO outbox VALUES (?,?,?)",
         "params": [workflow + "/notice", case, body]},
    ]
```

## 5. Runtime interfaces used by the application

| Interface | Application edit | Runtime behavior |
| --- | --- | --- |
| rt.input(value) | Capture an initial value | Returns a Ref used as a graph root. |
| rt.pure(name, *args) | Instrument deterministic work | Resolve Ref arguments, compute/reuse the helper result, record current data parents, and return a Ref. |
| rt.llm(slot, request) | Instrument a model call | Reuse the exact invocation’s saved response, or obtain a new response outside final validation. A miss during validation suspends execution. |
| rt.sql(call_ref) | Instrument SQL | Read current committed rows plus local buffered changes, or stage a write. Record data, active control, and conservative SQL-order dependencies. |
| rt.control(ref) | Instrument a branch or iteration decision | Operations inside the scope receive a control dependency on ref. Reading .value to choose a branch is supported when paired with this scope. |
| rt.checkpoint(stage, request, **refs) | Make a model call resumable | Save a program position and named live Refs. This does not change the model’s data dependencies or save database state. |
| rt.saved_values(frame) | Restore application locals | Return named Refs after Engine attaches the retained nodes and buffer to the repair attempt. |
| rt.output(ref) | Return an instrumented result | Record an OUTPUT node and return it to Engine. |

## 6. Expected selective reuse

| Change after preparation | Committed A | Model calls |
| --- | --- | --- |
| No conflicting update | $400 | L0, L1, L2 initially; no additional calls |
| X increases from $0 to $400 | $100 | L2 only during repair |
| X increases from $0 to $50 | $400 | No additional calls; L2 request is unchanged |
| Case delay changes from 9 to 2 days | $0 | L1 and L2 during repair |

With a concurrent $400 refund, the plain baseline commits its stale $400 candidate and reaches $800 total. AoD commits $100 and reaches the $500 cap. The original 15 tests cover this contrast, lineage, continuations, buffering, and atomic publication.

## 7. Checklist for another agent task

| Application surface | Edit to make | What to preserve |
| --- | --- | --- |
| Task inputs and model configuration | Wrap immutable initial values with rt.input. | Do not convert mutable DB observations into fixed inputs. |
| Prompt, parameter, and action builders | Register them and call through rt.pure with Ref arguments. | Pass Refs across these boundaries; extracting .value and computing outside Runtime hides dependencies. |
| Model calls | Use rt.llm with a stable logical slot and complete request. | A changing call order or branch may need stage/iteration/subcall IDs. The adapter must not use hidden conversation state. |
| Database/tool reads | Use an instrumented read adapter. | Read fresh state on final replay. A remote read is not a pure function merely because it is called from Python. |
| Branches and loops | Preserve the original control flow; add rt.control around dependent work. | Do not force another task into the refund application’s three stages. |
| Suspend/resume points | Save the live Refs and reconstruct locals on resume. | A dynamic agent loop can save its turn, history, pending tool call, and other actual live state. |
| Writes and notifications | Buffer transactional effects; use an outbox for messages. | A CRM or benchmark tool backend needs equivalent buffering/validation/publication support; rt.sql does not wrap arbitrary remote APIs. |
| Workflow entry point | Share one Store and call Engine.prepare / Engine.finish. | Final replay reconstructs decisions and writes. An earlier candidate write list is not authoritative. |

The application program contains explicit stages; it does not supply a prebuilt DAG to Store. Ref arguments expose data edges as those stages execute, and rt.control exposes dependencies on decisions controlling execution. Passing values alone cannot reveal where they came from.

Final validation in this implementation reexecutes both SQL queries. Only repair skips the retained prefix. The implementation is synchronous and resumes one missing LLM at a time. L0’s descriptive plan supplies the case used by the queries; the application defines the overall stages.

For CRMArena-like and customer-support benchmark agents, preserve the existing task logic and instrument these boundaries. This guide is a migration pattern; each non-SQL tool backend still needs an appropriate transactional adapter.
