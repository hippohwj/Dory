# Single-turn mode

Why CRMArena-Pro's default evaluation mode exists, the cast of components
involved in one episode, what each one does, and a fully worked concrete
trajectory showing them all in action.

Companion to [`ARCHITECTURE.md`](./ARCHITECTURE.md) (general benchmark
wiring), [`BENCHMARK_TASKS.md`](./BENCHMARK_TASKS.md) (what each task asks),
and [`SMOKE_TEST_TUTORIAL.md`](./SMOKE_TEST_TUTORIAL.md) (how to run it).

---

## Why single-turn exists

Single-turn is the **isolated-skill measurement** mode. The agent receives
the fully-specified question as the user message and produces an answer in
one episode — no clarification dialogue, no incremental spec revelation.
Three reasons it is the default for the paper's headline results:

1. **Skill isolation.** Multi-turn entangles "can write correct SOQL" with
   "can extract a spec from an underspecified question." Single-turn
   measures the first cleanly; the gap between single-turn and multi-turn
   scores then quantifies the second.
2. **Reproducibility.** No simulated-user LLM in the loop → fewer sources
   of stochastic noise → easier to compare model A vs model B.
3. **Cost.** No third LLM endpoint per task → ~2–3× cheaper to run than
   multi-turn.

Paper Table 2's headline numbers (`o1` 47.5 %, `gpt-4o-mini` 21.3 % on
B2B, etc.) are all single-turn. Multi-turn results are reported separately
to expose the additional information-gathering skill drop.

---

## The cast (single-turn mode)

| # | Role | Function & duty | Lives in |
|---|---|---|---|
| 1 | **Orchestrator** | Top-level driver. Picks task instances one at a time, creates env + agent, calls `agent.act()`, appends result to checkpointed JSON. Owns the `for` loop. | `run_tasks.py:13-159` |
| 2 | **Task instance** | The "exam question." A dict with `query` (natural-language instruction), `metadata` (extra context), `answer` (ground truth), `reward_metric` (how to score), `task` (category). Loaded once from HuggingFace at startup. | `crm_sandbox/data/assets.py`; per-task dicts in HF dataset `Salesforce/CRMArenaPro` |
| 3 | **ChatAgent** | The agent runner. Assembles the system prompt (persona + schema + metadata), runs the ReAct loop, calls the LLM, parses `<execute>` / `<respond>` tags, hands actions to env, appends observations to the message history. Outer loop terminator on `respond` or `max_turns`. | `crm_sandbox/agents/chat_agent.py` |
| 4 | **Agent LLM** | The model under test (`gpt-4o-mini`, `o1`, `gemini-2.5-pro`, etc.). Receives the message history, emits a `<thought>` block + one action. This is the artifact the benchmark scores. | external — via `litellm.completion()` |
| 5 | **ChatEnv** | The environment between agent and the world. Receives actions; on `execute` it calls `SalesforceConnector.run_query`; on `respond` it triggers the evaluator and ends the episode. Maintains task state, action log, observation log. | `crm_sandbox/env/env.py:10-82` |
| 6 | **SalesforceConnector** | Thin SOQL/SOSL facade. Strips ```` ```sql ```` fences, dispatches SOQL vs SOSL by checking the `FIND` prefix, calls `simple_salesforce`, normalizes the response (drops `attributes`, prunes all-null columns), surfaces Salesforce errors as `(error_string, 0)` so the env can return them to the agent without crashing. | `crm_sandbox/env/connect_sandbox.py` |
| 7 | **Salesforce Org** | The actual database. A hosted multi-tenant CRM with 25 object types populated with synthetic B2B or B2C data (29 K / 54 K records). Only SOQL/SOSL accepted; read-only access for the benchmark. | external — `login.salesforce.com` |
| 8 | **Evaluator** | The reward judge. On `respond`, it compares the agent's answer text against `task["answer"]`. Tries fast-path exact string match first; falls back to LLM-based answer extraction with task-specific prompts (ID extractor for `case_routing`, month extractor for `monthly_trend_analysis`, BANT extractor for `lead_qualification`, etc.). Outputs `{parsed_answer, reward ∈ {0, 1}}`. | `crm_sandbox/env/env.py:267-565` |
| 9 | **Evaluator LLM** | The extractor model (default `gpt-4o`). Pulls structured answers out of free-text responses. Only fires when the fast-path exact match fails. | external — via `litellm.completion()` |

(In single-turn, the simulated user from multi-turn mode is absent.)

---

## End-to-end concrete scenario

**Task chosen**: `monthly_trend_analysis` instance `idx=312`, B2B Org, model
`gpt-4o-mini`. This task picks the answer-extractor evaluator path (richer
than `handle_time`'s short-circuited exact-match).

```python
task = {
    "idx":  312,
    "task": "monthly_trend_analysis",
    "query": "In 2023, which month had the highest number of new cases "
             "created? Return the month name.",
    "metadata": {
        "required": "Cases created during the 2023 calendar year",
        "optional": "Group by calendar month and count records."
    },
    "answer": ["June"],
    "reward_metric": "exact_match",
    "persona": "You are an operations analyst preparing monthly trends."
}
```

Ground truth: `["June"]`.

### Stage 1 — Orchestrator selects the instance

`run_tasks.py:87` iterates the 100 instances of `monthly_trend_analysis`.
When `idx=312` comes up:

```python
print(f"Running task {idx}")
reward = agent.act(env, idx=312)         # ← line 121
```

The orchestrator's sole job here is to call `agent.act()` and later append
the result to `results/.../results_*.json`.

### Stage 2 — Task is loaded into the env

`ChatAgent.act()` immediately calls `env.reset(task_index=312)`:

```python
# env.py:33
def reset(self, task_index):
    self.task = self.tasks[task_index]
    self.actions = []
    return self.task["query"], self.task["metadata"]
```

This returns the natural-language query string and the metadata block to
the agent. The `task` dict is now ChatEnv's internal state for the rest
of the episode.

### Stage 3 — ChatAgent assembles the system prompt

`chat_agent.py:86-97` builds the prompt from four ingredients:

1. **Persona + ReAct guidelines** from `REACT_INTERNAL_PROMPT` (`prompts.py`).
2. **Schema description** — all 25 Salesforce objects with their fields,
   rendered from `B2B_SCHEMA`.
3. **Task metadata** — appends `task["metadata"]["required"]`
   (`"Cases created during the 2023 calendar year"`).
4. **User message** — the verbatim `task["query"]`.

Resulting `messages`:

```python
messages = [
    {"role": "system", "content":
        "You are an expert in Salesforce... [persona]\n"
        "Instructions: ...\n"
        "Action: 'execute' or 'respond'...\n"
        "...\n"
        "Case\n"
        "  - Id, OwnerId, CreatedDate, ClosedDate, Status, ...\n"
        "CaseHistory__c\n"
        "  - CaseId__c, Field__c, OldValue__c, NewValue__c, ...\n"
        "...[all 25 objects]\n"
        "\nCases created during the 2023 calendar year"
    },
    {"role": "user", "content":
        "In 2023, which month had the highest number of new cases created? "
        "Return the month name."
    }
]
```

### Stage 4 — First Agent-LLM call (turn 1)

`chat_agent.py:127`:

```python
res = litellm.completion(
    model="gpt-4o-mini-2024-07-18",
    custom_llm_provider="openai",
    messages=messages,
    temperature=0.0,
    max_tokens=2000,
)
```

The Agent LLM's response:

```
<thought>
I need to count cases per month in 2023. I'll fetch CreatedDate for all
cases in 2023 and group by calendar month.
</thought>
<execute>
SELECT CreatedDate
FROM Case
WHERE CreatedDate >= 2023-01-01T00:00:00Z
  AND CreatedDate < 2024-01-01T00:00:00Z
</execute>
```

ChatAgent parses this (`message_action_parser`, line 197) into:

```python
action = {"name": "execute", "content": "SELECT CreatedDate FROM Case WHERE ..."}
```

### Stage 5 — ChatEnv dispatches the SOQL

`env.py:45`:

```python
def step(self, action):
    if action["name"] == "execute":
        result, status = self.sf_connector.run_query(action["content"])
        observation = result
        ...
```

### Stage 6 — SalesforceConnector → Salesforce REST API → records

`connect_sandbox.py:40-72`:

```python
def run_query(self, query):
    # 1. Strip ```sql fences if present
    query = self.preprocess_query(query)
    # 2. SOQL (not SOSL — doesn't start with FIND)
    result = self.sf.query_all(query)          # ← HTTPS to Salesforce
    # 3. Normalize records
    for row in result["records"]:
        del row["attributes"]
    return list_of_normalized_dicts, 1
```

Salesforce returns ~487 records (representative number — actual data is
synthetic):

```python
result = [
    {"CreatedDate": "2023-01-04T08:22:11.000+0000"},
    {"CreatedDate": "2023-01-08T14:55:00.000+0000"},
    {"CreatedDate": "2023-01-12T09:00:00.000+0000"},
    {"CreatedDate": "2023-02-03T11:30:00.000+0000"},
    ...
    {"CreatedDate": "2023-06-04T08:00:00.000+0000"},
    {"CreatedDate": "2023-06-09T15:22:00.000+0000"},
    {"CreatedDate": "2023-06-15T10:11:00.000+0000"},
    ...
    # ~487 records total
]
status = 1
```

The connector returns this to ChatEnv, which appends it as `observation`
and bundles `done=False`, `reward=0`.

### Stage 7 — Observation becomes the next user message

`chat_agent.py:177`:

```python
self.messages.append({
    "role": "user",
    "content": f"Salesforce instance output: [list of 487 dicts ...]"
})
```

`messages` now has 3 entries.

### Stage 8 — Second Agent-LLM call (turn 2)

The Agent LLM now sees the 487 dates and reasons about them:

```
<thought>
I have 487 cases. Let me count by month from the CreatedDate field:
- January: 32
- February: 28
- March: 41
- April: 35
- May: 44
- June: 78    ← highest
- July: 51
- August: 43
- September: 39
- October: 37
- November: 41
- December: 38

June has the most new cases (78).
</thought>
<respond>The month with the highest number of new cases in 2023 was June,
with 78 cases.</respond>
```

ChatAgent parses → `action = {"name": "respond", "content": "The month
with the highest number of new cases in 2023 was June, with 78 cases."}`.

### Stage 9 — ChatEnv triggers the Evaluator

`env.py:56`:

```python
elif action["name"] == "respond":
    observation = "DONE"
    done = True
    reward_info = self.calculate_reward()       # ← evaluator runs
    reward = reward_info["reward"]
```

`calculate_reward` → `Evaluator.evaluate(...)` (`env.py:527`):

```python
proposed_answer = "The month with the highest number of new cases in 2023 was June, with 78 cases."
gt_answer = ["June"]
reward_metric = "exact_match"
task_name = "monthly_trend_analysis"
```

### Stage 10 — Evaluator: fast-path exact match fails

`env.py:534-548`:

```python
# Try exact string match first
if len(gt_answer) == 1:
    cleaned_proposed = proposed_answer.strip().strip('"').strip("'")
    # cleaned_proposed = "The month with the highest..."
    # gt_answer[0] = "June"
    if cleaned_proposed == gt_answer[0]:        # False — strings don't match
        return {"parsed_answer": [...], "reward": 1}

# Fall through to LLM-based extraction
parsed_answers = sorted(self.parse_answers(proposed_answer, task_name))
```

The proposed answer is a sentence, not `"June"` verbatim. Exact match
misses → goes to LLM extraction.

### Stage 11 — Evaluator-LLM extracts the month

`Evaluator.parse_answers` (`env.py:398`) picks the **month system prompt**
for this task category:

```python
if task_name == "monthly_trend_analysis":
    system_prompt = self.month_system_prompt    # ← from env.py:314
```

The month extractor prompt (paraphrased):

```
You are an evaluator that extracts Months from a text response.
Guidelines:
  - Focus only on extracting Months (e.g. May, June).
  - If multiple Months are present, extract all of them.
  - If no Month is found, respond with "None".

Examples:
  Input: "June has the most issues."
  Output: { "extracted_answers": ["June"] }
  ...
```

This goes to the Evaluator LLM (`gpt-4o`):

```python
res = litellm.completion(
    model="gpt-4o",
    custom_llm_provider="openai",
    messages=[
        {"role": "system", "content": month_system_prompt},
        {"role": "user", "content": "The month with the highest number of new cases in 2023 was June, with 78 cases."}
    ]
)
# response.content = '{ "extracted_answers": ["June"] }'

parsed_answers = ["June"]
```

### Stage 12 — Evaluator scores

`env.py:549-553`:

```python
parsed_answers = sorted(["June"])      # ["June"]
if parsed_answers == sorted(gt_answer): # ["June"] == ["June"] → True
    reward = 1
```

Returns:

```python
{"parsed_answer": ["June"], "reward": 1}
```

### Stage 13 — ChatEnv ends the episode

```python
info["end_reason"] = {
    "source": "agent",
    "message": "Submit action",
    "content": "The month with the highest...",
    "parsed_answer": ["June"]
}
return "DONE", reward=1, done=True, info
```

### Stage 14 — ChatAgent.act exits the ReAct loop

`done=True` breaks out of the while loop (`chat_agent.py:174-175`). The
function returns `reward=1`.

### Stage 15 — Orchestrator records and moves on

`run_tasks.py:125-156`:

```python
result = {
    "task_id": 312,
    "task_type": "monthly_trend_analysis",
    "gt_answer": ["June"],
    "reward": 1,
    "agent_info": {
        "end_reason": {...},
        "observation_sizes": [487],
        "usage": {
            "cost": [0.00018, 0.00026],
            "completion_tokens": [42, 198],
            "prompt_tokens": [5640, 8980],
            "total_tokens": [5682, 9178]
        },
        "total_cost": 0.00044,
        "num_turns": (0, 2)
    },
    "traj": [...full messages...]
}
```

Appended to
`results/smoke_b2b/results_gpt-4o-mini-2024-07-18_react_monthly_trend_analysis.json`.
Console prints `✅ task_id=312`. Loop continues to `idx=313` with a fresh
env state.

---

## What this trajectory reveals about each role

| Role | What it actually did in this trajectory |
|---|---|
| Orchestrator | 1 call to `agent.act(env, 312)`, 1 JSON append, 1 console print. |
| Task instance | Supplied the query, metadata, ground truth (`["June"]`), reward metric. |
| ChatAgent | Assembled prompt, ran 2 ReAct iterations, parsed 1 `execute` and 1 `respond`, ended cleanly. |
| Agent LLM | 2 completions: turn 1 (`gpt-4o-mini` thinks + writes SOQL), turn 2 (does mental aggregation, writes free-text answer). |
| ChatEnv | 2 `step()` calls: routed SOQL to connector, routed respond to evaluator. |
| SalesforceConnector | 1 SOQL execute. 1 HTTPS round-trip. Returned 487 records normalized to list-of-dicts. |
| Salesforce Org | Ran one `SELECT CreatedDate FROM Case WHERE ...`, returned the rows. Read-only, no side effects. |
| Evaluator | 1 evaluate() call. Fast-path exact match failed (free-text response), fell through to LLM extraction with `month_system_prompt`. |
| Evaluator LLM | 1 completion: extracted `["June"]` from the agent's sentence. |

**Endpoint tally**: 2 Agent-LLM calls + 1 Salesforce call + 1 Evaluator-LLM
call = 4 external round-trips for one task instance. Total cost ≈ $0.0005
(Agent + Evaluator together).
