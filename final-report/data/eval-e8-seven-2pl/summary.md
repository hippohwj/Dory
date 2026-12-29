| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.01666666666666667 | 1500 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0 | pass | 551.26 | 1 | 0 | 11.52 | 14.02 | 5 | 4 | 0 | 1.0 |
| long-ssi | 40 | hotspot:0.8 | 0.0 | fake | 0.3333333333333333 | 1500 | 1 / 1 | 40 | 0 | 0 | 0 | 100.0% | 0.0959 | FAIL | 183.53 | 14 | 0 | 32.65 | 63.79 | 5.2 | 4.2 | 2 | 1.0 |
| long-ssi | 80 | hotspot:0.8 | 0.0 | fake | 0.6666666666666666 | 1500 | 1 / 1 | 32 | 48 | 48 | 0 | 40.0% | 0.4577 | FAIL | 217.0 | 56 | 0 | 78.17 | 100.69 | 4.76 | 3.96 | 10 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1 | 1 / 1 | 36 | 84 | 84 | 0 | 30.0% | 0.7788 | FAIL | 219.0 | 91 | 0 | 84.63 | 100.86 | 4.53 | 3.77 | 14 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 500 | 1 / 1 | 35 | 85 | 85 | 0 | 29.2% | 0.7863 | FAIL | 219.0 | 92 | 0 | 84.82 | 100.84 | 4.86 | 4.19 | 30 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1000 | 1 / 1 | 37 | 83 | 83 | 0 | 30.8% | 0.7762 | FAIL | 219.0 | 92 | 1 | 83.92 | 100.76 | 4.58 | 3.85 | 16 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1500 | 1 / 1 | 36 | 84 | 84 | 0 | 30.0% | 0.7765 | FAIL | 219.0 | 92 | 1 | 83.97 | 100.76 | 4.58 | 3.85 | 16 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 2000 | 1 / 1 | 36 | 84 | 84 | 0 | 30.0% | 0.7766 | FAIL | 219.0 | 92 | 0 | 83.99 | 100.77 | 4.58 | 3.85 | 16 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 2500 | 1 / 1 | 38 | 82 | 82 | 0 | 31.7% | 0.769 | FAIL | 219.0 | 92 | 0 | 84.21 | 100.84 | 4.55 | 3.77 | 13 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 3000 | 1 / 1 | 38 | 82 | 82 | 0 | 31.7% | 0.7761 | FAIL | 219.0 | 92 | 1 | 83.87 | 100.85 | 4.58 | 3.82 | 15 | 1.0 |
| long-ssi | 160 | hotspot:0.8 | 0.0 | fake | 1.333333333333333 | 1500 | 1 / 1 | 29 | 131 | 131 | 0 | 18.1% | 1.1503 | FAIL | 219.26 | 129 | 1 | 92.37 | 100.79 | 4.61 | 3.89 | 29 | 1.0 |
| long-ssi | 160 | hotspot:0.8 | 0.0 | fake | 1.666666666666667 | 1500 | 1 / 1 | 29 | 131 | 131 | 0 | 18.1% | 1.4585 | FAIL | 195.4 | 143 | 1 | 90.98 | 100.77 | 4.78 | 4.12 | 40 | 1.0 |
| long-ssi | 160 | hotspot:0.8 | 0.0 | fake | 2.0 | 1500 | 1 / 1 | 30 | 130 | 130 | 0 | 18.8% | 1.8359 | FAIL | 179.5 | 148 | 2 | 92.0 | 100.96 | 5.8 | 5.42 | 110 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | hotspot:0.8 | 0.01666666666666667 | open | 1500 | 1.0 | 90000.0 | 64368.1 | 255132 | 85897.3 | 181102.7 | 85896.5 | 255133 | 82482.9 | 0 | 0 | 0 |  |  | 0.0 | 783.8 |
| long-ssi | hotspot:0.8 | 0.3333333333333333 | open | 1500 | 1.0 | 90000.0 | 14952.7 | 134133 | 89293.9 | 167968.8 | 89292.2 | 134137 | 969.7 | 0 | 0 | 0 |  |  | 0.0 | 123.9 |
| long-ssi | hotspot:0.8 | 0.6666666666666666 | open | 1500 | 1.0 | 90000.0 | 11830.5 | 137103 | 118714.9 | 204014.1 | 118710.4 | 137109 | 5172.0 | 0 | 0 | 0 |  |  | 0.0 | 119.5 |
| long-ssi | hotspot:0.8 | 1.0 | open | 1 | 1.0 | 60.0 | 11.5 | 78 | 112400.1 | 198069.4 | 109013.8 | 84 | 32646.5 | 0 | 0 | 0 |  |  | 0.0 | 1.4 |
| long-ssi | hotspot:0.8 | 1.0 | open | 500 | 1.0 | 30000.0 | 4093.8 | 45044 | 118385.1 | 204410.5 | 118365.9 | 45052 | 6355.7 | 0 | 0 | 0 |  |  | 0.0 | 41.4 |
| long-ssi | hotspot:0.8 | 1.0 | open | 1000 | 1.0 | 60000.0 | 8145.3 | 90217 | 118080.6 | 204435.9 | 118070.4 | 90225 | 4758.0 | 0 | 0 | 0 |  |  | 0.0 | 119.0 |
| long-ssi | hotspot:0.8 | 1.0 | open | 1500 | 1.0 | 90000.0 | 11847.0 | 136646 | 119711.0 | 205624.6 | 119704.2 | 136654 | 5029.2 | 0 | 0 | 0 |  |  | 0.0 | 142.3 |
| long-ssi | hotspot:0.8 | 1.0 | open | 2000 | 1.0 | 120000.0 | 14893.5 | 185444 | 122572.3 | 207560.4 | 122567.0 | 185453 | 5384.4 | 0 | 0 | 0 |  |  | 0.0 | 246.2 |
| long-ssi | hotspot:0.8 | 1.0 | open | 2500 | 1.0 | 150000.0 | 17844.6 | 234588 | 124709.8 | 209018.2 | 124705.3 | 234598 | 6079.8 | 0 | 0 | 0 |  |  | 0.0 | 222.0 |
| long-ssi | hotspot:0.8 | 1.0 | open | 3000 | 1.0 | 180000.0 | 21362.9 | 281605 | 124885.7 | 209062.9 | 124882.1 | 281612 | 6564.4 | 0 | 0 | 0 |  |  | 0.0 | 276.3 |
| long-ssi | hotspot:0.8 | 1.333333333333333 | open | 1500 | 1.0 | 90000.0 | 11121.5 | 139252 | 124107.7 | 206854.6 | 124097.9 | 139262 | 12594.1 | 0 | 0 | 0 |  |  | 0.0 | 158.0 |
| long-ssi | hotspot:0.8 | 1.666666666666667 | open | 1500 | 1.0 | 90000.0 | 10249.1 | 110543 | 114331.6 | 184901.9 | 114319.9 | 110555 | 12503.7 | 0 | 0 | 0 |  |  | 0.0 | 141.3 |
| long-ssi | hotspot:0.8 | 2.0 | open | 1500 | 1.0 | 90000.0 | 9715.2 | 90871 | 106252.5 | 169715.8 | 106240.6 | 90882 | 10031.8 | 0 | 0 | 0 |  |  | 0.0 | 105.1 |

Feasible range: 10 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1500 threads |
|---|---|
| 0.0166667 | all |

| long-ssi: rate /s | 1500 threads |
|---|---|
| 0.0166667 | pass, 64368.1 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.0166667 | 1 / 1 | 64368.1 | 1500 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 1500 | 1 / 1 | 0.0166667 |

Feasible range: 40 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1500 threads |
|---|---|
| 0.333333 | none |

| long-ssi: rate /s | 1500 threads |
|---|---|
| 0.333333 | FAIL, 100% completed, backlog +0.0959/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.333333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 1500 | 0 / 1 | no feasible point |

Feasible range: 80 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1500 threads |
|---|---|
| 0.666667 | none |

| long-ssi: rate /s | 1500 threads |
|---|---|
| 0.666667 | FAIL, 40% completed, backlog +0.4577/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.666667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 1500 | 0 / 1 | no feasible point |

Feasible range: 120 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1 thread | 500 threads | 1000 threads | 1500 threads | 2000 threads | 2500 threads | 3000 threads |
|---|---|---|---|---|---|---|---|
| 1 | none | none | none | none | none | none | none |

| long-ssi: rate /s | 1 thread | 500 threads | 1000 threads | 1500 threads | 2000 threads | 2500 threads | 3000 threads |
|---|---|---|---|---|---|---|---|
| 1 | FAIL, 30% completed, backlog +0.7788/s | FAIL, 29% completed, backlog +0.7863/s | FAIL, 31% completed, backlog +0.7762/s | FAIL, 30% completed, backlog +0.7765/s | FAIL, 30% completed, backlog +0.7766/s | FAIL, 32% completed, backlog +0.769/s | FAIL, 32% completed, backlog +0.7761/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 1 | 0 / 7 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 1 | 0 / 1 | no feasible point |
| long-ssi | 500 | 0 / 1 | no feasible point |
| long-ssi | 1000 | 0 / 1 | no feasible point |
| long-ssi | 1500 | 0 / 1 | no feasible point |
| long-ssi | 2000 | 0 / 1 | no feasible point |
| long-ssi | 2500 | 0 / 1 | no feasible point |
| long-ssi | 3000 | 0 / 1 | no feasible point |

Feasible range: 160 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1500 threads |
|---|---|
| 1.33333 | none |
| 1.66667 | none |
| 2 | none |

| long-ssi: rate /s | 1500 threads |
|---|---|
| 1.33333 | FAIL, 18% completed, backlog +1.1503/s |
| 1.66667 | FAIL, 18% completed, backlog +1.4585/s |
| 2 | FAIL, 19% completed, backlog +1.8359/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 1.33333 | 0 / 1 | no feasible point |  |
| long-ssi | 1.66667 | 0 / 1 | no feasible point |  |
| long-ssi | 2 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 1500 | 0 / 3 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 256 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
