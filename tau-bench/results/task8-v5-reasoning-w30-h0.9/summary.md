| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 30 | hotspot:0.9 | 0.25 | 1 / 1 | 6.34 | 14.188 | 1.54 | 2.48 | 4 | 6.84 | 256 | 0 | 0.122 | 0 |
| long-ssi | 30 | hotspot:0.9 | 0.25 | 1 / 1 | 139.06 | 0.647 | 1.03 | 114.06 | 35.2 | 45.6 | 936 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 0.25 | 1 / 1 | 77.57 | 1.16 | 13.44 | 56.32 | 35.78 | 192.27 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 0.25 | 1 / 1 | 43.98 | 2.047 | 3.11 | 33.62 | 4 | 109.56 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 0.5 | 1 / 1 | 8.21 | 10.958 | 2.16 | 3.44 | 4 | 5.54 | 139 | 0 | 0.133 | 0 |
| long-ssi | 30 | hotspot:0.9 | 0.5 | 1 / 1 | 201.86 | 0.446 | 3.18 | 162.74 | 35.5 | 46 | 945 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 0.5 | 1 / 1 | 101.54 | 0.886 | 21.31 | 60.29 | 39.62 | 199.13 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 0.5 | 1 / 1 | 45.04 | 1.998 | 8.24 | 37.93 | 4 | 134.13 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 1.0 | 1 / 1 | 13.66 | 6.589 | 4.08 | 5.29 | 4 | 5.33 | 120 | 0 | 0.133 | 0 |
| long-ssi | 30 | hotspot:0.9 | 1.0 | 1 / 1 | 397.27 | 0.227 | 6.18 | 325.11 | 41.97 | 54.62 | 1139 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 1.0 | 1 / 1 | 173.09 | 0.52 | 45.45 | 81.01 | 40.84 | 199.51 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 1.0 | 1 / 1 | 40.16 | 2.241 | 6.04 | 29.86 | 4 | 97.8 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 2.0 | 1 / 1 | 25.96 | 3.466 | 8.08 | 9.28 | 4 | 5.36 | 122 | 0 | 0.133 | 0 |
| long-ssi | 30 | hotspot:0.9 | 2.0 | 1 / 1 | 677.45 | 0.133 | 8.06 | 553.36 | 40.87 | 53.16 | 1106 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 2.0 | 1 / 1 | 336.14 | 0.268 | 102.06 | 147.42 | 42.98 | 209.91 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 2.0 | 1 / 1 | 60.47 | 1.488 | 8.51 | 35.16 | 4 | 60.38 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 4.0 | 1 / 1 | 50.3 | 1.789 | 16.09 | 17.34 | 4 | 5.47 | 132 | 0 | 0.133 | 0 |
| long-ssi | 30 | hotspot:0.9 | 4.0 | 1 / 1 | 1312.72 | 0.069 | 16.41 | 1071.86 | 41.27 | 53.69 | 1118 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 4.0 | 1 / 1 | 664.83 | 0.135 | 209.1 | 291.2 | 42.91 | 209.09 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 4.0 | 1 / 1 | 74.52 | 1.208 | 16.18 | 35.35 | 4 | 56.96 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 8.0 | 1 / 1 | 97.53 | 0.923 | 32.08 | 33.08 | 4 | 4.99 | 89 | 0 | 0.133 | 0 |
| long-ssi | 30 | hotspot:0.9 | 8.0 | 1 / 1 | 2578.27 | 0.035 | 64.04 | 2127.4 | 44.37 | 57.82 | 1211 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 8.0 | 1 / 1 | 1320.32 | 0.068 | 417.19 | 541.15 | 42.73 | 208.47 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 8.0 | 1 / 1 | 107.4 | 0.838 | 32.15 | 41.52 | 4 | 45.42 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 30 | hotspot:0.9 | 0.25 | 18.86 | 1.97 | 0 | 15.89 | 15.89 | 0 | 112 |
| dory-facts | 30 | hotspot:0.9 | 0.25 | 11.72 | 3.68 | 0 | 7.04 | 7.04 | 14.09 | 4 |
| dory | 30 | hotspot:0.9 | 0.5 | 19.37 | 0.56 | 0 | 17.81 | 17.81 | 0 | 124 |
| dory-facts | 30 | hotspot:0.9 | 0.5 | 13.92 | 3.97 | 0 | 8.96 | 8.96 | 17.91 | 4 |
| dory | 30 | hotspot:0.9 | 1.0 | 19.67 | 0.24 | 0 | 18.42 | 18.42 | 0 | 124 |
| dory-facts | 30 | hotspot:0.9 | 1.0 | 9.96 | 2.63 | 0 | 6.32 | 6.32 | 12.64 | 4 |
| dory | 30 | hotspot:0.9 | 2.0 | 20.71 | 0.22 | 0 | 19.49 | 19.49 | 0 | 88 |
| dory-facts | 30 | hotspot:0.9 | 2.0 | 7.11 | 2.57 | 0 | 3.54 | 3.54 | 7.09 | 4 |
| dory | 30 | hotspot:0.9 | 4.0 | 20.59 | 0.13 | 0 | 19.46 | 19.46 | 0 | 88 |
| dory-facts | 30 | hotspot:0.9 | 4.0 | 6.34 | 2.02 | 0 | 3.32 | 3.32 | 6.64 | 4 |
| dory | 30 | hotspot:0.9 | 8.0 | 20.57 | 0.2 | 0 | 19.37 | 19.37 | 0 | 90 |
| dory-facts | 30 | hotspot:0.9 | 8.0 | 4.28 | 0.77 | 0 | 2.51 | 2.51 | 5.02 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
