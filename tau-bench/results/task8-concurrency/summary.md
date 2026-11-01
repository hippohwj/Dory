| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 1 | hotspot:0.9 | 1.0 | 1 / 1 | 16.33 | 0.245 | 4.08 | 4.1 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| long-ssi | 1 | hotspot:0.9 | 1.0 | 1 / 1 | 16.14 | 0.248 | 4.03 | 4.05 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| dory | 1 | hotspot:0.9 | 1.0 | 1 / 1 | 16.33 | 0.245 | 4.08 | 4.1 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| dory-facts | 1 | hotspot:0.9 | 1.0 | 1 / 1 | 16.33 | 0.245 | 4.07 | 4.1 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| plain | 10 | hotspot:0.9 | 1.0 | 1 / 1 | 16.76 | 2.387 | 4.09 | 4.37 | 4 | 4.67 | 27 | 0 | 0.225 | 0 |
| long-ssi | 10 | hotspot:0.9 | 1.0 | 1 / 1 | 178.03 | 0.225 | 8.03 | 124.91 | 19.18 | 23.2 | 192 | 51 | 1.0 | 0 |
| dory | 10 | hotspot:0.9 | 1.0 | 1 / 1 | 80.72 | 0.496 | 18.72 | 22.66 | 16.25 | 75.55 | 0 | 0 | 1.0 | 0 |
| dory-facts | 10 | hotspot:0.9 | 1.0 | 1 / 1 | 18.57 | 2.154 | 4.11 | 5.43 | 4 | 27.4 | 0 | 0 | 1.0 | 0 |
| plain | 20 | hotspot:0.9 | 1.0 | 1 / 1 | 17.05 | 4.692 | 4.09 | 4.71 | 4 | 4.59 | 47 | 0 | 0.175 | 0 |
| long-ssi | 20 | hotspot:0.9 | 1.0 | 1 / 1 | 393.77 | 0.203 | 4.03 | 298.56 | 33.42 | 42.65 | 773 | 116 | 1.0 | 0 |
| dory | 20 | hotspot:0.9 | 1.0 | 1 / 1 | 155.09 | 0.516 | 37.02 | 50.26 | 30.27 | 146.07 | 0 | 0 | 1.0 | 0 |
| dory-facts | 20 | hotspot:0.9 | 1.0 | 1 / 1 | 23.48 | 3.407 | 4.13 | 10.73 | 4 | 42.71 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 1.0 | 1 / 1 | 18.45 | 6.505 | 4.08 | 5.32 | 4 | 5.26 | 151 | 1 | 0.158 | 0 |
| long-ssi | 30 | hotspot:0.9 | 1.0 | 1 / 1 | 593.27 | 0.202 | 4.03 | 455.98 | 47.33 | 61.17 | 1715 | 262 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 1.0 | 1 / 1 | 231.06 | 0.519 | 55.58 | 80.36 | 44.68 | 219.97 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 1.0 | 1 / 1 | 51.36 | 2.336 | 5.01 | 31.84 | 4 | 83.47 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 1.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory-facts | 1 | hotspot:0.9 | 1.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory | 10 | hotspot:0.9 | 1.0 | 7.2 | 0.07 | 0 | 6.12 | 6.12 | 0 | 30 |
| dory-facts | 10 | hotspot:0.9 | 1.0 | 2.5 | 0.3 | 0 | 1.2 | 1.2 | 2.4 | 4 |
| dory | 20 | hotspot:0.9 | 1.0 | 14.25 | 0.11 | 0 | 13.14 | 13.14 | 0 | 64 |
| dory-facts | 20 | hotspot:0.9 | 1.0 | 3.96 | 0.66 | 0.01 | 2.29 | 2.3 | 4.58 | 4 |
| dory | 30 | hotspot:0.9 | 1.0 | 21.72 | 0.37 | 0 | 20.34 | 20.35 | 0 | 114 |
| dory-facts | 30 | hotspot:0.9 | 1.0 | 8.59 | 2.36 | 0.02 | 5.23 | 5.23 | 10.28 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
