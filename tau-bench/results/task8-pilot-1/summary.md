| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 10 | hotspot:0 | 1.0 | 1 / 1 | 16.8 | 2.381 | 4.08 | 4.4 | 4 | 4.4 | 16 | 10 | 0.975 | 0 |
| long-ssi | 10 | hotspot:0 | 1.0 | 1 / 1 | 184.23 | 0.217 | 4.03 | 131.07 | 21.7 | 23 | 190 | 188 | 1.0 | 0 |
| dory | 10 | hotspot:0 | 1.0 | 1 / 1 | 19.24 | 2.079 | 4.08 | 4.93 | 4.05 | 15.45 | 0 | 0 | 1.0 | 0 |
| dory-facts | 10 | hotspot:0 | 1.0 | 1 / 1 | 17.53 | 2.281 | 4.08 | 4.74 | 4 | 15.45 | 0 | 0 | 1.0 | 0 |
| plain | 10 | hotspot:1 | 1.0 | 1 / 1 | 16.77 | 2.385 | 4.08 | 4.36 | 4 | 4.55 | 22 | 0 | 0.1 | 0 |
| long-ssi | 10 | hotspot:1 | 1.0 | 1 / 1 | 183.81 | 0.218 | 4.03 | 130.7 | 18.25 | 23 | 190 | 0 | 1.0 | 0 |
| dory | 10 | hotspot:1 | 1.0 | 1 / 1 | 90.93 | 0.44 | 22.4 | 25.11 | 19.75 | 93.45 | 0 | 0 | 1.0 | 0 |
| dory-facts | 10 | hotspot:1 | 1.0 | 1 / 1 | 18.66 | 2.144 | 4.11 | 5.68 | 4 | 30.5 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 10 | hotspot:0 | 1.0 | 1.32 | 0.3 | 0.3 | 0.03 | 0.03 | 0 | 6 |
| dory-facts | 10 | hotspot:0 | 1.0 | 1.32 | 0.3 | 0.3 | 0.03 | 0.03 | 0.05 | 4 |
| dory | 10 | hotspot:1 | 1.0 | 9.03 | 0.15 | 0 | 7.88 | 7.88 | 0 | 30 |
| dory-facts | 10 | hotspot:1 | 1.0 | 2.83 | 0.38 | 0 | 1.45 | 1.45 | 2.9 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
