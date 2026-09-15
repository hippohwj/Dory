# Phase 5d Concurrency Experiment: Read-Only Baseline

**Run**: `run_20260602_112406` &nbsp;&nbsp;|&nbsp;&nbsp; **Date**: 2026-06-02 &nbsp;&nbsp;|&nbsp;&nbsp; **Commit**: `f5fc83b` (and follow-ups)

## Question

Branching is the natural interface for self-consistency (SC) trial isolation: each of the N parallel trials wants its own consistent view of state, reads that aren't polluted by sibling writes, and the ability to independently commit or discard its work.

The hypothesis: **explicit physical branching (Doltgres-style) is conceptually simple but pays metadata overhead. Implicit branching via MVCC + OCC (CockroachDB-style SERIALIZABLE transactions with deferred commit) delivers the same semantics with lower overhead at SC scale.**

## Experiment setup

| Parameter | Value |
|---|---|
| Task | `wrong_stage_rectification` (B2B) |
| Trajectory corpus | 50 captured trajectories from Stage A (`08a_generate_trajectories.py`) |
| Capture model | `gpt-4o-mini-2024-07-18` at temperature 0 |
| Instances per datapoint | `parallel = 20` (fixed sample via `seed=42`) |
| Trial counts (N) | `{2, 10, 20, 50}` |
| Concurrent-trial counts | `N × parallel = {40, 200, 400, 1000}` |
| Backends compared | Doltgres branching, CockroachDB SERIALIZABLE, TiDB optimistic (added later) |
| CockroachDB version | `v26.2.1` (`--insecure`, in-memory store) |
| Doltgres image | `dolthub/doltgresql:latest` |
| Sync model | global `Barrier(N × parallel)` for synchronized start; per-instance `Barrier(N)` for commit/rollback sync |
| Winner policy | Trial 0 of each instance commits (merge_branch); trials 1..N-1 rollback (delete_branch only) |

The two backends are exposed through a unified `TrialWorkspace` interface (`crm_sandbox/env/trial_workspace.py`) with branching-flavored methods: `create_branch`, `connect_branch`, `run_query`, `merge_branch`, `delete_branch`. The Stage B replay loop in `08b_concurrency_experiment.py` is identical for both backends; only the concrete `TrialWorkspace` implementation differs.

## Note on workload realism

This is a **read-only baseline**. `gpt-4o-mini` consistently takes a lazy shortcut on this task — peek at the current `stagename`, parrot it back as the answer, no follow-up reads, no `UPDATE`. As a result, 42 of 50 captured trajectories contain exactly one `SELECT`; 7 contain two; 1 contains three; none contain UPDATEs.

Read-only doesn't invalidate the experiment — it just narrows the scope of what's measured. The full branching infrastructure (`create_branch / connect_branch / merge_branch / delete_branch`) runs regardless of whether the trial wrote anything, so this is a meaningful test of **the cost of providing branching semantics at scale, before any data-conflict resolution kicks in**.

A future Phase 2 experiment with write-rich trajectories (e.g., agent forced to apply the stage correction via UPDATE) would add the missing dimension: how each backend handles conflict resolution under concurrent writes.

## Headline result

> **3-way update.** This read-only run originally compared Doltgres vs CockroachDB. TiDB (optimistic OCC) was added later as a third backend and re-rendered into the same figures using the *identical* 20-instance sample (seed=42). The write-workload run (`run_20260603_003327`) is the complement: there CockroachDB is intractable (its write intents serialize concurrent same-row writers), so that figure is Doltgres vs TiDB.

Both MVCC backends (CockroachDB and TiDB) are consistently **~20-30× faster** than Doltgres's explicit branching across all concurrency levels. Among the two MVCC backends, CockroachDB is marginally ahead at low concurrency, but **TiDB pulls ahead at the highest concurrency** (N=50: 78 s vs 117 s).

![Headline result](figure.png)

The Doltgres bar at N=50 dwarfs everything else on the linear scale, making the small-N bars hard to read. The log-scale variant shows the gap holds throughout:

![Log scale](figure_log.png)

Summary of cumulative per-instance latencies (read-only workload):

| Concurrent trials | Doltgres | CockroachDB | TiDB | Doltgres vs best-MVCC |
|---:|---:|---:|---:|---:|
| 40 (N=2) | 3.24 s | **0.19 s** | 0.39 s | ~17× |
| 200 (N=10) | 105.26 s | **5.68 s** | 6.34 s | ~19× |
| 400 (N=20) | 301.10 s | **14.05 s** | 30.19 s | ~21× |
| 1000 (N=50) | 2321.88 s | 117.10 s | **78.07 s** | ~30× |

The Doltgres-vs-MVCC ratio is large and stable; the two MVCC backends are within ~2× of each other on reads (no write contention here to separate them), with TiDB scaling slightly better to 1000 concurrent trials. Note these are read-only SELECT trajectories: the architectural difference that actually separates CockroachDB from TiDB only appears under *concurrent writes* (see the write-workload run, where CockroachDB serializes and TiDB does not).

## Where the time goes (per backend)

Stacked component breakdown — each bar shows per-instance cumulative time, decomposed into the 5 branching ops:

![Component breakdown](figure_components.png)

Doltgres at N=50 is dominated by `create_branch` (blue, ~1768s out of 2322s ≈ 76%) and `delete_branch` (tan, ~549s ≈ 24%). The actual queries (`queries`, red) are essentially invisible — the SELECTs themselves are fast even under load.

CockroachDB at N=50 looks completely different: dominated by `queries` (red, ~98s out of 117s ≈ 84%), with the branching ops barely visible at all.

This is the architectural signature each backend exposes:
- **Doltgres pays in branch lifecycle.** Each `dolt_branch()` / `dolt_branch('-d')` is a small metadata mutation that requires acquiring an internal mutex; under 1000 concurrent calls, they serialize and inflate dramatically.
- **CockroachDB pays in query execution.** No branch lifecycle (transactions ARE the branches), but each SELECT under load reads from a growing MVCC version chain and competes for single-node CPU.

## Per-op scaling

The component figure shows aggregate stacks; the per-op breakdown reveals the actual scaling of each operation:

![Per-op breakdown](figure_ops_breakdown.png)

Reading the 5 subplots (log y-axis, ms):

| Op | Doltgres scaling (N=2 → 50) | CockroachDB scaling | Observation |
|---|---|---|---|
| `create_branch` | 1.2 s → 35 s (**~28×**) | 0 ms (annotated) | Doltgres serialization explodes; CockroachDB has no equivalent step |
| `connect_branch` | ~50 ms → ~250 ms (~5×) | ~50 ms → ~250 ms (~5×) | Comparable. Both are paying connection-pool / handshake costs at scale. |
| `queries` | ~20 ms → ~30 ms (~1.5×) | **35 ms → 2000 ms (~57×)** | The hidden CockroachDB cost. MVCC contention. |
| `merge_branch` | 30 ms → 15 ms (flat) | ~5 ms → ~25 ms (~5×) | Both cheap; this is a read-only workload so "merge" is essentially empty |
| `delete_branch` | 330 ms → 12000 ms (**~36×**) | 5 ms → 130 ms (~26×) | Doltgres metadata cost again. CockroachDB's close-connection is light. |

Key finding the per-op view surfaces that the aggregated view buries: **CockroachDB queries themselves slow down dramatically under concurrent load.** The mean SELECT latency grows from 35ms to 2 seconds as concurrency rises — invisible in the headline figure, where it gets folded into a small fraction of the total cumulative cost on the orange bar.

The two backends pay their concurrency tax in different places:
- Doltgres: branch lifecycle ops dominate, query execution stays fast
- CockroachDB: query execution dominates, branch lifecycle stays cheap

## Per-op variability

Same 5-subplot layout, but plotting **per-trial stdev** instead of mean:

![Per-op stdev](figure_stdev.png)

Notable patterns:

- **Doltgres `create_branch` and `delete_branch`** show stdev of ~15s and ~10s respectively at N=50. The variance is on the same order as the mean — i.e., some trials wait dramatically longer than others. This is the classic signature of a contended lock: most trials get through quickly, a few get stuck at the back of the queue.
- **CockroachDB `queries`** stdev grows from ~15 ms to ~800 ms (mean grows 35 ms → 2000 ms). Variance is roughly 40% of mean throughout — MVCC adds proportional variance, not bursty tail latency.
- **CockroachDB `connect_branch / merge_branch / delete_branch`** stdev stays small (<150ms) at all N values. These ops are consistent regardless of load — predictable cost.

For an SC orchestrator deciding which backend to build on, the variability story matters as much as the mean: CockroachDB delivers predictable per-trial timing; Doltgres exhibits a fat-tailed distribution where individual trials can stall.

## Interpretation

The hypothesis is supported. **Implicit branching via MVCC + OCC delivers SC's required isolation semantics at substantially lower cost than explicit physical branching at the concurrency levels SC needs.**

Mechanistically:
- An SC system that uses branching as its concurrency-control interface needs to support N concurrent trials, each with isolated reads and writes, and the ability to pick one to commit.
- Doltgres satisfies this with one branch per trial — a clean conceptual model, but the branch metadata operations are heavy and serialize under load.
- CockroachDB satisfies the same requirements with one open SERIALIZABLE transaction per trial — branches are implicit in MVCC versioning. No metadata operations on the critical path.

For the specific case where only one trial commits per round (SC voting), the implicit model is even more efficient because conflict resolution never fires — only one transaction reaches commit, so there's nothing to conflict with.

## Caveats and what this experiment does NOT measure

1. **Read-only workload only.** Without UPDATEs, the experiment doesn't exercise write-write conflict handling. Doltgres's branches would still be cheap merges; CockroachDB would face actual SERIALIZABLE conflict detection on writes. The relative cost might shift.

2. **Single-node deployment.** Both backends were single-node Docker containers. CockroachDB is designed to scale horizontally; a multi-node cluster might have different (likely worse) per-trial latency due to network coordination, but might also handle higher concurrency without the single-CPU bottleneck that's surfacing in the `queries` curve.

3. **Doltgres versioning is a recent project.** The metadata-mutex bottleneck shown here may improve in future versions; the numbers reflect a specific point-in-time implementation.

4. **`gpt-4o-mini` shortcuts.** A model that actually does deep reasoning on this task would produce trajectories with more reads and writes. The branching infrastructure cost would remain a fixed per-trial overhead, but it would represent a smaller fraction of total wall time.

5. **No retries or conflict handling tested.** Our deferred-commit pattern (trial 0 commits, rest rollback) avoids OCC retry thrashing by design. A different SC pattern that asks ALL trials to commit would produce different results, especially on CockroachDB.

6. **Trajectory diversity is low.** All 50 trajectories converge to similar 1-2 query patterns. Real SC workloads with M divergent trajectories per instance would have richer query mixes.

## Next steps

- **Phase 2 — write-rich workload**: extend `wrong_stage_rectification` to require the agent to issue an `UPDATE` as part of the answer. Re-run the experiment. Compare:
  - Doltgres: real merges with real diffs (extra cost)
  - CockroachDB: SERIALIZABLE conflict detection at commit (extra cost for trial 0; rollbacks for others)
- **Multi-node CockroachDB cluster**: see whether horizontal scaling lifts the `queries` bottleneck.
- **Add Neon as a third branching baseline**: Neon implements branching via copy-on-write Postgres pages; would sit between Doltgres (explicit physical) and CockroachDB (implicit MVCC).
- **Add Yugabyte as an Apache-2.0 alternative to CockroachDB**: confirms the result generalizes across distributed-SQL MVCC implementations.

## Reproducing this run

```bash
# Containers (Cockroach + Doltgres up; both populated)
./scripts/pg-control/start_cockroach.sh
./scripts/pg-control/start_doltgres.sh
.venv/bin/python3 scripts/pg-control/migrate_sqlite_to_postgres.py --target cockroach --org b2b
# (Doltgres already populated from prior Phase 5a migration)

# Stage A - generate trajectory corpus (~5-10 min, ~$1)
.venv/bin/python3 scripts/08a_generate_trajectories.py --parallel 20

# Stage B - run the sweep (~10 min)
.venv/bin/python3 scripts/08b_concurrency_experiment.py \
    --parallel 20 --n-values 2,10,20,50 --backends doltgres,cockroach

# Re-render figures from existing data (no DB calls)
.venv/bin/python3 scripts/08b_concurrency_experiment.py \
    --render-only results/concurrency/run_20260602_112406
```

## Files in this run

| File | Contents |
|---|---|
| `config.json` | Invocation args, seed, selected task instance IDs |
| `raw.json` | Every per-trial timing breakdown (~1.5 MB) |
| `summary.csv` | Per-datapoint aggregates (avg, stdev, min/max, component breakdowns) |
| `figure.png` | Headline bar chart (linear scale) |
| `figure_log.png` | Same data on log y-axis |
| `figure_components.png` | Stacked per-instance components per backend |
| `figure_ops_breakdown.png` | Per-op mean latency, 5 subplots, log scale |
| `figure_stdev.png` | Per-op stdev, same layout as ops_breakdown |
| `readonly-analysis.md` | This document |
