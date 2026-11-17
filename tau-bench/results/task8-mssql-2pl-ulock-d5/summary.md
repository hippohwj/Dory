| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 62.93 | 0.048 | 20.09 | 22.51 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| dory | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.71 | 0.049 | 20.16 | 20.4 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.63 | 0.049 | 20.14 | 20.32 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| long-ssi | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 236.28 | 0.102 | 70.11 | 85.11 | 4.46 | 4.67 | 5 | 5 | 1.0 | 0 |
| dory | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 244.04 | 0.098 | 80.7 | 100.89 | 13.42 | 65.96 | 0 | 0 | 1.0 | 0 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 63.32 | 0.379 | 20.21 | 22.75 | 4 | 28.25 | 0 | 0 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0 | 5.0 | 1 / 1 | 152.0 | 0.316 | 20.11 | 80.11 | 6.12 | 6.83 | 34 | 32 | 1.0 | 0 |
| dory | 16 | hotspot:0 | 5.0 | 1 / 1 | 82.6 | 0.581 | 20.21 | 22.54 | 4.08 | 17.73 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1 / 1 | 74.64 | 0.643 | 20.31 | 29.82 | 4 | 30.58 | 0 | 0 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 389.32 | 0.123 | 63.61 | 230.42 | 5.42 | 6 | 28 | 24 | 1.0 | 0 |
| dory | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 334.59 | 0.143 | 66.24 | 141.13 | 14.04 | 67.65 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 66.91 | 0.717 | 20.3 | 25.86 | 4 | 29.88 | 0 | 0 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 463.17 | 0.104 | 150.62 | 187.41 | 4.77 | 5.15 | 18 | 18 | 1.0 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 457.92 | 0.105 | 147.7 | 188.99 | 24.21 | 119.29 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 65.26 | 0.735 | 20.25 | 24.42 | 4 | 31.17 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0 | 5.0 | 1 / 1 | 177.0 | 0.508 | 22.19 | 98.75 | 6.2 | 6.93 | 66 | 58 | 1.0 | 0 |
| dory | 30 | hotspot:0 | 5.0 | 1 / 1 | 75.21 | 1.197 | 20.26 | 30.36 | 4.29 | 23.46 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0 | 5.0 | 1 / 1 | 67.5 | 1.333 | 20.26 | 25.93 | 4 | 22.06 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 274.02 | 0.328 | 42.17 | 114.22 | 6 | 6.67 | 60 | 50 | 1.0 | 0 |
| dory | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 216.1 | 0.416 | 23.59 | 131.09 | 7.02 | 36.73 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 75.06 | 1.199 | 20.29 | 27.44 | 4 | 26.68 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 526.13 | 0.171 | 108.95 | 216.88 | 5.33 | 5.79 | 41 | 35 | 1.0 | 0 |
| dory | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 506.76 | 0.178 | 31.51 | 263.24 | 18.38 | 89.33 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 67.44 | 1.335 | 20.34 | 26.02 | 4 | 27.34 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 678.41 | 0.133 | 189.82 | 270.63 | 4.76 | 5.01 | 23 | 20 | 1.0 | 0 |
| dory | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 668.63 | 0.135 | 126.05 | 307.91 | 28.56 | 140.09 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 69.73 | 1.291 | 20.37 | 28.06 | 4 | 34.76 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 816.21 | 0.11 | 280.53 | 303.01 | 4.13 | 4.19 | 5 | 4 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 832.56 | 0.108 | 255.03 | 374.11 | 41.8 | 209.91 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 88.68 | 1.015 | 20.36 | 47.34 | 4 | 60.73 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:1 | 5.0 | 1 / 1 | 917.64 | 0.098 | 300.59 | 300.69 | 4.02 | 4.03 | 1 | 1 | 1.0 | 0 |
| dory | 30 | hotspot:1 | 5.0 | 1 / 1 | 940.8 | 0.096 | 312.75 | 358.71 | 51.02 | 249.66 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:1 | 5.0 | 1 / 1 | 72.03 | 1.25 | 20.34 | 30.4 | 4 | 40.23 | 0 | 0 | 1.0 | 0 |
| long-ssi | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 868.74 | 0.111 | 270.72 | 320.86 | 4.11 | 4.16 | 4 | 2 | 1.0 | 0 |
| dory | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 884.33 | 0.109 | 212.1 | 410.52 | 41.4 | 204.03 | 0 | 0 | 1.0 | 0 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 74.39 | 1.291 | 20.26 | 33.4 | 4 | 49.84 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory | 8 | hotspot:0.9 | 5.0 | 6.17 | 0 | 0 | 4.71 | 5.17 | 0 | 22 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 2.42 | 0 | 0 | 0.79 | 1.42 | 1.58 | 4 |
| dory | 16 | hotspot:0 | 5.0 | 1.29 | 0 | 0 | 0.04 | 0.29 | 0 | 6 |
| dory-facts | 16 | hotspot:0 | 5.0 | 2.67 | 0.33 | 0.33 | 0.04 | 1.33 | 0.06 | 4 |
| dory | 16 | hotspot:0.5 | 5.0 | 6.33 | 0 | 0 | 5.02 | 5.33 | 0 | 28 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 2.5 | 0.02 | 0.02 | 0.98 | 1.48 | 1.92 | 4 |
| dory | 16 | hotspot:0.9 | 5.0 | 11.54 | 0 | 0 | 10.1 | 10.54 | 0 | 40 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 2.75 | 0 | 0 | 1.17 | 1.75 | 2.33 | 4 |
| dory | 30 | hotspot:0 | 5.0 | 1.83 | 0 | 0 | 0.14 | 0.83 | 0 | 6 |
| dory-facts | 30 | hotspot:0 | 5.0 | 1.71 | 0.01 | 0.01 | 0.12 | 0.7 | 0.24 | 4 |
| dory | 30 | hotspot:0.25 | 5.0 | 3.18 | 0.01 | 0.01 | 1.51 | 2.17 | 0 | 34 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | 2.2 | 0.03 | 0.03 | 0.33 | 1.17 | 0.66 | 4 |
| dory | 30 | hotspot:0.5 | 5.0 | 8.46 | 0 | 0 | 7.19 | 7.46 | 0 | 54 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | 2.28 | 0 | 0 | 0.67 | 1.28 | 1.32 | 4 |
| dory | 30 | hotspot:0.75 | 5.0 | 13.57 | 0.01 | 0.01 | 12.28 | 12.56 | 0 | 62 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | 3.07 | 0 | 0 | 1.26 | 2.07 | 2.51 | 4 |
| dory | 30 | hotspot:0.9 | 5.0 | 20.61 | 0 | 0 | 18.9 | 19.61 | 0 | 76 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | 5.66 | 0.03 | 0.01 | 2.72 | 4.62 | 5 | 4 |
| dory | 30 | hotspot:1 | 5.0 | 24.53 | 0 | 0 | 23.51 | 23.53 | 0 | 78 |
| dory-facts | 30 | hotspot:1 | 5.0 | 3.51 | 0 | 0 | 1.98 | 2.51 | 3.88 | 4 |
| dory | 32 | hotspot:0.9 | 5.0 | 20.01 | 0 | 0 | 18.7 | 19.01 | 0 | 84 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | 4.47 | 0 | 0 | 2.55 | 3.47 | 4.79 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
