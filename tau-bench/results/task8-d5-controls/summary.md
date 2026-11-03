| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 48 | hotspot:0 | 5.0 | 1 / 1 | 62.32 | 2.311 | 20.3 | 21.5 | 4 | 4.03 | 5 | 0 | 0.757 | 0 |
| long-ssi | 48 | hotspot:0 | 5.0 | 1 / 1 | 745.52 | 0.193 | 24.94 | 370.34 | 12.9 | 13.86 | 355 | 290 | 1.0 | 0 |
| dory | 48 | hotspot:0 | 5.0 | 1 / 1 | 101.18 | 1.423 | 20.84 | 32.28 | 4.68 | 18.01 | 0 | 0 | 1.0 | 0 |
| dory-facts | 48 | hotspot:0 | 5.0 | 1 / 1 | 63.51 | 2.267 | 20.28 | 22.84 | 4 | 17.82 | 0 | 0 | 1.0 | 0 |
| plain | 48 | private | 5.0 | 1 / 1 | 62.42 | 2.307 | 20.25 | 21.58 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| long-ssi | 48 | private | 5.0 | 1 / 1 | 731.89 | 0.197 | 20.06 | 252.15 | 10.44 | 10.44 | 232 | 232 | 1.0 | 0 |
| dory | 48 | private | 5.0 | 1 / 1 | 63.23 | 2.277 | 20.31 | 22.25 | 4 | 14.94 | 0 | 0 | 1.0 | 0 |
| dory-facts | 48 | private | 5.0 | 1 / 1 | 63.63 | 2.263 | 20.27 | 22.34 | 4 | 15.17 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 48 | hotspot:0 | 5.0 | 1.49 | 0.15 | 0.12 | 0.34 | 0.34 | 0 | 10 |
| dory-facts | 48 | hotspot:0 | 5.0 | 1.52 | 0.24 | 0.19 | 0.26 | 0.28 | 0.53 | 4 |
| dory | 48 | private | 5.0 | 1.24 | 0.24 | 0.24 | 0 | 0 | 0 | 4 |
| dory-facts | 48 | private | 5.0 | 1.29 | 0.29 | 0.29 | 0 | 0 | 0 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
