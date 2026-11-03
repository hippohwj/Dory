| method | C | policy | d | calls | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 20 | hotspot:0 | 5.0 | 3 | 1 / 1 | 46.53 | 1.29 | 15.3 | 15.8 | 3 | 4.05 | 3 | 0 | 0.95 | 0 |
| long-ssi | 20 | hotspot:0 | 5.0 | 3 | 1 / 1 | 90.41 | 0.664 | 15.28 | 30.28 | 3.55 | 4.73 | 11 | 2 | 1.0 | 0 |
| dory | 20 | hotspot:0 | 5.0 | 3 | 1 / 1 | 51.5 | 1.165 | 15.35 | 16.09 | 3.03 | 14.47 | 0 | 0 | 1.0 | 0 |
| dory-facts | 20 | hotspot:0 | 5.0 | 3 | 1 / 1 | 46.85 | 1.281 | 15.35 | 16.05 | 3 | 14.77 | 0 | 0 | 1.0 | 0 |
| plain | 20 | hotspot:0.5 | 5.0 | 3 | 1 / 1 | 46.4 | 1.293 | 15.2 | 16.03 | 3 | 5.1 | 66 | 0 | 0.417 | 0 |
| long-ssi | 20 | hotspot:0.5 | 5.0 | 3 | 1 / 1 | 559.21 | 0.107 | 15.29 | 424.91 | 16.9 | 22.53 | 278 | 0 | 1.0 | 0 |
| dory | 20 | hotspot:0.5 | 5.0 | 3 | 1 / 1 | 197.94 | 0.303 | 30.62 | 87.56 | 8.18 | 66.43 | 0 | 0 | 1.0 | 0 |
| dory-facts | 20 | hotspot:0.5 | 5.0 | 3 | 1 / 1 | 50.71 | 1.183 | 15.14 | 18.49 | 3 | 28.83 | 0 | 0 | 1.0 | 0 |
| plain | 20 | hotspot:0.75 | 5.0 | 3 | 1 / 1 | 46.37 | 1.294 | 15.18 | 15.94 | 3 | 4.92 | 55 | 0 | 0.317 | 0 |
| long-ssi | 20 | hotspot:0.75 | 5.0 | 3 | 1 / 1 | 709.19 | 0.085 | 15.2 | 561.67 | 22.55 | 30.07 | 391 | 0 | 1.0 | 0 |
| dory | 20 | hotspot:0.75 | 5.0 | 3 | 1 / 1 | 244.04 | 0.246 | 55.34 | 100.82 | 11.15 | 97.03 | 0 | 0 | 1.0 | 0 |
| dory-facts | 20 | hotspot:0.75 | 5.0 | 3 | 1 / 1 | 48.99 | 1.225 | 15.14 | 18.34 | 3 | 33.27 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | calls | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 20 | hotspot:0 | 5.0 | 3 | 1.07 | 0.03 | 0.02 | 0.03 | 0.03 | 0 | 4 |
| dory-facts | 20 | hotspot:0 | 5.0 | 3 | 1.12 | 0.07 | 0.02 | 0.05 | 0.05 | 0.05 | 3 |
| dory | 20 | hotspot:0.5 | 5.0 | 3 | 6.25 | 0.07 | 0 | 5.18 | 5.18 | 0 | 20 |
| dory-facts | 20 | hotspot:0.5 | 5.0 | 3 | 2.7 | 0.45 | 0 | 1.25 | 1.25 | 1.25 | 3 |
| dory | 20 | hotspot:0.75 | 5.0 | 3 | 9.3 | 0.15 | 0 | 8.15 | 8.15 | 0 | 24 |
| dory-facts | 20 | hotspot:0.75 | 5.0 | 3 | 2.95 | 0.38 | 0 | 1.57 | 1.57 | 1.57 | 3 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
