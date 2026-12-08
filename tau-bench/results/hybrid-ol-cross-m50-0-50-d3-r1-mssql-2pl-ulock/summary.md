| method | requests | policy | d | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 10 | hotspot:0.8 | 3.0 | 0.03333333333333333 | 70 | 1 / 1 | 10 | 0 | 0 | 100.0% | -0.0007 | pass | 282.07 | 1 | 0 | 12.54 | 14.59 | 4 | 4 | 0 | 1.0 |
| long-ssi | 20 | hotspot:0.8 | 3.0 | 0.06666666666666667 | 50 | 1 / 1 | 20 | 0 | 0 | 100.0% | -0.0003 | pass | 297.08 | 2 | 0 | 12.33 | 12.36 | 4 | 4 | 0 | 1.0 |
| long-ssi | 20 | hotspot:0.8 | 3.0 | 0.06666666666666667 | 90 | 1 / 1 | 20 | 0 | 0 | 100.0% | -0.0003 | pass | 297.09 | 2 | 0 | 12.34 | 12.38 | 4 | 4 | 0 | 1.0 |
| long-ssi | 30 | hotspot:0.8 | 3.0 | 0.1 | 70 | 1 / 1 | 30 | 0 | 0 | 100.0% | 0.0 | pass | 302.11 | 2 | 0 | 12.25 | 12.12 | 4 | 4 | 0 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.1 | 42000.0 | 0 | 1191.7 | 5250.0 | 1190.5 | 3815 | 1190.5 | 0 | 0 | 0 | 6880.79 | 7550.99 | 1887.748 | 378.2 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.2 | 29885.6 | 571 | 1480.0 | 5402.1 | 1478.1 | 2596 | 1481.2 | 0 | 0 | 0 | 4358.57 | 5074.64 | 1268.661 | 386.4 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.1 | 47612.5 | 31820 | 13731.7 | 37459.7 | 13730.3 | 32613 | 12784.6 | 0 | 0 | 0 | 6793.2 | 7896.34 | 1974.085 | 525.5 |
| long-ssi | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 35968.6 | 28806 | 18549.3 | 54246.1 | 18547.6 | 34719 | 17239.7 | 0 | 0 | 0 | 4884.03 | 5805.3 | 1451.326 | 492.7 |

Feasible range: 10 requests, hotspot:0.8, d 3, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.0333333 | all |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.0333333 | pass, 42000 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.0333333 | 1 / 1 | 42000 | 70 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 70 | 1 / 1 | 0.0333333 |

Feasible range: 20 requests, hotspot:0.8, d 3, OLTP open loop, think 0.1 s

| passing: rate /s | 50 threads | 90 threads |
|---|---|---|
| 0.0666667 | all | all |

| long-ssi: rate /s | 50 threads | 90 threads |
|---|---|---|
| 0.0666667 | pass, 29885.6 tpm | pass, 47612.5 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.0666667 | 2 / 2 | 47612.5 | 90 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 50 | 1 / 1 | 0.0666667 |
| long-ssi | 90 | 1 / 1 | 0.0666667 |

Feasible range: 30 requests, hotspot:0.8, d 3, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.1 | all |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.1 | pass, 35968.6 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.1 | 1 / 1 | 35968.6 | 70 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 70 | 1 / 1 | 0.1 |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
