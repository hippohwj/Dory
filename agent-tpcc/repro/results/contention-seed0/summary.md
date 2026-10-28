# TPC-C agent on Dory: contention experiment

Started 2026-10-27 14:56:49 UTC, commit 6d4acc2 with uncommitted changes. PostgreSQL, SERIALIZABLE; scripted model, 10 s per call; 16 background workflows plus the agent; reasoning 10 s per stage; seed 0; arrival jitter 0-0.05 s; at most 8 attempts; deadline 1800 s. Settings and metrics follow branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z.

| Task type | Submitted | Committed | Giveups | E2E mean / min / max (s) | Whole-experiment goodput (tasks/s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 | 1 | 0 | 52.008 / 52.008 / 52.008 | 0.019221 (window 52.027 s) | 0.019221 (window 52.027 s) |
| NewOrder on (W1, D1) | 8 | 8 | 0 | 30.016 / 22.023 / 36.656 | 0.153768 (window 52.027 s) | 0.217996 (window 36.698 s) |
| Stock in W2/W3 | 8 | 8 | 0 | 23.312 / 21.359 / 25.183 | 0.153768 (window 52.027 s) | 0.317462 (window 25.200 s) |

| Task type | Validations total / per task | Conflict aborts | All V aborts | Repairs | Aborted V time per task (s) | New model calls per task |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0 | 0.000000 | 5.000 |
| NewOrder on (W1, D1) | 64 / 8.000 | 28/64 (43.75%) | 56/64 (87.50%) | 28 | 4.160617 | 2.000 |
| Stock in W2/W3 | 32 / 4.000 | 12/32 (37.50%) | 24/32 (75.00%) | 12 | 1.088525 | 2.000 |

| Workflow | Outcome | E2E (s) | Validations | Conflicts | Deviations | Repairs | Model calls |
| --- | --- | --- | --- | --- | --- | --- | --- |
| neworder-0-c3cbcb35 | committed | 36.656 | 15 | 7 | 7 | 7 | 2 |
| stock-1-c3cbcb35 | committed | 21.411 | 1 | 0 | 0 | 0 | 2 |
| neworder-2-c3cbcb35 | committed | 24.646 | 3 | 1 | 1 | 1 | 2 |
| stock-3-c3cbcb35 | committed | 22.762 | 3 | 1 | 1 | 1 | 2 |
| neworder-4-c3cbcb35 | committed | 31.605 | 9 | 4 | 4 | 4 | 2 |
| stock-5-c3cbcb35 | committed | 25.169 | 7 | 3 | 3 | 3 | 2 |
| neworder-6-c3cbcb35 | committed | 27.237 | 5 | 2 | 2 | 2 | 2 |
| stock-7-c3cbcb35 | committed | 25.183 | 7 | 3 | 3 | 3 | 2 |
| neworder-8-c3cbcb35 | committed | 29.568 | 7 | 3 | 3 | 3 | 2 |
| stock-9-c3cbcb35 | committed | 22.767 | 3 | 1 | 1 | 1 | 2 |
| neworder-10-c3cbcb35 | committed | 33.399 | 11 | 5 | 5 | 5 | 2 |
| stock-11-c3cbcb35 | committed | 23.925 | 5 | 2 | 2 | 2 | 2 |
| neworder-12-c3cbcb35 | committed | 34.995 | 13 | 6 | 6 | 6 | 2 |
| stock-13-c3cbcb35 | committed | 23.922 | 5 | 2 | 2 | 2 | 2 |
| neworder-14-c3cbcb35 | committed | 22.023 | 1 | 0 | 0 | 0 | 2 |
| stock-15-c3cbcb35 | committed | 21.359 | 1 | 0 | 0 | 0 | 2 |
| agent-c3cbcb35 | committed | 52.008 | 1 | 0 | 0 | 0 | 5 |

Checks: all passed (TPC-C conditions 2-4, stock counters, the agent's order, the orders on each district against the committed workflows).
