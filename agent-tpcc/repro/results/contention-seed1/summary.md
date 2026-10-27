# TPC-C agent on Dory: contention experiment

Started 2026-10-27 14:57:47 UTC, commit 6d4acc2 with uncommitted changes. PostgreSQL, SERIALIZABLE; scripted model, 10 s per call; 16 background workflows plus the agent; reasoning 10 s per stage; seed 1; arrival jitter 0-0.05 s; at most 8 attempts; deadline 1800 s. Settings and metrics follow branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z.

| Task type | Submitted | Committed | Giveups | E2E mean / min / max (s) | Whole-experiment goodput (tasks/s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 | 1 | 0 | 52.093 / 52.093 / 52.093 | 0.019190 (window 52.111 s) | 0.019190 (window 52.111 s) |
| NewOrder on (W1, D1) | 8 | 8 | 0 | 30.064 / 22.039 / 36.707 | 0.153518 (window 52.111 s) | 0.217790 (window 36.733 s) |
| Stock in W2/W3 | 8 | 8 | 0 | 23.423 / 21.434 / 25.424 | 0.153518 (window 52.111 s) | 0.314097 (window 25.470 s) |

| Task type | Validations total / per task | Conflict aborts | All V aborts | Repairs | Aborted V time per task (s) | New model calls per task |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0 | 0.000000 | 5.000 |
| NewOrder on (W1, D1) | 64 / 8.000 | 28/64 (43.75%) | 56/64 (87.50%) | 28 | 4.152727 | 2.000 |
| Stock in W2/W3 | 33 / 4.125 | 13/33 (39.39%) | 25/33 (75.76%) | 12 | 1.169817 | 2.000 |

| Workflow | Outcome | E2E (s) | Validations | Conflicts | Deviations | Repairs | Model calls |
| --- | --- | --- | --- | --- | --- | --- | --- |
| neworder-0-bfad93fc | committed | 27.255 | 5 | 2 | 2 | 2 | 2 |
| stock-1-bfad93fc | committed | 24.131 | 5 | 2 | 2 | 2 | 2 |
| neworder-2-bfad93fc | committed | 35.055 | 13 | 6 | 6 | 6 | 2 |
| stock-3-bfad93fc | committed | 25.142 | 7 | 3 | 3 | 3 | 2 |
| neworder-4-bfad93fc | committed | 22.039 | 1 | 0 | 0 | 0 | 2 |
| stock-5-bfad93fc | committed | 22.965 | 3 | 1 | 1 | 1 | 2 |
| neworder-6-bfad93fc | committed | 29.592 | 7 | 3 | 3 | 3 | 2 |
| stock-7-bfad93fc | committed | 23.908 | 5 | 2 | 2 | 2 | 2 |
| neworder-8-bfad93fc | committed | 33.476 | 11 | 5 | 5 | 5 | 2 |
| stock-9-bfad93fc | committed | 21.605 | 1 | 0 | 0 | 0 | 2 |
| neworder-10-bfad93fc | committed | 24.710 | 3 | 1 | 1 | 1 | 2 |
| stock-11-bfad93fc | committed | 22.775 | 3 | 1 | 1 | 1 | 2 |
| neworder-12-bfad93fc | committed | 31.678 | 9 | 4 | 4 | 4 | 2 |
| stock-13-bfad93fc | committed | 25.424 | 8 | 4 | 3 | 3 | 2 |
| neworder-14-bfad93fc | committed | 36.707 | 15 | 7 | 7 | 7 | 2 |
| stock-15-bfad93fc | committed | 21.434 | 1 | 0 | 0 | 0 | 2 |
| agent-bfad93fc | committed | 52.093 | 1 | 0 | 0 | 0 | 5 |

Checks: all passed (TPC-C conditions 2-4, stock counters, the agent's order, the orders on each district against the committed workflows).
