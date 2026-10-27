# TPC-C agent on Dory: contention experiment

Started 2026-10-27 16:09:09 UTC, commit 962e895 with uncommitted changes. PostgreSQL, SERIALIZABLE; scripted model, 10 s per call; 16 background workflows plus the agent; reasoning 10 s per stage; seed 0; arrival jitter 0-0.05 s; at most 8 attempts; deadline 1800 s. Settings and metrics follow branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z.

| Task type | Submitted | Committed | Giveups | E2E mean / min / max (s) | Whole-experiment goodput (tasks/s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 | 1 | 0 | 52.025 / 52.025 / 52.025 | 0.019214 (window 52.046 s) | 0.019214 (window 52.046 s) |
| NewOrder on (W1, D1) | 8 | 8 | 0 | 30.036 / 22.005 / 36.696 | 0.153711 (window 52.046 s) | 0.217835 (window 36.725 s) |
| Stock in W2/W3 | 8 | 8 | 0 | 23.342 / 21.399 / 25.209 | 0.153711 (window 52.046 s) | 0.317141 (window 25.225 s) |

| Task type | Validations total / per task | Conflict aborts | All V aborts | Repairs | Aborted V time per task (s) | New model calls per task |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0 | 0.000000 | 5.000 |
| NewOrder on (W1, D1) | 64 / 8.000 | 28/64 (43.75%) | 56/64 (87.50%) | 28 | 4.156492 | 2.000 |
| Stock in W2/W3 | 32 / 4.000 | 12/32 (37.50%) | 24/32 (75.00%) | 12 | 1.112567 | 2.000 |

| Workflow | Outcome | E2E (s) | Validations | Conflicts | Deviations | Repairs | Model calls |
| --- | --- | --- | --- | --- | --- | --- | --- |
| neworder-0-6a0625b4 | committed | 31.578 | 9 | 4 | 4 | 4 | 2 |
| stock-1-6a0625b4 | committed | 22.826 | 3 | 1 | 1 | 1 | 2 |
| neworder-2-6a0625b4 | committed | 22.005 | 1 | 0 | 0 | 0 | 2 |
| stock-3-6a0625b4 | committed | 23.980 | 5 | 2 | 2 | 2 | 2 |
| neworder-4-6a0625b4 | committed | 35.052 | 13 | 6 | 6 | 6 | 2 |
| stock-5-6a0625b4 | committed | 23.946 | 5 | 2 | 2 | 2 | 2 |
| neworder-6-6a0625b4 | committed | 29.528 | 7 | 3 | 3 | 3 | 2 |
| stock-7-6a0625b4 | committed | 25.209 | 7 | 3 | 3 | 3 | 2 |
| neworder-8-6a0625b4 | committed | 33.431 | 11 | 5 | 5 | 5 | 2 |
| stock-9-6a0625b4 | committed | 25.173 | 7 | 3 | 3 | 3 | 2 |
| neworder-10-6a0625b4 | committed | 36.696 | 15 | 7 | 7 | 7 | 2 |
| stock-11-6a0625b4 | committed | 21.416 | 1 | 0 | 0 | 0 | 2 |
| neworder-12-6a0625b4 | committed | 24.718 | 3 | 1 | 1 | 1 | 2 |
| stock-13-6a0625b4 | committed | 21.399 | 1 | 0 | 0 | 0 | 2 |
| neworder-14-6a0625b4 | committed | 27.280 | 5 | 2 | 2 | 2 | 2 |
| stock-15-6a0625b4 | committed | 22.791 | 3 | 1 | 1 | 1 | 2 |
| agent-6a0625b4 | committed | 52.025 | 1 | 0 | 0 | 0 | 5 |

Checks: all passed (TPC-C conditions 2-4, stock counters, the agent's order, the orders on each district against the committed workflows).
