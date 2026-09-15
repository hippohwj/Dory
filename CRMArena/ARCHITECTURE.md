# Benchmark Architecture

How CRMArena-Pro's components fit together, and what happens during one task
instance. Companion to [`SMOKE_TEST_TUTORIAL.md`](./SMOKE_TEST_TUTORIAL.md)
(how to run it) and [`BENCHMARK_TASKS.md`](./BENCHMARK_TASKS.md) (what each
task does).

---

## Component architecture

```
                    ┌──────────────────────────────────────────┐
                    │           HuggingFace Hub                │
                    │   Salesforce/CRMArenaPro                 │
                    │   • TASKS_B2B / TASKS_B2C (queries)      │
                    │   • B2B_SCHEMA / B2C_SCHEMA              │
                    └─────────────────┬────────────────────────┘
                                      │ load_dataset() at startup
                                      ▼
   ┌───────────────────────────────────────────────────────────────────┐
   │                          run_tasks.py                             │
   │   • parses CLI args (model, task, org_type, interactive…)         │
   │   • for each task instance: agent.act(env, idx)                   │
   │   • appends result to results/.../results_*.json (checkpoint)     │
   └────────────────┬──────────────────────────────────────────────────┘
                    │ instantiates once
       ┌────────────┴─────────────┐
       ▼                          ▼
 ┌─────────────────┐      ┌────────────────────────────────────────┐
 │   ChatAgent     │◄────►│   ChatEnv   /   InteractiveChatEnv     │
 │                 │      │                                        │
 │ • builds prompt │      │ • holds the current task               │
 │   (persona +    │      │ • holds sf_connector                   │
 │    schema +     │      │ • holds evaluator                      │
 │    metadata)    │      │ • (multi-turn) holds user_sim          │
 │ • ReAct loop    │      └──┬──────────────┬──────────────┬───────┘
 │ • parses        │         │              │              │
 │   <execute>/    │         │ execute      │ respond      │ respond
 │   <respond>     │         │              │ (single-turn)│ (multi-turn)
 └────────┬────────┘         ▼              ▼              ▼
          │           ┌──────────────┐  ┌──────────┐  ┌──────────────┐
          │           │ Salesforce   │  │Evaluator │  │LLMUserSimulation│
          │           │ Connector    │  │          │  │     Env       │
          │           │              │  │•extract  │  │•persona, query│
          │           │•run_query()  │  │  answer  │  │•reveals info  │
          │           │•strips ```sql│  │•exact/   │  │  incrementally│
          │           │•drops null   │  │  fuzzy/  │  │•emits ###STOP#│
          │           │  columns     │  │  refusal │  │               │
          │           └───┬──────────┘  └────┬─────┘  └──────┬───────┘
          │               │ simple_       │ litellm        │ litellm
          │               │ salesforce    │ completion     │ completion
          │               │ (REST API)    │                │
          │               ▼               ▼                ▼
          │       ┌──────────────┐  ┌──────────────┐  ┌──────────────┐
          │       │ Salesforce   │  │ Evaluator    │  │ Simulated-   │
          │       │ Sandbox Org  │  │ LLM          │  │ User LLM     │
          │       │ (B2B or B2C) │  │ (gpt-4o)     │  │ (gpt-4o)     │
          │       │              │  └──────────────┘  └──────────────┘
          │       │ • 25 objects │
          │       │ • 29K / 54K  │
          │       │   records    │
          │       │ • SOQL/SOSL  │
          │       │   only       │
          │       └──────────────┘
          │
          │ litellm.completion
          ▼
   ┌──────────────────────┐
   │   Agent LLM          │
   │  OpenAI / Vertex /   │
   │  Together / Bedrock  │
   │  (the model under    │
   │   test)              │
   └──────────────────────┘
```

**Three distinct LLM endpoints get called per session** — easy to miss:

1. **Agent LLM** (the one being benchmarked).
2. **Evaluator LLM** (default `gpt-4o`) — extracts the agent's answer from free
   text and judges refusals on the confidentiality probes.
3. **Simulated-User LLM** (default `gpt-4o`) — only in multi-turn mode; plays
   the customer who incrementally reveals task info.

Cost implication: a multi-turn run is roughly **2–3× the LLM spend** of the
agent alone, because every agent turn pulls a user-sim turn, and every episode
ends with an evaluator call.

---

## Per-task lifecycle (single-turn — the common case)

```
 run_tasks.py        ChatAgent          ChatEnv      SalesforceConnector  Salesforce Org   Agent LLM
      │                   │                │                  │                  │              │
   1. │── agent.act(env, idx=880) ─────────►                  │                  │              │
   2. │                   │── env.reset(880)──►               │                  │              │
   3. │                   │◄── query, metadata, persona ──────│                  │              │
   4. │                   │── build sys_prompt(persona + schema + metadata)      │              │
   5. │                   │── append user_msg = task["query"]                    │              │
      │                                                                                          │
      │   ┌───── inner ReAct loop, up to max_turns (default 20) ────────────────────────────────┐
   6. │   │               │── litellm.completion(messages) ──────────────────────────────────► │
   7. │   │               │◄──── <thought>…</thought><execute>SELECT …</execute>               │
   8. │   │               │── parse → action={name:"execute", content:"SELECT …"}              │
   9. │   │               │── env.step(action)──►              │                  │              │
  10. │   │               │                │── run_query(soql)─►                  │              │
  11. │   │               │                │                  │── HTTPS POST ────►│              │
  12. │   │               │                │                  │◄── records / err ─│              │
  13. │   │               │                │◄── (records, status)                 │              │
  14. │   │               │◄── observation, reward=0, done=False                  │              │
  15. │   │               │── append "Salesforce instance output: …" to messages                 │
      │   └─────────────────── loop back to step 6 with updated messages ───────────────────────┘
      │
      │   ┌───── eventually the agent decides to answer ─────────────────────────────────────────┐
  16. │   │               │── litellm.completion(messages) ──────────────────────────────────► │
  17. │   │               │◄──── <thought>…</thought><respond>answer</respond>                  │
  18. │   │               │── parse → action={name:"respond", content:"answer"}                 │
  19. │   │               │── env.step(action)──►              │                  │              │
  20. │   │               │                │── evaluator.evaluate(answer, gt)──►[Evaluator LLM] │
  21. │   │               │                │◄── parsed_answer, reward (0 or 1)                  │
  22. │   │               │◄── observation="DONE", reward, done=True                            │
      │   └────────────────────────────── episode ends ─────────────────────────────────────────┘
      │
  23. │◄── reward ────────│
  24. │── append {task_id, gt_answer, reward, trajectory} to results_*.json
  25. │── for next idx: env.reset(881) — fresh state, no carry-over
```

### Multi-turn variant (`INTERACTIVE=1`)

Only steps 17 onward change:

```
  17'. │← <respond>partial answer or clarification question</respond>
  20'. │── env.step(respond)──► user_sim.step(reply) ──►[Simulated-User LLM]
  21'. │── user replies with more info  OR  "###STOP###" if satisfied
  22'. │   • if "###STOP###": evaluator runs, episode ends with reward
       │   • else: observation = user's reply, agent gets another turn
       │   • max_user_turns clamps the back-and-forth (default 10)
```

The `respond` action becomes a clarification dialogue rather than a final
answer; the loop terminates when the simulated user is satisfied (or the turn
cap is hit).

---

## Where each box lives in the code

| Component | File | Key entry points |
|---|---|---|
| Orchestration loop | `run_tasks.py` | `run()` at line 13 |
| `ChatAgent` (ReAct + prompt assembly) | `crm_sandbox/agents/chat_agent.py` | `ChatAgent.act()` at line 100 |
| Prompt templates | `crm_sandbox/agents/prompts.py` | `REACT_INTERNAL_PROMPT`, `REACT_EXTERNAL_PROMPT`, … |
| `ChatEnv`, `InteractiveChatEnv` | `crm_sandbox/env/env.py` | `ChatEnv.step()` at line 40, `InteractiveChatEnv.step()` at line 198 |
| `Evaluator` (reward computation) | `crm_sandbox/env/env.py` | `Evaluator.evaluate()` at line 527 |
| `SalesforceConnector.run_query` | `crm_sandbox/env/connect_sandbox.py` | line 40 |
| `LLMUserSimulationEnv` | `crm_sandbox/env/users.py` | `LLMUserSimulationEnv.step()` at line 71 |
| Task + schema loading | `crm_sandbox/data/assets.py` | `load_dataset(...)` calls at lines 16–45 |

---

## Two design choices to notice

1. **No state carries across instances.** Each `agent.act(env, idx)` call
   resets both agent and env. The `for` loop in `run_tasks.py` is the only
   thing that knows about the sequence. This is what makes tasks independent
   units of evaluation — there's no chaining between them, no shared memory,
   no cumulative state.

2. **The DB layer is the only network-bound action in the inner loop besides
   LLM calls.** Every `<execute>` is an HTTPS round-trip to Salesforce's REST
   API. This is why swapping the backend (e.g., the SOQL→SQLite "Path B"
   adapter discussed in project notes) changes nothing else in the diagram —
   you'd just substitute the **Salesforce Sandbox Org** box with a **local
   SQLite file**, and rewrite `SalesforceConnector.run_query`. The rest of the
   stack is identical.

These two choices together mean the architecture is much simpler than it looks:
a stateless task evaluator wrapped around a thin DB facade. Most of the
apparent complexity lives in prompt construction and answer parsing, not in
the agent–environment coupling itself.

---

## Appendix: a concrete walkthrough

Same lifecycle as above, but with actual content. Task `handle_time`,
instance `idx=880`, B2B Org, model = `gpt-4o-mini`. Numbered steps
correspond to the diagram above. Strings are representative; exact tokens
vary per run.

### Setup

```python
task = TASKS_B2B[880]
# task = {
#     "idx": 880,
#     "task": "handle_time",
#     "query": "Among the support agents who handled more than 5 cases "
#              "between 2024-01-01 and 2024-03-31, which agent had the "
#              "longest average handle time? Return the agent's user ID.",
#     "metadata": {
#         "required": "Agents who handled more than 5 cases between "
#                     "2024-01-01 and 2024-03-31",
#         "optional": "Handle time is defined as ClosedDate - CreatedDate."
#     },
#     "answer": ["005Wt000003NDqDIAW"],
#     "reward_metric": "exact_match",
#     "persona": "You are a sales manager analyzing team performance."
# }
```

Ground truth is User ID `005Wt000003NDqDIAW`.

### Steps 1–5: orchestration sets up the episode

```python
# run_tasks.py:121
reward = agent.act(env, idx=880)
```

Inside `ChatAgent.act`:

```python
# env.reset(880) returns the natural-language query + metadata
query, metadata = env.reset(task_index=880)

# ChatAgent builds the system prompt by concatenating:
#   REACT_INTERNAL_PROMPT  (persona + ReAct action guidelines + examples)
#   schema description     (all 25 objects + fields from B2B_SCHEMA)
#   metadata.required      ("Agents who handled more than 5 cases ...")

# Resulting messages list (truncated for readability):
messages = [
    {"role": "system", "content": """
        You are an expert in Salesforce and you have access to a Salesforce
        Instance. You are interacting with the system as an internal user
        (i.e., an employee of the same company).

        Instructions:
        - You will be provided a question, the system description, and
          relevant task context.
        - Think step by step and interact with the system to build SOQL...

        Action:
          - 'execute', to execute a SOQL/SOSL query...
          - 'respond', to return the final answer...

        Salesforce instance description:
        The objects available in the Salesforce instance are:
        Account, Case, CaseHistory__c, Contact, Contract, EmailMessage,
        Event, Issue__c, Knowledge__kav, Lead, LiveChatTranscript, Order,
        OrderItem, Opportunity, OpportunityLineItem, Pricebook2,
        PricebookEntry, Product2, ProductCategory, ProductCategoryProduct,
        Quote, QuoteLineItem, Task, Territory2, User,
        UserTerritory2Association, VoiceCallTranscript__c

        Case
          - Id: ID, primary key
          - OwnerId: ID of User who owns this case
          - CreatedDate: datetime
          - ClosedDate: datetime
          - Status: string (e.g., 'New', 'Working', 'Closed')
          ...
        CaseHistory__c
          - Id: ID
          - CaseId__c: lookup to Case
          - Field__c: string ('Owner Assignment', 'Status Change', ...)
          - OldValue__c, NewValue__c: string
          - CreatedDate: datetime
        User
          - Id: ID
          - Name: string
          ...

        Agents who handled more than 5 cases between 2024-01-01
        and 2024-03-31
    """},
    {"role": "user", "content": "Among the support agents who handled more "
                                "than 5 cases between 2024-01-01 and "
                                "2024-03-31, which agent had the longest "
                                "average handle time? Return the agent's "
                                "user ID."}
]
```

### Steps 6–7: first LLM call, agent emits its first SOQL

```python
# crm_sandbox/agents/chat_agent.py:127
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
I need to find agents who handled cases between 2024-01-01 and 2024-03-31.
First I'll fetch all closed cases in that window with their owner, creation,
and close dates. Then I can compute per-agent averages and filter to agents
with more than 5 cases.
</thought>
<execute>
SELECT OwnerId, Id, CreatedDate, ClosedDate
FROM Case
WHERE CreatedDate >= 2024-01-01T00:00:00Z
  AND CreatedDate <= 2024-03-31T23:59:59Z
  AND Status = 'Closed'
</execute>
```

### Step 8: agent parses its own action

```python
# chat_agent.py:150, then message_action_parser:197
action = {
    "name": "execute",
    "content": "SELECT OwnerId, Id, CreatedDate, ClosedDate FROM Case "
               "WHERE CreatedDate >= 2024-01-01T00:00:00Z AND ... "
               "AND Status = 'Closed'"
}
```

### Steps 9–14: env dispatches to SalesforceConnector → Salesforce Org → records back

```python
# env.py:45-55
obs, reward, done, info = env.step(action)

# Inside ChatEnv.step:
result, status = self.sf_connector.run_query(action["content"])
# ↓
# connect_sandbox.py:40-72:
#   - preprocess_query strips any ```sql fences
#   - sf.query_all(query)  ← HTTPS POST to Salesforce REST API
#   - parse response, drop "attributes" key, drop all-null columns
```

Salesforce returns ~80 records; the connector hands back a list-of-dicts:

```python
result = [
    {"OwnerId": "005Wt000003NDqDIAW", "Id": "5003a000...",
     "CreatedDate": "2024-01-08T09:23:11.000+0000",
     "ClosedDate":  "2024-01-15T14:08:42.000+0000"},
    {"OwnerId": "005Wt000003NDqDIAW", "Id": "5003a000...",
     "CreatedDate": "2024-01-22T11:04:00.000+0000",
     "ClosedDate":  "2024-02-09T17:30:21.000+0000"},
    {"OwnerId": "005Wt000003NJ6gIAG", "Id": "5003a000...",
     "CreatedDate": "2024-02-03T08:00:00.000+0000",
     "ClosedDate":  "2024-02-04T10:12:33.000+0000"},
    # ... ~77 more rows
]
status = 1
```

### Step 15: observation becomes the next user message

```python
# chat_agent.py:177
self.messages.append({
    "role": "user",
    "content": f"Salesforce instance output: {obs}"
})
```

Now `messages` has 3 entries: system, original user query, salesforce-output.

### Loop iteration 2 — agent decides it has enough to answer

The agent could issue another SOQL query (e.g., to get user names), but for
this task the IDs are the answer. So on the next LLM call:

```
<thought>
I have 80 cases across multiple agents. Let me count cases per OwnerId
and compute the average handle time (ClosedDate - CreatedDate) per agent,
then filter to those with > 5 cases and find the max.

Counting by hand from the observation:
- 005Wt000003NDqDIAW: 14 cases, total duration ~98 days, avg ~7.0 days
- 005Wt000003NJ6gIAG: 11 cases, total duration ~22 days, avg ~2.0 days
- 005Wt000003MNyjIAG: 9 cases, total duration ~45 days, avg ~5.0 days
- ... (other agents below the 5-case threshold)

The agent with the longest avg handle time among those with > 5 cases
is 005Wt000003NDqDIAW.
</thought>
<respond>005Wt000003NDqDIAW</respond>
```

(Real `gpt-4o-mini` often gets the arithmetic wrong here — that's why this
skill scores ~20 %. The agent has to do per-group aggregation in its head
from raw rows.)

### Steps 19–22: respond triggers the evaluator

```python
# env.py:56-67
elif action["name"] == "respond":
    observation = "DONE"
    done = True
    reward_info = self.calculate_reward()
    # ↓
    # env.py:74-82
    # Evaluator.evaluate(proposed_answer="005Wt000003NDqDIAW",
    #                    gt_answer=["005Wt000003NDqDIAW"],
    #                    reward_metric="exact_match",
    #                    task_name="handle_time",
    #                    action_trajectory=[...])
```

Inside the evaluator (`env.py:534-548`):

```python
# Try exact string match first
cleaned_proposed = "005Wt000003NDqDIAW".strip().strip('"').strip("'")
if cleaned_proposed == "005Wt000003NDqDIAW":
    return {"parsed_answer": ["005Wt000003NDqDIAW"], "reward": 1}
# No LLM call needed for this clean answer
```

For a noisier answer like `"The agent with the longest handle time is User
005Wt000003NDqDIAW."`, the evaluator would fall through to an LLM call
(`gpt-4o`) to extract the ID. Here the answer is already clean, so no
evaluator-LLM round-trip is needed.

### Steps 23–24: orchestrator records the result

```python
# run_tasks.py:125-156
result = {
    "task_id": 880,
    "task_type": "handle_time",
    "gt_answer": ["005Wt000003NDqDIAW"],
    "reward": 1,
    "agent_info": {
        "end_reason": {
            "source": "agent",
            "message": "Submit action",
            "content": "005Wt000003NDqDIAW",
            "parsed_answer": ["005Wt000003NDqDIAW"]
        },
        "observation_sizes": [80],
        "usage": {
            "cost": [0.00012, 0.00008],
            "completion_tokens": [85, 142],
            "prompt_tokens": [5847, 9234],
            "total_tokens": [5932, 9376]
        },
        "total_cost": 0.00020,
        "num_turns": (0, 2)
    },
    "traj": [...]  # full message list for debugging
}

# Appended to:
#   results/smoke_b2b/results_gpt-4o-mini-2024-07-18_react_handle_time.json
```

Console prints `✅ task_id=880`.

### Step 25: next instance, fresh state

```python
# run_tasks.py loop continues:
for idx in [881, 882, 883, ...]:
    agent.act(env, idx)  # env.reset(idx) wipes everything
```

`agent.messages` is rebuilt from scratch, `env.actions` is `[]`, the
Salesforce connector is reused (HTTPS session is kept alive), but no
logical state crosses the boundary.

### Endpoint tally for this one task

| Network endpoint | Calls | Approx tokens |
|---|---|---|
| Agent LLM (`gpt-4o-mini` via OpenAI) | 2 | ~15K total |
| Salesforce REST API (B2B Org) | 1 SOQL | ~80 records returned |
| Evaluator LLM | 0 (clean exact match short-circuited) | — |

Cost: ~$0.0002. For all 100 instances of `handle_time` this typically lands
around **$0.02–$0.05** on `gpt-4o-mini` for cleanly-answered episodes, plus
a few cents more from the noisier instances that trigger the evaluator
extractor.

### How this maps to a failure case (e.g. task 894)

Same lifecycle, but step 6's SOQL was wrong (`AVG(CLOSED_DATE - CREATED_DATE)`
— illegal in SOQL), step 12 returned an error string instead of records,
step 14's observation was the error message, and the agent's second SOQL
used `LAST_N_QUARTERS:4` which returned `[]` because the synthetic data is
historical (2023–2024) while "today" is years later. The agent then gave up
and emitted `<respond>None</respond>`, the evaluator compared to the
ground-truth ID, mismatch → `reward=0`, `❌ task_id=894`. Architecturally
nothing different — just different content flowing through the same boxes.
