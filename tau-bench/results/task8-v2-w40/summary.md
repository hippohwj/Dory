| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 40 | hotspot:0 | 1.0 | 1 / 1 | 43.23 | 3.701 | 4.92 | 9.15 | 4 | 7.18 | 509 | 320 | 0.831 | 0 |
| long-ssi | 40 | hotspot:0 | 1.0 | 1 / 1 | 86.61 | 1.847 | 7.49 | 46.75 | 12.62 | 13.45 | 378 | 316 | 1.0 | 0 |
| dory | 40 | hotspot:0 | 1.0 | 1 / 1 | 35.69 | 4.483 | 5.64 | 11.69 | 4.64 | 23.39 | 0 | 0 | 1.0 | 0 |
| dory-facts | 40 | hotspot:0 | 1.0 | 1 / 1 | 34.52 | 4.635 | 5.7 | 14.06 | 4 | 26.32 | 0 | 0 | 1.0 | 0 |
| plain | 40 | hotspot:0.9 | 1.0 | 1 / 1 | 47.17 | 3.392 | 4.89 | 23.95 | 4 | 8.21 | 674 | 16 | 0.144 | 0 |
| long-ssi | 40 | hotspot:0.9 | 1.0 | 1 / 1 | 724.91 | 0.221 | 4.38 | 550.09 | 54.66 | 71.53 | 2701 | 3 | 1.0 | 0 |
| dory | 40 | hotspot:0.9 | 1.0 | 1 / 1 | 497.58 | 0.322 | 48.5 | 283.54 | 47.85 | 270.04 | 0 | 0 | 1.0 | 11 |
| dory-facts | 40 | hotspot:0.9 | 1.0 | 1 / 1 | 299.18 | 0.535 | 18.07 | 205.15 | 4 | 238.14 | 0 | 0 | 1.0 | 70 |
| plain | 40 | private | 1.0 | 1 / 1 | 45.55 | 3.512 | 4.92 | 18.33 | 4 | 7.61 | 577 | 448 | 1.0 | 0 |
| long-ssi | 40 | private | 1.0 | 1 / 1 | 145.02 | 1.103 | 4.38 | 100.95 | 17.57 | 17.57 | 543 | 543 | 1.0 | 0 |
| dory | 40 | private | 1.0 | 1 / 1 | 40.11 | 3.989 | 5.38 | 13.53 | 4 | 21.98 | 0 | 0 | 1.0 | 0 |
| dory-facts | 40 | private | 1.0 | 1 / 1 | 47.74 | 3.351 | 5.33 | 25.49 | 4 | 28.62 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 40 | hotspot:0 | 1.0 | 2.84 | 1.52 | 1.43 | 0.32 | 0.32 | 0 | 12 |
| dory-facts | 40 | hotspot:0 | 1.0 | 3.59 | 2.29 | 2.16 | 0.3 | 0.3 | 0.6 | 4 |
| dory | 40 | hotspot:0.9 | 1.0 | 27.58 | 4.58 | 0.02 | 22.01 | 22.01 | 0 | 236 |
| dory-facts | 40 | hotspot:0.9 | 1.0 | 25.41 | 8.11 | 0.03 | 16.29 | 16.29 | 31.02 | 4 |
| dory | 40 | private | 1.0 | 2.99 | 1.99 | 1.99 | 0 | 0 | 0 | 4 |
| dory-facts | 40 | private | 1.0 | 4.65 | 3.65 | 3.65 | 0 | 0 | 0 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
