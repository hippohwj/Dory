# TPC-C agent on Dory: contention experiment

Started 2026-10-27 16:12:04 UTC, commit 962e895 with uncommitted changes. PostgreSQL, SERIALIZABLE; scripted model, 10 s per call; 32 background workflows plus the agent; reasoning 10 s per stage; seed 0; arrival jitter 0-0.05 s; at most 8 attempts; deadline 1800 s. Settings and metrics follow branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z.

| Task type | Submitted | Committed | Giveups | E2E mean / min / max (s) | Whole-experiment goodput (tasks/s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 | 1 | 0 | 56.103 / 56.103 / 56.103 | 0.014224 (window 70.302 s) | 0.017823 (window 56.107 s) |
| NewOrder on (W1, D1) | 16 | 16 | 0 | 47.820 / 23.138 / 70.262 | 0.227590 (window 70.302 s) | 0.227590 (window 70.302 s) |
| Stock in W2/W3 | 16 | 16 | 0 | 29.498 / 22.081 / 36.406 | 0.227590 (window 70.302 s) | 0.439325 (window 36.420 s) |

| Task type | Validations total / per task | Conflict aborts | All V aborts | Repairs | Aborted V time per task (s) | New model calls per task |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 3 / 3.000 | 1/3 (33.33%) | 2/3 (66.67%) | 1 | 1.003222 | 5.000 |
| NewOrder on (W1, D1) | 224 / 14.000 | 107/224 (47.77%) | 208/224 (92.86%) | 101 | 12.062363 | 2.000 |
| Stock in W2/W3 | 124 / 7.750 | 56/124 (45.16%) | 108/124 (87.10%) | 52 | 3.901342 | 2.000 |

| Workflow | Outcome | E2E (s) | Validations | Conflicts | Deviations | Repairs | Model calls |
| --- | --- | --- | --- | --- | --- | --- | --- |
| neworder-0-6a54d80a | committed | 67.911 | 27 | 14 | 12 | 12 | 2 |
| stock-1-6a54d80a | committed | 29.387 | 7 | 3 | 3 | 3 | 2 |
| neworder-2-6a54d80a | committed | 27.642 | 3 | 1 | 1 | 1 | 2 |
| stock-3-6a54d80a | committed | 29.234 | 7 | 3 | 3 | 3 | 2 |
| neworder-4-6a54d80a | committed | 53.820 | 17 | 9 | 7 | 7 | 2 |
| stock-5-6a54d80a | committed | 27.175 | 5 | 2 | 2 | 2 | 2 |
| neworder-6-6a54d80a | committed | 70.262 | 29 | 15 | 13 | 13 | 2 |
| stock-7-6a54d80a | committed | 27.496 | 5 | 2 | 2 | 2 | 2 |
| neworder-8-6a54d80a | committed | 46.665 | 12 | 5 | 6 | 6 | 2 |
| stock-9-6a54d80a | committed | 31.451 | 9 | 4 | 4 | 4 | 2 |
| neworder-10-6a54d80a | committed | 38.590 | 8 | 3 | 4 | 4 | 2 |
| stock-11-6a54d80a | committed | 33.114 | 12 | 6 | 5 | 5 | 2 |
| neworder-12-6a54d80a | committed | 34.285 | 6 | 2 | 3 | 3 | 2 |
| stock-13-6a54d80a | committed | 36.406 | 15 | 7 | 7 | 7 | 2 |
| neworder-14-6a54d80a | committed | 23.138 | 1 | 0 | 0 | 0 | 2 |
| stock-15-6a54d80a | committed | 34.640 | 14 | 7 | 6 | 6 | 2 |
| neworder-16-6a54d80a | committed | 32.946 | 6 | 3 | 2 | 2 | 2 |
| stock-17-6a54d80a | committed | 34.752 | 13 | 6 | 6 | 6 | 2 |
| neworder-18-6a54d80a | committed | 50.318 | 14 | 6 | 7 | 7 | 2 |
| stock-19-6a54d80a | committed | 29.816 | 8 | 4 | 3 | 3 | 2 |
| neworder-20-6a54d80a | committed | 63.049 | 23 | 12 | 10 | 10 | 2 |
| stock-21-6a54d80a | committed | 33.232 | 11 | 5 | 5 | 5 | 2 |
| neworder-22-6a54d80a | committed | 30.433 | 3 | 0 | 2 | 2 | 2 |
| stock-23-6a54d80a | committed | 31.592 | 10 | 5 | 4 | 4 | 2 |
| neworder-24-6a54d80a | committed | 42.763 | 10 | 4 | 5 | 5 | 2 |
| stock-25-6a54d80a | committed | 24.727 | 3 | 1 | 1 | 1 | 2 |
| neworder-26-6a54d80a | committed | 65.633 | 25 | 13 | 11 | 11 | 2 |
| stock-27-6a54d80a | committed | 24.743 | 3 | 1 | 1 | 1 | 2 |
| neworder-28-6a54d80a | committed | 57.351 | 19 | 10 | 8 | 8 | 2 |
| stock-29-6a54d80a | committed | 22.081 | 1 | 0 | 0 | 0 | 2 |
| neworder-30-6a54d80a | committed | 60.321 | 21 | 10 | 10 | 10 | 2 |
| stock-31-6a54d80a | committed | 22.117 | 1 | 0 | 0 | 0 | 2 |
| agent-6a54d80a | committed | 56.103 | 3 | 1 | 1 | 1 | 5 |

Checks: all passed (TPC-C conditions 2-4, stock counters, the agent's order, the orders on each district against the committed workflows).
