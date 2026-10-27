# TPC-C agent on Dory: contention experiment

Started 2026-10-27 16:14:42 UTC, commit 962e895 with uncommitted changes. PostgreSQL, SERIALIZABLE; scripted model, 10 s per call; 32 background workflows plus the agent; reasoning 10 s per stage; seed 2; arrival jitter 0-0.05 s; at most 8 attempts; deadline 1800 s. Settings and metrics follow branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z.

| Task type | Submitted | Committed | Giveups | E2E mean / min / max (s) | Whole-experiment goodput (tasks/s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 | 1 | 0 | 75.385 / 75.385 / 75.385 | 0.013258 (window 75.426 s) | 0.013258 (window 75.426 s) |
| NewOrder on (W1, D1) | 16 | 16 | 0 | 44.697 / 23.121 / 65.361 | 0.212128 (window 75.426 s) | 0.244736 (window 65.376 s) |
| Stock in W2/W3 | 16 | 16 | 0 | 29.959 / 21.980 / 36.412 | 0.212128 (window 75.426 s) | 0.439063 (window 36.441 s) |

| Task type | Validations total / per task | Conflict aborts | All V aborts | Repairs | Aborted V time per task (s) | New model calls per task |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 3 / 3.000 | 0/3 (0.00%) | 2/3 (66.67%) | 2 | 0.571230 | 7.000 |
| NewOrder on (W1, D1) | 212 / 13.250 | 106/212 (50.00%) | 196/212 (92.45%) | 90 | 10.799428 | 2.000 |
| Stock in W2/W3 | 128 / 8.000 | 56/128 (43.75%) | 112/128 (87.50%) | 56 | 4.186306 | 2.000 |

| Workflow | Outcome | E2E (s) | Validations | Conflicts | Deviations | Repairs | Model calls |
| --- | --- | --- | --- | --- | --- | --- | --- |
| neworder-0-1a8302d7 | committed | 52.699 | 18 | 10 | 7 | 7 | 2 |
| stock-1-1a8302d7 | committed | 36.412 | 15 | 7 | 7 | 7 | 2 |
| neworder-2-1a8302d7 | committed | 27.666 | 3 | 1 | 1 | 1 | 2 |
| stock-3-1a8302d7 | committed | 24.702 | 3 | 1 | 1 | 1 | 2 |
| neworder-4-1a8302d7 | committed | 58.379 | 22 | 12 | 9 | 9 | 2 |
| stock-5-1a8302d7 | committed | 33.237 | 11 | 5 | 5 | 5 | 2 |
| neworder-6-1a8302d7 | committed | 60.853 | 24 | 13 | 10 | 10 | 2 |
| stock-7-1a8302d7 | committed | 34.995 | 13 | 6 | 6 | 6 | 2 |
| neworder-8-1a8302d7 | committed | 34.559 | 7 | 3 | 3 | 3 | 2 |
| stock-9-1a8302d7 | committed | 22.050 | 1 | 0 | 0 | 0 | 2 |
| neworder-10-1a8302d7 | committed | 33.948 | 6 | 2 | 3 | 3 | 2 |
| stock-11-1a8302d7 | committed | 21.980 | 1 | 0 | 0 | 0 | 2 |
| neworder-12-1a8302d7 | committed | 49.525 | 15 | 7 | 7 | 7 | 2 |
| stock-13-1a8302d7 | committed | 24.740 | 3 | 1 | 1 | 1 | 2 |
| neworder-14-1a8302d7 | committed | 65.361 | 28 | 15 | 12 | 12 | 2 |
| stock-15-1a8302d7 | committed | 36.359 | 15 | 7 | 7 | 7 | 2 |
| neworder-16-1a8302d7 | committed | 32.688 | 6 | 3 | 2 | 2 | 2 |
| stock-17-1a8302d7 | committed | 31.453 | 9 | 4 | 4 | 4 | 2 |
| neworder-18-1a8302d7 | committed | 38.655 | 9 | 4 | 4 | 4 | 2 |
| stock-19-1a8302d7 | committed | 27.476 | 5 | 2 | 2 | 2 | 2 |
| neworder-20-1a8302d7 | committed | 55.645 | 20 | 11 | 8 | 8 | 2 |
| stock-21-1a8302d7 | committed | 34.765 | 13 | 6 | 6 | 6 | 2 |
| neworder-22-1a8302d7 | committed | 23.121 | 1 | 0 | 0 | 0 | 2 |
| stock-23-1a8302d7 | committed | 33.262 | 11 | 5 | 5 | 5 | 2 |
| neworder-24-1a8302d7 | committed | 46.139 | 13 | 6 | 6 | 6 | 2 |
| stock-25-1a8302d7 | committed | 29.463 | 7 | 3 | 3 | 3 | 2 |
| neworder-26-1a8302d7 | committed | 63.091 | 26 | 14 | 11 | 11 | 2 |
| stock-27-1a8302d7 | committed | 31.517 | 9 | 4 | 4 | 4 | 2 |
| neworder-28-1a8302d7 | committed | 42.522 | 11 | 5 | 5 | 5 | 2 |
| stock-29-1a8302d7 | committed | 27.285 | 5 | 2 | 2 | 2 | 2 |
| neworder-30-1a8302d7 | committed | 30.302 | 3 | 0 | 2 | 2 | 2 |
| stock-31-1a8302d7 | committed | 29.641 | 7 | 3 | 3 | 3 | 2 |
| agent-1a8302d7 | committed | 75.385 | 3 | 0 | 2 | 2 | 7 |

Checks: all passed (TPC-C conditions 2-4, stock counters, the agent's order, the orders on each district against the committed workflows).
