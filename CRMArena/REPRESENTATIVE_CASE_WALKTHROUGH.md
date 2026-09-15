# Walkthrough — `wrong_stage_rectification` (idx = 403)

End-to-end single-turn lifecycle for one concrete instance of the
`wrong_stage_rectification` task, using a realistic `gpt-4o-mini`
trajectory: three separate SOQL reads, terse exact-match response, no
evaluator LLM call. **Total 4 LLM calls, 3 SOQL queries, SOQL/LLM
ratio = 0.75.**

Companion to:

- [`SINGLE_TURN.md`](./SINGLE_TURN.md) — why single-turn mode exists +
  per-role function definitions (the 9 roles referenced below are
  documented there).
- [`ARCHITECTURE.md`](./ARCHITECTURE.md) — abstract component diagram
  and per-task lifecycle.
- [`BENCHMARK_TASKS.md`](./BENCHMARK_TASKS.md) — what the
  `wrong_stage_rectification` task category does in general.
- [`TREESHAPE_STATS.md`](./TREESHAPE_STATS.md) — how this walkthrough
  feeds into the best-of-N tree-shape characterization.

---

## Why this instance

`wrong_stage_rectification` idx=403 was picked for documentation because
the trajectory shape it produces against `gpt-4o-mini` is:

1. **Realistic** — three separate SOQL reads (Opportunity, Tasks,
   Events) matches how smaller models typically decompose multi-object
   tasks. Parent-child subquery collapses are rare on this model.
2. **SOQL-dominated** — ratio 0.75 makes the DB layer the visible bulk
   of the work, which is the property the branching-DB / best-of-N
   analysis hinges on.
3. **Write-extension-ready** — the entire trajectory ends in a single
   one-field write target (`Opportunity.StageName`). Trivially
   convertible to a write task by replacing the final `<respond>` with
   an `UPDATE` statement.
4. **No evaluator LLM** — the agent's terse `<respond>Negotiation</respond>`
   triggers the Evaluator's fast-path exact match, short-circuiting the
   extractor LLM. Cleanest possible cost profile per episode.

---

## Setup

```python
task = {
    "idx":  403,
    "task": "wrong_stage_rectification",
    "query": "For opportunity 006Wt000003XYZIAY, check whether the current "
             "StageName accurately reflects the activities (Tasks and Events) "
             "associated with this opportunity. If not, return only the most "
             "appropriate stage name. The possible stages are: Qualification, "
             "Discovery, Quote, Negotiation, Closed.",
    "metadata": {
        "required": "Opportunity Id: 006Wt000003XYZIAY. Possible stages: "
                    "Qualification, Discovery, Quote, Negotiation, Closed. "
                    "Respond with just the stage name.",
    },
    "answer": ["Negotiation"],
    "reward_metric": "exact_match",
    "persona": "You are a sales operations manager auditing pipeline data."
}
```

Ground truth: `["Negotiation"]`. Underlying DB state for the targeted
Opportunity:

- `StageName = "Discovery"` (the current, wrong value the agent must
  rectify)
- 4 related `Task` records — all negotiation-stage signals
- 2 related `Event` records — both negotiation-stage meetings

The prompt's `Respond with just the stage name.` is a deliberate nudge
toward terse output. It keeps the evaluator on its exact-match fast
path and avoids the extractor LLM call.

---

## Stage 1 — Orchestrator picks idx 403

```python
# run_tasks.py:121
for idx, task in selected_tasks.items():        # idx=403 is one iteration
    ...
    reward = agent.act(env, idx=403)
```

## Stage 2 — Task loaded into env

```python
# env.py:33
def reset(self, task_index):
    self.task = self.tasks[task_index]
    self.actions = []
    return self.task["query"], self.task["metadata"]
```

## Stage 3 — ChatAgent assembles system prompt

`chat_agent.py:86-97` builds the prompt from persona + ReAct guidelines
+ `B2B_SCHEMA` + `task["metadata"]["required"]`. Initial `messages`:

```python
messages = [
    {"role": "system", "content":
        "You are an expert in Salesforce... [persona]\n"
        "Instructions: ...\n"
        "Action: 'execute' or 'respond'...\n"
        "Opportunity\n"
        "  - Id, StageName, Name, Amount, CloseDate, OwnerId, ...\n"
        "Task\n"
        "  - Id, Subject, Description, ActivityDate, WhatId, Status, ...\n"
        "Event\n"
        "  - Id, Subject, Description, ActivityDate, WhatId, ...\n"
        "...[all 25 objects]\n"
        "\nOpportunity Id: 006Wt000003XYZIAY. Possible stages: "
        "Qualification, Discovery, Quote, Negotiation, Closed. "
        "Respond with just the stage name."
    },
    {"role": "user", "content":
        "For opportunity 006Wt000003XYZIAY, check whether the current "
        "StageName accurately reflects the activities..."
    }
]
```

---

## Stage 4 — Agent-LLM call #1: fetch the Opportunity

```python
# chat_agent.py:127
res = litellm.completion(
    model="gpt-4o-mini-2024-07-18",
    custom_llm_provider="openai",
    messages=messages,
    temperature=0.0,
    max_tokens=2000,
)
```

Agent's response:

```
<thought>
I need to check this opportunity's current stage and its activities.
Let me start by getting the opportunity itself to see what stage it's in.
</thought>
<execute>
SELECT Id, StageName, Name, Amount, CloseDate
FROM Opportunity
WHERE Id = '006Wt000003XYZIAY'
</execute>
```

Parsed → `action = {"name": "execute", "content": "SELECT Id, StageName, ..."}`.

## Stage 5 — ChatEnv → SalesforceConnector → Salesforce Org (read #1)

```python
# env.py:45
result, status = self.sf_connector.run_query(action["content"])
```

Salesforce returns:

```python
result = [{
    "Id":        "006Wt000003XYZIAY",
    "StageName": "Discovery",
    "Name":      "Globex Inc - Enterprise Upgrade",
    "Amount":    180000,
    "CloseDate": "2024-07-15"
}]
status = 1
```

ChatEnv wraps as `observation`, `done=False`, `reward=0`. Appended to
`messages` as `"Salesforce instance output: [{...}]"`.

---

## Stage 6 — Agent-LLM call #2: fetch the Tasks

Agent now knows current stage is `"Discovery"`. Next it inspects
activities:

```
<thought>
Current stage is "Discovery". Now let me check the Tasks associated
with this opportunity to see what activities are happening.
</thought>
<execute>
SELECT Id, Subject, Description, ActivityDate, Status
FROM Task
WHERE WhatId = '006Wt000003XYZIAY'
ORDER BY ActivityDate DESC
LIMIT 10
</execute>
```

## Stage 7 — ChatEnv dispatches (read #2)

Salesforce returns:

```python
result = [
    {"Id": "00T3a000001a1", "Subject": "Pricing & discount terms — round 3",
     "Description": "Settled on 18% volume discount, MSA red-line returned",
     "ActivityDate": "2024-05-09", "Status": "Completed"},
    {"Id": "00T3a000001a2", "Subject": "Procurement legal review",
     "Description": "Their legal team flagged 3 clauses; sent counter-proposal",
     "ActivityDate": "2024-05-02", "Status": "Completed"},
    {"Id": "00T3a000001a3", "Subject": "Final commercial proposal",
     "Description": "Sent revised commercial doc with adjusted SLA",
     "ActivityDate": "2024-04-25", "Status": "Completed"},
    {"Id": "00T3a000001a4", "Subject": "Quote v2 walkthrough",
     "Description": "Reviewed quote v2 line-by-line with CFO",
     "ActivityDate": "2024-04-20", "Status": "Completed"}
]
status = 1
```

Appended to messages.

---

## Stage 8 — Agent-LLM call #3: fetch the Events

```
<thought>
The Tasks all show negotiation-stage activities (pricing, legal review,
final commercial proposal). Let me also check Events for any related
meetings to confirm the picture.
</thought>
<execute>
SELECT Id, Subject, Description, ActivityDate
FROM Event
WHERE WhatId = '006Wt000003XYZIAY'
ORDER BY ActivityDate DESC
LIMIT 10
</execute>
```

## Stage 9 — ChatEnv dispatches (read #3)

Salesforce returns:

```python
result = [
    {"Id": "00U3a000001e1", "Subject": "Contract terms negotiation",
     "Description": "90-min call: payment terms, termination clause, IP",
     "ActivityDate": "2024-05-07"},
    {"Id": "00U3a000001e2", "Subject": "Executive alignment",
     "Description": "Their CFO and CTO joined for commercial-side close-out",
     "ActivityDate": "2024-04-30"}
]
status = 1
```

Appended to messages.

---

## Stage 10 — Agent-LLM call #4: synthesize and terse respond

The agent now has all the evidence and commits to a clean
exact-match-friendly answer:

```
<thought>
Evidence summary:
- Current StageName: "Discovery"
- 4 recent Tasks: pricing/discount round 3, legal review, final commercial
  proposal, quote v2 walkthrough — all late-stage pricing/contract work
- 2 recent Events: contract terms negotiation, executive alignment

Signal interpretation:
- "Pricing & discount terms — round 3" → late-stage Negotiation
- "Procurement legal review" → Negotiation (contract phase)
- "Final commercial proposal" → Negotiation
- "Quote v2 walkthrough" → quote already exists, past Quote stage
- "Contract terms negotiation" → explicit Negotiation activity
- "Executive alignment" → close-out preparation

No close-out activities (no signed contract, no onboarding) → not Closed yet.
No discovery activities (no requirements gathering, no early demos).

The opportunity is clearly in Negotiation, not Discovery.
</thought>
<respond>Negotiation</respond>
```

Parsed → `action = {"name": "respond", "content": "Negotiation"}`.

---

## Stage 11 — ChatEnv triggers the Evaluator (fast path)

`env.py:56`:

```python
elif action["name"] == "respond":
    observation = "DONE"
    done = True
    reward_info = self.calculate_reward()
    reward = reward_info["reward"]
```

`Evaluator.evaluate` (`env.py:534-548`):

```python
proposed_answer = "Negotiation"
gt_answer       = ["Negotiation"]
reward_metric   = "exact_match"

# Fast-path exact match
if len(gt_answer) == 1:
    cleaned_proposed = proposed_answer.strip().strip('"').strip("'")
    # cleaned_proposed = "Negotiation"
    # gt_answer[0]     = "Negotiation"
    if cleaned_proposed == gt_answer[0]:           # True → SHORT-CIRCUIT
        return {"parsed_answer": ["Negotiation"], "reward": 1}
# (never reaches the LLM-extractor branch)
```

The terse one-word response hits the exact-match fast path. **No
Evaluator LLM call.**

## Stage 12 — ChatEnv ends the episode

```python
info["end_reason"] = {
    "source": "agent",
    "message": "Submit action",
    "content": "Negotiation",
    "parsed_answer": ["Negotiation"]
}
return "DONE", reward=1, done=True, info
```

## Stage 13 — ChatAgent exits the ReAct loop

`done=True` breaks out (`chat_agent.py:174-175`). Returns `reward=1`.

## Stage 14 — Orchestrator records and moves on

```python
result = {
    "task_id":   403,
    "task_type": "wrong_stage_rectification",
    "gt_answer": ["Negotiation"],
    "reward":    1,
    "agent_info": {
        "end_reason":        {...},
        "observation_sizes": [1, 4, 2],          # 1 Opp, 4 Tasks, 2 Events
        "usage": {
            "cost":              [0.00018, 0.00020, 0.00021, 0.00026],
            "completion_tokens": [42, 47, 51, 184],
            "prompt_tokens":     [5723, 6021, 6398, 7124],
            "total_tokens":      [5765, 6068, 6449, 7308]
        },
        "total_cost": 0.00085,
        "num_turns":  (0, 4)
    },
    "traj": [...full messages...]
}
```

Appended to
`results/smoke_b2b/results_gpt-4o-mini-2024-07-18_react_wrong_stage_rectification.json`.
Console prints `✅ task_id=403`.

---

## What each role did in this trajectory

| Role | Action count | Cost |
|---|---|---|
| Orchestrator | 1 call to `agent.act(env, 403)`; 1 JSON append | — |
| Task instance | Supplied query, metadata, ground truth `["Negotiation"]` | — |
| ChatAgent | Assembled prompt, ran **4** ReAct turns, parsed 3 `execute`s + 1 `respond` | — |
| **Agent LLM** | **4 completions** (turn 1 SOQL Opp, turn 2 SOQL Tasks, turn 3 SOQL Events, turn 4 synthesize + respond) | $0.00085 |
| ChatEnv | 4 `step()` calls: 3 to connector, 1 to evaluator | — |
| **SalesforceConnector** | **3 SOQL executes**, 3 HTTPS round-trips, returned 1 + 4 + 2 = 7 records | — |
| Salesforce Org | 3 `SELECT` queries against Opportunity, Task, Event — read-only | — |
| Evaluator | 1 evaluate() call. **Fast-path exact match succeeded** | — |
| **Evaluator LLM** | **0 calls** — short-circuited by terse response | $0 |

**Endpoint tally**:

- Agent LLM calls: **4**
- Salesforce SOQL calls: **3**
- Evaluator LLM calls: **0**
- Total LLM calls: **4**
- **SOQL / total-LLM ratio: 3 / 4 = 0.75**

---

## Comparison across trajectory variants of the same instance

Same `idx=403`, three different agent decompositions, all reach
`reward=1`:

| Variant | Agent turns | SOQL | Eval LLM | Total LLM | Ratio |
|---|---|---|---|---|---|
| Parent-child collapse (1 read) | 2 | 1 | 0 | 2 | 0.50 |
| Two-read split | 3 | 2 | 0 | 3 | 0.67 |
| **Three-read (this walkthrough — realistic gpt-4o-mini)** | **4** | **3** | **0** | **4** | **0.75** |
| Three-read + verbose respond | 4 | 3 | 1 | 5 | 0.60 |

The three-read pattern with terse respond is what you'd actually observe
in the results JSON if you ran this instance against `gpt-4o-mini`. It's
the **honest** representation of the agent's behavior — not the most
compact possible, not the most verbose, but the typical one.

The other variants are valid and would also produce `reward = 1` on the
same instance — they differ only in how the agent decomposes the work.

---

## Why this trajectory is ideal for the best-of-N + write-extension study

Three properties:

1. **SOQL-dominated (ratio 0.75).** Most of the work the branching DB
   has to support is reads, with one final write at commit time. This is
   the read-heavy, write-light profile that justifies copy-on-write
   branching.

2. **Each SOQL becomes a potential branching point** under Variant B
   per-turn sampling (`TREESHAPE_STATS.md`). If you sample K=3 candidate
   SOQLs per turn (each agent turn explores 3 alternative reads), you
   get D=4 depth × F_i=3 fanout = up to 81 branches per task instance.
   The realistic 3-read trajectory shows exactly where those branching
   opportunities sit.

3. **Clean single-field write extension.** Replace
   `<respond>Negotiation</respond>` with
   `UPDATE Opportunity SET StageName = 'Negotiation' WHERE Id = '006Wt000003XYZIAY'`.
   The agent's reasoning trajectory (the 3 reads) becomes the
   *justification* for the write; the selector can independently
   re-check the activities against the proposed stage on each candidate
   branch.
