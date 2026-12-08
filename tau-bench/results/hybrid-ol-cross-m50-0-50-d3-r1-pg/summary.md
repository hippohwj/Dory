| method | requests | policy | d | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 10 | hotspot:0.8 | 3.0 | 0.03333333333333333 | 70 | 1 / 1 | 8 | 2 | 2 | 80.0% | 0.004 | FAIL | 304.7 | 3 | 0 | 40.2 | 101.82 | 3.8 | 31.2 | 272 | 0.0 |
| long-ssi | 10 | hotspot:0.8 | 3.0 | 0.03333333333333333 | 70 | 1 / 1 | 2 | 8 | 8 | 20.0% | 0.0081 | FAIL | 327.25 | 4 | 0 | 93.26 | 100.02 | 31.6 | 41.5 | 99 | 1.0 |
| plain | 20 | hotspot:0.8 | 3.0 | 0.06666666666666667 | 50 | 1 / 1 | 20 | 0 | 0 | 100.0% | 0.0005 | pass | 297.12 | 2 | 0 | 13.77 | 13.93 | 4 | 7.95 | 79 | 0.05 |
| long-ssi | 20 | hotspot:0.8 | 3.0 | 0.06666666666666667 | 50 | 1 / 1 | 3 | 17 | 17 | 15.0% | 0.0174 | FAIL | 340.02 | 7 | 0 | 93.14 | 100.02 | 31.45 | 41.45 | 199 | 1.0 |
| plain | 20 | hotspot:0.8 | 3.0 | 0.06666666666666667 | 90 | 1 / 1 | 17 | 3 | 3 | 85.0% | 0.0166 | FAIL | 303.8 | 5 | 0 | 42.25 | 101.82 | 3.85 | 29.85 | 517 | 0.0 |
| long-ssi | 20 | hotspot:0.8 | 3.0 | 0.06666666666666667 | 90 | 1 / 1 | 3 | 17 | 17 | 15.0% | 0.0174 | FAIL | 340.02 | 7 | 0 | 93.15 | 100.04 | 31.45 | 41.45 | 199 | 1.0 |
| plain | 30 | hotspot:0.8 | 3.0 | 0.1 | 70 | 1 / 1 | 29 | 1 | 1 | 96.7% | 0.0028 | FAIL | 302.12 | 4 | 0 | 19.71 | 48.4 | 3.97 | 15.27 | 338 | 0.103 |
| long-ssi | 30 | hotspot:0.8 | 3.0 | 0.1 | 70 | 1 / 1 | 5 | 25 | 25 | 16.7% | 0.0267 | FAIL | 360.02 | 11 | 0 | 94.54 | 100.03 | 31.73 | 41.73 | 300 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.0 | 41352.0 | 0 | 1.4 | 1.0 | 0.9 | 246 | 0.9 | 0 | 0 | 0 | 6774.64 | 7434.5 | 1858.626 | 370.9 |
| long-ssi | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.0 | 38502.9 | 0 | 1.8 | 1.6 | 1.0 | 240 | 1.0 | 0 | 0 | 0 | 6307.88 | 6922.28 | 1730.569 | 370.3 |
| plain | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.2 | 30000.1 | 0 | 1.6 | 1.3 | 1.0 | 172 | 1.0 | 0 | 0 | 0 | 4378.03 | 5097.53 | 1274.383 | 397.7 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.0 | 26469.1 | 0 | 1.7 | 1.5 | 0.8 | 176 | 0.8 | 0 | 0 | 0 | 3862.74 | 4497.56 | 1124.39 | 389.2 |
| plain | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 53323.2 | 0 | 2.6 | 1.4 | 1.9 | 389 | 1.9 | 0 | 0 | 0 | 7779.69 | 9058.07 | 2264.518 | 461.2 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 47644.2 | 0 | 3.4 | 1.6 | 2.6 | 388 | 2.6 | 0 | 0 | 0 | 6951.14 | 8093.38 | 2023.344 | 469.5 |
| plain | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 41704.7 | 0 | 1.7 | 1.4 | 1.0 | 240 | 1.0 | 0 | 0 | 0 | 5837.33 | 6949.12 | 1737.279 | 374.0 |
| long-ssi | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 34998.0 | 0 | 1.7 | 1.6 | 0.9 | 236 | 0.9 | 0 | 0 | 0 | 4898.6 | 5831.6 | 1457.9 | 357.1 |

Feasible range: 10 requests, hotspot:0.8, d 3, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.0333333 | none |

| plain: rate /s | 70 threads |
|---|---|
| 0.0333333 | FAIL, 80% completed, backlog +0.004/s |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.0333333 | FAIL, 20% completed, backlog +0.0081/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.0333333 | 0 / 1 | no feasible point |  |
| long-ssi | 0.0333333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 70 | 0 / 1 | no feasible point |
| long-ssi | 70 | 0 / 1 | no feasible point |

Feasible range: 20 requests, hotspot:0.8, d 3, OLTP open loop, think 0.1 s

| passing: rate /s | 50 threads | 90 threads |
|---|---|---|
| 0.0666667 | plain | none |

| plain: rate /s | 50 threads | 90 threads |
|---|---|---|
| 0.0666667 | pass, 30000.1 tpm | FAIL, 85% completed, backlog +0.0166/s |

| long-ssi: rate /s | 50 threads | 90 threads |
|---|---|---|
| 0.0666667 | FAIL, 15% completed, backlog +0.0174/s | FAIL, 15% completed, backlog +0.0174/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.0666667 | 1 / 2 | 30000.1 | 50 |
| long-ssi | 0.0666667 | 0 / 2 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 50 | 1 / 1 | 0.0666667 |
| plain | 90 | 0 / 1 | no feasible point |
| long-ssi | 50 | 0 / 1 | no feasible point |
| long-ssi | 90 | 0 / 1 | no feasible point |

Feasible range: 30 requests, hotspot:0.8, d 3, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.1 | none |

| plain: rate /s | 70 threads |
|---|---|
| 0.1 | FAIL, 97% completed, backlog +0.0028/s |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.1 | FAIL, 17% completed, backlog +0.0267/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.1 | 0 / 1 | no feasible point |  |
| long-ssi | 0.1 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 70 | 0 / 1 | no feasible point |
| long-ssi | 70 | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
