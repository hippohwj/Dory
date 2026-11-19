| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 62.87 | 0.048 | 20.07 | 22.46 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| dory | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.48 | 0.05 | 20.12 | 20.24 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.59 | 0.05 | 20.15 | 20.3 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| long-ssi | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 471.95 | 0.051 | 20.07 | 356.1 | 16.75 | 21 | 102 | 34 | 1.0 | 0 |
| dory | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 243.01 | 0.099 | 75.89 | 90.96 | 13.25 | 63.12 | 0 | 0 | 1.0 | 0 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 62.28 | 0.385 | 20.2 | 21.67 | 4 | 26.58 | 0 | 0 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0 | 5.0 | 1 / 1 | 93.39 | 0.514 | 20.33 | 23.03 | 4.25 | 4.33 | 4 | 2 | 1.0 | 0 |
| dory | 16 | hotspot:0 | 5.0 | 1 / 1 | 71.85 | 0.668 | 20.46 | 21.27 | 4.08 | 14.58 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1 / 1 | 61.61 | 0.779 | 20.31 | 20.84 | 4 | 14.42 | 0 | 0 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 710.31 | 0.068 | 20.09 | 544.2 | 20.56 | 26.08 | 265 | 85 | 1.0 | 0 |
| dory | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 334.35 | 0.144 | 70.43 | 140.8 | 14.25 | 67.75 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 63.17 | 0.76 | 20.22 | 22.21 | 4 | 26.02 | 0 | 0 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 965.66 | 0.05 | 20.08 | 760.55 | 31.81 | 41.08 | 445 | 122 | 1.0 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 456.11 | 0.105 | 120.9 | 171.06 | 22.96 | 112.12 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 64.14 | 0.748 | 20.19 | 22.33 | 4 | 31.02 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0 | 5.0 | 1 / 1 | 108.93 | 0.826 | 20.37 | 59.78 | 5.03 | 5.38 | 31 | 11 | 1.0 | 0 |
| dory | 30 | hotspot:0 | 5.0 | 1 / 1 | 72.43 | 1.243 | 20.32 | 30.86 | 4.24 | 15.27 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0 | 5.0 | 1 / 1 | 62.36 | 1.443 | 20.37 | 21.28 | 4 | 15.36 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 472.2 | 0.191 | 23.16 | 263.45 | 11.07 | 13.42 | 212 | 69 | 1.0 | 0 |
| dory | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 212.5 | 0.424 | 20.73 | 132.43 | 6.93 | 29.02 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 62.92 | 1.43 | 20.39 | 21.56 | 4 | 18.49 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 1051.02 | 0.086 | 23.12 | 724.83 | 25.93 | 33.24 | 658 | 170 | 1.0 | 0 |
| dory | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 504.65 | 0.178 | 30.48 | 251.27 | 19.6 | 93.7 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 64.55 | 1.394 | 20.43 | 22.94 | 4 | 25.24 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 1459.6 | 0.062 | 23.28 | 1198.3 | 44.47 | 57.96 | 1214 | 336 | 1.0 | 0 |
| dory | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 667.89 | 0.135 | 162.84 | 298.81 | 29.61 | 146.03 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 67.26 | 1.338 | 20.45 | 23.63 | 4 | 32.04 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 1803.38 | 0.05 | 20.08 | 1508.19 | 56.27 | 73.69 | 1568 | 418 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 828.41 | 0.109 | 242.43 | 332.21 | 41.93 | 208.42 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 69.51 | 1.295 | 20.19 | 26.03 | 4 | 32.92 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:1 | 5.0 | 1 / 1 | 2021.54 | 0.045 | 20.07 | 1678.45 | 62.97 | 82.62 | 1769 | 464 | 1.0 | 0 |
| dory | 30 | hotspot:1 | 5.0 | 1 / 1 | 944.99 | 0.095 | 301.84 | 354.01 | 52.22 | 261.08 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:1 | 5.0 | 1 / 1 | 69.2 | 1.301 | 20.15 | 26.23 | 4 | 33.33 | 0 | 0 | 1.0 | 0 |
| long-ssi | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 1917.11 | 0.05 | 20.08 | 1572.6 | 57.75 | 75.67 | 1720 | 450 | 1.0 | 0 |
| dory | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 881.88 | 0.109 | 241.3 | 398.49 | 44.94 | 224.05 | 0 | 0 | 1.0 | 0 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 67.48 | 1.423 | 20.16 | 26.15 | 4 | 33.61 | 0 | 0 | 1.0 | 0 |
| long-ssi | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 2872.75 | 0.05 | 20.07 | 2350.93 | 86.69 | 114.25 | 3969 | 1002 | 1.0 | 0 |
| dory | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 1315.45 | 0.109 | 380.45 | 524.17 | 65.26 | 326.58 | 0 | 0 | 1.0 | 0 |
| dory-facts | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 73.49 | 1.96 | 20.37 | 29.46 | 4 | 37.15 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory | 8 | hotspot:0.9 | 5.0 | 5.92 | 0.17 | 0 | 4.62 | 4.75 | 0 | 22 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 2.21 | 0.12 | 0 | 1 | 1.08 | 1.96 | 4 |
| dory | 16 | hotspot:0 | 5.0 | 1.06 | 0.02 | 0 | 0.04 | 0.04 | 0 | 6 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1.04 | 0 | 0 | 0.04 | 0.04 | 0.08 | 4 |
| dory | 16 | hotspot:0.5 | 5.0 | 6.23 | 0.02 | 0 | 5.12 | 5.21 | 0 | 38 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 2.12 | 0.12 | 0 | 0.98 | 1 | 1.88 | 4 |
| dory | 16 | hotspot:0.9 | 5.0 | 10.71 | 0.06 | 0 | 9.48 | 9.65 | 0 | 36 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 2.62 | 0.19 | 0.02 | 1.38 | 1.44 | 2.65 | 4 |
| dory | 30 | hotspot:0 | 5.0 | 1.12 | 0 | 0 | 0.12 | 0.12 | 0 | 6 |
| dory-facts | 30 | hotspot:0 | 5.0 | 1.14 | 0.02 | 0 | 0.12 | 0.12 | 0.24 | 4 |
| dory | 30 | hotspot:0.25 | 5.0 | 2.49 | 0.02 | 0 | 1.47 | 1.47 | 0 | 34 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | 1.48 | 0.1 | 0.01 | 0.38 | 0.38 | 0.76 | 4 |
| dory | 30 | hotspot:0.5 | 5.0 | 8.87 | 0.03 | 0 | 7.8 | 7.83 | 0 | 80 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | 2.07 | 0.12 | 0.01 | 0.92 | 0.94 | 1.76 | 4 |
| dory | 30 | hotspot:0.75 | 5.0 | 14 | 0.07 | 0.01 | 12.81 | 12.93 | 0 | 92 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | 2.76 | 0.28 | 0.03 | 1.41 | 1.48 | 2.6 | 4 |
| dory | 30 | hotspot:0.9 | 5.0 | 20.18 | 0.03 | 0 | 18.97 | 19.14 | 0 | 104 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | 2.71 | 0.1 | 0 | 1.38 | 1.61 | 2.62 | 4 |
| dory | 30 | hotspot:1 | 5.0 | 25.42 | 0.1 | 0 | 24.11 | 24.32 | 0 | 90 |
| dory-facts | 30 | hotspot:1 | 5.0 | 2.79 | 0.14 | 0.02 | 1.47 | 1.64 | 2.73 | 4 |
| dory | 32 | hotspot:0.9 | 5.0 | 21.8 | 0.17 | 0.01 | 20.48 | 20.64 | 0 | 114 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | 2.82 | 0.19 | 0.03 | 1.46 | 1.64 | 2.72 | 4 |
| dory | 48 | hotspot:0.9 | 5.0 | 31.92 | 0.1 | 0 | 30.65 | 30.83 | 0 | 184 |
| dory-facts | 48 | hotspot:0.9 | 5.0 | 3.09 | 0.17 | 0.01 | 1.73 | 1.92 | 3.2 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
