# TPC-C agent on Dory: contention experiment

Started 2026-10-27 16:10:07 UTC, commit 962e895 with uncommitted changes. PostgreSQL, SERIALIZABLE; scripted model, 10 s per call; 16 background workflows plus the agent; reasoning 10 s per stage; seed 1; arrival jitter 0-0.05 s; at most 8 attempts; deadline 1800 s. Settings and metrics follow branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z.

| Task type | Submitted | Committed | Giveups | E2E mean / min / max (s) | Whole-experiment goodput (tasks/s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 | 1 | 0 | 52.044 / 52.044 / 52.044 | 0.019208 (window 52.062 s) | 0.019208 (window 52.062 s) |
| NewOrder on (W1, D1) | 8 | 8 | 0 | 30.045 / 22.026 / 36.697 | 0.153663 (window 52.062 s) | 0.217873 (window 36.719 s) |
| Stock in W2/W3 | 8 | 8 | 0 | 23.287 / 21.364 / 25.108 | 0.153663 (window 52.062 s) | 0.318081 (window 25.151 s) |

| Task type | Validations total / per task | Conflict aborts | All V aborts | Repairs | Aborted V time per task (s) | New model calls per task |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0 | 0.000000 | 5.000 |
| NewOrder on (W1, D1) | 64 / 8.000 | 28/64 (43.75%) | 56/64 (87.50%) | 28 | 4.158164 | 2.000 |
| Stock in W2/W3 | 32 / 4.000 | 12/32 (37.50%) | 24/32 (75.00%) | 12 | 1.094193 | 2.000 |

| Workflow | Outcome | E2E (s) | Validations | Conflicts | Deviations | Repairs | Model calls |
| --- | --- | --- | --- | --- | --- | --- | --- |
| neworder-0-3a78fa40 | committed | 27.283 | 5 | 2 | 2 | 2 | 2 |
| stock-1-3a78fa40 | committed | 21.364 | 1 | 0 | 0 | 0 | 2 |
| neworder-2-3a78fa40 | committed | 31.609 | 9 | 4 | 4 | 4 | 2 |
| stock-3-3a78fa40 | committed | 22.717 | 3 | 1 | 1 | 1 | 2 |
| neworder-4-3a78fa40 | committed | 36.697 | 15 | 7 | 7 | 7 | 2 |
| stock-5-3a78fa40 | committed | 23.863 | 5 | 2 | 2 | 2 | 2 |
| neworder-6-3a78fa40 | committed | 24.752 | 3 | 1 | 1 | 1 | 2 |
| stock-7-3a78fa40 | committed | 25.108 | 7 | 3 | 3 | 3 | 2 |
| neworder-8-3a78fa40 | committed | 33.413 | 11 | 5 | 5 | 5 | 2 |
| stock-9-3a78fa40 | committed | 25.094 | 7 | 3 | 3 | 3 | 2 |
| neworder-10-3a78fa40 | committed | 29.556 | 7 | 3 | 3 | 3 | 2 |
| stock-11-3a78fa40 | committed | 24.053 | 5 | 2 | 2 | 2 | 2 |
| neworder-12-3a78fa40 | committed | 22.026 | 1 | 0 | 0 | 0 | 2 |
| stock-13-3a78fa40 | committed | 22.712 | 3 | 1 | 1 | 1 | 2 |
| neworder-14-3a78fa40 | committed | 35.024 | 13 | 6 | 6 | 6 | 2 |
| stock-15-3a78fa40 | committed | 21.384 | 1 | 0 | 0 | 0 | 2 |
| agent-3a78fa40 | committed | 52.044 | 1 | 0 | 0 | 0 | 5 |

Checks: all passed (TPC-C conditions 2-4, stock counters, the agent's order, the orders on each district against the committed workflows).
