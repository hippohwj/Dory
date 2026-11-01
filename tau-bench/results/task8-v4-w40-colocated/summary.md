| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 40 | hotspot:0 | 1.0 | 1 / 1 | 21.16 | 7.562 | 4.84 | 6.59 | 4 | 4.03 | 4 | 0 | 0.769 | 0 |
| long-ssi | 40 | hotspot:0 | 1.0 | 1 / 1 | 40.09 | 3.991 | 4.63 | 11.34 | 5.59 | 6.03 | 81 | 13 | 1.0 | 0 |
| dory | 40 | hotspot:0 | 1.0 | 1 / 1 | 35.77 | 4.473 | 5.85 | 11.53 | 4.67 | 17.88 | 0 | 0 | 1.0 | 0 |
| dory-facts | 40 | hotspot:0 | 1.0 | 1 / 1 | 26.64 | 6.007 | 5.86 | 8.86 | 4 | 17.28 | 0 | 0 | 1.0 | 0 |
| plain | 40 | hotspot:0.9 | 1.0 | 1 / 1 | 33.18 | 4.823 | 4.27 | 8.56 | 4 | 5.92 | 308 | 0 | 0.156 | 0 |
| long-ssi | 40 | hotspot:0.9 | 1.0 | 1 / 1 | 639.04 | 0.25 | 4.09 | 489.3 | 51.03 | 66.7 | 2508 | 1 | 1.0 | 0 |
| dory | 40 | hotspot:0.9 | 1.0 | 1 / 1 | 433.7 | 0.369 | 46.8 | 243.72 | 48.89 | 259.26 | 0 | 0 | 1.0 | 0 |
| dory-facts | 40 | hotspot:0.9 | 1.0 | 1 / 1 | 190.87 | 0.838 | 12.11 | 154.43 | 4 | 165.26 | 0 | 0 | 1.0 | 65 |
| plain | 40 | private | 1.0 | 1 / 1 | 22.18 | 7.213 | 5.19 | 6.81 | 4 | 4.01 | 1 | 1 | 1.0 | 0 |
| long-ssi | 40 | private | 1.0 | 1 / 1 | 21.87 | 7.317 | 4.16 | 5.21 | 4.15 | 4.15 | 6 | 6 | 1.0 | 0 |
| dory | 40 | private | 1.0 | 1 / 1 | 24.66 | 6.489 | 5.67 | 8.2 | 4 | 14.12 | 0 | 0 | 1.0 | 0 |
| dory-facts | 40 | private | 1.0 | 1 / 1 | 24.99 | 6.404 | 5.48 | 8.13 | 4 | 14.05 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 40 | hotspot:0 | 1.0 | 1.43 | 0.09 | 0.03 | 0.34 | 0.34 | 0 | 12 |
| dory-facts | 40 | hotspot:0 | 1.0 | 1.37 | 0.09 | 0.01 | 0.28 | 0.28 | 0.56 | 4 |
| dory | 40 | hotspot:0.9 | 1.0 | 26.28 | 2.84 | 0 | 22.44 | 22.44 | 0 | 180 |
| dory-facts | 40 | hotspot:0.9 | 1.0 | 17.81 | 5.56 | 0 | 11.24 | 11.24 | 22.32 | 4 |
| dory | 40 | private | 1.0 | 1.03 | 0.03 | 0.03 | 0 | 0 | 0 | 4 |
| dory-facts | 40 | private | 1.0 | 1.01 | 0.01 | 0.01 | 0 | 0 | 0 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
