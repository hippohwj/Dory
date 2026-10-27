# TPC-C agent on Dory: contention experiment

Started 2026-10-27 16:06:14 UTC, commit 962e895 with uncommitted changes. PostgreSQL, SERIALIZABLE; scripted model, 10 s per call; 8 background workflows plus the agent; reasoning 10 s per stage; seed 0; arrival jitter 0-0.05 s; at most 8 attempts; deadline 1800 s. Settings and metrics follow branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z.

| Task type | Submitted | Committed | Giveups | E2E mean / min / max (s) | Whole-experiment goodput (tasks/s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 | 1 | 0 | 52.126 / 52.126 / 52.126 | 0.019180 (window 52.138 s) | 0.019180 (window 52.138 s) |
| NewOrder on (W1, D1) | 4 | 4 | 0 | 23.529 / 21.485 / 25.482 | 0.076720 (window 52.138 s) | 0.156729 (window 25.522 s) |
| Stock in W2/W3 | 4 | 4 | 0 | 21.684 / 21.171 / 22.192 | 0.076720 (window 52.138 s) | 0.179991 (window 22.223 s) |

| Task type | Validations total / per task | Conflict aborts | All V aborts | Repairs | Aborted V time per task (s) | New model calls per task |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0 | 0.000000 | 5.000 |
| NewOrder on (W1, D1) | 16 / 4.000 | 6/16 (37.50%) | 12/16 (75.00%) | 6 | 1.147265 | 2.000 |
| Stock in W2/W3 | 8 / 2.000 | 2/8 (25.00%) | 4/8 (50.00%) | 2 | 0.256670 | 2.000 |

| Workflow | Outcome | E2E (s) | Validations | Conflicts | Deviations | Repairs | Model calls |
| --- | --- | --- | --- | --- | --- | --- | --- |
| neworder-0-79271833 | committed | 21.485 | 1 | 0 | 0 | 0 | 2 |
| stock-1-79271833 | committed | 21.210 | 1 | 0 | 0 | 0 | 2 |
| neworder-2-79271833 | committed | 24.227 | 5 | 2 | 2 | 2 | 2 |
| stock-3-79271833 | committed | 22.164 | 3 | 1 | 1 | 1 | 2 |
| neworder-4-79271833 | committed | 22.923 | 3 | 1 | 1 | 1 | 2 |
| stock-5-79271833 | committed | 22.192 | 3 | 1 | 1 | 1 | 2 |
| neworder-6-79271833 | committed | 25.482 | 7 | 3 | 3 | 3 | 2 |
| stock-7-79271833 | committed | 21.171 | 1 | 0 | 0 | 0 | 2 |
| agent-79271833 | committed | 52.126 | 1 | 0 | 0 | 0 | 5 |

Checks: all passed (TPC-C conditions 2-4, stock counters, the agent's order, the orders on each district against the committed workflows).
