# TPC-C agent on Dory: contention experiment

Started 2026-10-27 14:58:46 UTC, commit 6d4acc2 with uncommitted changes. PostgreSQL, SERIALIZABLE; scripted model, 10 s per call; 16 background workflows plus the agent; reasoning 10 s per stage; seed 2; arrival jitter 0-0.05 s; at most 8 attempts; deadline 1800 s. Settings and metrics follow branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z.

| Task type | Submitted | Committed | Giveups | E2E mean / min / max (s) | Whole-experiment goodput (tasks/s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 | 1 | 0 | 52.098 / 52.098 / 52.098 | 0.019181 (window 52.135 s) | 0.019181 (window 52.135 s) |
| NewOrder on (W1, D1) | 8 | 8 | 0 | 30.177 / 22.107 / 36.917 | 0.153447 (window 52.135 s) | 0.216661 (window 36.924 s) |
| Stock in W2/W3 | 8 | 8 | 0 | 23.409 / 21.473 / 25.235 | 0.153447 (window 52.135 s) | 0.316733 (window 25.258 s) |

| Task type | Validations total / per task | Conflict aborts | All V aborts | Repairs | Aborted V time per task (s) | New model calls per task |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0 | 0.000000 | 5.000 |
| NewOrder on (W1, D1) | 64 / 8.000 | 28/64 (43.75%) | 56/64 (87.50%) | 28 | 4.202633 | 2.000 |
| Stock in W2/W3 | 32 / 4.000 | 12/32 (37.50%) | 24/32 (75.00%) | 12 | 1.122728 | 2.000 |

| Workflow | Outcome | E2E (s) | Validations | Conflicts | Deviations | Repairs | Model calls |
| --- | --- | --- | --- | --- | --- | --- | --- |
| neworder-0-b8984167 | committed | 27.314 | 5 | 2 | 2 | 2 | 2 |
| stock-1-b8984167 | committed | 21.473 | 1 | 0 | 0 | 0 | 2 |
| neworder-2-b8984167 | committed | 29.591 | 7 | 3 | 3 | 3 | 2 |
| stock-3-b8984167 | committed | 24.183 | 5 | 2 | 2 | 2 | 2 |
| neworder-4-b8984167 | committed | 31.809 | 9 | 4 | 4 | 4 | 2 |
| stock-5-b8984167 | committed | 25.235 | 7 | 3 | 3 | 3 | 2 |
| neworder-6-b8984167 | committed | 33.679 | 11 | 5 | 5 | 5 | 2 |
| stock-7-b8984167 | committed | 21.493 | 1 | 0 | 0 | 0 | 2 |
| neworder-8-b8984167 | committed | 24.731 | 3 | 1 | 1 | 1 | 2 |
| stock-9-b8984167 | committed | 23.998 | 5 | 2 | 2 | 2 | 2 |
| neworder-10-b8984167 | committed | 36.917 | 15 | 7 | 7 | 7 | 2 |
| stock-11-b8984167 | committed | 22.856 | 3 | 1 | 1 | 1 | 2 |
| neworder-12-b8984167 | committed | 22.107 | 1 | 0 | 0 | 0 | 2 |
| stock-13-b8984167 | committed | 22.856 | 3 | 1 | 1 | 1 | 2 |
| neworder-14-b8984167 | committed | 35.266 | 13 | 6 | 6 | 6 | 2 |
| stock-15-b8984167 | committed | 25.178 | 7 | 3 | 3 | 3 | 2 |
| agent-b8984167 | committed | 52.098 | 1 | 0 | 0 | 0 | 5 |

Checks: all passed (TPC-C conditions 2-4, stock counters, the agent's order, the orders on each district against the committed workflows).
