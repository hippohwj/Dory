| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 48 | hotspot:0 | 5.0 | 1 / 1 | 145.7 | 0.988 | 20.66 | 60.03 | 5.62 | 6.11 | 76 | 5 | 1.0 | 0 |
| dory | 48 | hotspot:0 | 5.0 | 1 / 1 | 112.67 | 1.278 | 20.93 | 32.28 | 4.71 | 17.65 | 0 | 0 | 1.0 | 0 |
| long-ssi | 48 | private | 5.0 | 1 / 1 | 81.31 | 1.771 | 20.17 | 20.9 | 4.14 | 4.14 | 5 | 5 | 1.0 | 0 |
| dory | 48 | private | 5.0 | 1 / 1 | 63.25 | 2.277 | 20.29 | 22.15 | 4 | 14.06 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 48 | hotspot:0 | 5.0 | 1.38 | 0.03 | 0.01 | 0.35 | 0.35 | 0 | 12 |
| dory | 48 | private | 5.0 | 1.01 | 0.01 | 0.01 | 0 | 0 | 0 | 4 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
