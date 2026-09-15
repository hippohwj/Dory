# Live-LLM CC baselines - rounds=3, N={1,3,6,9,12} (Azure)

Smoother-lines re-run of the CC sweep on Azure `gpt-4o-mini` (2.71M TPM),
`--rounds 3`, N={1,3,6,9,12}. Companion to the rounds=1 run
(`run_20260728_191723`). rounds=3 = 3 concurrent-bursts per datapoint, each on
a Zipfian-sampled hot opportunity, to average out single-burst / single-opp
noise.

## Results

| mode | N | goodput/s | avg lat (s) | p90 (s) | tokens/txn | abort | retries |
|------|---|-----------|-------------|---------|------------|-------|---------|
| saga | 1 | 0.175 | 5.7 | 5.8 | 22.2k | 0.00 | 0.00 |
| saga | 3 | 0.454 | 5.7 | 7.7 | 22.2k | 0.00 | 0.00 |
| saga | 6 | 0.756 | 6.4 | 9.0 | 22.8k | 0.00 | 0.00 |
| saga | 9 | 1.071 | 6.0 | 8.8 | 22.0k | 0.00 | 0.00 |
| saga | 12 | **1.643** | 5.7 | 6.5 | 20.6k | 0.00 | 0.00 |
| occ | 1 | 0.232 | 4.3 | 8.6 | 16.3k | 0.00 | 0.00 |
| occ | 3 | 0.460 | 5.1 | 14.2 | 19.1k | 0.18 | 0.22 |
| occ | 6 | 0.654 | 6.7 | 19.2 | 23.9k | 0.28 | 0.39 |
| occ | 9 | 0.600 | 8.7 | 29.6 | 34.2k | 0.44 | 0.78 |
| occ | 12 | 0.831 | 8.4 | 23.9 | 31.8k | 0.45 | 0.83 |
| pcc | 1 | 0.181 | 5.5 | 5.7 | 22.2k | 0.00 | 0.00 |
| pcc | 3 | 0.103 | 16.0 | 40.9 | 37.1k | 0.00 | 0.00 |
| pcc | 6 | 0.058 | **59.1** | **198.8** | 42.7k | 0.00 | 0.00 |
| pcc | 9 | 0.283 | 20.3 | 73.1 | 18.7k | 0.00 | 0.00 |
| pcc | 12 | 0.435 | 15.7 | 57.3 | 13.5k | 0.00 | 0.00 |

## Findings

- **Saga (clean):** goodput scales monotonically 0.17 -> 1.64 with flat ~6s
  latency and 0 aborts. This is the headline: with rate-limit headroom, the
  no-lock / no-abort design lets throughput rise with concurrency.
- **OCC (clean):** abort rate rises 0 -> 0.45, retries 0 -> 0.83, tokens climb
  (re-run waste); latency rises modestly. Non-blocking, so goodput still rises,
  just with wasted work.
- **PCC (NON-MONOTONIC - measurement caveat, see below):** latency spikes to
  59s (p90 198.8s) at N=6 then *drops* at N=9/12. This is not real "pcc gets
  faster under more load."

## PCC caveat (important)

The pcc curve is dominated by **live-agent work-length variance coupled to
serialization**, not by sampling noise (so more rounds do not fix it). Evidence
from per-workflow tokens:

| pcc N | workers doing full work (>=18k tok) | workers bailing (~8.6k tok, ~2s) |
|-------|-------------------------------------|----------------------------------|
| 6 | 17/18 | 0 |
| 9 | 9/27 | 18 |
| 12 | 12/36 | 24 |

Mechanism: under pcc the workers **serialize** through the `FOR UPDATE` lock, so
a later worker acquires the lock and reads state **already modified by an
earlier worker** in the same round. The live agent then does a *short* run
(~2 LLM calls, ~8.6k tokens, ~2s) instead of the full ~22k/~40s rectification.
Those short runs release the lock quickly and **break the blocking chain**,
artificially lowering pcc latency and raising goodput at N=9/12. At N=6 nearly
all agents happened to do full work -> real serialization -> the 198.8s p90
spike, which is the genuine blocking pathology.

Saga and occ do NOT show this because they run **concurrently**: every worker
reads the same initial (wrong) state before anyone commits, so per-worker work
is uniform -> the clean lines.

## Status / next step

Accepted with this caveat (Option A) so the figure can be reviewed. The pcc
line is a measurement artifact of live-agent + same-row serialization; the N=6
point (198.8s p90 vs saga's ~6s) is the valid evidence that pcc blocks
catastrophically under contention. A clean, monotonic pcc curve would require a
**fixed synthetic reasoning delay** (uniform lock-hold per worker) - to be run
as a separate controlled figure (Option B) as the next step.
