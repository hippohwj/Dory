# Self-Consistency on CRMArena — design borrowed from DAIL-SQL

A design proposal for extending CRMArena with a self-consistency mechanism,
adapting the implementation pattern used by DAIL-SQL (Gao et al. 2023,
`github.com/BeachWang/DAIL-SQL`) for text-to-SQL.

Companion to:
- [`TREESHAPE_STATS.md`](./TREESHAPE_STATS.md) — best-of-N tree-shape
  characterization that motivates this design.
- [`REPRESENTATIVE_CASE_WALKTHROUGH.md`](./REPRESENTATIVE_CASE_WALKTHROUGH.md)
  and [`SINGLE_TURN.md`](./SINGLE_TURN.md) — the single-trial baseline this
  design extends.

**Status**: design only. Not implemented. The implementation plan in §5 will
be revised based on optimization instructions before any code is written.

---

## 1. How DAIL-SQL's self-consistency actually works

Three components in their code:

### 1.1 Sampling — single API call with `n` parameter

`llm/chatgpt.py:ask_chat`:

```python
response = openai.ChatCompletion.create(
    model=model, messages=messages, temperature=temperature, n=n  # ← N candidates in one call
)
response_clean = [choice["message"]["content"] for choice in response["choices"]]
```

For self-consistency the wrapper script (`run_dail_sql_with_sc.sh`) sets
temperature > 0 and `--n 5+`.

### 1.2 Per-candidate cleanup

`ask_llm.py` normalizes each of the N candidates: collapse whitespace,
ensure `SELECT` prefix, strip trailing `/*` comments via
`process_duplication`. Output: a list of N `processed_sqls`.

### 1.3 Execution-result clustering — the core insight

`utils/post_process.py:get_sqls`:

```python
for sql in p_sqls:
    flag, denotation = get_exec_output(db_path, sql)
    if flag == "exception":
        continue                                      # ← discard erroring SQLs entirely
    denotation_match = False
    for id, cluster in enumerate(cluster_sql_list):
        center_sql = cluster[0]
        if result_eq(map_sql2denotation[center_sql], denotation, False):  # ← cluster by RESULT
            cluster_sql_list[id].append(sql)
            denotation_match = True
            break
    if not denotation_match:
        cluster_sql_list.append([sql])
cluster_sql_list.sort(key=lambda x: len(x), reverse=True)  # ← largest cluster wins
return cluster_sql_list[0][0]                              # ← first SQL of largest cluster
```

The critical observation: **clusters are keyed by execution result, not by
SQL text**. `result_eq()` (`post_process.py:73-95`) handles column
permutations and row reordering so that semantically equivalent SQLs cluster
together. Pure text voting would split votes among different-looking but
equivalent SQLs.

### 1.4 Four design choices worth borrowing

1. **N candidates at temperature > 0** — provides the variance self-consistency needs.
2. **Discard failed cases** (exception SQLs don't vote) — clean failure handling.
3. **Cluster by canonical execution output, not by text** — semantic equivalence over syntactic equivalence.
4. **Simple tiebreaker** — pick the first item of the largest cluster. No exotic weighting.

---

## 2. Mapping DAIL-SQL primitives to CRMArena

DAIL-SQL is single-shot SQL; CRMArena is multi-turn ReAct. The primitives
don't transfer 1:1 — here's the right mapping:

| DAIL-SQL primitive | CRMArena equivalent | Notes |
|---|---|---|
| One candidate = one SQL | One candidate = one **full trajectory** (system prompt → N agent turns → `<respond>`) | The unit of voting is a *whole agent run*, not a single LLM call |
| Sample N via `openai.ChatCompletion.create(n=N)` | Run `agent.act(env, idx)` **N times independently** | Multi-turn breaks the native-`n` shortcut; need N process-level runs |
| Execute SQL → cluster by result | Run trajectory → extract final answer via `Evaluator.parse_answers()` → cluster by that canonical answer | `parse_answers` already does what `result_eq` does for SQL: maps free-text responses to a canonical key (`["Discovery"]`, `["005Wt..."]`, etc.) |
| Exception SQL → discard | Trajectory with `agent.info.end_reason.source == "agent.error"` OR parsed_answer `["None"]` (when agent gave up) → discard from voting | Same "failed trial doesn't get a vote" principle |
| Largest cluster wins | Largest answer-cluster wins | Identical |
| First SQL of cluster is representative | First trajectory of cluster is representative | Used to recover the trajectory for the user-facing output |

The mapping is clean because **`Evaluator.parse_answers` is already
CRMArena's analog of DAIL-SQL's `result_eq`** — it canonicalizes the
agent's free-text response into a structured key suitable for
hashing / clustering.

---

## 3. Architectural design

```
                          one task instance (e.g. idx=1305)
                                       │
       ┌─────────────────────┬─────────┴─────────┬─────────────────────┐
       ▼                     ▼                   ▼                     ▼
  trial 1            trial 2            ...                  trial N
  (temp=0.7)         (temp=0.7)                              (temp=0.7)
       │                     │                                         │
   ChatAgent.act         ChatAgent.act                             ChatAgent.act
       │                     │                                         │
  multi-turn SOQL      multi-turn SOQL                             multi-turn SOQL
       │                     │                                         │
   <respond X>          <respond Y>                                <respond X>
       │                     │                                         │
   Evaluator.parse      Evaluator.parse                            Evaluator.parse
       │                     │                                         │
   parsed=["X"]         parsed=["Y"]                               parsed=["X"]
       └─────────────────────┴─────────┬─────────────────────────────┬─┘
                                       ▼
                          Cluster by parsed answer
                          {["X"]: [trial 1, trial N, ...],
                           ["Y"]: [trial 2, ...]}
                                       ▼
                          Pick largest cluster
                          (DAIL-SQL: cluster_sql_list[0])
                                       ▼
                          Winner: ["X"]
                                       ▼
                          Reward = 1 if ["X"] == gt_answer
                                  else 0
```

This is a **strict port** of DAIL-SQL's three components, with:
- `agent.act()` substituted for `openai.ChatCompletion.create()`
- `Evaluator.parse_answers()` substituted for `get_exec_output()` + `result_eq()`

---

## 4. Implementation plan

Five concrete additions, none touching CRMArena framework code:

### 4.1 Enable non-zero temperature in agent

`chat_agent.py:127-136` currently hardcodes `temperature=0.0`. Two options:

- **A. Monkey-patch `litellm.completion`** (same trick `06_smoke_single_instance.py` uses for logging) — inject `temperature=args.temperature` into every agent call's kwargs.
- **B. Subclass `ChatAgent`** — override `act` to pass temperature through.

Option A keeps framework untouched and is consistent with the existing
`06_*.py` script style.

### 4.2 New script `scripts/07_self_consistency.py`

Pattern matches `06_smoke_single_instance.py` but with an N-trial outer
loop:

```python
parser.add_argument("--n", type=int, default=12)
parser.add_argument("--temperature", type=float, default=0.7)
parser.add_argument("--parallel", type=int, default=1, help="Concurrent trials (rate-limit-aware)")
# … same --task, --idx, --model args …

# Monkey-patch litellm.completion to inject temperature into agent calls
# (skip for evaluator calls — keep those at temp=0 for deterministic extraction)

trials = []
for t in range(args.n):
    agent = ChatAgent(...)
    reward_single = agent.act(env, target_idx)
    parsed = agent.info.get("end_reason", {}).get("parsed_answer")
    trials.append({
        "trial":         t,
        "final_answer":  parsed,         # canonical key from Evaluator.parse_answers
        "raw_response":  agent.info.get("end_reason", {}).get("content"),
        "num_soql":      ...,            # count from agent.messages
        "soql_errors":   ...,
        "single_reward": reward_single,
        "agent_info":    agent.info,
    })

# DAIL-SQL voting (post_process.py:get_sqls analog)
clusters = collections.defaultdict(list)
for tr in trials:
    key = tuple(tr["final_answer"]) if tr["final_answer"] else None
    if key is None or key == ("None",):  # discard failed trials (analog: flag == 'exception')
        continue
    clusters[key].append(tr)

winning_key, winning_cluster = max(clusters.items(), key=lambda kv: len(kv[1]))
sc_reward = 1 if list(winning_key) == sorted(task['answer']) else 0

# Print summary
print(f"Single-trial accuracy: {sum(t['single_reward'] for t in trials)/len(trials):.1%}")
print(f"Best-of-N (N={args.n}) accuracy: {sc_reward}")
print(f"Per-answer vote distribution:")
for key, cluster in sorted(clusters.items(), key=lambda kv: -len(kv[1])):
    print(f"  {list(key)}: {len(cluster)} trials")
```

### 4.3 Per-trial parallelism (optional)

`concurrent.futures.ThreadPoolExecutor(max_workers=args.parallel)` to run
trials in parallel. Watch out for:

- OpenAI rate limits (tier 1 = 500 RPM, tier 0 = 3 RPM for gpt-4o-mini)
- Salesforce sandbox API limits (~100K calls/day on dev orgs)
- LLM-call-capture log thread-safety — add a Lock around `_llm_call_log.append`

For initial runs, `--parallel 1` is fine (12 trials serial ≈ 12 × 30s ≈ 6
minutes for a 2-turn task).

### 4.4 Save all N trajectories + the vote

Output schema (per-task):

```json
{
  "task_id": 1305,
  "n": 12,
  "temperature": 0.7,
  "trials": [
    {"trial": 0, "final_answer": ["Negotiation"], "num_soql": 1, "soql_errors": 0, "single_reward": 0, "llm_calls": [...]},
    "..."
  ],
  "clusters": {
    "['Negotiation']": [0, 2, 3, 7, 9, 11],
    "['Closed']":      [1, 4, 5, 6, 8, 10]
  },
  "winning_answer": ["Closed"],
  "sc_reward": 1,
  "single_trial_accuracy": 0.083,
  "lift": 1
}
```

### 4.5 Update reference docs once measured

Once empirical numbers exist:
- `BENCHMARK_TASKS.md` — add a "self-consistency lift" column to the task
  table
- `TREESHAPE_STATS.md` — replace *estimated* γ_argmax = 0.917 and ratio
  numbers with measured ones

---

## 5. Beyond DAIL-SQL — three CRMArena-specific extensions

DAIL-SQL is a strict port. CRMArena's richer trajectory data enables three
meaningful extensions:

### 5.1 Extension A — Diligence-weighted voting

DAIL-SQL: each non-exception SQL = 1 vote. CRMArena: weight by trajectory
quality.

```python
def diligence_weight(trial):
    # Trajectories that actually queried the data carry more weight than
    # trajectories that gave up after 1 SOQL or never queried at all.
    return min(trial["num_soql"], 5) / 5.0  # cap at 5 queries
```

Why it matters for CRMArena: we observed in idx=1305 that some trials take
a "lazy shortcut" (one SOQL, then guess). Pure vote count gives a lazy
wrong-answer trial the same weight as a diligent right-answer trial.
Diligence weighting fixes that.

### 5.2 Extension B — Downstream verification (selector)

For specific task types, verify the winning answer via independent
Salesforce queries:

| Task | Winning answer "X" | Verification SOQL |
|---|---|---|
| `wrong_stage_rectification` → "Closed" | `SELECT IsClosed FROM Opportunity WHERE Id = '...'` (after a write would happen) | — |
| `case_routing` → user_id | `SELECT Group_Name FROM User WHERE Id = 'X'` matches routing rule? | — |
| `quote_approval` → "Approved" | Check pricing within discount cap from Knowledge article | — |

This is **beyond pure DAIL-SQL** because DAIL-SQL's verification IS the
execution itself (the result is the answer). CRMArena's answers reference
DB state that can be independently queried.

### 5.3 Extension C — Variant B (per-turn sampling)

The deeper version: sample K candidate SOQLs at each agent turn, execute
each on a branch, vote per turn. This was Variant B in
`TREESHAPE_STATS.md`. It generalizes DAIL-SQL's single-step sampling into
multi-step sampling.

```
Turn 1: sample K=3 SOQLs → execute on branches → pick best path → continue
Turn 2: sample K=3 SOQLs → execute → pick best → continue
…
Total branches: 3^D
```

This isn't a port of DAIL-SQL — it's a generalization. Worth scoping
separately.

---

## 6. Cost / runtime per task instance

For idx=1305 (the verified ambiguous Negotiation → Closed case):

| Setting | LLM calls | Wall-clock | Cost |
|---|---|---|---|
| Single-trial baseline (current `06_smoke_single_instance.py`) | 3 (2 agent + 1 evaluator) | ~10 s | $0.001 |
| **Self-consistency N=12** (no extensions, strict DAIL-SQL port) | ~36 (24 agent + 12 evaluator) | ~120 s serial / ~30 s with --parallel 4 | $0.012 |
| Self-consistency + diligence weighting | same | same | same |
| Self-consistency + downstream verification | ~36 + ~12 selector SOQLs | +3 s | $0.013 |

For a full 5-instance portfolio (1305, 1326, 1280, 1312, 1291) at N=12:
~$0.06 per sweep. Affordable.

---

## 7. Concrete first cut (held pending instructions)

If implemented as a strict DAIL-SQL port:

1. Write `scripts/07_self_consistency.py` (~150 lines, mirrors `06_*` structure).
2. Monkey-patch `litellm.completion` to inject temperature into agent calls only (leave evaluator at temp=0).
3. Implement Phase 1 + Phase 2 + Phase 3 strict-port DAIL-SQL voting.
4. Run on idx=1305 with N=12.
5. Compare against the single-trial reward=0 baseline.

That's ~half a day of work. Extensions A/B/C come later once baseline
numbers exist.

This implementation plan is held pending optimization instructions
before any code is written.
