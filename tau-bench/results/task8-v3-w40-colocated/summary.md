| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 40 | hotspot:0 | 1.0 | 1 / 1 | 21.41 | 7.473 | 4.98 | 6.52 | 4 | 4.06 | 10 | 6 | 0.738 | 0 |
| long-ssi | 40 | hotspot:0 | 1.0 | 1 / 1 | 46.43 | 3.446 | 4.83 | 16.69 | 6.83 | 7.39 | 136 | 66 | 1.0 | 0 |
| dory | 40 | hotspot:0 | 1.0 | 1 / 1 | 34.96 | 4.577 | 5.35 | 10.22 | 4.7 | 18.07 | 0 | 0 | 1.0 | 0 |
| dory-facts | 40 | hotspot:0 | 1.0 | 1 / 1 | 27.28 | 5.866 | 5.91 | 9.07 | 4 | 17.79 | 0 | 0 | 1.0 | 0 |
| plain | 40 | hotspot:0.9 | 1.0 | 1 / 1 | 25.23 | 6.342 | 4.36 | 8.19 | 4 | 5.86 | 298 | 0 | 0.131 | 0 |
| long-ssi | 40 | hotspot:0.9 | 1.0 | 1 / 1 | 688.17 | 0.233 | 4.13 | 518.57 | 52.06 | 68.08 | 2563 | 1 | 1.0 | 0 |
| dory | 40 | hotspot:0.9 | 1.0 | 1 / 1 | 442.35 | 0.362 | 53.59 | 252.81 | 50.91 | 267.61 | 0 | 0 | 1.0 | 0 |
| dory-facts | 40 | hotspot:0.9 | 1.0 | 1 / 1 | 208.33 | 0.768 | 14.96 | 175.5 | 4 | 176.32 | 0 | 0 | 1.0 | 29 |
| plain | 40 | private | 1.0 | 1 / 1 | 20.6 | 7.768 | 4.65 | 6.52 | 4 | 4.06 | 10 | 7 | 1.0 | 0 |
| long-ssi | 40 | private | 1.0 | 1 / 1 | 41.58 | 3.848 | 4.22 | 12.92 | 5.9 | 5.9 | 76 | 76 | 1.0 | 0 |
| dory | 40 | private | 1.0 | 1 / 1 | 23.68 | 6.756 | 5.38 | 7.58 | 4 | 14.22 | 0 | 0 | 1.0 | 0 |
| dory-facts | 40 | private | 1.0 | 1 / 1 | 23.87 | 6.703 | 5.5 | 7.26 | 4 | 14.45 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 40 | hotspot:0 | 1.0 | 1.47 | 0.12 | 0.04 | 0.35 | 0.35 | 0 | 14 |
| dory-facts | 40 | hotspot:0 | 1.0 | 1.46 | 0.17 | 0.11 | 0.29 | 0.29 | 0.59 | 4 |
| dory | 40 | hotspot:0.9 | 1.0 | 26.99 | 2.54 | 0 | 23.46 | 23.46 | 0 | 226 |
| dory-facts | 40 | hotspot:0.9 | 1.0 | 19.01 | 5.99 | 0 | 12.01 | 12.01 | 23.95 | 4 |
| dory | 40 | private | 1.0 | 1.06 | 0.06 | 0.06 | 0 | 0 | 0 | 4 |
| dory-facts | 40 | private | 1.0 | 1.11 | 0.11 | 0.11 | 0 | 0 | 0 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
