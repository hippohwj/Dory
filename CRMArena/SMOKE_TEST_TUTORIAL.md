# Smoke-Test Tutorial

A step-by-step walkthrough to verify the CRMArena-Pro benchmark runs end-to-end
on this machine before making any modifications.

Each step is independent so you can isolate failures. The whole thing takes
~10 minutes plus whatever the benchmark itself runs.

---

## Prerequisites

- Linux or macOS, `bash`
- Python 3.10 or 3.11 (3.9 / 3.12 likely work but untested)
- An OpenAI API key (recommended for the smoke test — cheapest path)
- Network access to `login.salesforce.com` and `api.openai.com`

---

## Step 1 — Install

```bash
./scripts/01_setup.sh
source .venv/bin/activate
```

What it does:
- creates `.venv/`
- `pip install -e .` (installs the `crm_sandbox` package + requirements)
- copies `.env.example` → `.env` if missing
- makes the other scripts executable

After this, edit `.env` and add your `OPENAI_API_KEY=sk-...`.

**About the Salesforce credentials in `.env`:** The bundled ones may be stale.
If `Step 2` below reports `INVALID_LOGIN`, replace them with the set published
in [`README.md`](./README.md) (different usernames / passwords / tokens than
`.env.example` — the README's are newer).

---

## Step 2 — Verify Salesforce connection

```bash
python scripts/02_verify_salesforce.py
```

For each org type (`b2b`, `b2c`, `original`), the script connects and runs
`SELECT Id, Name FROM Account LIMIT 1`. Expected output:

```
[b2b] OK — 1 row returned (sample: {'Id': '001...', 'Name': '...'})
[b2c] OK — 1 row returned (...)
[original] OK — 1 row returned (...)
```

If you see `INVALID_LOGIN` / `INVALID_PASSWORD`:
- Try the credentials from `README.md` (newer set).
- If both fail, the shared sandbox may be rotated. Two fallbacks:
  1. Email `othorat@salesforce.com` to request access (see README).
  2. Skip the live Org entirely and use the local SQLite dumps in
     `local_data/*.db` (same data — see project notes for the SOQL→SQL
     translation path).

---

## Step 3 — Verify the LLM provider

```bash
python scripts/03_verify_llm.py
# or with a different model/provider:
python scripts/03_verify_llm.py --model gpt-4o-mini-2024-07-18 --provider openai
```

Sends a one-token completion. Expected: `Response: 'OK'`.

If you see `AuthenticationError`, your `OPENAI_API_KEY` in `.env` is missing
or invalid.

---

## Step 4 — Run a single task end-to-end

```bash
./scripts/04_smoke_test.sh
```

Defaults: `gpt-4o-mini` on the `handle_time` task against the B2B Org,
ReAct strategy, single-turn. Override via env vars:

```bash
MODEL=gpt-4o-2024-11-20 TASK=transfer_count ORG_TYPE=b2c ./scripts/04_smoke_test.sh
```

You'll see the agent stream `<thought>` / `<execute>` / `Observation:` /
`<respond>` blocks live. After each completed instance, the script prints
`✅ task_id=N` or `❌ task_id=N` and appends to the results JSON.

**You do not need to wait for all 100 instances.** Hit `Ctrl-C` after 5–10
tasks complete. Results are written incrementally to
`results/smoke_b2b/results_<model>_react_handle_time.json`, and
`--reuse_results` is enabled so re-running resumes from the checkpoint.

Cost estimate: full 100-instance run on `gpt-4o-mini` ≈ \$1–3.

---

## Step 4b (optional) — Fast iteration on a single instance

When you want to inspect one specific task instance (or just iterate fast
without waiting for the 100-instance loop), use:

```bash
./scripts/06_smoke_single_instance.py
```

Defaults to `wrong_stage_rectification idx=1305` on the B2B Org with
`gpt-4o-mini`. idx=1305 is the top best-of-N candidate in the dataset —
a `Negotiation → Closed` adjacent transition with maximally mixed activity
signals (see `REPRESENTATIVE_CASE_WALKTHROUGH.md` and `TREESHAPE_STATS.md`
for why). The agent's trajectory streams live to stdout the same way as
Step 4, then a result summary prints at the end.

### Common overrides

```bash
# Specific idx (any in the 1280-1379 range for wrong_stage_rectification)
./scripts/06_smoke_single_instance.py --idx 1320

# Different task
./scripts/06_smoke_single_instance.py --task case_routing

# Different model
./scripts/06_smoke_single_instance.py --model gpt-4o-2024-11-20

# Save full trajectory + every LLM call's prompt to
# results/single_runs/<task>_<idx>_<model>.json
# (the saved JSON's `llm_calls` field captures agent + evaluator LLM calls,
# each with full input messages, response content, token usage, and cost)
./scripts/06_smoke_single_instance.py --save

# B2C Org instead of B2B
./scripts/06_smoke_single_instance.py --org-type b2c
```

### Graceful fallback if the requested idx doesn't exist

If the requested idx isn't in the dataset for the requested task, the
script lists the available idxes for that task and falls back to the
first one. For example, asking for an out-of-range idx:

```
$ ./scripts/06_smoke_single_instance.py --idx 9999
Requested idx=9999 not found for task 'wrong_stage_rectification'.
  Available idxes for 'wrong_stage_rectification' (100 total): [1280, 1281, 1282, ...] ...
  Falling back to first available: idx=1280
```

Re-run with `--idx <one from the list>` to target a specific one. To
discover the idx range for any task:

```bash
.venv/bin/python3 -c "
from crm_sandbox.data.assets import TASKS_B2B
ids = sorted(t['idx'] for t in TASKS_B2B if t['task'] == 'wrong_stage_rectification')
print(f'{len(ids)} instances, range {min(ids)}-{max(ids)}: {ids[:5]} ...')
"
```

### Exit codes for shell scripting

| Exit code | Meaning |
|---|---|
| `0` | `reward == 1` (task succeeded) |
| `2` | `reward == 0` (task failed) |
| `1` | Setup or runtime error (auth, import, crash) |

Useful for iterating a small set of specific instances without the full 100:

```bash
for idx in 1300 1305 1310; do
    ./scripts/06_smoke_single_instance.py --idx $idx && echo "  → success" || echo "  → fail/error"
done
```

### When to use Step 4 vs Step 4b

| Use Step 4 (`04_smoke_test.sh`) when… | Use Step 4b (`06_smoke_single_instance.py`) when… |
|---|---|
| Measuring accuracy across the whole 100-instance task | Tracing one specific instance |
| You want resumable checkpointing | You want one-shot run-and-print |
| Benchmarking model quality | Debugging an agent failure |
| Producing the JSON for `05_inspect_results.py` | Iterating on prompt / SOQL behavior |

A worked walkthrough of one `wrong_stage_rectification` instance produced
by this script is in
[`REPRESENTATIVE_CASE_WALKTHROUGH.md`](./REPRESENTATIVE_CASE_WALKTHROUGH.md).

---

## Step 5 — Inspect results

```bash
python scripts/05_inspect_results.py results/smoke_b2b
```

Prints success rate and the first few trajectories' answers vs ground truth.
Example output:

```
=== results/smoke_b2b/results_gpt-4o-mini-2024-07-18_react_handle_time.json ===
  tasks: 8    success: 2/8 (25.0%)
  sample:
    id=  0 reward=1 gt=['005...'] → The agent with the highest average handle time is 005...
    id=  1 reward=0 gt=['005...'] → Based on the data, the agent is 005...
    id=  2 reward=1 gt=['005...'] → 005...
```

A non-zero success rate with sensible SOQL trajectories means the full stack
(agent loop, Salesforce backend, evaluator, checkpointing) works. The paper
reports `gpt-4o-mini` ≈ 19.3 % on Database/B2B single-turn (Table 2), so ~1–3
successes out of 10 is expected.

---

## Step 6 (optional) — Verify the multi-turn / user-simulator path

```bash
INTERACTIVE=1 ./scripts/04_smoke_test.sh
```

This exercises `InteractiveChatEnv` + `LLMUserSimulationEnv`. You'll see the
simulated user reveal task info incrementally and emit `###STOP###` when the
agent's answer satisfies the original instruction.

---

## Common failure modes

| Symptom | Cause | Fix |
|---|---|---|
| `INVALID_LOGIN` from Salesforce | Credentials rotated | Try README's set, then request access or pivot to local SQLite |
| `RATE_LIMIT_EXCEEDED` from Salesforce | Shared sandbox API budget exhausted | Wait, or switch `ORG_TYPE` |
| `AuthenticationError` from OpenAI | Missing/invalid `OPENAI_API_KEY` | Set in `.env` |
| `Loaded 0 tasks` | Typo in `TASK` | Use a name from `run_tasks.py` argparse `choices` list |
| HuggingFace dataset download hangs | First-time pull of `Salesforce/CRMArenaPro` | Run `python -c "from crm_sandbox.data import assets"` once to pre-warm |
| All `❌` with sensible SOQL | The model is genuinely failing the task — that's the benchmark working | Read a trajectory to confirm; try a stronger model |

---

## What's next

Once Steps 2–5 all pass, the project functions end-to-end on your machine and
you can move on to your own modifications (e.g., swapping the SOQL backend
for a local SQLite engine — see `crm_sandbox/env/connect_sandbox.py`,
`SalesforceConnector.run_query`).
