# TPC-C agent on Dory: contention experiment

Started 2026-10-27 16:03:19 UTC, commit 962e895 with uncommitted changes. PostgreSQL, SERIALIZABLE; scripted model, 10 s per call; 4 background workflows plus the agent; reasoning 10 s per stage; seed 0; arrival jitter 0-0.05 s; at most 8 attempts; deadline 1800 s. Settings and metrics follow branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z.

| Task type | Submitted | Committed | Giveups | E2E mean / min / max (s) | Whole-experiment goodput (tasks/s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 | 1 | 0 | 52.067 / 52.067 / 52.067 | 0.019202 (window 52.079 s) | 0.019202 (window 52.079 s) |
| NewOrder on (W1, D1) | 2 | 2 | 0 | 21.660 / 21.105 / 22.215 | 0.038403 (window 52.079 s) | 0.089859 (window 22.257 s) |
| Stock in W2/W3 | 2 | 2 | 0 | 21.123 / 21.118 / 21.129 | 0.038403 (window 52.079 s) | 0.094627 (window 21.136 s) |

| Task type | Validations total / per task | Conflict aborts | All V aborts | Repairs | Aborted V time per task (s) | New model calls per task |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0 | 0.000000 | 5.000 |
| NewOrder on (W1, D1) | 4 / 2.000 | 1/4 (25.00%) | 2/4 (50.00%) | 1 | 0.278872 | 2.000 |
| Stock in W2/W3 | 2 / 1.000 | 0/2 (0.00%) | 0/2 (0.00%) | 0 | 0.000000 | 2.000 |

| Workflow | Outcome | E2E (s) | Validations | Conflicts | Deviations | Repairs | Model calls |
| --- | --- | --- | --- | --- | --- | --- | --- |
| neworder-0-1677ca32 | committed | 22.215 | 3 | 1 | 1 | 1 | 2 |
| stock-1-1677ca32 | committed | 21.129 | 1 | 0 | 0 | 0 | 2 |
| neworder-2-1677ca32 | committed | 21.105 | 1 | 0 | 0 | 0 | 2 |
| stock-3-1677ca32 | committed | 21.118 | 1 | 0 | 0 | 0 | 2 |
| agent-1677ca32 | committed | 52.067 | 1 | 0 | 0 | 0 | 5 |

Checks: all passed (TPC-C conditions 2-4, stock counters, the agent's order, the orders on each district against the committed workflows).
