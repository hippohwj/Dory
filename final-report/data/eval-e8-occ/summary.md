| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.03333333333333333 | 70 | 1 / 1 | 2 | 8 | 8 | 0 | 20.0% | 0.0081 | FAIL | 320.54 | 4 | 0 | 92.15 | 100.01 | 38.5 | 37.5 | 89 | 1.0 |
| long-cache | 10 | hotspot:0.8 | 0.0 | fake | 0.03333333333333333 | 70 | 1 / 1 | 4 | 6 | 6 | 0 | 40.0% | 0.0124 | FAIL | 312.45 | 4 | 0 | 81.57 | 100.0 | 4.4 | 203.7 | 505 | 1.0 |
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 50 | 1 / 1 | 4 | 6 | 6 | 0 | 40.0% | 0.0517 | FAIL | 207.42 | 7 | 0 | 87.85 | 100.0 | 36.6 | 35.6 | 83 | 1.0 |
| long-cache | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 50 | 1 / 1 | 7 | 3 | 3 | 0 | 70.0% | 0.0569 | FAIL | 167.64 | 7 | 0 | 68.62 | 100.02 | 4.7 | 176.7 | 434 | 1.0 |
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 70 | 1 / 1 | 4 | 6 | 6 | 0 | 40.0% | 0.0517 | FAIL | 198.6 | 7 | 0 | 86.98 | 100.0 | 36.2 | 35.2 | 82 | 1.0 |
| long-cache | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 70 | 1 / 1 | 6 | 4 | 4 | 0 | 60.0% | 0.0545 | FAIL | 166.72 | 7 | 1 | 69.16 | 100.0 | 4.6 | 183.2 | 451 | 1.0 |
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 90 | 1 / 1 | 4 | 6 | 6 | 0 | 40.0% | 0.0517 | FAIL | 198.62 | 7 | 0 | 86.98 | 100.0 | 36.2 | 35.2 | 82 | 1.0 |
| long-cache | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 90 | 1 / 1 | 6 | 4 | 4 | 0 | 60.0% | 0.0557 | FAIL | 167.33 | 7 | 0 | 67.99 | 100.0 | 4.6 | 180.4 | 445 | 1.0 |
| long-ssi | 15 | hotspot:0.8 | 0.0 | fake | 0.1 | 70 | 1 / 1 | 6 | 9 | 9 | 0 | 40.0% | 0.0773 | FAIL | 220.55 | 11 | 0 | 91.0 | 100.0 | 37.27 | 36.27 | 126 | 1.0 |
| long-cache | 15 | hotspot:0.8 | 0.0 | fake | 0.1 | 70 | 1 / 1 | 9 | 6 | 6 | 0 | 60.0% | 0.083 | FAIL | 174.88 | 11 | 0 | 72.19 | 100.0 | 4.6 | 183.53 | 679 | 1.0 |
| long-ssi | 20 | hotspot:0.8 | 0.0 | fake | 0.1333333333333333 | 70 | 1 / 1 | 6 | 14 | 14 | 0 | 30.0% | 0.1014 | FAIL | 215.53 | 14 | 0 | 88.92 | 100.0 | 36.65 | 35.65 | 168 | 1.0 |
| long-cache | 20 | hotspot:0.8 | 0.0 | fake | 0.1333333333333333 | 70 | 1 / 1 | 13 | 7 | 7 | 0 | 65.0% | 0.0941 | FAIL | 183.33 | 13 | 0 | 66.21 | 100.0 | 4.7 | 165.4 | 813 | 1.0 |
| long-ssi | 20 | hotspot:0.8 | 0.0 | fake | 0.1666666666666667 | 70 | 1 / 1 | 7 | 13 | 13 | 0 | 35.0% | 0.1601 | FAIL | 202.0 | 17 | 0 | 90.75 | 100.0 | 37.25 | 36.25 | 170 | 1.0 |
| long-cache | 20 | hotspot:0.8 | 0.0 | fake | 0.1666666666666667 | 70 | 1 / 1 | 15 | 5 | 5 | 0 | 75.0% | 0.137 | FAIL | 155.2 | 15 | 0 | 60.71 | 100.0 | 4.75 | 157.4 | 772 | 1.0 |
| long-ssi | 25 | hotspot:0.8 | 0.0 | fake | 0.2 | 70 | 1 / 1 | 9 | 16 | 16 | 0 | 36.0% | 0.1831 | FAIL | 216.7 | 21 | 0 | 94.99 | 100.01 | 38.96 | 37.96 | 221 | 1.0 |
| long-cache | 25 | hotspot:0.8 | 0.0 | fake | 0.2 | 70 | 1 / 1 | 18 | 7 | 7 | 0 | 72.0% | 0.1578 | FAIL | 165.39 | 19 | 0 | 62.04 | 100.0 | 4.72 | 157.08 | 963 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.0 | 39308.0 | 0 | 3.6 | 1.3 | 3.1 | 439 | 3.1 | 0 | 0 | 0 |  |  | 0.0 | 418.2 |
| long-cache | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.0 | 40325.0 | 0 | 18.9 | 2.5 | 18.4 | 1694 | 18.4 | 5 | 0 | 0 |  |  | 0.0 | 564.0 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.0 | 21694.8 | 0 | 2.8 | 1.3 | 2.2 | 237 | 2.2 | 0 | 0 | 0 |  |  | 0.0 | 355.4 |
| long-cache | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.0 | 26840.4 | 0 | 6.8 | 3.5 | 6.1 | 275 | 6.1 | 5 | 0 | 0 |  |  | 0.0 | 415.7 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 70 | 0.1 | 42000.0 | 31722.1 | 0 | 3.4 | 2.6 | 2.8 | 343 | 2.8 | 0 | 0 | 0 |  |  | 0.0 | 361.3 |
| long-cache | hotspot:0.8 | 0.06666666666666667 | open | 70 | 0.1 | 42000.0 | 37786.4 | 0 | 7.9 | 5.3 | 7.4 | 373 | 7.4 | 5 | 0 | 0 |  |  | 0.0 | 482.5 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 40780.6 | 0 | 5.7 | 4.9 | 5.1 | 535 | 5.1 | 0 | 0 | 0 |  |  | 0.0 | 406.1 |
| long-cache | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 48405.0 | 0 | 6.7 | 5.5 | 6.2 | 566 | 6.2 | 5 | 0 | 0 |  |  | 0.0 | 587.6 |
| long-ssi | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 28565.2 | 0 | 5.3 | 5.2 | 4.7 | 446 | 4.7 | 0 | 0 | 0 |  |  | 0.0 | 421.1 |
| long-cache | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 36021.6 | 0 | 7.8 | 5.3 | 7.1 | 406 | 7.1 | 5 | 0 | 0 |  |  | 0.0 | 491.5 |
| long-ssi | hotspot:0.8 | 0.1333333333333333 | open | 70 | 0.1 | 42000.0 | 29229.8 | 0 | 4.8 | 5.0 | 4.1 | 401 | 4.1 | 0 | 0 | 0 |  |  | 0.0 | 398.1 |
| long-cache | hotspot:0.8 | 0.1333333333333333 | open | 70 | 0.1 | 42000.0 | 34358.0 | 0 | 8.9 | 5.0 | 8.2 | 437 | 8.2 | 16 | 0 | 0 |  |  | 0.0 | 405.7 |
| long-ssi | hotspot:0.8 | 0.1666666666666667 | open | 70 | 0.1 | 42000.0 | 24949.6 | 0 | 2.9 | 4.7 | 2.2 | 260 | 2.2 | 0 | 0 | 0 |  |  | 0.0 | 374.2 |
| long-cache | hotspot:0.8 | 0.1666666666666667 | open | 70 | 0.1 | 42000.0 | 32467.9 | 0 | 8.2 | 5.0 | 7.5 | 313 | 7.5 | 16 | 0 | 0 |  |  | 0.0 | 416.0 |
| long-ssi | hotspot:0.8 | 0.2 | open | 70 | 0.1 | 42000.0 | 24226.9 | 0 | 7.6 | 7.6 | 6.8 | 407 | 6.8 | 0 | 0 | 0 |  |  | 0.0 | 446.3 |
| long-cache | hotspot:0.8 | 0.2 | open | 70 | 0.1 | 42000.0 | 31735.7 | 0 | 12.2 | 13.6 | 11.3 | 403 | 11.3 | 21 | 0 | 0 |  |  | 0.0 | 422.1 |

Feasible range: 10 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0333333 |  | none |  |
| 0.0666667 | none | none | none |

| long-ssi: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0333333 |  | FAIL, 20% completed, backlog +0.0081/s |  |
| 0.0666667 | FAIL, 40% completed, backlog +0.0517/s | FAIL, 40% completed, backlog +0.0517/s | FAIL, 40% completed, backlog +0.0517/s |

| long-cache: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0333333 |  | FAIL, 40% completed, backlog +0.0124/s |  |
| 0.0666667 | FAIL, 70% completed, backlog +0.0569/s | FAIL, 60% completed, backlog +0.0545/s | FAIL, 60% completed, backlog +0.0557/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.0333333 | 0 / 1 | no feasible point |  |
| long-ssi | 0.0666667 | 0 / 3 | no feasible point |  |
| long-cache | 0.0333333 | 0 / 1 | no feasible point |  |
| long-cache | 0.0666667 | 0 / 3 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 50 | 0 / 1 | no feasible point |
| long-ssi | 70 | 0 / 2 | no feasible point |
| long-ssi | 90 | 0 / 1 | no feasible point |
| long-cache | 50 | 0 / 1 | no feasible point |
| long-cache | 70 | 0 / 2 | no feasible point |
| long-cache | 90 | 0 / 1 | no feasible point |

Feasible range: 15 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.1 | none |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.1 | FAIL, 40% completed, backlog +0.0773/s |

| long-cache: rate /s | 70 threads |
|---|---|
| 0.1 | FAIL, 60% completed, backlog +0.083/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.1 | 0 / 1 | no feasible point |  |
| long-cache | 0.1 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 70 | 0 / 1 | no feasible point |
| long-cache | 70 | 0 / 1 | no feasible point |

Feasible range: 20 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.133333 | none |
| 0.166667 | none |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.133333 | FAIL, 30% completed, backlog +0.1014/s |
| 0.166667 | FAIL, 35% completed, backlog +0.1601/s |

| long-cache: rate /s | 70 threads |
|---|---|
| 0.133333 | FAIL, 65% completed, backlog +0.0941/s |
| 0.166667 | FAIL, 75% completed, backlog +0.137/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.133333 | 0 / 1 | no feasible point |  |
| long-ssi | 0.166667 | 0 / 1 | no feasible point |  |
| long-cache | 0.133333 | 0 / 1 | no feasible point |  |
| long-cache | 0.166667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 70 | 0 / 2 | no feasible point |
| long-cache | 70 | 0 / 2 | no feasible point |

Feasible range: 25 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.2 | none |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.2 | FAIL, 36% completed, backlog +0.1831/s |

| long-cache: rate /s | 70 threads |
|---|---|
| 0.2 | FAIL, 72% completed, backlog +0.1578/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.2 | 0 / 1 | no feasible point |  |
| long-cache | 0.2 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 70 | 0 / 1 | no feasible point |
| long-cache | 70 | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
