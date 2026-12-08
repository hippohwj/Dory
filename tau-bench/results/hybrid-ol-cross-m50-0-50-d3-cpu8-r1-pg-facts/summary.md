| method | requests | policy | d | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi-facts | 10 | hotspot:0.8 | 3.0 | 0.03333333333333333 | 70 | 1 / 1 | 4 | 6 | 6 | 40.0% | 0.0121 | FAIL | 314.9 | 4 | 0 | 82.49 | 100.79 | 3.4 | 204 | 506 | 1.0 |
| long-ssi-facts | 20 | hotspot:0.8 | 3.0 | 0.06666666666666667 | 50 | 1 / 1 | 8 | 12 | 12 | 40.0% | 0.0221 | FAIL | 325.91 | 7 | 0 | 77.49 | 100.41 | 3.4 | 190.8 | 946 | 1.0 |
| long-ssi-facts | 20 | hotspot:0.8 | 3.0 | 0.06666666666666667 | 70 | 1 / 1 | 9 | 11 | 11 | 45.0% | 0.0221 | FAIL | 328.44 | 7 | 0 | 77.57 | 100.69 | 3.45 | 191.6 | 949 | 1.0 |
| long-ssi-facts | 20 | hotspot:0.8 | 3.0 | 0.06666666666666667 | 90 | 1 / 1 | 10 | 10 | 10 | 50.0% | 0.0235 | FAIL | 328.59 | 7 | 0 | 74.92 | 100.51 | 3.5 | 186.75 | 924 | 1.0 |
| long-ssi-facts | 30 | hotspot:0.8 | 3.0 | 0.1 | 70 | 1 / 1 | 12 | 18 | 18 | 40.0% | 0.0347 | FAIL | 333.34 | 11 | 0 | 78.3 | 100.78 | 3.4 | 191.6 | 1425 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi-facts | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.0 | 40012.6 | 0 | 3.7 | 1.3 | 3.0 | 309 | 3.0 | 0 | 0 | 0 | 6555.21 | 7193.7 | 1798.424 | 549.1 |
| long-ssi-facts | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.0 | 27614.4 | 0 | 4.4 | 1.6 | 3.6 | 210 | 3.6 | 0 | 0 | 0 | 4029.88 | 4692.17 | 1173.042 | 459.5 |
| long-ssi-facts | hotspot:0.8 | 0.06666666666666667 | open | 70 | 0.1 | 42000.0 | 38363.2 | 0 | 4.9 | 1.8 | 4.1 | 307 | 4.1 | 0 | 0 | 0 | 5600.2 | 6520.72 | 1630.179 | 471.2 |
| long-ssi-facts | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 49300.6 | 0 | 69.6 | 256.4 | 68.7 | 2800 | 68.7 | 3 | 0 | 0 | 7192.79 | 8374.73 | 2093.682 | 636.1 |
| long-ssi-facts | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 37799.4 | 0 | 6.5 | 2.2 | 5.6 | 374 | 5.6 | 0 | 0 | 0 | 5290.7 | 6298.38 | 1574.595 | 494.7 |

Feasible range: 10 requests, hotspot:0.8, d 3, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.0333333 | none |

| long-ssi-facts: rate /s | 70 threads |
|---|---|
| 0.0333333 | FAIL, 40% completed, backlog +0.0121/s |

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
| 0.0666667 | FAIL, 40% completed, backlog +0.0221/s | FAIL, 45% completed, backlog +0.0221/s | FAIL, 50% completed, backlog +0.0235/s |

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
| 0.1 | FAIL, 40% completed, backlog +0.0347/s |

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
