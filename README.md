# AoD Refund DAG Demo

## Run and test

Requires **Python 3.10+** with **SQLite 3.37+**. Uses only the standard library; `RefundModel` is a scripted model substitute, so no API key is required. Run from the directory containing `AoD_Refund_DAG_Demo.py`:

```bash
# Run the refund, branch-change, and live-read demonstrations.
python3 AoD_Refund_DAG_Demo.py

# Run all correctness checks.
python3 AoD_Refund_DAG_Demo.py --test

# Optional: retain business databases in a fresh directory.
python3 AoD_Refund_DAG_Demo.py --directory ./my_new_demo
```

**Verified: 28 tests pass.** Coverage includes live reads, buffered writes, exact cache matching, selective repair, changed branches, predicate changes, writer exclusion, atomic rollback, and duplicate prevention.

The first demonstration prepares a $400 refund, observes another transaction's $400 refund against a $500 cap, repairs at L2, and commits $100. `--directory` retains only business databases; execution graphs, caches, and continuations remain in RAM.

## Core method

The agent executes speculatively against current committed data plus its own buffered writes, while an in-memory DAG records dependencies and caches retain computed results. Final validation replays the driver inside a protected transaction with a **new empty buffer**, reruns SQL in execution order, and reuses LLM responses only when their complete reconstructed requests match. An LLM cache miss saves the continuation, required graph nodes, and local buffer; the transaction rolls back, repair resumes outside it, and final replay is retried. A successful replay flushes its own writes and commits them atomically with the workflow receipt; no database image or retained snapshot is required.

The prototype uses SQLite `BEGIN IMMEDIATE` to exclude competing writers during final replay and publication. Serializable protection must cover the replay's reads, including predicates and absent rows, and its writes; speculative observations themselves may span different committed states.

```mermaid
flowchart TD
    P["Prepare using live reads and local writes"] --> V["Final replay with an empty buffer"]
    V -->|"Missing LLM response"| S["Save local state and roll back"]
    S --> R["Resume missing call outside transaction"]
    R -->|"Retry within budget"| V
    V -->|"Replay completes"| F["Flush writes and check invariant"]
    F -->|"Pass"| C["Commit writes and receipt"]
    F -->|"Failure"| E["Roll back and raise"]
    V -->|"Other execution error"| E
```

## Architecture and Core components

![Architecture](figures/AoD_Method_Architecture.png)

| Component | Responsibility |
| --- | --- |
| Agent driver | Advances the agent loop and selects operations from model responses |
| `Runtime` | Executes one attempt and records its dependencies and local effects |
| `Store` | Shares DAG nodes, cached values, and recovery state across attempts |
| `BufferedSQL` / `WriteBuffer` | Implements live reads with local changes and deferred writes |
| `Engine` | Coordinates preparation, protected replay, repair, and atomic commit |

### 1. Agent driver

**Interfaces:** `agent_driver(rt, frame=None)` runs from the beginning or a saved continuation and returns an output `Ref`. Registered pure helpers build requests, decode replies, select SQL calls, and append observations to history.

**Core data:** workflow `spec` contains initial messages, model configuration, allowed tables, code version, and turn limit. Local `history`, `config`, `request`, and `reply` are references to recorded values; `turn` identifies the model-call slot.

**How it works:** each turn builds a request, saves a continuation, calls `rt.llm(("agent_loop@1", turn), request)`, and decodes the response. Within `rt.control(decision)`, it returns when no calls remain or executes the selected SQL through `rt.sql()` and appends observations to history. The graph grows as this program runs; SQL choices come from the response, with no predefined refund graph.

### 2. Runtime

**Interfaces:** `Runtime(store, spec, db, model, cache_only=..., mode=...)` creates one attempt.

| Method | Behavior |
| --- | --- |
| `input(value)` / `output(ref)` | Record initial values / the final output; return a `Ref` |
| `pure(impl, *args)` | Resolve inputs, reuse or compute a deterministic result, and record a node |
| `llm(slot, request)` | Reuse an exact response; on a miss, call the model or raise `NeedsLLM` |
| `sql(call_ref)` | Read or stage a write and return a tool-observation `Ref` |
| `control(ref)` | Add control dependencies to operations within the scope |
| `continuation(...)` / `resume(state)` | Capture / restore driver and attempt working state |
| `flush()` | Publish buffered commands inside the final transaction |

**Core data:**

| Fields | Purpose |
| --- | --- |
| `attempt`, `position` | Identify this execution and each operation's position |
| `controls`, `last_db` | Track active control dependencies and the preceding SQL operation |
| `used_slots` | Prevent duplicate logical LLM slots within an attempt |
| `buffer`, `_sql_session` | Hold local changes and the adapter that overlays them on live reads |
| `writes`, `effect_nodes` | Describe staged writes and identify their DAG nodes |
| `frame` | Save the turn, history/config/request IDs, counters, slots, and preceding effects |

**How it works:** `_record()` adds the attempt, operation position, and active controls, then delegates node creation to `Store.record()`. `Ref` arguments supply data edges; `control()` supplies control edges; consecutive SQL operations supply conservative order edges. Cache hits create new nodes linked to current inputs. `cache_only=True` prohibits new model calls while still allowing pure computation and SQL.

```mermaid
flowchart TD
    D["Decoded decision"] -->|"Data and control"| Q["Selected SQL call"]
    Q -->|"Data"| O["SQL observation"]
    D -->|"Control"| O
    P["Previous SQL observation"] -->|"Order"| O
```

The driver saves `frame` immediately **before** each LLM invocation, so repair can retry the missing slot. `resume()` restores the local buffer, retained node membership, counters, slots, and prior effects; the driver retrieves the saved request and continues. These are explicit continuation boundaries, not arbitrary Python-stack checkpoints.

### 3. Store

**Interfaces:**

| Group | Methods |
| --- | --- |
| Workflow and attempt lifecycle | `register`, `load`, `begin`, `end`, `release`, `close` |
| Recording and graph access | `record`, `ref`, `nodes_for`, `ancestors`, `descendants` |
| Memo lookup | `lookup`, `lookup_pure` |
| Repair | `plan_repair`, `capture_resume`, `retain_resume`, `complete_repair` |

**Core data:** ordinary in-memory dictionaries and sets.

| Structure | Contents |
| --- | --- |
| `workflows` | Workflow ID → immutable specification |
| `nodes`, `children` | Node ID → immutable node; parent ID → child IDs |
| `attempts` | Attempt ID → mode, status, active node IDs, output root |
| `llm_memo`, `pure_memo` | Exact invocation → immutable saved value |
| `resume_states` | Resume ID → continuation, repair plan, and local `BufferState` |

A `Node` stores its implementation, argument recipe, output, status, and data/control/order parents. A `Ref` exposes its node ID and a copy of its value. Frozen mappings/tuples protect saved values from application mutation.

**How it works:** `record()` checks dependency membership, creates the node, updates the children index and active-node set, and optionally inserts a cache entry. Memo keys are:

```python
# LLM: one saved sample per logical slot and exact request.
(spec["id"], spec["code"], encode(slot), encode(request))

# Pure computation: same implementation and resolved values.
(spec["id"], spec["code"], impl, encode(inputs))
```

`encode()` produces JSON with sorted dictionary keys and preserved list order. Dictionary lookup compares complete keys; attempt and node IDs are excluded. Different request variants coexist, and `CACHE_MISS` distinguishes absence from a cached `None`.

For repair, `plan_repair()` compares aligned operation positions and traverses descendants to describe affected old work. It retains the ancestor closure of the **failed validation's** saved history, configuration, request, preceding effects, and last SQL node. `retain_resume()` shares these original nodes with the repair attempt. `ResumeState` combines that plan with the frame and local buffer; completing repair records the new candidate and releases the saved buffer.

### 4. BufferedSQL and WriteBuffer

**Interfaces:** `BufferedSQL(db, tables, buffer).execute(call)` handles a read or write; `flush()` applies ordered commands. `WriteBuffer.save()` produces an immutable `BufferState`; `WriteBuffer.restore(state)` recreates mutable local state.

**Core data:**

| Buffer field | Contents |
| --- | --- |
| `inserted[table][key]` | Complete newly inserted rows |
| `updated[table][key]` | Changed columns of existing rows |
| `deleted[table]` | Deleted primary keys |
| `commands` | Ordered `WriteIntent` records: SQL, parameters, expected row count |
| `flushed` | Prevents repeated publication and further agent SQL after flushing |

**How it works:** a per-statement SQL `WITH` expression overlays local changes on current base rows **before** filtering, joins, and aggregation. Untouched columns remain live. Writes update the overlay and append commands; they remain provisional. During final replay, `flush()` executes the original commands in order within the existing transaction and checks affected row counts. The engine commits or rolls back that transaction.

Every final attempt starts with an empty buffer and rebuilds its writes as execution proceeds, preserving read-your-own-writes. Repair restores only earlier local changes; subsequent queries still read current committed data.

### 5. Engine

**Interfaces:**

| Method | Execution policy | Normal outcome |
| --- | --- | --- |
| `prepare(workflow)` | Live reads, empty buffer, new model calls allowed | `prepared` |
| `try_commit(workflow)` | Protected full replay, empty buffer, model cache only | `committed` or `needs_repair` |
| `repair(resume_id)` | Restore continuation and local buffer; model calls allowed | `repaired` |
| `finish(workflow, max_attempts=8)` | Alternate final validation and repair within the retry budget | `committed` |

An existing business receipt can return `already_committed`. Call `prepare()` before `finish()` for the initial candidate.

**Core data:** references to `store`, the live database, the model callable, and an application validator. `Result` carries status, attempt ID, output, write descriptions, and optional resume ID/repair plan. The business table `workflow_commits(id, spec, output)` records committed outcomes.

**How it works:** the engine creates a runtime for each phase. `try_commit()` begins the transaction, replays the driver, flushes reconstructed writes, runs the validator, and commits business rows, outbox entries, and receipt together. A model miss saves local state and rolls back before repair; other execution or validation failures roll back and propagate. The receipt prevents duplicate business effects on retries, including after loss of RAM state when the business database persists.

`RefundModel` and `check_refund_cap` supply the demo's application behavior and invariant. They are replaceable dependencies; the model is scripted, and the outbox is not delivered by this prototype.

## Current scope

- Final validation replays the complete driver and every SQL operation encountered. The DAG does **not** yet select a minimal validation-query set or schedule arbitrary unaffected later branches; affected-effect lists describe repair candidates.
- One synchronous controller owns each `Store`, and repair resumes one ready LLM call. Repeated conflicts can exhaust the retry budget.
- Retain the same `Store` across attempts. `release(workflow)` frees that workflow's state; unfinished progress is lost on process restart.
- Pure functions must depend only on explicit inputs. Track dependencies with `Ref` arguments and control scopes; include all model inputs in the request. Bump `CODE_VERSION` when driver/operator semantics change.
- The SQL adapter supports the demo's `SELECT` queries and bounded single-table `INSERT VALUES`, `UPDATE`, and `DELETE`. Unsupported forms are rejected; triggers, generated keys, foreign keys, DML subqueries, and arbitrary external effects are outside this prototype. Use `ORDER BY` when result order matters.
