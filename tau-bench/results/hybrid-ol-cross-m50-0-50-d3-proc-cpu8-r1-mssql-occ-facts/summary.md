| method | requests | policy | d | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi-facts | 10 | hotspot:0.8 | 3.0 | 0.03333333333333333 | 70 | 1 / 1 | 3 | 7 | 7 | 30.0% | 0.0117 | FAIL | 310.03 | 4 | 0 | 82.36 | 101.45 | 3.4 | 203.6 | 505 | 1.0 |
| long-ssi-facts | 20 | hotspot:0.8 | 3.0 | 0.06666666666666667 | 50 | 1 / 1 | 9 | 11 | 11 | 45.0% | 0.0218 | FAIL | 319.96 | 7 | 0 | 76.62 | 100.99 | 3.45 | 189.6 | 939 | 1.0 |
| long-ssi-facts | 20 | hotspot:0.8 | 3.0 | 0.06666666666666667 | 70 | 1 / 1 | 9 | 11 | 11 | 45.0% | 0.0218 | FAIL | 322.25 | 7 | 0 | 76.89 | 101.09 | 3.45 | 190.4 | 943 | 1.0 |
| long-ssi-facts | 20 | hotspot:0.8 | 3.0 | 0.06666666666666667 | 90 | 1 / 1 | 9 | 11 | 11 | 45.0% | 0.0218 | FAIL | 319.98 | 7 | 0 | 76.81 | 101.35 | 3.45 | 190.2 | 942 | 1.0 |
| long-ssi-facts | 30 | hotspot:0.8 | 3.0 | 0.1 | 70 | 1 / 1 | 11 | 19 | 19 | 36.7% | 0.0344 | FAIL | 323.61 | 11 | 1 | 77.75 | 101.22 | 3.37 | 190.67 | 1419 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi-facts | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.0 | 40639.0 | 0 | 19.2 | 1.4 | 18.6 | 1207 | 18.6 | 8 | 0 | 0 | 6658.05 | 7306.58 | 1826.646 | 423.4 |
| long-ssi-facts | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.0 | 28124.2 | 0 | 9.2 | 1.4 | 8.5 | 360 | 8.5 | 24 | 0 | 0 | 4104.89 | 4779.56 | 1194.889 | 415.2 |
| long-ssi-facts | hotspot:0.8 | 0.06666666666666667 | open | 70 | 0.1 | 42000.0 | 39094.8 | 0 | 17.5 | 1.4 | 16.9 | 1064 | 16.9 | 24 | 0 | 0 | 5707.61 | 6645.83 | 1661.458 | 433.7 |
| long-ssi-facts | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 50624.0 | 0 | 24.2 | 1.5 | 23.6 | 1718 | 23.6 | 24 | 0 | 0 | 7386.5 | 8600.33 | 2150.082 | 538.6 |
| long-ssi-facts | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 38927.8 | 0 | 29.2 | 1.7 | 28.4 | 1441 | 28.4 | 40 | 0 | 0 | 5449.63 | 6487.64 | 1621.911 | 516.9 |

Feasible range: 10 requests, hotspot:0.8, d 3, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.0333333 | none |

| long-ssi-facts: rate /s | 70 threads |
|---|---|
| 0.0333333 | FAIL, 30% completed, backlog +0.0117/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi-facts | 0.0333333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi-facts | 70 | 0 / 1 | no feasible point |

Feasible range: 20 requests, hotspot:0.8, d 3, OLTP open loop, think 0.1 s

| passing: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | none | none | none |

| long-ssi-facts: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | FAIL, 45% completed, backlog +0.0218/s | FAIL, 45% completed, backlog +0.0218/s | FAIL, 45% completed, backlog +0.0218/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi-facts | 0.0666667 | 0 / 3 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi-facts | 50 | 0 / 1 | no feasible point |
| long-ssi-facts | 70 | 0 / 1 | no feasible point |
| long-ssi-facts | 90 | 0 / 1 | no feasible point |

Feasible range: 30 requests, hotspot:0.8, d 3, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.1 | none |

| long-ssi-facts: rate /s | 70 threads |
|---|---|
| 0.1 | FAIL, 37% completed, backlog +0.0344/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi-facts | 0.1 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi-facts | 70 | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
