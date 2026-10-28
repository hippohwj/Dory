# Dory TPC-C agent: test results

- Started 2026-10-27 12:39:20 UTC, commit fd5d43e with uncommitted changes
- Runs per cell: 5; scripted model, latency 3-5 s; writers' seed 100
- W1: NewOrder/s on (W1, D1), the agent's district. W2+W3: NewOrder/s on (W2, D1) and (W3, D1), each ordering an item whose stock the agent checks there.
- Each column: median (min-max) over the cell's runs. Passed: the workflow committed and the checks of the database found no problem.

| W1 | W2+W3 | passed | model calls | repairs | validates | V conflicts | seconds | W1 commits | W2+W3 commits |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 0 | 5/5 | 5 | 0 | 1 | 0 | 22.0 (20.3-23.6) | 0 | 0 |
| 0 | 0.2 | 5/5 | 5 (5-7) | 0 (0-1) | 1 (1-2) | 0 | 22.3 (21.5-31.5) | 0 | 3 (0-8) |
| 0 | 0.5 | 5/5 | 7 (5-15) | 2 (0-6) | 3 (1-7) | 0 | 33.9 (24.0-65.6) | 0 | 14 (8-40) |
| 0.5 | 0 | 5/5 | 5 | 1 (0-2) | 2 (1-4) | 0 (0-1) | 21.6 (19.7-23.3) | 8 (4-11) | 0 |
| 0.5 | 0.2 | 5/5 | 5 (5-7) | 1 (0-2) | 2 (1-4) | 0 (0-1) | 24.3 (20.7-31.8) | 10 (3-13) | 3 (0-8) |
| 0.5 | 0.5 | 5/5 | 11 (5-15) | 5 (1-9) | 7 (2-13) | 1 (0-3) | 50.4 (22.2-65.7) | 18 (9-32) | 24 (8-40) |
| 2 | 0 | 5/5 | 6 (5-7) | 6 (2-9) | 11 (3-14) | 2 (0-5) | 33.0 (25.0-41.0) | 37 (29-59) | 0 |
| 2 | 0.2 | 5/5 | 5 (5-8) | 4 (1-7) | 11 (2-15) | 5 (0-7) | 28.7 (23.1-45.9) | 40 (28-59) | 6 (0-9) |
| 2 | 0.5 | 5/5 | 13 (7-19) | 7 (3-13) | 14 (5-20) | 6 (1-10) | 61.8 (34.1-96.3) | 81 (37-121) | 23 (8-58) |

## Runs that did not pass

None.
