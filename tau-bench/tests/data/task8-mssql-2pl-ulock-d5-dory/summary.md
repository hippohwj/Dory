| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 60.58 | 0.05 | 20.13 | 20.33 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| dory | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 243.06 | 0.099 | 60.92 | 119.44 | 12.08 | 55.71 | 0 | 0 | 1.0 | 0 |
| dory | 16 | hotspot:0 | 5.0 | 1 / 1 | 73.86 | 0.65 | 20.19 | 23.41 | 4.08 | 17.27 | 0 | 0 | 1.0 | 0 |
| dory | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 335.01 | 0.143 | 60.61 | 159.69 | 13.21 | 61.25 | 0 | 0 | 1.0 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 455.57 | 0.105 | 137.59 | 208.51 | 23.17 | 111.21 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0 | 5.0 | 1 / 1 | 84.9 | 1.06 | 20.2 | 30.25 | 4.29 | 21.21 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 226.36 | 0.398 | 21.75 | 136.31 | 6.98 | 34.01 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 506.03 | 0.178 | 32.35 | 271.96 | 19.89 | 96.43 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 670.26 | 0.134 | 146.7 | 322.69 | 29.24 | 143.48 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 832.06 | 0.108 | 221.8 | 363.26 | 41.42 | 204.13 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:1 | 5.0 | 1 / 1 | 942.19 | 0.096 | 272.03 | 390.72 | 48.2 | 236.96 | 0 | 0 | 1.0 | 0 |
| dory | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 880.38 | 0.109 | 248.1 | 423.82 | 40.42 | 199 | 0 | 0 | 1.0 | 0 |
| dory | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 1307.16 | 0.11 | 339.6 | 594.45 | 63.62 | 315.9 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory | 8 | hotspot:0.9 | 5.0 | 5.12 | 0 | 0 | 4.04 | 4.12 | 0 | 24 |
| dory | 16 | hotspot:0 | 5.0 | 1.25 | 0 | 0 | 0.04 | 0.25 | 0 | 6 |
| dory | 16 | hotspot:0.5 | 5.0 | 5.71 | 0 | 0 | 4.6 | 4.71 | 0 | 34 |
| dory | 16 | hotspot:0.9 | 5.0 | 10.69 | 0 | 0 | 9.58 | 9.69 | 0 | 44 |
| dory | 30 | hotspot:0 | 5.0 | 1.63 | 0 | 0 | 0.14 | 0.63 | 0 | 6 |
| dory | 30 | hotspot:0.25 | 5.0 | 2.94 | 0 | 0 | 1.49 | 1.94 | 0 | 32 |
| dory | 30 | hotspot:0.5 | 5.0 | 9.2 | 0 | 0 | 7.94 | 8.2 | 0 | 58 |
| dory | 30 | hotspot:0.75 | 5.0 | 13.89 | 0.01 | 0.01 | 12.62 | 12.88 | 0 | 70 |
| dory | 30 | hotspot:0.9 | 5.0 | 19.94 | 0 | 0 | 18.71 | 18.94 | 0 | 74 |
| dory | 30 | hotspot:1 | 5.0 | 23.27 | 0 | 0 | 22.1 | 22.27 | 0 | 80 |
| dory | 32 | hotspot:0.9 | 5.0 | 19.48 | 0 | 0 | 18.21 | 18.48 | 0 | 90 |
| dory | 48 | hotspot:0.9 | 5.0 | 31.15 | 0 | 0 | 29.81 | 30.15 | 0 | 130 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
