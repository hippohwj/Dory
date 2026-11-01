| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 1 | hotspot:0.9 | 1.0 | 1 / 1 | 16.12 | 0.248 | 4.03 | 4.04 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| dory | 1 | hotspot:0.9 | 1.0 | 1 / 1 | 16.51 | 0.242 | 4.12 | 4.14 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| dory-facts | 1 | hotspot:0.9 | 1.0 | 1 / 1 | 16.51 | 0.242 | 4.12 | 4.14 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| long-ssi | 10 | hotspot:0.9 | 1.0 | 1 / 1 | 148.47 | 0.269 | 8.1 | 104.81 | 16.52 | 20.7 | 167 | 0 | 1.0 | 0 |
| dory | 10 | hotspot:0.9 | 1.0 | 1 / 1 | 83.2 | 0.481 | 20.89 | 25.93 | 16.85 | 78.95 | 0 | 0 | 1.0 | 0 |
| dory-facts | 10 | hotspot:0.9 | 1.0 | 1 / 1 | 22.74 | 1.759 | 4.23 | 8.51 | 4 | 33.15 | 0 | 0 | 1.0 | 0 |
| long-ssi | 20 | hotspot:0.9 | 1.0 | 1 / 1 | 339.41 | 0.236 | 4.06 | 244.07 | 27.81 | 35.75 | 635 | 0 | 1.0 | 0 |
| dory | 20 | hotspot:0.9 | 1.0 | 1 / 1 | 169.89 | 0.471 | 33.06 | 72.29 | 28.85 | 141.6 | 0 | 0 | 1.0 | 0 |
| dory-facts | 20 | hotspot:0.9 | 1.0 | 1 / 1 | 30.52 | 2.621 | 4.48 | 15.59 | 4 | 52.2 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 1.0 | 1 / 1 | 497.35 | 0.241 | 4.12 | 364.98 | 39.85 | 51.8 | 1434 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 1.0 | 1 / 1 | 274.44 | 0.437 | 43.52 | 135.62 | 39.67 | 200.83 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 1.0 | 1 / 1 | 87.51 | 1.371 | 6.16 | 66.82 | 4 | 116.55 | 0 | 0 | 1.0 | 0 |
| long-ssi | 40 | hotspot:0.9 | 1.0 | 1 / 1 | 664.83 | 0.241 | 4.58 | 500.06 | 51.79 | 67.72 | 2549 | 0 | 1.0 | 0 |
| dory | 40 | hotspot:0.9 | 1.0 | 1 / 1 | 428.43 | 0.373 | 49.71 | 262.14 | 49.27 | 257.23 | 0 | 0 | 1.0 | 0 |
| dory-facts | 40 | hotspot:0.9 | 1.0 | 1 / 1 | 135.02 | 1.185 | 9.15 | 103.19 | 4 | 145.93 | 0 | 0 | 1.0 | 38 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 1.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory-facts | 1 | hotspot:0.9 | 1.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory | 10 | hotspot:0.9 | 1.0 | 7.58 | 0.15 | 0 | 6.42 | 6.42 | 0 | 34 |
| dory-facts | 10 | hotspot:0.9 | 1.0 | 3.33 | 0.7 | 0 | 1.62 | 1.62 | 3.25 | 4 |
| dory | 20 | hotspot:0.9 | 1.0 | 13.86 | 0.44 | 0 | 12.43 | 12.43 | 0 | 88 |
| dory-facts | 20 | hotspot:0.9 | 1.0 | 4.92 | 0.9 | 0 | 3.02 | 3.02 | 6.05 | 4 |
| dory | 30 | hotspot:0.9 | 1.0 | 19.72 | 0.88 | 0 | 17.83 | 17.83 | 0 | 152 |
| dory-facts | 30 | hotspot:0.9 | 1.0 | 12.04 | 3.3 | 0 | 7.74 | 7.74 | 15.48 | 4 |
| dory | 40 | hotspot:0.9 | 1.0 | 25.82 | 2.19 | 0 | 22.64 | 22.64 | 0 | 260 |
| dory-facts | 40 | hotspot:0.9 | 1.0 | 15.64 | 4.85 | 0 | 9.79 | 9.79 | 19.57 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
