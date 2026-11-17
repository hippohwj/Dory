| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 63.17 | 0.047 | 20.09 | 22.71 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| dory | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.77 | 0.049 | 20.19 | 20.37 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.8 | 0.049 | 20.18 | 20.41 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| long-ssi | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 353.97 | 0.068 | 37.54 | 255.32 | 11.75 | 14.33 | 62 | 1 | 1.0 | 0 |
| dory | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 244.21 | 0.098 | 85.77 | 91.06 | 13.5 | 66.04 | 0 | 0 | 1.0 | 0 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 63.45 | 0.378 | 20.27 | 22.72 | 4 | 26.96 | 0 | 0 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0 | 5.0 | 1 / 1 | 165.04 | 0.291 | 22.91 | 105.24 | 6.81 | 7.75 | 45 | 43 | 1.0 | 0 |
| dory | 16 | hotspot:0 | 5.0 | 1 / 1 | 73.74 | 0.651 | 20.2 | 23.16 | 4.08 | 19.29 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1 / 1 | 65.02 | 0.738 | 20.31 | 24.31 | 4 | 21.98 | 0 | 0 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 670.47 | 0.072 | 70.95 | 549.38 | 17.85 | 22.48 | 222 | 39 | 1.0 | 0 |
| dory | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 338.74 | 0.142 | 60.55 | 151.39 | 14.29 | 73.31 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 65.72 | 0.73 | 20.28 | 24.48 | 4 | 28.15 | 0 | 0 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 969.57 | 0.05 | 180.63 | 684.81 | 29.08 | 37.46 | 402 | 53 | 1.0 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 459.82 | 0.104 | 140.5 | 171.83 | 23.58 | 121.58 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 76.48 | 0.628 | 20.38 | 35.09 | 4 | 52.92 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0 | 5.0 | 1 / 1 | 213.13 | 0.422 | 20.46 | 117.29 | 7.47 | 8.62 | 104 | 92 | 1.0 | 0 |
| dory | 30 | hotspot:0 | 5.0 | 1 / 1 | 76.91 | 1.17 | 20.26 | 30.42 | 4.29 | 21.58 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0 | 5.0 | 1 / 1 | 66.31 | 1.357 | 20.33 | 23.92 | 4 | 20.36 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 468.5 | 0.192 | 34.5 | 258.71 | 10.1 | 12.13 | 183 | 87 | 1.0 | 0 |
| dory | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 217.73 | 0.413 | 22.06 | 121.6 | 7.13 | 37.99 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 70.29 | 1.28 | 20.21 | 24.76 | 4 | 23.9 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 1232.29 | 0.073 | 94.83 | 880.8 | 25.21 | 32.3 | 638 | 120 | 1.0 | 0 |
| dory | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 511.94 | 0.176 | 35.35 | 257.47 | 19.84 | 106.28 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 70.41 | 1.278 | 20.19 | 26.12 | 4 | 31.81 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 1669.07 | 0.054 | 146.12 | 1344.94 | 38.4 | 49.87 | 1032 | 189 | 1.0 | 0 |
| dory | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 674.45 | 0.133 | 146.14 | 298.78 | 29.04 | 153.74 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 166.29 | 0.541 | 30.55 | 84.66 | 4 | 190.93 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 2081.53 | 0.043 | 351.13 | 1561.0 | 49.37 | 64.5 | 1362 | 135 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 946.84 | 0.095 | 172.46 | 564.99 | 32.69 | 509.04 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 224.19 | 0.401 | 47.34 | 130.98 | 4 | 318.62 | 0 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:1 | 5.0 | 1 / 1 | 2331.6 | 0.039 | 399.73 | 1831.13 | 58.83 | 77.12 | 1646 | 207 | 1.0 | 0 |
| dory | 30 | hotspot:1 | 5.0 | 1 / 1 | 1181.14 | 0.076 | 205.94 | 793.58 | 37.11 | 607.43 | 0 | 0 | 1.0 | 6 |
| dory-facts | 30 | hotspot:1 | 5.0 | 1 / 1 | 228.8 | 0.393 | 51.19 | 119.75 | 4 | 375.28 | 0 | 0 | 1.0 | 0 |
| long-ssi | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 2235.59 | 0.043 | 349.01 | 1764.54 | 53.91 | 70.55 | 1598 | 196 | 1.0 | 0 |
| dory | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 1097.77 | 0.087 | 181.86 | 765.1 | 32.78 | 533.22 | 0 | 0 | 1.0 | 5 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 232.2 | 0.413 | 46.53 | 156.52 | 4 | 310.8 | 0 | 0 | 1.0 | 0 |
| long-ssi | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 4050.49 | 0.036 | 712.28 | 2962.83 | 91.44 | 120.6 | 4199 | 884 | 1.0 | 0 |
| dory | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 1788.45 | 0.081 | 219.07 | 1399.6 | 39.48 | 864.27 | 0 | 0 | 1.0 | 500 |
| dory-facts | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 441.24 | 0.326 | 83.09 | 295.64 | 4 | 548.82 | 0 | 0 | 1.0 | 625 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory | 8 | hotspot:0.9 | 5.0 | 6.12 | 0 | 0 | 4.75 | 5.12 | 0 | 18 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 2.17 | 0 | 0 | 0.79 | 1.17 | 1.58 | 4 |
| dory | 16 | hotspot:0 | 5.0 | 1.42 | 0 | 0 | 0.04 | 0.42 | 0 | 6 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1.69 | 0 | 0 | 0.04 | 0.69 | 0.08 | 4 |
| dory | 16 | hotspot:0.5 | 5.0 | 6.81 | 0 | 0 | 5.15 | 5.81 | 0 | 30 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 2.31 | 0 | 0 | 0.62 | 1.31 | 1.25 | 4 |
| dory | 16 | hotspot:0.9 | 5.0 | 11.62 | 0 | 0 | 9.81 | 10.62 | 0 | 34 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 4.33 | 0 | 0 | 1.96 | 3.33 | 3.15 | 4 |
| dory | 30 | hotspot:0 | 5.0 | 1.66 | 0.01 | 0.01 | 0.14 | 0.64 | 0 | 6 |
| dory-facts | 30 | hotspot:0 | 5.0 | 1.53 | 0.01 | 0.01 | 0.12 | 0.52 | 0.24 | 4 |
| dory | 30 | hotspot:0.25 | 5.0 | 3.26 | 0 | 0 | 1.58 | 2.26 | 0 | 34 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | 1.89 | 0.01 | 0.01 | 0.31 | 0.88 | 0.62 | 4 |
| dory | 30 | hotspot:0.5 | 5.0 | 10.04 | 0 | 0 | 7.93 | 9.04 | 0 | 52 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | 2.62 | 0 | 0 | 0.69 | 1.62 | 1.32 | 4 |
| dory | 30 | hotspot:0.75 | 5.0 | 14.73 | 0 | 0 | 12.58 | 13.73 | 0 | 72 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | 15.99 | 0.24 | 0.02 | 7.5 | 14.74 | 9.22 | 4 |
| dory | 30 | hotspot:0.9 | 5.0 | 47.38 | 0.89 | 0.1 | 16.73 | 45.49 | 0 | 106 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | 26.77 | 0.32 | 0.03 | 13.14 | 25.44 | 15.12 | 4 |
| dory | 30 | hotspot:1 | 5.0 | 57.77 | 2.66 | 0.82 | 19.32 | 54.11 | 0 | 106 |
| dory-facts | 30 | hotspot:1 | 5.0 | 31.02 | 0.14 | 0.01 | 15.61 | 29.88 | 18.07 | 4 |
| dory | 32 | hotspot:0.9 | 5.0 | 50.86 | 1.71 | 0.54 | 17.38 | 48.16 | 0 | 105 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | 25.57 | 0.11 | 0 | 13.45 | 24.46 | 15.44 | 4 |
| dory | 48 | hotspot:0.9 | 5.0 | 81.34 | 1.88 | 0.32 | 25.2 | 78.46 | 0 | 157 |
| dory-facts | 48 | hotspot:0.9 | 5.0 | 46.1 | 0.17 | 0.03 | 22.76 | 44.93 | 24.81 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
