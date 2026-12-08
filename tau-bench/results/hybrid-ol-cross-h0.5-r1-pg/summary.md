| method | requests | policy | d | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 10 | hotspot:0.5 | 5.0 | 0.03333333333333333 | 70 | 1 / 1 | 0 | 10 | 0 | 100.0% | -0.0003 | pass | 290.12 | 1 | 0 | 20.13 | 20.15 | 4 | 4.2 | 2 |  |
| long-ssi | 10 | hotspot:0.5 | 5.0 | 0.03333333333333333 | 70 | 1 / 1 | 2 | 8 | 8 | 20.0% | 0.0081 | FAIL | 320.13 | 4 | 0 | 93.04 | 100.03 | 18.6 | 24 | 54 | 1.0 |
| plain | 20 | hotspot:0.5 | 5.0 | 0.06666666666666667 | 50 | 1 / 1 | 2 | 18 | 0 | 100.0% | 0.0006 | pass | 305.11 | 2 | 0 | 20.13 | 20.19 | 4 | 4.05 | 1 | 0.0 |
| long-ssi | 20 | hotspot:0.5 | 5.0 | 0.06666666666666667 | 50 | 1 / 1 | 4 | 16 | 16 | 20.0% | 0.0174 | FAIL | 340.09 | 7 | 0 | 92.53 | 100.02 | 18.4 | 23.75 | 107 | 1.0 |
| plain | 20 | hotspot:0.5 | 5.0 | 0.06666666666666667 | 70 | 1 / 1 | 3 | 17 | 0 | 100.0% | 0.0006 | pass | 305.13 | 2 | 0 | 20.14 | 20.19 | 4 | 4.25 | 5 | 0.0 |
| long-ssi | 20 | hotspot:0.5 | 5.0 | 0.06666666666666667 | 70 | 1 / 1 | 4 | 16 | 16 | 20.0% | 0.0174 | FAIL | 340.1 | 7 | 0 | 92.54 | 100.03 | 18.4 | 23.75 | 107 | 1.0 |
| plain | 20 | hotspot:0.5 | 5.0 | 0.06666666666666667 | 90 | 1 / 1 | 2 | 18 | 0 | 100.0% | 0.0006 | pass | 305.12 | 2 | 0 | 20.14 | 20.17 | 4 | 4 | 0 | 0.0 |
| long-ssi | 20 | hotspot:0.5 | 5.0 | 0.06666666666666667 | 90 | 1 / 1 | 4 | 16 | 16 | 20.0% | 0.0174 | FAIL | 340.1 | 7 | 0 | 93.04 | 100.03 | 18.55 | 23.95 | 108 | 1.0 |
| plain | 30 | hotspot:0.5 | 5.0 | 0.1 | 70 | 1 / 1 | 7 | 23 | 0 | 100.0% | 0.0013 | pass | 310.12 | 3 | 0 | 20.14 | 20.16 | 4 | 4.5 | 15 | 0.143 |
| long-ssi | 30 | hotspot:0.5 | 5.0 | 0.1 | 70 | 1 / 1 | 5 | 25 | 25 | 16.7% | 0.0267 | FAIL | 365.03 | 11 | 0 | 94.88 | 100.04 | 18.9 | 24.4 | 165 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | hotspot:0.5 | 0.03333333333333333 | open | 70 | 0.1 | 42000.1 | 41999.9 | 0 | 1.9 | 1.2 | 1.1 | 195 | 1.1 | 0 | 0 | 10 | 5600.39 | 8400.79 | 2100.197 | 412.6 |
| long-ssi | hotspot:0.5 | 0.03333333333333333 | open | 70 | 0.1 | 42000.0 | 39359.3 | 0 | 2.3 | 1.7 | 1.4 | 229 | 1.4 | 0 | 0 | 0 | 5248.28 | 7872.6 | 1968.15 | 443.5 |
| plain | hotspot:0.5 | 0.06666666666666667 | open | 50 | 0.1 | 30000.0 | 29497.3 | 0 | 1.6 | 1.3 | 0.9 | 146 | 0.9 | 0 | 0 | 18 | 4378.29 | 6396.66 | 1599.166 | 422.4 |
| long-ssi | hotspot:0.5 | 0.06666666666666667 | open | 50 | 0.1 | 30000.0 | 26463.0 | 0 | 1.8 | 1.6 | 0.9 | 134 | 0.9 | 0 | 0 | 0 | 3927.9 | 5738.64 | 1434.661 | 407.6 |
| plain | hotspot:0.5 | 0.06666666666666667 | open | 70 | 0.1 | 42000.0 | 41293.8 | 0 | 1.9 | 1.3 | 1.2 | 232 | 1.2 | 0 | 0 | 17 | 6127.96 | 8951.78 | 2237.945 | 443.9 |
| long-ssi | hotspot:0.5 | 0.06666666666666667 | open | 70 | 0.1 | 42000.0 | 37047.5 | 0 | 2.1 | 1.7 | 1.2 | 233 | 1.2 | 0 | 0 | 0 | 5497.8 | 8031.25 | 2007.811 | 426.1 |
| plain | hotspot:0.5 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 53093.1 | 0 | 2.2 | 1.4 | 1.4 | 302 | 1.4 | 0 | 0 | 18 | 7876.77 | 11505.92 | 2876.48 | 386.4 |
| long-ssi | hotspot:0.5 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 47632.7 | 0 | 5.0 | 2.9 | 4.0 | 422 | 4.0 | 0 | 0 | 0 | 7066.68 | 10322.59 | 2580.648 | 548.1 |
| plain | hotspot:0.5 | 0.1 | open | 70 | 0.1 | 42000.0 | 40629.2 | 0 | 2.1 | 1.3 | 1.3 | 256 | 1.3 | 0 | 0 | 23 | 6239.11 | 9043.67 | 2260.918 | 438.0 |
| long-ssi | hotspot:0.5 | 0.1 | open | 70 | 0.1 | 42000.0 | 34517.0 | 0 | 2.6 | 2.1 | 1.6 | 234 | 1.6 | 0 | 0 | 0 | 5300.51 | 7683.15 | 1920.788 | 412.0 |

Feasible range: 10 requests, hotspot:0.5, d 5, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.0333333 | plain |

| plain: rate /s | 70 threads |
|---|---|
| 0.0333333 | pass, 41999.9 tpm |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.0333333 | FAIL, 20% completed, backlog +0.0081/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.0333333 | 1 / 1 | 41999.9 | 70 |
| long-ssi | 0.0333333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 70 | 1 / 1 | 0.0333333 |
| long-ssi | 70 | 0 / 1 | no feasible point |

Feasible range: 20 requests, hotspot:0.5, d 5, OLTP open loop, think 0.1 s

| passing: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | plain | plain | plain |

| plain: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | pass, 29497.3 tpm | pass, 41293.8 tpm | pass, 53093.1 tpm |

| long-ssi: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | FAIL, 20% completed, backlog +0.0174/s | FAIL, 20% completed, backlog +0.0174/s | FAIL, 20% completed, backlog +0.0174/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.0666667 | 3 / 3 | 53093.1 | 90 |
| long-ssi | 0.0666667 | 0 / 3 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 50 | 1 / 1 | 0.0666667 |
| plain | 70 | 1 / 1 | 0.0666667 |
| plain | 90 | 1 / 1 | 0.0666667 |
| long-ssi | 50 | 0 / 1 | no feasible point |
| long-ssi | 70 | 0 / 1 | no feasible point |
| long-ssi | 90 | 0 / 1 | no feasible point |

Feasible range: 30 requests, hotspot:0.5, d 5, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.1 | plain |

| plain: rate /s | 70 threads |
|---|---|
| 0.1 | pass, 40629.2 tpm |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.1 | FAIL, 17% completed, backlog +0.0267/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.1 | 1 / 1 | 40629.2 | 70 |
| long-ssi | 0.1 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 70 | 1 / 1 | 0.1 |
| long-ssi | 70 | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
