# TPC-C agent on Dory: contention experiment

Started 2026-10-27 16:21:16 UTC, commit 962e895 with uncommitted changes. PostgreSQL, SERIALIZABLE; scripted model, 10 s per call; 64 background workflows plus the agent; reasoning 10 s per stage; seed 2; arrival jitter 0-0.05 s; at most 8 attempts; deadline 1800 s. Settings and metrics follow branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z.

| Task type | Submitted | Committed | Giveups | E2E mean / min / max (s) | Whole-experiment goodput (tasks/s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 | 1 | 0 | 91.826 / 91.826 / 91.826 | 0.006628 (window 150.866 s) | 0.010886 (window 91.862 s) |
| NewOrder on (W1, D1) | 32 | 32 | 0 | 83.046 / 23.358 / 150.859 | 0.212109 (window 150.866 s) | 0.212109 (window 150.866 s) |
| Stock in W2/W3 | 32 | 32 | 0 | 44.920 / 23.346 / 69.562 | 0.212109 (window 150.866 s) | 0.459931 (window 69.576 s) |

| Task type | Validations total / per task | Conflict aborts | All V aborts | Repairs | Aborted V time per task (s) | New model calls per task |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 4 / 4.000 | 0/4 (0.00%) | 3/4 (75.00%) | 3 | 2.648657 | 8.000 |
| NewOrder on (W1, D1) | 1011 / 31.594 | 648/1011 (64.09%) | 979/1011 (96.83%) | 331 | 22.594727 | 2.000 |
| Stock in W2/W3 | 572 / 17.875 | 398/572 (69.58%) | 540/572 (94.41%) | 142 | 9.735654 | 2.000 |

| Workflow | Outcome | E2E (s) | Validations | Conflicts | Deviations | Repairs | Model calls |
| --- | --- | --- | --- | --- | --- | --- | --- |
| neworder-0-4d87bac2 | committed | 64.884 | 28 | 22 | 5 | 5 | 2 |
| stock-1-4d87bac2 | committed | 30.537 | 6 | 3 | 2 | 2 | 2 |
| neworder-2-4d87bac2 | committed | 35.060 | 7 | 0 | 6 | 6 | 2 |
| stock-3-4d87bac2 | committed | 23.554 | 1 | 0 | 0 | 0 | 2 |
| neworder-4-4d87bac2 | committed | 38.507 | 12 | 7 | 4 | 4 | 2 |
| stock-5-4d87bac2 | committed | 60.893 | 30 | 22 | 7 | 7 | 2 |
| neworder-6-4d87bac2 | committed | 97.471 | 38 | 25 | 12 | 12 | 2 |
| stock-7-4d87bac2 | committed | 38.100 | 13 | 10 | 2 | 2 | 2 |
| neworder-8-4d87bac2 | committed | 41.566 | 13 | 3 | 9 | 9 | 2 |
| stock-9-4d87bac2 | committed | 23.346 | 1 | 0 | 0 | 0 | 2 |
| neworder-10-4d87bac2 | committed | 76.966 | 32 | 23 | 8 | 8 | 2 |
| stock-11-4d87bac2 | committed | 51.283 | 23 | 16 | 6 | 6 | 2 |
| neworder-12-4d87bac2 | committed | 138.897 | 54 | 37 | 16 | 16 | 2 |
| stock-13-4d87bac2 | committed | 63.763 | 32 | 23 | 8 | 8 | 2 |
| neworder-14-4d87bac2 | committed | 68.985 | 29 | 25 | 3 | 3 | 2 |
| stock-15-4d87bac2 | committed | 67.439 | 34 | 24 | 9 | 9 | 2 |
| neworder-16-4d87bac2 | committed | 146.808 | 58 | 35 | 22 | 22 | 2 |
| stock-17-4d87bac2 | committed | 37.779 | 13 | 8 | 4 | 4 | 2 |
| neworder-18-4d87bac2 | committed | 28.616 | 3 | 1 | 1 | 1 | 2 |
| stock-19-4d87bac2 | committed | 45.098 | 18 | 14 | 3 | 3 | 2 |
| neworder-20-4d87bac2 | committed | 52.037 | 22 | 17 | 4 | 4 | 2 |
| stock-21-4d87bac2 | committed | 31.670 | 7 | 4 | 2 | 2 | 2 |
| neworder-22-4d87bac2 | committed | 46.605 | 15 | 3 | 11 | 11 | 2 |
| stock-23-4d87bac2 | committed | 63.120 | 31 | 19 | 11 | 11 | 2 |
| neworder-24-4d87bac2 | committed | 60.572 | 24 | 11 | 12 | 12 | 2 |
| stock-25-4d87bac2 | committed | 29.091 | 4 | 2 | 1 | 1 | 2 |
| neworder-26-4d87bac2 | committed | 150.859 | 62 | 40 | 21 | 21 | 2 |
| stock-27-4d87bac2 | committed | 50.259 | 22 | 16 | 5 | 5 | 2 |
| neworder-28-4d87bac2 | committed | 109.259 | 42 | 27 | 14 | 14 | 2 |
| stock-29-4d87bac2 | committed | 45.814 | 20 | 13 | 6 | 6 | 2 |
| neworder-30-4d87bac2 | committed | 23.358 | 1 | 0 | 0 | 0 | 2 |
| stock-31-4d87bac2 | committed | 31.197 | 7 | 4 | 2 | 2 | 2 |
| neworder-32-4d87bac2 | committed | 84.025 | 34 | 17 | 16 | 16 | 2 |
| stock-33-4d87bac2 | committed | 43.734 | 18 | 14 | 3 | 3 | 2 |
| neworder-34-4d87bac2 | committed | 103.548 | 40 | 32 | 7 | 7 | 2 |
| stock-35-4d87bac2 | committed | 49.318 | 21 | 15 | 5 | 5 | 2 |
| neworder-36-4d87bac2 | committed | 114.776 | 44 | 25 | 18 | 18 | 2 |
| stock-37-4d87bac2 | committed | 69.562 | 36 | 25 | 10 | 10 | 2 |
| neworder-38-4d87bac2 | committed | 134.566 | 52 | 36 | 15 | 15 | 2 |
| stock-39-4d87bac2 | committed | 40.633 | 15 | 10 | 4 | 4 | 2 |
| neworder-40-4d87bac2 | committed | 35.652 | 11 | 8 | 2 | 2 | 2 |
| stock-41-4d87bac2 | committed | 33.170 | 10 | 7 | 2 | 2 | 2 |
| neworder-42-4d87bac2 | committed | 129.982 | 50 | 32 | 17 | 17 | 2 |
| stock-43-4d87bac2 | committed | 41.282 | 16 | 12 | 3 | 3 | 2 |
| neworder-44-4d87bac2 | committed | 54.756 | 20 | 5 | 14 | 14 | 2 |
| stock-45-4d87bac2 | committed | 39.098 | 14 | 10 | 3 | 3 | 2 |
| neworder-46-4d87bac2 | committed | 98.109 | 40 | 24 | 15 | 15 | 2 |
| stock-47-4d87bac2 | committed | 59.062 | 28 | 20 | 7 | 7 | 2 |
| neworder-48-4d87bac2 | committed | 125.183 | 48 | 34 | 13 | 13 | 2 |
| stock-49-4d87bac2 | committed | 56.429 | 27 | 21 | 5 | 5 | 2 |
| neworder-50-4d87bac2 | committed | 30.884 | 4 | 0 | 3 | 3 | 2 |
| stock-51-4d87bac2 | committed | 57.055 | 27 | 19 | 7 | 7 | 2 |
| neworder-52-4d87bac2 | committed | 66.136 | 28 | 12 | 15 | 15 | 2 |
| stock-53-4d87bac2 | committed | 42.396 | 17 | 12 | 4 | 4 | 2 |
| neworder-54-4d87bac2 | committed | 74.908 | 31 | 26 | 4 | 4 | 2 |
| stock-55-4d87bac2 | committed | 53.402 | 24 | 16 | 7 | 7 | 2 |
| neworder-56-4d87bac2 | committed | 142.963 | 56 | 38 | 17 | 17 | 2 |
| stock-57-4d87bac2 | committed | 49.931 | 23 | 16 | 6 | 6 | 2 |
| neworder-58-4d87bac2 | committed | 120.100 | 46 | 32 | 13 | 13 | 2 |
| stock-59-4d87bac2 | committed | 32.552 | 9 | 5 | 3 | 3 | 2 |
| neworder-60-4d87bac2 | committed | 70.404 | 31 | 24 | 6 | 6 | 2 |
| stock-61-4d87bac2 | committed | 47.255 | 21 | 16 | 4 | 4 | 2 |
| neworder-62-4d87bac2 | committed | 91.015 | 36 | 27 | 8 | 8 | 2 |
| stock-63-4d87bac2 | committed | 29.624 | 4 | 2 | 1 | 1 | 2 |
| agent-4d87bac2 | committed | 91.826 | 4 | 0 | 3 | 3 | 8 |

Checks: all passed (TPC-C conditions 2-4, stock counters, the agent's order, the orders on each district against the committed workflows).
