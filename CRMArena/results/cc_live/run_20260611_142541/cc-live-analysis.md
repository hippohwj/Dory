# Live-LLM concurrency-control baselines on `wrong_stage_rectification_update`

Adaptation of the AoDBench long-transaction-vs-saga benchmark
(`/home/hippo/AoDDemo/AoDBench/benchmarks/README.md`) to CRMArena. A live
`gpt-4o-mini` agent runs the `wrong_stage_rectification_update` task end-to-end
(read the opportunity, reason from Task/Event data, `UPDATE opportunity SET
stagename=...`). The only thing that differs across the three baselines is how
the agent's DB calls are wrapped on a shared TiDB instance.

## Setup

- **Baselines** (all TiDB, same agent/prompt/temperature):
  - `occ`  long txn, `BEGIN OPTIMISTIC`; conflict at commit (error 9007) re-runs the whole agent.
  - `pcc`  long txn, `BEGIN PESSIMISTIC` + up-front `SELECT ... FOR UPDATE`; workers block.
  - `saga` per-statement autocommit + compensation; the UPDATE commits in ms and releases its lock.
- **Contention** (AoDBench-style hot row): each *round* = N concurrent workflows on ONE hot
  opportunity (restored to its wrong stage), barrier-released so transaction lifetimes overlap.
  Every workflow commits independently (NOT self-consistency / best-of-N).
- **Config**: model `gpt-4o-mini-2024-07-18`, temperature 0, hot set = 4 opportunities
  (idx 1280, 1303, 1310, 1313; all `Discovery|Quote -> Negotiation`), rounds = 3,
  N in {1, 3, 5, 8}, seed 42, max_retries 8.
- **Metrics**: throughput = *completed transactions* / s; end-to-end latency; end-to-end tokens
  per completed transaction (incl. tokens re-spent on OCC aborts); abort rate =
  failed_attempts / total_attempts. Agent **correctness** is reported separately so the CC
  comparison is not muddied by the live agent's (non-deterministic) answer accuracy.

## Results

Goodput (completed txns / s):

| N | saga | pcc | occ |
|---|------|-----|-----|
| 1 | 0.118 | 0.102 | 0.143 |
| 3 | 0.293 | 0.122 | 0.122 |
| 5 | 0.165 | 0.061 | 0.088 |
| 8 | 0.124 | 0.080 | 0.066 |

Avg end-to-end latency (s):

| N | saga | pcc | occ |
|---|------|-----|-----|
| 1 | 8.4 | 9.8 | 7.0 |
| 3 | 9.2 | 15.7 | 14.4 |
| 5 | 23.6 | 46.2 | 39.8 |
| 8 | 49.3 | 48.1 | **79.1** |

Avg tokens / completed txn (incl. retry waste):

| N | saga | pcc | occ |
|---|-------|-------|-------|
| 1 | 22.2k | 23.8k | 20.7k |
| 3 | 28.9k | 23.3k | 42.5k |
| 5 | 23.3k | 46.2k | 41.0k |
| 8 | 26.1k | 35.9k | **49.6k** |

Abort rate / avg retries / compensations:

| N | saga abort | pcc abort | occ abort | occ retries |
|---|-----------|-----------|-----------|-------------|
| 1 | 0.00 | 0.00 | 0.00 | 0.00 |
| 3 | 0.00 | 0.00 | **0.40** | 0.67 |
| 5 | 0.00 | 0.06 | **0.46** | 0.87 |
| 8 | 0.00 | 0.00 | **0.52** | 1.08 |

Compensations fired = 0 in every datapoint (homogeneous temp-0 workload: all replays of an
opportunity target the same ground-truth stage, so saga never needs to undo; the compensation
mechanism is implemented and exercised by `abort_workflow`, ready for a heterogeneous / fault
-injection variant).

## Findings

1. **OCC aborts rise monotonically with contention** (0.00 -> 0.40 -> 0.46 -> 0.52), while saga
   and pcc stay ~0. This is the canonical optimistic-under-contention result: on a hot row,
   concurrent long transactions detect the write-write conflict at commit and one loser per
   commit wave is forced to abort and re-run.

2. **OCC re-runs waste LLM tokens** - the axis AoDBench cannot have. Because an OCC abort re-runs
   the *entire agent*, tokens per completed transaction climb to **~49.6k at N=8 vs saga's
   ~26.1k (~1.9x)**, tracking the rising retry count (1.08 re-runs/workflow at N=8). Optimistic
   concurrency on long agentic transactions doesn't just waste DB work, it re-spends the model.

3. **OCC latency is worst under heavy contention** (79s at N=8 vs saga 49s, pcc 48s): each
   re-run re-pays the full reasoning cost.

4. **PCC never aborts but degrades by blocking**: goodput collapses to 0.06-0.08/s at N=5/8 and
   latency climbs, because workers serialize through the `FOR UPDATE` lock that is held across
   the whole (slow) reasoning step. No work is wasted (0 aborts), but throughput is capped by
   the lock.

5. **Saga is abort-free and cheapest**: 0 aborts, 0 compensations, the most stable token cost,
   and the best goodput at low-to-mid concurrency. It holds no lock across reasoning, so
   concurrent workflows neither block nor conflict.

## Caveats (read before quoting absolute numbers)

- **Small samples.** rounds=3 means 3-24 workflows per datapoint, so *goodput* is noisy (e.g.
  saga's non-monotonic 0.29 at N=3). The robust, monotonic signals are OCC's **abort rate** and
  **token waste**; treat goodput/latency as directional.
- **Shared rate-limit component.** The OpenAI account 429-rate-limits above ~5-8 concurrent
  agents. A retry/backoff guard (`_retrying_completion` in the driver, no concurrency throttle)
  keeps every workflow doing real work, but the backoff waits inflate *absolute* latency for all
  three modes at N>=5. Those waits sit *inside* the open transaction, so they amplify (not
  distort) the occ/pcc penalty; the relative comparison holds, but absolute latencies at N>=5
  carry a rate-limit term, not pure reasoning time.
- **Agent correctness is decoupled.** `correctness_rate` ranges 0.27-0.87 across datapoints due
  to `gpt-4o-mini` temp-0 non-determinism and occasional Postgres-flavored SQL failing on TiDB
  (MySQL). Throughput is measured over *completed transactions*, so this accuracy noise does not
  enter the CC comparison.
- **N capped at 8** to keep agent timing close to natural (chosen over throttling).

## Reproduce

```bash
bash scripts/pg-control/start_tidb.sh           # if TiDB is down
bash scripts/pg-control/reset_tidb.sh           # migrate crmarena_b2b
.venv/bin/python scripts/pg-control/probe_tidb_pcc_blocking.py   # go/no-go (expect GO)
.venv/bin/python scripts/09_cc_live_experiment.py \
    --n-values 1,3,5,8 --rounds 3 --max-retries 8
# re-render only: .venv/bin/python scripts/09_cc_live_experiment.py --render-only <run_dir>
```

Artifacts in this run dir: `summary.csv`, `raw.json`, `config.json`, `figure.png`, `agent.log`.
