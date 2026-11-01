# Concurrency sweep at hotspot:0.9 on fixture version 4, on 4 CPUs

long-ssi, dory and dory-facts at 1, 10, 20, 30 and 40 workers x 4
requests, hotspot:0.9, d = 1 s, seed 0, on fixture version 4 (commit
278255a). The runner and PostgreSQL 16.11 ran on one machine, both confined
by cpusets to the same 4 logical CPUs (4 physical cores of one NUMA node):
the client (the runner, the method processes and the lock sampler) and
every PostgreSQL process. One run per cell. All 15 runs are valid; every
request booked, and every booking saw the inventory it changed (consistent
share 1.0). `RUNNING.md` says what fixture version 4 changes and how to run
the sweep.

    python -m premise_bench.task8_compare run --methods long-ssi,dory,dory-facts \
        --workers 1,10,20,30,40 --policies hotspot:0.9 --reasoning-seconds 1 --seeds 0 \
        --output results/task8-v4-concurrency-h0.9-pg4cpu-colocated
    python -m premise_bench.task8_locks sample \
        --output results/task8-v4-concurrency-h0.9-pg4cpu-colocated/locks.jsonl

## Batch time and throughput

Batch seconds (requests per minute):

| workers | long-ssi | dory | dory-facts |
|---|---|---|---|
| 1 | 16.1 (14.9) | 16.5 (14.5) | 16.5 (14.5) |
| 10 | 148.5 (16.2) | 83.2 (28.8) | 22.7 (105.5) |
| 20 | 339.4 (14.1) | 169.9 (28.3) | 30.5 (157.3) |
| 30 | 497.4 (14.5) | 274.4 (26.2) | 87.5 (82.3) |
| 40 | 664.8 (14.4) | 428.4 (22.4) | 135.0 (71.1) |

## Latency

Per request, start to end, seconds, p50 / p95 / max:

| workers | long-ssi | dory | dory-facts |
|---|---|---|---|
| 1 | 4.0 / 4.0 / 4.0 | 4.1 / 4.1 / 4.1 | 4.1 / 4.1 / 4.1 |
| 10 | 8.1 / 104 / 136 | 20.9 / 25.7 / 36.6 | 4.2 / 8.5 / 10.1 |
| 20 | 4.1 / 243 / 327 | 33.1 / 72.1 / 101 | 4.5 / 15.6 / 17.5 |
| 30 | 4.1 / 364 / 485 | 43.5 / 135 / 201 | 6.2 / 66.8 / 74.9 |
| 40 | 4.6 / 499 / 653 | 49.7 / 262 / 416 | 9.2 / 103 / 122 |

## Work per request

Reasoning calls; for long-ssi its serialization failures (whole attempts);
for dory and dory-facts validates, repairs, reasoning results reused and
serialization failures of bookings outside V:

| workers | long-ssi: calls / failures | dory: calls / validates / repairs / failures | dory-facts: calls / validates / repairs / reused / failures |
|---|---|---|---|
| 1 | 4.0 / 0 | 4.0 / 1.0 / 0 / 0 | 4.0 / 1.0 / 0 / 0 / 0 |
| 10 | 16.5 / 4.2 | 16.9 / 7.6 / 6.4 / 0.2 | 4.0 / 3.3 / 1.6 / 3.3 / 0.7 |
| 20 | 27.8 / 7.9 | 28.9 / 13.9 / 12.4 / 0.8 | 4.0 / 4.9 / 3.0 / 6.1 / 2.0 |
| 30 | 39.9 / 12.0 | 39.7 / 19.7 / 17.8 / 2.1 | 4.0 / 12.0 / 7.7 / 15.5 / 6.3 |
| 40 | 51.8 / 15.9 | 49.3 / 25.8 / 22.6 / 4.2 | 4.0 / 15.6 / 9.8 / 19.6 / 8.5 |

## What the sweep shows

- long-ssi commits about one request per attempt (4 s of reasoning inside
  the transaction) whatever the concurrency: 14-16 requests a minute. A
  few requests commit on their first attempt while the rest are rerun for
  minutes (p50 about 4 s, p95 up to 499 s), each rerun repeating its
  reasoning calls.
- dory peaks at 10-20 workers (28-29 a minute). Every repair after a
  deviation calls the model again, because the reasoning steps see the
  exact seat counts that each commit on the hot row changes: about 50
  reasoning calls per request at 40 workers.
- dory-facts gives its reasoning steps only the facts the decision needs
  (the price, whether there are seats), so its repairs reuse the model's
  results: 4 calls per request at every concurrency, and the highest
  throughput (157 a minute at 20 workers). Beyond 20 workers its validates
  and its bookings outside V meet the hot row more often, and throughput
  falls to 71 a minute at 40.
- One run per cell: at hotspot:0.9, runs of one configuration on the same
  machine vary by tens of percent.

`task8-concurrency` ran 1-30 workers of these methods on fixture version 1,
on another server whose client and PostgreSQL shared 4 cores (by the
design doc's notes): long-ssi 16.1 / 178 / 394 / 593 s, dory 16.3 / 80.7 /
155 / 231 s, dory-facts 16.3 / 18.6 / 23.5 / 51.4 s at 1 / 10 / 20 / 30
workers.
