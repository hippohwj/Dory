| method | requests | policy | d | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 24 | hotspot:0.8 | 5.0 | 0.03333333333333333 | 70 | 1 / 1 | 5 | 19 | 19 | 25.0% | 0.007 | FAIL | 863.53 | 11 | 1 | 273.21 | 300.1 | 53.96 | 71.08 | 411 | 1.0 |
| long-ssi | 48 | hotspot:0.8 | 5.0 | 0.06666666666666667 | 50 | 1 / 1 | 9 | 39 | 39 | 22.5% | 0.0145 | FAIL | 900.03 | 21 | 0 | 272.34 | 300.08 | 54.35 | 71.44 | 820 | 1.0 |
| long-ssi | 48 | hotspot:0.8 | 5.0 | 0.06666666666666667 | 70 | 1 / 1 | 8 | 40 | 40 | 20.0% | 0.0145 | FAIL | 900.04 | 21 | 0 | 273.16 | 300.11 | 54.15 | 71.29 | 823 | 1.0 |
| long-ssi | 48 | hotspot:0.8 | 5.0 | 0.06666666666666667 | 90 | 1 / 1 | 4 | 44 | 44 | 10.0% | 0.0145 | FAIL | 990.03 | 21 | 0 | 288.68 | 300.09 | 56.98 | 75.19 | 874 | 1.0 |
| long-ssi | 72 | hotspot:0.8 | 5.0 | 0.1 | 70 | 1 / 1 | 15 | 57 | 57 | 25.0% | 0.0219 | FAIL | 951.77 | 31 | 0 | 276.31 | 300.07 | 54.54 | 71.88 | 1248 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.0 | 35018.8 | 0 | 17990.8 | 32422.1 | 17989.0 | 19627 | 17989.0 | 0 | 0 | 0 | 8190.4 | 9731.4 | 2432.851 | 893.7 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.0 | 23999.0 | 0 | 22.1 | 5.2 | 20.5 | 1374 | 20.5 | 0 | 0 | 0 | 5581.16 | 6664.0 | 1666.0 | 539.0 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 70 | 0.1 | 42000.0 | 33598.5 | 0 | 6823.8 | 10317.2 | 6822.0 | 6473 | 6822.0 | 0 | 0 | 0 | 7817.48 | 9334.35 | 2333.587 | 791.0 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 39271.2 | 0 | 113764.7 | 229731.9 | 113762.9 | 151724 | 113762.9 | 0 | 0 | 0 | 9139.42 | 10912.87 | 2728.217 | 1034.6 |
| long-ssi | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 31772.3 | 0 | 2613.9 | 8649.9 | 2612.0 | 5423 | 2612.0 | 0 | 0 | 0 | 6910.22 | 8537.74 | 2134.436 | 753.0 |

Feasible range: 24 requests, hotspot:0.8, d 5, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.0333333 | none |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.0333333 | FAIL, 25% completed, backlog +0.007/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.0333333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 70 | 0 / 1 | no feasible point |

Feasible range: 48 requests, hotspot:0.8, d 5, OLTP open loop, think 0.1 s

| passing: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | none | none | none |

| long-ssi: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | FAIL, 22% completed, backlog +0.0145/s | FAIL, 20% completed, backlog +0.0145/s | FAIL, 10% completed, backlog +0.0145/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.0666667 | 0 / 3 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 50 | 0 / 1 | no feasible point |
| long-ssi | 70 | 0 / 1 | no feasible point |
| long-ssi | 90 | 0 / 1 | no feasible point |

Feasible range: 72 requests, hotspot:0.8, d 5, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.1 | none |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.1 | FAIL, 25% completed, backlog +0.0219/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.1 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 70 | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 120 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
