# TPC-C agent on Dory: contention experiment

Started 2026-10-27 16:07:12 UTC, commit 962e895 with uncommitted changes. PostgreSQL, SERIALIZABLE; scripted model, 10 s per call; 8 background workflows plus the agent; reasoning 10 s per stage; seed 1; arrival jitter 0-0.05 s; at most 8 attempts; deadline 1800 s. Settings and metrics follow branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z.

| Task type | Submitted | Committed | Giveups | E2E mean / min / max (s) | Whole-experiment goodput (tasks/s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 | 1 | 0 | 52.083 / 52.083 / 52.083 | 0.019191 (window 52.109 s) | 0.019191 (window 52.109 s) |
| NewOrder on (W1, D1) | 4 | 4 | 0 | 23.378 / 21.349 / 25.289 | 0.076762 (window 52.109 s) | 0.157926 (window 25.328 s) |
| Stock in W2/W3 | 4 | 4 | 0 | 21.731 / 21.126 / 22.378 | 0.076762 (window 52.109 s) | 0.178544 (window 22.403 s) |

| Task type | Validations total / per task | Conflict aborts | All V aborts | Repairs | Aborted V time per task (s) | New model calls per task |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0 | 0.000000 | 5.000 |
| NewOrder on (W1, D1) | 16 / 4.000 | 6/16 (37.50%) | 12/16 (75.00%) | 6 | 1.166752 | 2.000 |
| Stock in W2/W3 | 9 / 2.250 | 3/9 (33.33%) | 5/9 (55.56%) | 2 | 0.333287 | 2.000 |

| Workflow | Outcome | E2E (s) | Validations | Conflicts | Deviations | Repairs | Model calls |
| --- | --- | --- | --- | --- | --- | --- | --- |
| neworder-0-f03e94a5 | committed | 25.289 | 7 | 3 | 3 | 3 | 2 |
| stock-1-f03e94a5 | committed | 22.126 | 3 | 1 | 1 | 1 | 2 |
| neworder-2-f03e94a5 | committed | 24.052 | 5 | 2 | 2 | 2 | 2 |
| stock-3-f03e94a5 | committed | 22.378 | 4 | 2 | 1 | 1 | 2 |
| neworder-4-f03e94a5 | committed | 22.819 | 3 | 1 | 1 | 1 | 2 |
| stock-5-f03e94a5 | committed | 21.126 | 1 | 0 | 0 | 0 | 2 |
| neworder-6-f03e94a5 | committed | 21.349 | 1 | 0 | 0 | 0 | 2 |
| stock-7-f03e94a5 | committed | 21.293 | 1 | 0 | 0 | 0 | 2 |
| agent-f03e94a5 | committed | 52.083 | 1 | 0 | 0 | 0 | 5 |

Checks: all passed (TPC-C conditions 2-4, stock counters, the agent's order, the orders on each district against the committed workflows).
