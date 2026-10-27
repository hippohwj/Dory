# TPC-C agent on Dory: contention experiment

Started 2026-10-27 16:05:15 UTC, commit 962e895 with uncommitted changes. PostgreSQL, SERIALIZABLE; scripted model, 10 s per call; 4 background workflows plus the agent; reasoning 10 s per stage; seed 2; arrival jitter 0-0.05 s; at most 8 attempts; deadline 1800 s. Settings and metrics follow branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z.

| Task type | Submitted | Committed | Giveups | E2E mean / min / max (s) | Whole-experiment goodput (tasks/s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 | 1 | 0 | 52.064 / 52.064 / 52.064 | 0.019197 (window 52.090 s) | 0.019197 (window 52.090 s) |
| NewOrder on (W1, D1) | 2 | 2 | 0 | 21.672 / 21.161 / 22.183 | 0.038395 (window 52.090 s) | 0.090011 (window 22.220 s) |
| Stock in W2/W3 | 2 | 2 | 0 | 21.357 / 21.119 / 21.594 | 0.038395 (window 52.090 s) | 0.092492 (window 21.623 s) |

| Task type | Validations total / per task | Conflict aborts | All V aborts | Repairs | Aborted V time per task (s) | New model calls per task |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0 | 0.000000 | 5.000 |
| NewOrder on (W1, D1) | 4 / 2.000 | 1/4 (25.00%) | 2/4 (50.00%) | 1 | 0.269127 | 2.000 |
| Stock in W2/W3 | 3 / 1.500 | 1/3 (33.33%) | 1/3 (33.33%) | 0 | 0.169719 | 2.000 |

| Workflow | Outcome | E2E (s) | Validations | Conflicts | Deviations | Repairs | Model calls |
| --- | --- | --- | --- | --- | --- | --- | --- |
| neworder-0-48887b1f | committed | 21.161 | 1 | 0 | 0 | 0 | 2 |
| stock-1-48887b1f | committed | 21.594 | 2 | 1 | 0 | 0 | 2 |
| neworder-2-48887b1f | committed | 22.183 | 3 | 1 | 1 | 1 | 2 |
| stock-3-48887b1f | committed | 21.119 | 1 | 0 | 0 | 0 | 2 |
| agent-48887b1f | committed | 52.064 | 1 | 0 | 0 | 0 | 5 |

Checks: all passed (TPC-C conditions 2-4, stock counters, the agent's order, the orders on each district against the committed workflows).
