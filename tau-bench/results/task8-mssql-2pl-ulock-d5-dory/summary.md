| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.71 | 0.049 | 20.16 | 20.4 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| dory | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 244.04 | 0.098 | 80.7 | 100.89 | 13.42 | 65.96 | 0 | 0 | 1.0 | 0 |
| dory | 16 | hotspot:0 | 5.0 | 1 / 1 | 82.6 | 0.581 | 20.21 | 22.54 | 4.08 | 17.73 | 0 | 0 | 1.0 | 0 |
| dory | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 334.59 | 0.143 | 66.24 | 141.13 | 14.04 | 67.65 | 0 | 0 | 1.0 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 457.92 | 0.105 | 147.7 | 188.99 | 24.21 | 119.29 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0 | 5.0 | 1 / 1 | 75.21 | 1.197 | 20.26 | 30.36 | 4.29 | 23.46 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 216.1 | 0.416 | 23.59 | 131.09 | 7.02 | 36.73 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 506.76 | 0.178 | 31.51 | 263.24 | 18.38 | 89.33 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 668.63 | 0.135 | 126.05 | 307.91 | 28.56 | 140.09 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 832.56 | 0.108 | 255.03 | 374.11 | 41.8 | 209.91 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:1 | 5.0 | 1 / 1 | 940.8 | 0.096 | 312.75 | 358.71 | 51.02 | 249.66 | 0 | 0 | 1.0 | 0 |
| dory | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 884.33 | 0.109 | 212.1 | 410.52 | 41.4 | 204.03 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory | 8 | hotspot:0.9 | 5.0 | 6.17 | 0 | 0 | 4.71 | 5.17 | 0 | 22 |
| dory | 16 | hotspot:0 | 5.0 | 1.29 | 0 | 0 | 0.04 | 0.29 | 0 | 6 |
| dory | 16 | hotspot:0.5 | 5.0 | 6.33 | 0 | 0 | 5.02 | 5.33 | 0 | 28 |
| dory | 16 | hotspot:0.9 | 5.0 | 11.54 | 0 | 0 | 10.1 | 10.54 | 0 | 40 |
| dory | 30 | hotspot:0 | 5.0 | 1.83 | 0 | 0 | 0.14 | 0.83 | 0 | 6 |
| dory | 30 | hotspot:0.25 | 5.0 | 3.18 | 0.01 | 0.01 | 1.51 | 2.17 | 0 | 34 |
| dory | 30 | hotspot:0.5 | 5.0 | 8.46 | 0 | 0 | 7.19 | 7.46 | 0 | 54 |
| dory | 30 | hotspot:0.75 | 5.0 | 13.57 | 0.01 | 0.01 | 12.28 | 12.56 | 0 | 62 |
| dory | 30 | hotspot:0.9 | 5.0 | 20.61 | 0 | 0 | 18.9 | 19.61 | 0 | 76 |
| dory | 30 | hotspot:1 | 5.0 | 24.53 | 0 | 0 | 23.51 | 23.53 | 0 | 78 |
| dory | 32 | hotspot:0.9 | 5.0 | 20.01 | 0 | 0 | 18.7 | 19.01 | 0 | 84 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
