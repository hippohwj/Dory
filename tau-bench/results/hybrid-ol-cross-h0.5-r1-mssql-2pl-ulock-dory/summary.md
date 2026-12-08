| method | requests | policy | d | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory-facts | 20 | hotspot:0.5 | 5.0 | 0.06666666666666667 | 50 | 1 / 1 | 7 | 13 | 13 | 35.0% | 0.013 | FAIL | 315.28 | 7 | 0 | 81.69 | 100.1 | 16.35 | 87.85 | 0 | 1.0 |
| dory-facts | 20 | hotspot:0.5 | 5.0 | 0.06666666666666667 | 70 | 1 / 1 | 10 | 10 | 10 | 50.0% | 0.0181 | FAIL | 315.87 | 7 | 0 | 78.81 | 100.07 | 15.7 | 85.1 | 0 | 1.0 |
| dory-facts | 20 | hotspot:0.5 | 5.0 | 0.06666666666666667 | 90 | 1 / 1 | 6 | 14 | 14 | 30.0% | 0.0197 | FAIL | 316.07 | 7 | 0 | 85.73 | 100.09 | 17.15 | 94.5 | 0 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory-facts | hotspot:0.5 | 0.06666666666666667 | open | 50 | 0.1 | 30000.0 | 28546.1 | 0 | 2.1 | 2.2 | 0.9 | 136 | 0.9 | 0 | 0 | 0 | 4237.09 | 6190.38 | 1547.594 | 363.7 |
| dory-facts | hotspot:0.5 | 0.06666666666666667 | open | 70 | 0.1 | 42000.0 | 39889.5 | 0 | 2.6 | 2.4 | 1.4 | 203 | 1.4 | 0 | 0 | 0 | 5919.55 | 8647.34 | 2161.836 | 362.5 |
| dory-facts | hotspot:0.5 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 51253.3 | 0 | 6.2 | 5.5 | 5.0 | 431 | 5.0 | 0 | 0 | 0 | 7603.83 | 11107.23 | 2776.808 | 442.3 |

| method | policy | rate /s | OLTP threads | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory-facts | hotspot:0.5 | 0.06666666666666667 | 50 | 8.3 | 0 | 0 | 7.95 | 7.95 | 2.15 | 21 |
| dory-facts | hotspot:0.5 | 0.06666666666666667 | 70 | 8.1 | 0 | 0 | 7.6 | 7.6 | 2.25 | 20 |
| dory-facts | hotspot:0.5 | 0.06666666666666667 | 90 | 9.05 | 0 | 0 | 8.75 | 8.75 | 2.65 | 21 |

Feasible range: 20 requests, hotspot:0.5, d 5, OLTP open loop, think 0.1 s

| passing: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | none | none | none |

| dory-facts: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | FAIL, 35% completed, backlog +0.013/s | FAIL, 50% completed, backlog +0.0181/s | FAIL, 30% completed, backlog +0.0197/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-facts | 0.0666667 | 0 / 3 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-facts | 50 | 0 / 1 | no feasible point |
| dory-facts | 70 | 0 / 1 | no feasible point |
| dory-facts | 90 | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
