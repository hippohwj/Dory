| method | requests | policy | d | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory-facts | 10 | hotspot:0.8 | 3.0 | 0.03333333333333333 | 70 | 1 / 1 | 10 | 0 | 0 | 100.0% | -0.0004 | pass | 282.53 | 1 | 0 | 12.54 | 13.06 | 4 | 56 | 0 | 1.0 |
| dory-facts | 20 | hotspot:0.8 | 3.0 | 0.06666666666666667 | 50 | 1 / 1 | 20 | 0 | 0 | 100.0% | 0.0 | pass | 297.47 | 1 | 0 | 12.55 | 13.26 | 4 | 65.5 | 0 | 1.0 |
| dory-facts | 20 | hotspot:0.8 | 3.0 | 0.06666666666666667 | 90 | 1 / 1 | 20 | 0 | 0 | 100.0% | 0.0 | pass | 298.13 | 1 | 0 | 12.77 | 13.6 | 4 | 82.5 | 0 | 1.0 |
| dory-facts | 30 | hotspot:0.8 | 3.0 | 0.1 | 70 | 1 / 1 | 30 | 0 | 0 | 100.0% | 0.0003 | pass | 302.24 | 2 | 0 | 12.5 | 13.57 | 4 | 55.33 | 0 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory-facts | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.2 | 41999.9 | 1 | 2.9 | 2.0 | 1.9 | 220 | 1.9 | 0 | 0 | 0 | 6880.78 | 7550.98 | 1887.744 | 342.5 |
| dory-facts | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.1 | 30000.0 | 0 | 2.2 | 1.9 | 1.1 | 161 | 1.1 | 0 | 0 | 0 | 4378.01 | 5097.52 | 1274.38 | 386.6 |
| dory-facts | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.1 | 53999.9 | 0 | 15.5 | 95.5 | 14.5 | 424 | 14.5 | 0 | 0 | 0 | 7878.41 | 9173.02 | 2293.254 | 340.9 |
| dory-facts | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 41688.5 | 0 | 3.9 | 2.7 | 2.9 | 241 | 2.9 | 0 | 0 | 0 | 5835.06 | 6946.42 | 1736.605 | 374.7 |

| method | policy | rate /s | OLTP threads | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory-facts | hotspot:0.8 | 0.03333333333333333 | 70 | 5.2 | 0 | 0 | 4.2 | 4.2 | 8.4 | 4 |
| dory-facts | hotspot:0.8 | 0.06666666666666667 | 50 | 6.15 | 0 | 0 | 5.15 | 5.15 | 10.3 | 4 |
| dory-facts | hotspot:0.8 | 0.06666666666666667 | 90 | 7.85 | 0 | 0 | 6.85 | 6.85 | 13.7 | 4 |
| dory-facts | hotspot:0.8 | 0.1 | 70 | 5.13 | 0 | 0 | 4.13 | 4.13 | 8.27 | 4 |

Feasible range: 10 requests, hotspot:0.8, d 3, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.0333333 | all |

| dory-facts: rate /s | 70 threads |
|---|---|
| 0.0333333 | pass, 41999.9 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-facts | 0.0333333 | 1 / 1 | 41999.9 | 70 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-facts | 70 | 1 / 1 | 0.0333333 |

Feasible range: 20 requests, hotspot:0.8, d 3, OLTP open loop, think 0.1 s

| passing: rate /s | 50 threads | 90 threads |
|---|---|---|
| 0.0666667 | all | all |

| dory-facts: rate /s | 50 threads | 90 threads |
|---|---|---|
| 0.0666667 | pass, 30000 tpm | pass, 53999.9 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-facts | 0.0666667 | 2 / 2 | 53999.9 | 90 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-facts | 50 | 1 / 1 | 0.0666667 |
| dory-facts | 90 | 1 / 1 | 0.0666667 |

Feasible range: 30 requests, hotspot:0.8, d 3, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.1 | all |

| dory-facts: rate /s | 70 threads |
|---|---|
| 0.1 | pass, 41688.5 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-facts | 0.1 | 1 / 1 | 41688.5 | 70 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-facts | 70 | 1 / 1 | 0.1 |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
