| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 63.17 | 0.047 | 20.09 | 22.71 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| dory | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.57 | 0.05 | 20.11 | 20.32 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.52 | 0.05 | 20.11 | 20.29 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| long-ssi | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 353.97 | 0.068 | 37.54 | 255.32 | 11.75 | 14.33 | 62 | 1 | 1.0 | 0 |
| dory | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 248.25 | 0.097 | 76.68 | 90.88 | 12.92 | 62.46 | 0 | 0 | 1.0 | 0 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 62.87 | 0.382 | 20.2 | 22.44 | 4 | 25.25 | 0 | 0 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0 | 5.0 | 1 / 1 | 165.04 | 0.291 | 22.91 | 105.24 | 6.81 | 7.75 | 45 | 43 | 1.0 | 0 |
| dory | 16 | hotspot:0 | 5.0 | 1 / 1 | 71.65 | 0.67 | 20.16 | 21.94 | 4.04 | 16.1 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1 / 1 | 67.99 | 0.706 | 20.15 | 24.63 | 4 | 19.62 | 0 | 0 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 670.47 | 0.072 | 70.95 | 549.38 | 17.85 | 22.48 | 222 | 39 | 1.0 | 0 |
| dory | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 336.7 | 0.143 | 68.23 | 150.23 | 14.62 | 72.31 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 68.97 | 0.696 | 20.25 | 26.21 | 4 | 26.65 | 0 | 0 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 969.57 | 0.05 | 180.63 | 684.81 | 29.08 | 37.46 | 402 | 53 | 1.0 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 457.81 | 0.105 | 136.12 | 201.8 | 21.38 | 104.81 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 69.04 | 0.695 | 20.22 | 27.84 | 4 | 31.02 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0 | 5.0 | 1 / 1 | 213.13 | 0.422 | 20.46 | 117.29 | 7.47 | 8.62 | 104 | 92 | 1.0 | 0 |
| dory | 30 | hotspot:0 | 5.0 | 1 / 1 | 84.13 | 1.07 | 20.17 | 30.24 | 4.31 | 17.81 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0 | 5.0 | 1 / 1 | 69.05 | 1.303 | 20.15 | 27.95 | 4 | 21.83 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 468.5 | 0.192 | 34.5 | 258.71 | 10.1 | 12.13 | 183 | 87 | 1.0 | 0 |
| dory | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 235.06 | 0.383 | 21.35 | 111.11 | 6.8 | 32.7 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 65.98 | 1.364 | 20.21 | 24.21 | 4 | 22.34 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 1232.29 | 0.073 | 94.83 | 880.8 | 25.21 | 32.3 | 638 | 120 | 1.0 | 0 |
| dory | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 524.22 | 0.172 | 30.63 | 273.9 | 19.91 | 102.17 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 67.94 | 1.325 | 20.49 | 24.83 | 4 | 26.81 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 1669.07 | 0.054 | 146.12 | 1344.94 | 38.4 | 49.87 | 1032 | 189 | 1.0 | 0 |
| dory | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 674.33 | 0.133 | 141.24 | 287.41 | 27.99 | 141.23 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 69.62 | 1.293 | 20.28 | 27.62 | 4 | 28.12 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 2081.53 | 0.043 | 351.13 | 1561.0 | 49.37 | 64.5 | 1362 | 135 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 859.13 | 0.105 | 211.68 | 503.09 | 39.04 | 204.72 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 84.42 | 1.066 | 24.22 | 33.18 | 4 | 41.76 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:1 | 5.0 | 1 / 1 | 2331.6 | 0.039 | 399.73 | 1831.13 | 58.83 | 77.12 | 1646 | 207 | 1.0 | 0 |
| dory | 30 | hotspot:1 | 5.0 | 1 / 1 | 954.04 | 0.094 | 302.22 | 333.96 | 50.53 | 254.73 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:1 | 5.0 | 1 / 1 | 73.48 | 1.225 | 20.25 | 30.62 | 4 | 33.48 | 0 | 0 | 1.0 | 0 |
| long-ssi | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 2235.59 | 0.043 | 349.01 | 1764.54 | 53.91 | 70.55 | 1598 | 196 | 1.0 | 0 |
| dory | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 913.91 | 0.105 | 220.57 | 505.84 | 42.71 | 222.3 | 0 | 0 | 1.0 | 0 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 80.92 | 1.186 | 21.04 | 29.75 | 4 | 35.94 | 0 | 0 | 1.0 | 0 |
| long-ssi | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 4050.49 | 0.036 | 712.28 | 2962.83 | 91.44 | 120.6 | 4199 | 884 | 1.0 | 0 |
| dory | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 1390.03 | 0.104 | 297.13 | 818.65 | 56.76 | 318.12 | 0 | 0 | 1.0 | 22 |
| dory-facts | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 142.68 | 1.009 | 31.21 | 84.91 | 4 | 85.04 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory | 8 | hotspot:0.9 | 5.0 | 5.75 | 0.04 | 0 | 4.46 | 4.71 | 0 | 18 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 2.04 | 0 | 0 | 0.75 | 1.04 | 1.5 | 4 |
| dory | 16 | hotspot:0 | 5.0 | 1.12 | 0 | 0 | 0.02 | 0.12 | 0 | 6 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1.48 | 0 | 0 | 0.04 | 0.48 | 0.08 | 4 |
| dory | 16 | hotspot:0.5 | 5.0 | 6.67 | 0 | 0 | 5.31 | 5.67 | 0 | 32 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 2.12 | 0.02 | 0 | 0.85 | 1.1 | 1.67 | 4 |
| dory | 16 | hotspot:0.9 | 5.0 | 9.98 | 0 | 0 | 8.69 | 8.98 | 0 | 44 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 2.48 | 0 | 0 | 1.12 | 1.48 | 2.19 | 4 |
| dory | 30 | hotspot:0 | 5.0 | 1.3 | 0 | 0 | 0.16 | 0.3 | 0 | 6 |
| dory-facts | 30 | hotspot:0 | 5.0 | 1.67 | 0 | 0 | 0.12 | 0.67 | 0.24 | 4 |
| dory | 30 | hotspot:0.25 | 5.0 | 2.77 | 0 | 0 | 1.4 | 1.77 | 0 | 32 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | 1.71 | 0 | 0 | 0.36 | 0.71 | 0.69 | 4 |
| dory | 30 | hotspot:0.5 | 5.0 | 9.52 | 0.02 | 0 | 8.08 | 8.5 | 0 | 70 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | 2.11 | 0 | 0 | 0.73 | 1.11 | 1.42 | 4 |
| dory | 30 | hotspot:0.75 | 5.0 | 13.52 | 0 | 0 | 12.02 | 12.52 | 0 | 70 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | 2.28 | 0 | 0 | 0.89 | 1.28 | 1.77 | 4 |
| dory | 30 | hotspot:0.9 | 5.0 | 19.43 | 0.04 | 0 | 17.73 | 18.39 | 0 | 109 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | 3.38 | 0.02 | 0 | 1.78 | 2.36 | 3.03 | 4 |
| dory | 30 | hotspot:1 | 5.0 | 24.78 | 0.01 | 0 | 23.32 | 23.77 | 0 | 94 |
| dory-facts | 30 | hotspot:1 | 5.0 | 2.79 | 0 | 0 | 1.24 | 1.79 | 2.47 | 4 |
| dory | 32 | hotspot:0.9 | 5.0 | 21.49 | 0.2 | 0.05 | 19.42 | 20.29 | 0 | 122 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | 2.94 | 0.01 | 0 | 1.36 | 1.93 | 2.5 | 4 |
| dory | 48 | hotspot:0.9 | 5.0 | 29.94 | 0.74 | 0.32 | 27.28 | 28.21 | 0 | 204 |
| dory-facts | 48 | hotspot:0.9 | 5.0 | 6.75 | 0.33 | 0.16 | 4.55 | 5.42 | 6.44 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
