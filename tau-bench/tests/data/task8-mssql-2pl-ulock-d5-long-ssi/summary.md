| method | C | policy | d | valid / runs | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 1 | hotspot:0.9 | 5.0 | 1 / 1 | 62.93 | 0.048 | 20.09 | 22.51 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| long-ssi | 8 | hotspot:0.9 | 5.0 | 1 / 1 | 236.28 | 0.102 | 70.11 | 85.11 | 4.46 | 4.67 | 5 | 5 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0 | 5.0 | 1 / 1 | 152.0 | 0.316 | 20.11 | 80.11 | 6.12 | 6.83 | 34 | 32 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.5 | 5.0 | 1 / 1 | 389.32 | 0.123 | 63.61 | 230.42 | 5.42 | 6 | 28 | 24 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | 1 / 1 | 463.17 | 0.104 | 150.62 | 187.41 | 4.77 | 5.15 | 18 | 18 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0 | 5.0 | 1 / 1 | 177.0 | 0.508 | 22.19 | 98.75 | 6.2 | 6.93 | 66 | 58 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.25 | 5.0 | 1 / 1 | 274.02 | 0.328 | 42.17 | 114.22 | 6 | 6.67 | 60 | 50 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.5 | 5.0 | 1 / 1 | 526.13 | 0.171 | 108.95 | 216.88 | 5.33 | 5.79 | 41 | 35 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.75 | 5.0 | 1 / 1 | 678.41 | 0.133 | 189.82 | 270.63 | 4.76 | 5.01 | 23 | 20 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 5.0 | 1 / 1 | 816.21 | 0.11 | 280.53 | 303.01 | 4.13 | 4.19 | 5 | 4 | 1.0 | 0 |
| long-ssi | 30 | hotspot:1 | 5.0 | 1 / 1 | 917.64 | 0.098 | 300.59 | 300.69 | 4.02 | 4.03 | 1 | 1 | 1.0 | 0 |
| long-ssi | 32 | hotspot:0.9 | 5.0 | 1 / 1 | 868.74 | 0.111 | 270.72 | 320.86 | 4.11 | 4.16 | 4 | 2 | 1.0 | 0 |
| long-ssi | 48 | hotspot:0.9 | 5.0 | 1 / 1 | 1318.59 | 0.109 | 422.54 | 483.62 | 4.45 | 4.62 | 24 | 21 | 1.0 | 0 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.
