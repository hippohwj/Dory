| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 30 | hotspot:0 | 5.0 | 1 / 1 | 61.72 | 1.458 | 20.24 | 21.08 | 4 | 4.02 | 2 | 0 | 0.878 | 0 |
| long-ssi | 30 | hotspot:0 | 5.0 | 1 / 1 | 100.96 | 0.891 | 20.62 | 40.26 | 4.83 | 5.07 | 24 | 3 | 1.0 | 0 |
| dory | 30 | hotspot:0 | 5.0 | 1 / 1 | 82.02 | 1.097 | 20.51 | 30.65 | 4.31 | 15.6 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0 | 5.0 | 1 / 1 | 61.78 | 1.457 | 20.25 | 21.19 | 4 | 15.4 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 61.79 | 1.457 | 20.21 | 21.14 | 4 | 4.1 | 9 | 0 | 0.711 | 0 |
| long-ssi | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 402.43 | 0.224 | 20.39 | 233.47 | 8.71 | 10.27 | 141 | 1 | 1.0 | 0 |
| dory | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 223.66 | 0.402 | 20.96 | 122.74 | 7.04 | 29.62 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 63.35 | 1.421 | 20.29 | 21.92 | 4 | 19.27 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 61.6 | 1.461 | 20.28 | 21.03 | 4 | 4.43 | 39 | 0 | 0.456 | 0 |
| long-ssi | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 966.54 | 0.093 | 20.58 | 708.34 | 20.93 | 26.58 | 508 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 504.35 | 0.178 | 35.93 | 251.2 | 19.18 | 90.38 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 66.15 | 1.361 | 20.25 | 23.09 | 4 | 26.09 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 61.46 | 1.464 | 20.1 | 21.08 | 4 | 4.43 | 39 | 0 | 0.311 | 0 |
| long-ssi | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 1299.88 | 0.069 | 20.52 | 1034.4 | 31.8 | 41.07 | 834 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 667.04 | 0.135 | 155.8 | 301.53 | 29.96 | 144.4 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 64.88 | 1.387 | 20.14 | 22.88 | 4 | 28.22 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 61.94 | 1.453 | 20.08 | 21.2 | 4 | 5.14 | 103 | 0 | 0.133 | 0 |
| long-ssi | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 1628.25 | 0.055 | 20.33 | 1331.94 | 41.9 | 54.53 | 1137 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 827.65 | 0.109 | 251.25 | 338.61 | 42.29 | 206.2 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 76.52 | 1.176 | 20.19 | 30.81 | 4 | 46.96 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:1 | 5.0 | 1 / 1 | 63.46 | 1.418 | 20.07 | 21.62 | 4 | 5.87 | 168 | 0 | 0.033 | 0 |
| long-ssi | 30 | hotspot:1 | 5.0 | 1 / 1 | 1850.04 | 0.049 | 20.04 | 1533.73 | 48.2 | 62.93 | 1326 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:1 | 5.0 | 1 / 1 | 939.54 | 0.096 | 291.33 | 388.78 | 52.33 | 256.56 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:1 | 5.0 | 1 / 1 | 77.67 | 1.159 | 20.13 | 33.9 | 4 | 56.56 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 30 | hotspot:0 | 5.0 | 1.17 | 0.01 | 0 | 0.16 | 0.16 | 0 | 6 |
| dory-facts | 30 | hotspot:0 | 5.0 | 1.17 | 0.04 | 0 | 0.12 | 0.12 | 0.24 | 4 |
| dory | 30 | hotspot:0.25 | 5.0 | 2.62 | 0.1 | 0.01 | 1.52 | 1.52 | 0 | 36 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | 1.57 | 0.11 | 0 | 0.46 | 0.46 | 0.91 | 4 |
| dory | 30 | hotspot:0.5 | 5.0 | 8.71 | 0.12 | 0 | 7.59 | 7.59 | 0 | 70 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | 2.42 | 0.4 | 0.01 | 1.02 | 1.02 | 2.04 | 4 |
| dory | 30 | hotspot:0.75 | 5.0 | 14.13 | 0.16 | 0 | 12.98 | 12.98 | 0 | 86 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | 2.53 | 0.31 | 0 | 1.22 | 1.22 | 2.44 | 4 |
| dory | 30 | hotspot:0.9 | 5.0 | 20.33 | 0.19 | 0 | 19.14 | 19.14 | 0 | 102 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | 4.68 | 1.04 | 0 | 2.63 | 2.63 | 5.27 | 4 |
| dory | 30 | hotspot:1 | 5.0 | 25.39 | 0.22 | 0 | 24.17 | 24.17 | 0 | 96 |
| dory-facts | 30 | hotspot:1 | 5.0 | 6.12 | 1.8 | 0 | 3.32 | 3.32 | 6.64 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
