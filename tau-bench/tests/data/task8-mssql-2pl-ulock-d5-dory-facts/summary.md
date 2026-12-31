| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.63 | 0.049 | 20.17 | 20.29 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 62.29 | 0.385 | 20.2 | 21.86 | 4 | 28.25 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1 / 1 | 64.34 | 0.746 | 20.17 | 23.12 | 4 | 18.77 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 64.05 | 0.749 | 20.2 | 23.48 | 4 | 29.06 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 64.65 | 0.742 | 20.2 | 23.84 | 4 | 34.5 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0 | 5.0 | 1 / 1 | 65.5 | 1.374 | 20.14 | 24.92 | 4 | 20.72 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 65.13 | 1.382 | 20.26 | 24.3 | 4 | 21.72 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 67.2 | 1.339 | 20.23 | 26.09 | 4 | 29.74 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 66.8 | 1.347 | 20.26 | 25.77 | 4 | 31.68 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 71.61 | 1.257 | 20.26 | 30.47 | 4 | 42.42 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:1 | 5.0 | 1 / 1 | 72.99 | 1.233 | 20.26 | 31.99 | 4 | 46.86 | 0 | 0 | 1.0 | 0 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 70.45 | 1.363 | 20.22 | 29.43 | 4 | 42.15 | 0 | 0 | 1.0 | 0 |
| dory-facts | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 75.91 | 1.897 | 20.24 | 32.49 | 4 | 38.21 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 2.33 | 0 | 0 | 1.33 | 1.33 | 2.67 | 4 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1.4 | 0 | 0 | 0.04 | 0.4 | 0.08 | 4 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 2.44 | 0.02 | 0 | 1.29 | 1.42 | 2.58 | 4 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 2.94 | 0 | 0 | 1.88 | 1.94 | 3.71 | 4 |
| dory-facts | 30 | hotspot:0 | 5.0 | 1.58 | 0 | 0 | 0.12 | 0.58 | 0.24 | 4 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | 1.67 | 0 | 0 | 0.32 | 0.67 | 0.64 | 4 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | 2.49 | 0 | 0 | 1.1 | 1.49 | 2.2 | 4 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | 2.7 | 0 | 0 | 1.36 | 1.7 | 2.71 | 4 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | 3.78 | 0 | 0 | 2.47 | 2.78 | 4.92 | 4 |
| dory-facts | 30 | hotspot:1 | 5.0 | 4.11 | 0 | 0 | 3.01 | 3.11 | 5.91 | 4 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | 3.74 | 0 | 0 | 2.51 | 2.74 | 5.01 | 4 |
| dory-facts | 48 | hotspot:0.9 | 5.0 | 3.31 | 0 | 0 | 1.96 | 2.31 | 3.87 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
