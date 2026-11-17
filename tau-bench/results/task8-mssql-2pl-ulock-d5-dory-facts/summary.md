| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.63 | 0.049 | 20.14 | 20.32 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 63.32 | 0.379 | 20.21 | 22.75 | 4 | 28.25 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1 / 1 | 74.64 | 0.643 | 20.31 | 29.82 | 4 | 30.58 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 66.91 | 0.717 | 20.3 | 25.86 | 4 | 29.88 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 65.26 | 0.735 | 20.25 | 24.42 | 4 | 31.17 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0 | 5.0 | 1 / 1 | 67.5 | 1.333 | 20.26 | 25.93 | 4 | 22.06 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 75.06 | 1.199 | 20.29 | 27.44 | 4 | 26.68 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 67.44 | 1.335 | 20.34 | 26.02 | 4 | 27.34 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 69.73 | 1.291 | 20.37 | 28.06 | 4 | 34.76 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 88.68 | 1.015 | 20.36 | 47.34 | 4 | 60.73 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:1 | 5.0 | 1 / 1 | 72.03 | 1.25 | 20.34 | 30.4 | 4 | 40.23 | 0 | 0 | 1.0 | 0 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 74.39 | 1.291 | 20.26 | 33.4 | 4 | 49.84 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 2.42 | 0 | 0 | 0.79 | 1.42 | 1.58 | 4 |
| dory-facts | 16 | hotspot:0 | 5.0 | 2.67 | 0.33 | 0.33 | 0.04 | 1.33 | 0.06 | 4 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 2.5 | 0.02 | 0.02 | 0.98 | 1.48 | 1.92 | 4 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 2.75 | 0 | 0 | 1.17 | 1.75 | 2.33 | 4 |
| dory-facts | 30 | hotspot:0 | 5.0 | 1.71 | 0.01 | 0.01 | 0.12 | 0.7 | 0.24 | 4 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | 2.2 | 0.03 | 0.03 | 0.33 | 1.17 | 0.66 | 4 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | 2.28 | 0 | 0 | 0.67 | 1.28 | 1.32 | 4 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | 3.07 | 0 | 0 | 1.26 | 2.07 | 2.51 | 4 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | 5.66 | 0.03 | 0.01 | 2.72 | 4.62 | 5 | 4 |
| dory-facts | 30 | hotspot:1 | 5.0 | 3.51 | 0 | 0 | 1.98 | 2.51 | 3.88 | 4 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | 4.47 | 0 | 0 | 2.55 | 3.47 | 4.79 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
