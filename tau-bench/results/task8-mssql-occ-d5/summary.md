| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 62.87 | 0.048 | 20.07 | 22.46 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| dory | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.6 | 0.05 | 20.14 | 20.31 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.63 | 0.049 | 20.14 | 20.34 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| long-ssi | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 471.95 | 0.051 | 20.07 | 356.1 | 16.75 | 21 | 102 | 34 | 1.0 | 0 |
| dory | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 242.27 | 0.099 | 75.66 | 99.49 | 13.17 | 65.21 | 0 | 0 | 1.0 | 0 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 62.26 | 0.385 | 20.21 | 21.49 | 4 | 31.75 | 0 | 0 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0 | 5.0 | 1 / 1 | 93.39 | 0.514 | 20.33 | 23.03 | 4.25 | 4.33 | 4 | 2 | 1.0 | 0 |
| dory | 16 | hotspot:0 | 5.0 | 1 / 1 | 71.22 | 0.674 | 20.27 | 20.89 | 4.04 | 14.21 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1 / 1 | 61.7 | 0.778 | 20.27 | 20.99 | 4 | 14.67 | 0 | 0 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 710.31 | 0.068 | 20.09 | 544.2 | 20.56 | 26.08 | 265 | 85 | 1.0 | 0 |
| dory | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 334.04 | 0.144 | 65.76 | 132.18 | 13.71 | 67.1 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 63.95 | 0.751 | 20.27 | 22.82 | 4 | 30.25 | 0 | 0 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 965.66 | 0.05 | 20.08 | 760.55 | 31.81 | 41.08 | 445 | 122 | 1.0 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 455.62 | 0.105 | 140.98 | 171.26 | 23.5 | 118.06 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 65.85 | 0.729 | 20.3 | 24.49 | 4 | 40.9 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0 | 5.0 | 1 / 1 | 108.93 | 0.826 | 20.37 | 59.78 | 5.03 | 5.38 | 31 | 11 | 1.0 | 0 |
| dory | 30 | hotspot:0 | 5.0 | 1 / 1 | 81.81 | 1.1 | 20.34 | 30.69 | 4.29 | 15.53 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0 | 5.0 | 1 / 1 | 62.7 | 1.435 | 20.52 | 21.49 | 4 | 15.36 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 472.2 | 0.191 | 23.16 | 263.45 | 11.07 | 13.42 | 212 | 69 | 1.0 | 0 |
| dory | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 234.2 | 0.384 | 20.62 | 131.13 | 7 | 30.07 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 63.28 | 1.422 | 20.62 | 21.49 | 4 | 18.29 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 1051.02 | 0.086 | 23.12 | 724.83 | 25.93 | 33.24 | 658 | 170 | 1.0 | 0 |
| dory | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 506.85 | 0.178 | 31.09 | 247.38 | 18.6 | 92.39 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 65.65 | 1.371 | 20.35 | 24.33 | 4 | 32.3 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 1459.6 | 0.062 | 23.28 | 1198.3 | 44.47 | 57.96 | 1214 | 336 | 1.0 | 0 |
| dory | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 668.14 | 0.135 | 152.84 | 316.1 | 29.84 | 157.51 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 70.34 | 1.279 | 20.52 | 28.54 | 4 | 46.79 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 1803.38 | 0.05 | 20.08 | 1508.19 | 56.27 | 73.69 | 1568 | 418 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 830.77 | 0.108 | 235.29 | 333.07 | 42.28 | 216.76 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 112.09 | 0.803 | 20.98 | 67.47 | 4 | 145.83 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:1 | 5.0 | 1 / 1 | 2021.54 | 0.045 | 20.07 | 1678.45 | 62.97 | 82.62 | 1769 | 464 | 1.0 | 0 |
| dory | 30 | hotspot:1 | 5.0 | 1 / 1 | 949.41 | 0.095 | 291.97 | 373.33 | 51.52 | 264.21 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:1 | 5.0 | 1 / 1 | 65.44 | 1.375 | 20.18 | 24.6 | 4 | 36.12 | 0 | 0 | 1.0 | 0 |
| long-ssi | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 1917.11 | 0.05 | 20.08 | 1572.6 | 57.75 | 75.67 | 1720 | 450 | 1.0 | 0 |
| dory | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 879.82 | 0.109 | 276.06 | 344.54 | 45.62 | 235.14 | 0 | 0 | 1.0 | 0 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 107.25 | 0.895 | 20.83 | 65.36 | 4 | 137.92 | 0 | 0 | 1.0 | 0 |
| long-ssi | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 2872.75 | 0.05 | 20.07 | 2350.93 | 86.69 | 114.25 | 3969 | 1002 | 1.0 | 0 |
| dory | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 1307.87 | 0.11 | 351.83 | 614.32 | 66.03 | 347.63 | 0 | 0 | 1.0 | 0 |
| dory-facts | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 95.28 | 1.511 | 21.43 | 49.5 | 4 | 104.51 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory | 8 | hotspot:0.9 | 5.0 | 6.04 | 0.17 | 0 | 4.58 | 4.88 | 0 | 22 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 2.79 | 0.29 | 0.04 | 1.25 | 1.5 | 2.33 | 4 |
| dory | 16 | hotspot:0 | 5.0 | 1.02 | 0 | 0 | 0.02 | 0.02 | 0 | 6 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1.08 | 0.04 | 0.02 | 0.04 | 0.04 | 0.08 | 4 |
| dory | 16 | hotspot:0.5 | 5.0 | 6.19 | 0.06 | 0 | 4.85 | 5.12 | 0 | 34 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 2.62 | 0.29 | 0.02 | 1 | 1.33 | 1.94 | 4 |
| dory | 16 | hotspot:0.9 | 5.0 | 11.27 | 0.08 | 0 | 9.75 | 10.19 | 0 | 44 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 3.58 | 0.4 | 0.06 | 1.67 | 2.19 | 3.04 | 4 |
| dory | 30 | hotspot:0 | 5.0 | 1.16 | 0.01 | 0 | 0.14 | 0.14 | 0 | 6 |
| dory-facts | 30 | hotspot:0 | 5.0 | 1.14 | 0.02 | 0.01 | 0.12 | 0.12 | 0.24 | 4 |
| dory | 30 | hotspot:0.25 | 5.0 | 2.57 | 0.07 | 0.01 | 1.5 | 1.5 | 0 | 34 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | 1.43 | 0.06 | 0 | 0.36 | 0.38 | 0.71 | 4 |
| dory | 30 | hotspot:0.5 | 5.0 | 8.72 | 0.12 | 0 | 7.3 | 7.6 | 0 | 72 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | 2.78 | 0.3 | 0.04 | 1.2 | 1.48 | 2.12 | 4 |
| dory | 30 | hotspot:0.75 | 5.0 | 14.93 | 0.14 | 0.01 | 12.97 | 13.79 | 0 | 68 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | 4.16 | 0.54 | 0.09 | 1.8 | 2.61 | 3.17 | 4 |
| dory | 30 | hotspot:0.9 | 5.0 | 20.86 | 0.08 | 0 | 19.16 | 19.78 | 0 | 90 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | 13.57 | 2.2 | 0.5 | 5.44 | 10.37 | 8.8 | 4 |
| dory | 30 | hotspot:1 | 5.0 | 25.69 | 0.19 | 0.01 | 23.82 | 24.5 | 0 | 140 |
| dory-facts | 30 | hotspot:1 | 5.0 | 3.08 | 0.07 | 0 | 1.16 | 2.01 | 2.26 | 4 |
| dory | 32 | hotspot:0.9 | 5.0 | 22.73 | 0.19 | 0 | 20.82 | 21.54 | 0 | 116 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | 12.82 | 2.1 | 0.59 | 5.07 | 9.72 | 8.05 | 4 |
| dory | 48 | hotspot:0.9 | 5.0 | 33.66 | 0.23 | 0.03 | 31.1 | 32.43 | 0 | 188 |
| dory-facts | 48 | hotspot:0.9 | 5.0 | 9.8 | 1.58 | 0.44 | 3.65 | 7.22 | 6.11 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
