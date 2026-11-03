| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.27 | 0.05 | 20.08 | 20.1 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| long-ssi | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.12 | 0.05 | 20.04 | 20.05 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| dory | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.26 | 0.05 | 20.08 | 20.11 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.27 | 0.05 | 20.08 | 20.11 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| plain | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 60.46 | 0.397 | 20.09 | 20.27 | 4 | 4.5 | 12 | 0 | 0.25 | 0 |
| long-ssi | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 421.61 | 0.057 | 40.04 | 297.77 | 13.62 | 16.83 | 77 | 0 | 1.0 | 0 |
| dory | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 241.82 | 0.099 | 70.26 | 90.5 | 12.83 | 58.5 | 0 | 0 | 1.0 | 0 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 61.57 | 0.39 | 20.11 | 21.2 | 4 | 28.25 | 0 | 0 | 1.0 | 0 |
| plain | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 61.01 | 0.787 | 20.08 | 20.78 | 4 | 5.12 | 54 | 0 | 0.167 | 0 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 866.65 | 0.055 | 40.04 | 712.78 | 24.31 | 31.08 | 325 | 0 | 1.0 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 453.57 | 0.106 | 125.47 | 228.09 | 23.83 | 113.92 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 63.6 | 0.755 | 20.12 | 22.87 | 4 | 33.83 | 0 | 0 | 1.0 | 0 |
| plain | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 61.78 | 1.554 | 20.08 | 21.29 | 4 | 5.24 | 119 | 0 | 0.135 | 0 |
| long-ssi | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 1731.98 | 0.055 | 30.23 | 1417.08 | 44.56 | 58.08 | 1298 | 0 | 1.0 | 0 |
| dory | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 878.64 | 0.109 | 246.94 | 405.64 | 44.25 | 216.21 | 0 | 0 | 1.0 | 0 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 85.37 | 1.125 | 20.15 | 37.38 | 4 | 50 | 0 | 0 | 1.0 | 0 |
| plain | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 72.66 | 1.982 | 20.08 | 22.8 | 4 | 6.04 | 294 | 0 | 0.132 | 0 |
| long-ssi | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 2619.84 | 0.055 | 20.07 | 2180.96 | 65.23 | 85.64 | 2939 | 0 | 1.0 | 0 |
| dory | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 1305.7 | 0.11 | 383.94 | 536.06 | 66.12 | 325.68 | 0 | 0 | 1.0 | 0 |
| dory-facts | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 96.58 | 1.491 | 20.37 | 51.43 | 4 | 77.69 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory | 8 | hotspot:0.9 | 5.0 | 5.5 | 0.08 | 0 | 4.42 | 4.42 | 0 | 26 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 2.46 | 0.25 | 0 | 1.21 | 1.21 | 2.42 | 4 |
| dory | 16 | hotspot:0.9 | 5.0 | 11.1 | 0.19 | 0 | 9.92 | 9.92 | 0 | 52 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 3.02 | 0.31 | 0 | 1.71 | 1.71 | 3.42 | 4 |
| dory | 32 | hotspot:0.9 | 5.0 | 21.36 | 0.24 | 0 | 20.12 | 20.12 | 0 | 108 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | 5.59 | 1.78 | 0 | 2.81 | 2.81 | 5.62 | 4 |
| dory | 48 | hotspot:0.9 | 5.0 | 32.28 | 0.22 | 0 | 31.06 | 31.06 | 0 | 132 |
| dory-facts | 48 | hotspot:0.9 | 5.0 | 7.99 | 2.15 | 0 | 4.85 | 4.85 | 9.69 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
