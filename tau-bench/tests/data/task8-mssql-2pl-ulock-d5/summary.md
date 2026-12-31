| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 62.93 | 0.048 | 20.09 | 22.51 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| dory | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.58 | 0.05 | 20.13 | 20.33 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.63 | 0.049 | 20.17 | 20.29 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| long-ssi | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 236.28 | 0.102 | 70.11 | 85.11 | 4.46 | 4.67 | 5 | 5 | 1.0 | 0 |
| dory | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 243.06 | 0.099 | 60.92 | 119.44 | 12.08 | 55.71 | 0 | 0 | 1.0 | 0 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 62.29 | 0.385 | 20.2 | 21.86 | 4 | 28.25 | 0 | 0 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0 | 5.0 | 1 / 1 | 152.0 | 0.316 | 20.11 | 80.11 | 6.12 | 6.83 | 34 | 32 | 1.0 | 0 |
| dory | 16 | hotspot:0 | 5.0 | 1 / 1 | 73.86 | 0.65 | 20.19 | 23.41 | 4.08 | 17.27 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1 / 1 | 64.34 | 0.746 | 20.17 | 23.12 | 4 | 18.77 | 0 | 0 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 389.32 | 0.123 | 63.61 | 230.42 | 5.42 | 6 | 28 | 24 | 1.0 | 0 |
| dory | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 335.01 | 0.143 | 60.61 | 159.69 | 13.21 | 61.25 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 64.05 | 0.749 | 20.2 | 23.48 | 4 | 29.06 | 0 | 0 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 463.17 | 0.104 | 150.62 | 187.41 | 4.77 | 5.15 | 18 | 18 | 1.0 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 455.57 | 0.105 | 137.59 | 208.51 | 23.17 | 111.21 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 64.65 | 0.742 | 20.2 | 23.84 | 4 | 34.5 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0 | 5.0 | 1 / 1 | 177.0 | 0.508 | 22.19 | 98.75 | 6.2 | 6.93 | 66 | 58 | 1.0 | 0 |
| dory | 30 | hotspot:0 | 5.0 | 1 / 1 | 84.9 | 1.06 | 20.2 | 30.25 | 4.29 | 21.21 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0 | 5.0 | 1 / 1 | 65.5 | 1.374 | 20.14 | 24.92 | 4 | 20.72 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 274.02 | 0.328 | 42.17 | 114.22 | 6 | 6.67 | 60 | 50 | 1.0 | 0 |
| dory | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 226.36 | 0.398 | 21.75 | 136.31 | 6.98 | 34.01 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 65.13 | 1.382 | 20.26 | 24.3 | 4 | 21.72 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 526.13 | 0.171 | 108.95 | 216.88 | 5.33 | 5.79 | 41 | 35 | 1.0 | 0 |
| dory | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 506.03 | 0.178 | 32.35 | 271.96 | 19.89 | 96.43 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 67.2 | 1.339 | 20.23 | 26.09 | 4 | 29.74 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 678.41 | 0.133 | 189.82 | 270.63 | 4.76 | 5.01 | 23 | 20 | 1.0 | 0 |
| dory | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 670.26 | 0.134 | 146.7 | 322.69 | 29.24 | 143.48 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 66.8 | 1.347 | 20.26 | 25.77 | 4 | 31.68 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 816.21 | 0.11 | 280.53 | 303.01 | 4.13 | 4.19 | 5 | 4 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 832.06 | 0.108 | 221.8 | 363.26 | 41.42 | 204.13 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 71.61 | 1.257 | 20.26 | 30.47 | 4 | 42.42 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:1 | 5.0 | 1 / 1 | 917.64 | 0.098 | 300.59 | 300.69 | 4.02 | 4.03 | 1 | 1 | 1.0 | 0 |
| dory | 30 | hotspot:1 | 5.0 | 1 / 1 | 942.19 | 0.096 | 272.03 | 390.72 | 48.2 | 236.96 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:1 | 5.0 | 1 / 1 | 72.99 | 1.233 | 20.26 | 31.99 | 4 | 46.86 | 0 | 0 | 1.0 | 0 |
| long-ssi | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 868.74 | 0.111 | 270.72 | 320.86 | 4.11 | 4.16 | 4 | 2 | 1.0 | 0 |
| dory | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 880.38 | 0.109 | 248.1 | 423.82 | 40.42 | 199 | 0 | 0 | 1.0 | 0 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 70.45 | 1.363 | 20.22 | 29.43 | 4 | 42.15 | 0 | 0 | 1.0 | 0 |
| long-ssi | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 1318.59 | 0.109 | 422.54 | 483.62 | 4.45 | 4.62 | 24 | 21 | 1.0 | 0 |
| dory | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 1307.16 | 0.11 | 339.6 | 594.45 | 63.62 | 315.9 | 0 | 0 | 1.0 | 0 |
| dory-facts | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 75.91 | 1.897 | 20.24 | 32.49 | 4 | 38.21 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory | 8 | hotspot:0.9 | 5.0 | 5.12 | 0 | 0 | 4.04 | 4.12 | 0 | 24 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 2.33 | 0 | 0 | 1.33 | 1.33 | 2.67 | 4 |
| dory | 16 | hotspot:0 | 5.0 | 1.25 | 0 | 0 | 0.04 | 0.25 | 0 | 6 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1.4 | 0 | 0 | 0.04 | 0.4 | 0.08 | 4 |
| dory | 16 | hotspot:0.5 | 5.0 | 5.71 | 0 | 0 | 4.6 | 4.71 | 0 | 34 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 2.44 | 0.02 | 0 | 1.29 | 1.42 | 2.58 | 4 |
| dory | 16 | hotspot:0.9 | 5.0 | 10.69 | 0 | 0 | 9.58 | 9.69 | 0 | 44 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 2.94 | 0 | 0 | 1.88 | 1.94 | 3.71 | 4 |
| dory | 30 | hotspot:0 | 5.0 | 1.63 | 0 | 0 | 0.14 | 0.63 | 0 | 6 |
| dory-facts | 30 | hotspot:0 | 5.0 | 1.58 | 0 | 0 | 0.12 | 0.58 | 0.24 | 4 |
| dory | 30 | hotspot:0.25 | 5.0 | 2.94 | 0 | 0 | 1.49 | 1.94 | 0 | 32 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | 1.67 | 0 | 0 | 0.32 | 0.67 | 0.64 | 4 |
| dory | 30 | hotspot:0.5 | 5.0 | 9.2 | 0 | 0 | 7.94 | 8.2 | 0 | 58 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | 2.49 | 0 | 0 | 1.1 | 1.49 | 2.2 | 4 |
| dory | 30 | hotspot:0.75 | 5.0 | 13.89 | 0.01 | 0.01 | 12.62 | 12.88 | 0 | 70 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | 2.7 | 0 | 0 | 1.36 | 1.7 | 2.71 | 4 |
| dory | 30 | hotspot:0.9 | 5.0 | 19.94 | 0 | 0 | 18.71 | 18.94 | 0 | 74 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | 3.78 | 0 | 0 | 2.47 | 2.78 | 4.92 | 4 |
| dory | 30 | hotspot:1 | 5.0 | 23.27 | 0 | 0 | 22.1 | 22.27 | 0 | 80 |
| dory-facts | 30 | hotspot:1 | 5.0 | 4.11 | 0 | 0 | 3.01 | 3.11 | 5.91 | 4 |
| dory | 32 | hotspot:0.9 | 5.0 | 19.48 | 0 | 0 | 18.21 | 18.48 | 0 | 90 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | 3.74 | 0 | 0 | 2.51 | 2.74 | 5.01 | 4 |
| dory | 48 | hotspot:0.9 | 5.0 | 31.15 | 0 | 0 | 29.81 | 30.15 | 0 | 130 |
| dory-facts | 48 | hotspot:0.9 | 5.0 | 3.31 | 0 | 0 | 1.96 | 2.31 | 3.87 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
