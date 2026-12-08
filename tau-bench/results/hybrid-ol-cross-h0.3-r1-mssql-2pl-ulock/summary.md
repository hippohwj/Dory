| method | requests | policy | d | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 10 | hotspot:0.3 | 5.0 | 0.03333333333333333 | 70 | 1 / 1 | 10 | 0 | 0 | 100.0% | -0.0006 | pass | 290.08 | 1 | 0 | 20.94 | 24.65 | 4 | 4 | 0 | 1.0 |
| long-ssi | 20 | hotspot:0.3 | 5.0 | 0.06666666666666667 | 50 | 1 / 1 | 20 | 0 | 0 | 100.0% | 0.0003 | pass | 305.08 | 2 | 0 | 20.45 | 20.47 | 4 | 4 | 0 | 1.0 |
| long-ssi | 20 | hotspot:0.3 | 5.0 | 0.06666666666666667 | 70 | 1 / 1 | 20 | 0 | 0 | 100.0% | 0.0003 | pass | 305.09 | 2 | 0 | 20.51 | 20.71 | 4 | 4 | 0 | 1.0 |
| long-ssi | 20 | hotspot:0.3 | 5.0 | 0.06666666666666667 | 90 | 1 / 1 | 20 | 0 | 0 | 100.0% | 0.0003 | pass | 305.1 | 2 | 0 | 20.6 | 20.71 | 4 | 4 | 0 | 1.0 |
| long-ssi | 30 | hotspot:0.3 | 5.0 | 0.1 | 70 | 1 / 1 | 30 | 0 | 0 | 100.0% | 0.001 | pass | 310.09 | 3 | 0 | 20.43 | 21.58 | 4 | 4 | 0 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | hotspot:0.3 | 0.03333333333333333 | open | 70 | 0.1 | 42000.1 | 41999.8 | 0 | 481.7 | 4420.1 | 479.3 | 2097 | 479.3 | 0 | 0 | 0 | 2520.6 | 4199.98 | 1049.995 | 463.3 |
| long-ssi | hotspot:0.3 | 0.06666666666666667 | open | 50 | 0.1 | 30000.0 | 29350.7 | 759 | 539.0 | 5411.9 | 536.1 | 1548 | 500.5 | 0 | 0 | 0 | 1314.4 | 2908.11 | 727.028 | 428.0 |
| long-ssi | hotspot:0.3 | 0.06666666666666667 | open | 70 | 0.1 | 42000.0 | 41088.5 | 1066 | 644.3 | 6096.2 | 641.4 | 2198 | 606.2 | 0 | 0 | 0 | 1837.24 | 4059.34 | 1014.836 | 435.4 |
| long-ssi | hotspot:0.3 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 52822.6 | 1390 | 1425.0 | 8746.1 | 1419.9 | 4273 | 1387.9 | 0 | 0 | 0 | 2362.0 | 5218.28 | 1304.57 | 584.5 |
| long-ssi | hotspot:0.3 | 0.1 | open | 70 | 0.1 | 42000.0 | 40632.7 | 0 | 763.3 | 6752.0 | 760.1 | 2617 | 760.1 | 0 | 0 | 0 | 1440.75 | 3591.03 | 897.757 | 439.4 |

Feasible range: 10 requests, hotspot:0.3, d 5, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.0333333 | all |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.0333333 | pass, 41999.8 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.0333333 | 1 / 1 | 41999.8 | 70 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 70 | 1 / 1 | 0.0333333 |

Feasible range: 20 requests, hotspot:0.3, d 5, OLTP open loop, think 0.1 s

| passing: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | all | all | all |

| long-ssi: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | pass, 29350.7 tpm | pass, 41088.5 tpm | pass, 52822.6 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.0666667 | 3 / 3 | 52822.6 | 90 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 50 | 1 / 1 | 0.0666667 |
| long-ssi | 70 | 1 / 1 | 0.0666667 |
| long-ssi | 90 | 1 / 1 | 0.0666667 |

Feasible range: 30 requests, hotspot:0.3, d 5, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.1 | all |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.1 | pass, 40632.7 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.1 | 1 / 1 | 40632.7 | 70 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 70 | 1 / 1 | 0.1 |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
