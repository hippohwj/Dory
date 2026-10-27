# TPC-C agent on Dory: contention experiment

Started 2026-10-27 16:13:20 UTC, commit 962e895 with uncommitted changes. PostgreSQL, SERIALIZABLE; scripted model, 10 s per call; 32 background workflows plus the agent; reasoning 10 s per stage; seed 1; arrival jitter 0-0.05 s; at most 8 attempts; deadline 1800 s. Settings and metrics follow branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z.

| Task type | Submitted | Committed | Giveups | E2E mean / min / max (s) | Whole-experiment goodput (tasks/s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 | 1 | 0 | 75.927 / 75.927 / 75.927 | 0.013167 (window 75.946 s) | 0.013167 (window 75.946 s) |
| NewOrder on (W1, D1) | 16 | 16 | 0 | 47.593 / 23.126 / 69.843 | 0.210675 (window 75.946 s) | 0.228953 (window 69.883 s) |
| Stock in W2/W3 | 16 | 16 | 0 | 30.012 / 22.036 / 37.439 | 0.210675 (window 75.946 s) | 0.426912 (window 37.478 s) |

| Task type | Validations total / per task | Conflict aborts | All V aborts | Repairs | Aborted V time per task (s) | New model calls per task |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 3 / 3.000 | 0/3 (0.00%) | 2/3 (66.67%) | 2 | 0.562325 | 7.000 |
| NewOrder on (W1, D1) | 224 / 14.000 | 107/224 (47.77%) | 208/224 (92.86%) | 101 | 11.923809 | 2.000 |
| Stock in W2/W3 | 129 / 8.062 | 57/129 (44.19%) | 113/129 (87.60%) | 56 | 4.141067 | 2.000 |

| Workflow | Outcome | E2E (s) | Validations | Conflicts | Deviations | Repairs | Model calls |
| --- | --- | --- | --- | --- | --- | --- | --- |
| neworder-0-52a7b4a5 | committed | 56.854 | 19 | 10 | 8 | 8 | 2 |
| stock-1-52a7b4a5 | committed | 37.439 | 16 | 8 | 7 | 7 | 2 |
| neworder-2-52a7b4a5 | committed | 50.168 | 14 | 6 | 7 | 7 | 2 |
| stock-3-52a7b4a5 | committed | 33.223 | 11 | 5 | 5 | 5 | 2 |
| neworder-4-52a7b4a5 | committed | 42.562 | 10 | 4 | 5 | 5 | 2 |
| stock-5-52a7b4a5 | committed | 31.515 | 9 | 4 | 4 | 4 | 2 |
| neworder-6-52a7b4a5 | committed | 59.858 | 21 | 11 | 9 | 9 | 2 |
| stock-7-52a7b4a5 | committed | 36.350 | 15 | 7 | 7 | 7 | 2 |
| neworder-8-52a7b4a5 | committed | 53.663 | 17 | 9 | 7 | 7 | 2 |
| stock-9-52a7b4a5 | committed | 29.513 | 7 | 3 | 3 | 3 | 2 |
| neworder-10-52a7b4a5 | committed | 27.648 | 3 | 1 | 1 | 1 | 2 |
| stock-11-52a7b4a5 | committed | 24.713 | 3 | 1 | 1 | 1 | 2 |
| neworder-12-52a7b4a5 | committed | 34.091 | 6 | 2 | 3 | 3 | 2 |
| stock-13-52a7b4a5 | committed | 34.945 | 13 | 6 | 6 | 6 | 2 |
| neworder-14-52a7b4a5 | committed | 65.282 | 25 | 13 | 11 | 11 | 2 |
| stock-15-52a7b4a5 | committed | 29.484 | 7 | 3 | 3 | 3 | 2 |
| neworder-16-52a7b4a5 | committed | 32.863 | 6 | 3 | 2 | 2 | 2 |
| stock-17-52a7b4a5 | committed | 27.457 | 5 | 2 | 2 | 2 | 2 |
| neworder-18-52a7b4a5 | committed | 46.527 | 12 | 5 | 6 | 6 | 2 |
| stock-19-52a7b4a5 | committed | 27.281 | 5 | 2 | 2 | 2 | 2 |
| neworder-20-52a7b4a5 | committed | 62.600 | 23 | 12 | 10 | 10 | 2 |
| stock-21-52a7b4a5 | committed | 33.258 | 11 | 5 | 5 | 5 | 2 |
| neworder-22-52a7b4a5 | committed | 67.550 | 27 | 14 | 12 | 12 | 2 |
| stock-23-52a7b4a5 | committed | 22.040 | 1 | 0 | 0 | 0 | 2 |
| neworder-24-52a7b4a5 | committed | 69.843 | 29 | 14 | 14 | 14 | 2 |
| stock-25-52a7b4a5 | committed | 24.717 | 3 | 1 | 1 | 1 | 2 |
| neworder-26-52a7b4a5 | committed | 23.126 | 1 | 0 | 0 | 0 | 2 |
| stock-27-52a7b4a5 | committed | 34.769 | 13 | 6 | 6 | 6 | 2 |
| neworder-28-52a7b4a5 | committed | 38.445 | 8 | 3 | 4 | 4 | 2 |
| stock-29-52a7b4a5 | committed | 22.036 | 1 | 0 | 0 | 0 | 2 |
| neworder-30-52a7b4a5 | committed | 30.403 | 3 | 0 | 2 | 2 | 2 |
| stock-31-52a7b4a5 | committed | 31.444 | 9 | 4 | 4 | 4 | 2 |
| agent-52a7b4a5 | committed | 75.927 | 3 | 0 | 2 | 2 | 7 |

Checks: all passed (TPC-C conditions 2-4, stock counters, the agent's order, the orders on each district against the committed workflows).
