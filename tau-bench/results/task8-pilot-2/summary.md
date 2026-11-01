| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 10 | hotspot:0 | 1.0 | 1 / 1 | 16.87 | 2.371 | 4.1 | 4.42 | 4 | 4.72 | 29 | 14 | 0.975 | 0 |
| long-ssi | 10 | hotspot:0 | 1.0 | 1 / 1 | 175.2 | 0.228 | 4.03 | 126.68 | 21.3 | 22.2 | 182 | 181 | 1.0 | 0 |
| dory | 10 | hotspot:0 | 1.0 | 1 / 1 | 19.41 | 2.061 | 4.08 | 4.95 | 4.05 | 15.85 | 0 | 0 | 1.0 | 0 |
| dory-facts | 10 | hotspot:0 | 1.0 | 1 / 1 | 17.79 | 2.248 | 4.08 | 5.1 | 4 | 16.02 | 0 | 0 | 1.0 | 0 |
| plain | 10 | hotspot:1 | 1.0 | 1 / 1 | 16.75 | 2.389 | 4.08 | 4.34 | 4 | 4.55 | 22 | 0 | 0.1 | 0 |
| long-ssi | 10 | hotspot:1 | 1.0 | 1 / 1 | 183.77 | 0.218 | 4.03 | 130.66 | 18.25 | 23 | 190 | 0 | 1.0 | 0 |
| dory | 10 | hotspot:1 | 1.0 | 1 / 1 | 91.04 | 0.439 | 22.4 | 22.46 | 19.75 | 93.15 | 0 | 0 | 1.0 | 0 |
| dory-facts | 10 | hotspot:1 | 1.0 | 1 / 1 | 19.05 | 2.099 | 4.12 | 5.87 | 4 | 31.75 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 10 | hotspot:0 | 1.0 | 1.43 | 0.4 | 0.4 | 0.03 | 0.03 | 0 | 6 |
| dory-facts | 10 | hotspot:0 | 1.0 | 1.43 | 0.38 | 0.38 | 0.03 | 0.05 | 0.05 | 4 |
| dory | 10 | hotspot:1 | 1.0 | 8.95 | 0.07 | 0 | 7.88 | 7.88 | 0 | 22 |
| dory-facts | 10 | hotspot:1 | 1.0 | 2.88 | 0.3 | 0 | 1.57 | 1.57 | 3.15 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
