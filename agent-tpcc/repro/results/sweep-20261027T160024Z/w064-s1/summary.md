# TPC-C agent on Dory: contention experiment

Started 2026-10-27 16:18:39 UTC, commit 962e895 with uncommitted changes. PostgreSQL, SERIALIZABLE; scripted model, 10 s per call; 64 background workflows plus the agent; reasoning 10 s per stage; seed 1; arrival jitter 0-0.05 s; at most 8 attempts; deadline 1800 s. Settings and metrics follow branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z.

| Task type | Submitted | Committed | Giveups | E2E mean / min / max (s) | Whole-experiment goodput (tasks/s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 1 | 1 | 0 | 104.780 / 104.780 / 104.780 | 0.006585 (window 151.849 s) | 0.009543 (window 104.793 s) |
| NewOrder on (W1, D1) | 32 | 32 | 0 | 88.567 / 23.287 / 151.843 | 0.210735 (window 151.849 s) | 0.210735 (window 151.849 s) |
| Stock in W2/W3 | 32 | 32 | 0 | 54.143 / 23.296 / 80.412 | 0.210735 (window 151.849 s) | 0.397818 (window 80.439 s) |

| Task type | Validations total / per task | Conflict aborts | All V aborts | Repairs | Aborted V time per task (s) | New model calls per task |
| --- | --- | --- | --- | --- | --- | --- |
| Agent | 5 / 5.000 | 0/5 (0.00%) | 4/5 (80.00%) | 4 | 2.756007 | 9.000 |
| NewOrder on (W1, D1) | 741 / 23.156 | 331/741 (44.67%) | 709/741 (95.68%) | 378 | 27.690890 | 2.000 |
| Stock in W2/W3 | 524 / 16.375 | 260/524 (49.62%) | 492/524 (93.89%) | 232 | 14.536290 | 2.000 |

| Workflow | Outcome | E2E (s) | Validations | Conflicts | Deviations | Repairs | Model calls |
| --- | --- | --- | --- | --- | --- | --- | --- |
| neworder-0-b4e3dcbc | committed | 98.512 | 27 | 11 | 15 | 15 | 2 |
| stock-1-b4e3dcbc | committed | 52.429 | 13 | 6 | 6 | 6 | 2 |
| neworder-2-b4e3dcbc | committed | 84.969 | 22 | 8 | 13 | 13 | 2 |
| stock-3-b4e3dcbc | committed | 32.955 | 6 | 3 | 2 | 2 | 2 |
| neworder-4-b4e3dcbc | committed | 148.400 | 48 | 24 | 23 | 23 | 2 |
| stock-5-b4e3dcbc | committed | 28.383 | 3 | 1 | 1 | 1 | 2 |
| neworder-6-b4e3dcbc | committed | 129.157 | 38 | 19 | 18 | 18 | 2 |
| stock-7-b4e3dcbc | committed | 39.262 | 9 | 4 | 4 | 4 | 2 |
| neworder-8-b4e3dcbc | committed | 141.428 | 44 | 19 | 24 | 24 | 2 |
| stock-9-b4e3dcbc | committed | 43.508 | 9 | 4 | 4 | 4 | 2 |
| neworder-10-b4e3dcbc | committed | 36.747 | 4 | 0 | 3 | 3 | 2 |
| stock-11-b4e3dcbc | committed | 74.127 | 30 | 16 | 13 | 13 | 2 |
| neworder-12-b4e3dcbc | committed | 145.057 | 46 | 20 | 25 | 25 | 2 |
| stock-13-b4e3dcbc | committed | 33.392 | 5 | 2 | 2 | 2 | 2 |
| neworder-14-b4e3dcbc | committed | 97.898 | 25 | 12 | 12 | 12 | 2 |
| stock-15-b4e3dcbc | committed | 62.971 | 22 | 11 | 10 | 10 | 2 |
| neworder-16-b4e3dcbc | committed | 45.020 | 8 | 2 | 5 | 5 | 2 |
| stock-17-b4e3dcbc | committed | 56.194 | 15 | 7 | 7 | 7 | 2 |
| neworder-18-b4e3dcbc | committed | 92.396 | 24 | 12 | 11 | 11 | 2 |
| stock-19-b4e3dcbc | committed | 28.692 | 3 | 1 | 1 | 1 | 2 |
| neworder-20-b4e3dcbc | committed | 151.843 | 50 | 22 | 27 | 27 | 2 |
| stock-21-b4e3dcbc | committed | 80.412 | 32 | 17 | 14 | 14 | 2 |
| neworder-22-b4e3dcbc | committed | 133.468 | 40 | 19 | 20 | 20 | 2 |
| stock-23-b4e3dcbc | committed | 69.046 | 26 | 14 | 11 | 11 | 2 |
| neworder-24-b4e3dcbc | committed | 67.037 | 14 | 5 | 8 | 8 | 2 |
| stock-25-b4e3dcbc | committed | 77.955 | 30 | 15 | 14 | 14 | 2 |
| neworder-26-b4e3dcbc | committed | 137.606 | 42 | 21 | 20 | 20 | 2 |
| stock-27-b4e3dcbc | committed | 59.614 | 20 | 11 | 8 | 8 | 2 |
| neworder-28-b4e3dcbc | committed | 59.650 | 12 | 6 | 5 | 5 | 2 |
| stock-29-b4e3dcbc | committed | 66.933 | 21 | 10 | 10 | 10 | 2 |
| neworder-30-b4e3dcbc | committed | 83.828 | 20 | 7 | 12 | 12 | 2 |
| stock-31-b4e3dcbc | committed | 36.996 | 8 | 4 | 3 | 3 | 2 |
| neworder-32-b4e3dcbc | committed | 52.632 | 10 | 2 | 7 | 7 | 2 |
| stock-33-b4e3dcbc | committed | 70.014 | 23 | 11 | 11 | 11 | 2 |
| neworder-34-b4e3dcbc | committed | 114.669 | 31 | 17 | 13 | 13 | 2 |
| stock-35-b4e3dcbc | committed | 66.033 | 24 | 14 | 9 | 9 | 2 |
| neworder-36-b4e3dcbc | committed | 124.557 | 36 | 17 | 18 | 18 | 2 |
| stock-37-b4e3dcbc | committed | 23.307 | 1 | 0 | 0 | 0 | 2 |
| neworder-38-b4e3dcbc | committed | 68.723 | 15 | 4 | 10 | 10 | 2 |
| stock-39-b4e3dcbc | committed | 52.190 | 15 | 8 | 6 | 6 | 2 |
| neworder-40-b4e3dcbc | committed | 38.968 | 6 | 3 | 2 | 2 | 2 |
| stock-41-b4e3dcbc | committed | 75.513 | 27 | 13 | 13 | 13 | 2 |
| neworder-42-b4e3dcbc | committed | 42.336 | 7 | 3 | 3 | 3 | 2 |
| stock-43-b4e3dcbc | committed | 48.091 | 13 | 7 | 5 | 5 | 2 |
| neworder-44-b4e3dcbc | committed | 50.182 | 9 | 1 | 7 | 7 | 2 |
| stock-45-b4e3dcbc | committed | 72.853 | 25 | 12 | 12 | 12 | 2 |
| neworder-46-b4e3dcbc | committed | 119.739 | 34 | 16 | 17 | 17 | 2 |
| stock-47-b4e3dcbc | committed | 71.732 | 28 | 14 | 13 | 13 | 2 |
| neworder-48-b4e3dcbc | committed | 76.990 | 18 | 6 | 11 | 11 | 2 |
| stock-49-b4e3dcbc | committed | 48.045 | 11 | 5 | 5 | 5 | 2 |
| neworder-50-b4e3dcbc | committed | 31.175 | 3 | 1 | 1 | 1 | 2 |
| stock-51-b4e3dcbc | committed | 76.682 | 32 | 16 | 15 | 15 | 2 |
| neworder-52-b4e3dcbc | committed | 109.399 | 29 | 12 | 16 | 16 | 2 |
| stock-53-b4e3dcbc | committed | 63.486 | 19 | 9 | 9 | 9 | 2 |
| neworder-54-b4e3dcbc | committed | 75.823 | 17 | 9 | 7 | 7 | 2 |
| stock-55-b4e3dcbc | committed | 43.797 | 11 | 5 | 5 | 5 | 2 |
| neworder-56-b4e3dcbc | committed | 103.952 | 27 | 15 | 11 | 11 | 2 |
| stock-57-b4e3dcbc | committed | 38.628 | 7 | 3 | 3 | 3 | 2 |
| neworder-58-b4e3dcbc | committed | 91.755 | 23 | 13 | 9 | 9 | 2 |
| stock-59-b4e3dcbc | committed | 23.296 | 1 | 0 | 0 | 0 | 2 |
| neworder-60-b4e3dcbc | committed | 23.287 | 1 | 0 | 0 | 0 | 2 |
| stock-61-b4e3dcbc | committed | 59.949 | 17 | 8 | 8 | 8 | 2 |
| neworder-62-b4e3dcbc | committed | 56.950 | 11 | 5 | 5 | 5 | 2 |
| stock-63-b4e3dcbc | committed | 56.105 | 18 | 9 | 8 | 8 | 2 |
| agent-b4e3dcbc | committed | 104.780 | 5 | 0 | 4 | 4 | 9 |

Checks: all passed (TPC-C conditions 2-4, stock counters, the agent's order, the orders on each district against the committed workflows).
