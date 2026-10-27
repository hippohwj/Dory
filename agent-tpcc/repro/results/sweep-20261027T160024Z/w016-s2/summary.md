# TPC-C agent on Dory: contention experiment

Started 2026-10-27 16:11:05 UTC, commit 962e895 with uncommitted changes. PostgreSQL, SERIALIZABLE; scripted model, 10 s per call; 16 background workflows plus the agent; reasoning 10 s per stage; seed 2; arrival jitter 0-0.05 s; at most 8 attempts; deadline 1800 s. Settings and metrics follow branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z.

| Task type | Submitted | Committed | Giveups | E2E mean / min / max (s) | Whole-experiment goodput (tasks/s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 | 1 | 0 | 52.059 / 52.059 / 52.059 | 0.019195 (window 52.097 s) | 0.019195 (window 52.097 s) |
| NewOrder on (W1, D1) | 8 | 8 | 0 | 28.863 / 22.058 / 34.380 | 0.153561 (window 52.097 s) | 0.232647 (window 34.387 s) |
| Stock in W2/W3 | 8 | 8 | 0 | 23.342 / 21.429 / 25.178 | 0.153561 (window 52.097 s) | 0.317465 (window 25.200 s) |

| Task type | Validations total / per task | Conflict aborts | All V aborts | Repairs | Aborted V time per task (s) | New model calls per task |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0 | 0.000000 | 5.000 |
| NewOrder on (W1, D1) | 55 / 6.875 | 24/55 (43.64%) | 47/55 (85.45%) | 23 | 3.520939 | 2.000 |
| Stock in W2/W3 | 32 / 4.000 | 12/32 (37.50%) | 24/32 (75.00%) | 12 | 1.092040 | 2.000 |

| Workflow | Outcome | E2E (s) | Validations | Conflicts | Deviations | Repairs | Model calls |
| --- | --- | --- | --- | --- | --- | --- | --- |
| neworder-0-85feeebf | committed | 29.643 | 7 | 3 | 3 | 3 | 2 |
| stock-1-85feeebf | committed | 21.429 | 1 | 0 | 0 | 0 | 2 |
| neworder-2-85feeebf | committed | 28.614 | 6 | 3 | 2 | 2 | 2 |
| stock-3-85feeebf | committed | 21.452 | 1 | 0 | 0 | 0 | 2 |
| neworder-4-85feeebf | committed | 24.740 | 3 | 1 | 1 | 1 | 2 |
| stock-5-85feeebf | committed | 23.974 | 5 | 2 | 2 | 2 | 2 |
| neworder-6-85feeebf | committed | 27.282 | 5 | 2 | 2 | 2 | 2 |
| stock-7-85feeebf | committed | 22.817 | 3 | 1 | 1 | 1 | 2 |
| neworder-8-85feeebf | committed | 31.338 | 9 | 4 | 4 | 4 | 2 |
| stock-9-85feeebf | committed | 22.815 | 3 | 1 | 1 | 1 | 2 |
| neworder-10-85feeebf | committed | 34.380 | 13 | 6 | 6 | 6 | 2 |
| stock-11-85feeebf | committed | 25.147 | 7 | 3 | 3 | 3 | 2 |
| neworder-12-85feeebf | committed | 22.058 | 1 | 0 | 0 | 0 | 2 |
| stock-13-85feeebf | committed | 25.178 | 7 | 3 | 3 | 3 | 2 |
| neworder-14-85feeebf | committed | 32.853 | 11 | 5 | 5 | 5 | 2 |
| stock-15-85feeebf | committed | 23.926 | 5 | 2 | 2 | 2 | 2 |
| agent-85feeebf | committed | 52.059 | 1 | 0 | 0 | 0 | 5 |

Checks: all passed (TPC-C conditions 2-4, stock counters, the agent's order, the orders on each district against the committed workflows).
