# TPC-C agent on Dory: contention experiment

Started 2026-10-27 16:16:03 UTC, commit 962e895 with uncommitted changes. PostgreSQL, SERIALIZABLE; scripted model, 10 s per call; 64 background workflows plus the agent; reasoning 10 s per stage; seed 0; arrival jitter 0-0.05 s; at most 8 attempts; deadline 1800 s. Settings and metrics follow branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z.

| Task type | Submitted | Committed | Giveups | E2E mean / min / max (s) | Whole-experiment goodput (tasks/s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 | 1 | 0 | 98.615 / 98.615 / 98.615 | 0.006690 (window 149.486 s) | 0.010138 (window 98.639 s) |
| NewOrder on (W1, D1) | 32 | 32 | 0 | 84.787 / 23.535 / 149.440 | 0.214066 (window 149.486 s) | 0.214066 (window 149.486 s) |
| Stock in W2/W3 | 32 | 32 | 0 | 48.528 / 23.284 / 70.387 | 0.214066 (window 149.486 s) | 0.454506 (window 70.406 s) |

| Task type | Validations total / per task | Conflict aborts | All V aborts | Repairs | Aborted V time per task (s) | New model calls per task |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 6 / 6.000 | 1/6 (16.67%) | 5/6 (83.33%) | 4 | 2.066644 | 9.000 |
| NewOrder on (W1, D1) | 957 / 29.906 | 551/957 (57.58%) | 925/957 (96.66%) | 374 | 24.499761 | 2.000 |
| Stock in W2/W3 | 523 / 16.344 | 316/523 (60.42%) | 491/523 (93.88%) | 175 | 11.900431 | 2.000 |

| Workflow | Outcome | E2E (s) | Validations | Conflicts | Deviations | Repairs | Model calls |
| --- | --- | --- | --- | --- | --- | --- | --- |
| neworder-0-d59f8122 | committed | 108.638 | 39 | 24 | 14 | 14 | 2 |
| stock-1-d59f8122 | committed | 56.951 | 21 | 13 | 7 | 7 | 2 |
| neworder-2-d59f8122 | committed | 85.548 | 33 | 18 | 14 | 14 | 2 |
| stock-3-d59f8122 | committed | 43.219 | 13 | 7 | 5 | 5 | 2 |
| neworder-4-d59f8122 | committed | 47.102 | 13 | 7 | 5 | 5 | 2 |
| stock-5-d59f8122 | committed | 58.221 | 23 | 15 | 7 | 7 | 2 |
| neworder-6-d59f8122 | committed | 76.986 | 28 | 19 | 8 | 8 | 2 |
| stock-7-d59f8122 | committed | 52.441 | 18 | 12 | 5 | 5 | 2 |
| neworder-8-d59f8122 | committed | 78.444 | 29 | 16 | 12 | 12 | 2 |
| stock-9-d59f8122 | committed | 48.332 | 16 | 10 | 5 | 5 | 2 |
| neworder-10-d59f8122 | committed | 42.509 | 10 | 6 | 3 | 3 | 2 |
| stock-11-d59f8122 | committed | 63.859 | 28 | 16 | 11 | 11 | 2 |
| neworder-12-d59f8122 | committed | 43.530 | 11 | 3 | 7 | 7 | 2 |
| stock-13-d59f8122 | committed | 67.923 | 29 | 19 | 9 | 9 | 2 |
| neworder-14-d59f8122 | committed | 129.075 | 48 | 29 | 18 | 18 | 2 |
| stock-15-d59f8122 | committed | 60.031 | 25 | 16 | 8 | 8 | 2 |
| neworder-16-d59f8122 | committed | 68.547 | 26 | 20 | 5 | 5 | 2 |
| stock-17-d59f8122 | committed | 46.049 | 14 | 9 | 4 | 4 | 2 |
| neworder-18-d59f8122 | committed | 30.174 | 3 | 1 | 1 | 1 | 2 |
| stock-19-d59f8122 | committed | 35.903 | 8 | 5 | 2 | 2 | 2 |
| neworder-20-d59f8122 | committed | 102.992 | 37 | 20 | 16 | 16 | 2 |
| stock-21-d59f8122 | committed | 64.539 | 27 | 17 | 9 | 9 | 2 |
| neworder-22-d59f8122 | committed | 62.295 | 22 | 11 | 10 | 10 | 2 |
| stock-23-d59f8122 | committed | 48.001 | 16 | 10 | 5 | 5 | 2 |
| neworder-24-d59f8122 | committed | 97.112 | 35 | 24 | 10 | 10 | 2 |
| stock-25-d59f8122 | committed | 70.387 | 32 | 20 | 11 | 11 | 2 |
| neworder-26-d59f8122 | committed | 53.945 | 17 | 8 | 8 | 8 | 2 |
| stock-27-d59f8122 | committed | 40.746 | 10 | 6 | 3 | 3 | 2 |
| neworder-28-d59f8122 | committed | 119.269 | 44 | 27 | 16 | 16 | 2 |
| stock-29-d59f8122 | committed | 60.925 | 24 | 15 | 8 | 8 | 2 |
| neworder-30-d59f8122 | committed | 124.224 | 46 | 25 | 20 | 20 | 2 |
| stock-31-d59f8122 | committed | 51.834 | 18 | 11 | 6 | 6 | 2 |
| neworder-32-d59f8122 | committed | 137.836 | 52 | 31 | 20 | 20 | 2 |
| stock-33-d59f8122 | committed | 47.405 | 15 | 10 | 4 | 4 | 2 |
| neworder-34-d59f8122 | committed | 145.631 | 56 | 34 | 21 | 21 | 2 |
| stock-35-d59f8122 | committed | 31.746 | 4 | 1 | 2 | 2 | 2 |
| neworder-36-d59f8122 | committed | 23.535 | 1 | 0 | 0 | 0 | 2 |
| stock-37-d59f8122 | committed | 32.372 | 5 | 3 | 1 | 1 | 2 |
| neworder-38-d59f8122 | committed | 58.512 | 20 | 13 | 6 | 6 | 2 |
| stock-39-d59f8122 | committed | 23.534 | 1 | 0 | 0 | 0 | 2 |
| neworder-40-d59f8122 | committed | 82.980 | 30 | 19 | 10 | 10 | 2 |
| stock-41-d59f8122 | committed | 36.213 | 8 | 3 | 4 | 4 | 2 |
| neworder-42-d59f8122 | committed | 34.343 | 5 | 2 | 2 | 2 | 2 |
| stock-43-d59f8122 | committed | 42.219 | 12 | 6 | 5 | 5 | 2 |
| neworder-44-d59f8122 | committed | 84.587 | 31 | 16 | 14 | 14 | 2 |
| stock-45-d59f8122 | committed | 59.141 | 24 | 15 | 8 | 8 | 2 |
| neworder-46-d59f8122 | committed | 48.635 | 14 | 3 | 10 | 10 | 2 |
| stock-47-d59f8122 | committed | 61.611 | 27 | 16 | 10 | 10 | 2 |
| neworder-48-d59f8122 | committed | 71.598 | 27 | 12 | 14 | 14 | 2 |
| stock-49-d59f8122 | committed | 23.284 | 1 | 0 | 0 | 0 | 2 |
| neworder-50-d59f8122 | committed | 141.882 | 54 | 28 | 25 | 25 | 2 |
| stock-51-d59f8122 | committed | 27.880 | 3 | 1 | 1 | 1 | 2 |
| neworder-52-d59f8122 | committed | 90.913 | 33 | 20 | 12 | 12 | 2 |
| stock-53-d59f8122 | committed | 41.553 | 10 | 5 | 4 | 4 | 2 |
| neworder-54-d59f8122 | committed | 133.578 | 50 | 31 | 18 | 18 | 2 |
| stock-55-d59f8122 | committed | 66.183 | 29 | 18 | 10 | 10 | 2 |
| neworder-56-d59f8122 | committed | 67.334 | 25 | 13 | 11 | 11 | 2 |
| stock-57-d59f8122 | committed | 53.067 | 19 | 11 | 7 | 7 | 2 |
| neworder-58-d59f8122 | committed | 114.051 | 41 | 23 | 17 | 17 | 2 |
| stock-59-d59f8122 | committed | 56.005 | 21 | 14 | 6 | 6 | 2 |
| neworder-60-d59f8122 | committed | 57.935 | 19 | 11 | 7 | 7 | 2 |
| stock-61-d59f8122 | committed | 27.642 | 2 | 0 | 1 | 1 | 2 |
| neworder-62-d59f8122 | committed | 149.440 | 58 | 37 | 20 | 20 | 2 |
| stock-63-d59f8122 | committed | 53.667 | 20 | 12 | 7 | 7 | 2 |
| agent-d59f8122 | committed | 98.615 | 6 | 1 | 4 | 4 | 9 |

Checks: all passed (TPC-C conditions 2-4, stock counters, the agent's order, the orders on each district against the committed workflows).
