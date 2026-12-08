| method | requests | policy | d | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 10 | hotspot:0.5 | 5.0 | 0.03333333333333333 | 70 | 1 / 1 | 2 | 8 | 8 | 20.0% | 0.0081 | FAIL | 320.33 | 4 | 0 | 93.11 | 100.1 | 18.5 | 23.9 | 54 | 1.0 |
| long-ssi | 20 | hotspot:0.5 | 5.0 | 0.06666666666666667 | 50 | 1 / 1 | 4 | 16 | 16 | 20.0% | 0.0174 | FAIL | 350.23 | 7 | 0 | 93.07 | 100.06 | 18.55 | 23.95 | 108 | 1.0 |
| long-ssi | 20 | hotspot:0.5 | 5.0 | 0.06666666666666667 | 70 | 1 / 1 | 4 | 16 | 16 | 20.0% | 0.0174 | FAIL | 350.27 | 7 | 0 | 93.11 | 100.13 | 18.55 | 23.95 | 108 | 1.0 |
| long-ssi | 20 | hotspot:0.5 | 5.0 | 0.06666666666666667 | 90 | 1 / 1 | 2 | 18 | 18 | 10.0% | 0.0174 | FAIL | 385.03 | 7 | 0 | 97.34 | 100.13 | 19.4 | 25.15 | 115 | 1.0 |
| long-ssi | 30 | hotspot:0.5 | 5.0 | 0.1 | 70 | 1 / 1 | 5 | 25 | 25 | 16.7% | 0.0267 | FAIL | 365.43 | 11 | 0 | 95.33 | 100.09 | 19 | 24.57 | 167 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | hotspot:0.5 | 0.03333333333333333 | open | 70 | 0.1 | 42000.0 | 39333.8 | 0 | 124.1 | 651.6 | 122.3 | 2012 | 122.3 | 0 | 0 | 0 | 5244.88 | 7867.5 | 1966.875 | 424.6 |
| long-ssi | hotspot:0.5 | 0.06666666666666667 | open | 50 | 0.1 | 30000.0 | 25696.9 | 0 | 34.9 | 2.9 | 33.4 | 1131 | 33.4 | 0 | 0 | 0 | 3814.19 | 5572.51 | 1393.128 | 423.1 |
| long-ssi | hotspot:0.5 | 0.06666666666666667 | open | 70 | 0.1 | 42000.0 | 35972.4 | 0 | 203.5 | 1515.7 | 201.6 | 2081 | 201.6 | 0 | 0 | 0 | 5338.27 | 7798.2 | 1949.549 | 414.7 |
| long-ssi | hotspot:0.5 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 42074.3 | 0 | 29135.2 | 67341.5 | 29132.6 | 40156 | 29132.6 | 0 | 0 | 0 | 6242.05 | 9118.01 | 2279.503 | 551.1 |
| long-ssi | hotspot:0.5 | 0.1 | open | 70 | 0.1 | 42000.0 | 34479.3 | 0 | 1721.3 | 3938.9 | 1718.8 | 2211 | 1718.8 | 0 | 0 | 0 | 5294.73 | 7674.77 | 1918.693 | 596.7 |

Feasible range: 10 requests, hotspot:0.5, d 5, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.0333333 | none |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.0333333 | FAIL, 20% completed, backlog +0.0081/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.0333333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 70 | 0 / 1 | no feasible point |

Feasible range: 20 requests, hotspot:0.5, d 5, OLTP open loop, think 0.1 s

| passing: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | none | none | none |

| long-ssi: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | FAIL, 20% completed, backlog +0.0174/s | FAIL, 20% completed, backlog +0.0174/s | FAIL, 10% completed, backlog +0.0174/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.0666667 | 0 / 3 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 50 | 0 / 1 | no feasible point |
| long-ssi | 70 | 0 / 1 | no feasible point |
| long-ssi | 90 | 0 / 1 | no feasible point |

Feasible range: 30 requests, hotspot:0.5, d 5, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.1 | none |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.1 | FAIL, 17% completed, backlog +0.0267/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.1 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 70 | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
