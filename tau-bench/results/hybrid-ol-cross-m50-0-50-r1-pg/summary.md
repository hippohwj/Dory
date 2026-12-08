| method | requests | policy | d | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 20 | hotspot:0.8 | 5.0 | 0.06666666666666667 | 50 | 1 / 1 | 20 | 0 | 0 | 100.0% | 0.0016 | pass | 305.12 | 3 | 1 | 22.06 | 33.05 | 4 | 11.15 | 143 | 0.0 |
| long-ssi | 20 | hotspot:0.8 | 5.0 | 0.06666666666666667 | 50 | 1 / 1 | 2 | 18 | 18 | 10.0% | 0.0174 | FAIL | 355.02 | 7 | 0 | 95.28 | 100.02 | 18.75 | 24.3 | 110 | 1.0 |
| plain | 20 | hotspot:0.8 | 5.0 | 0.06666666666666667 | 70 | 1 / 1 | 18 | 2 | 2 | 90.0% | 0.0071 | FAIL | 306.66 | 4 | 0 | 32.75 | 101.82 | 3.9 | 19.2 | 304 | 0.0 |
| long-ssi | 20 | hotspot:0.8 | 5.0 | 0.06666666666666667 | 70 | 1 / 1 | 2 | 18 | 18 | 10.0% | 0.0174 | FAIL | 355.02 | 7 | 0 | 95.28 | 100.02 | 18.75 | 24.3 | 110 | 1.0 |
| plain | 20 | hotspot:0.8 | 5.0 | 0.06666666666666667 | 90 | 1 / 1 | 13 | 7 | 7 | 65.0% | 0.0105 | FAIL | 306.83 | 6 | 0 | 63.8 | 101.83 | 3.65 | 38.9 | 698 | 0.0 |
| long-ssi | 20 | hotspot:0.8 | 5.0 | 0.06666666666666667 | 90 | 1 / 1 | 2 | 18 | 18 | 10.0% | 0.0174 | FAIL | 355.02 | 7 | 0 | 95.28 | 100.03 | 18.75 | 24.3 | 110 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.0 | 29496.7 | 0 | 1.7 | 1.2 | 1.1 | 206 | 1.1 | 0 | 0 | 0 | 7174.28 | 8353.34 | 2088.335 | 440.4 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.0 | 25350.8 | 0 | 1.5 | 1.5 | 0.8 | 165 | 0.8 | 0 | 0 | 0 | 6165.9 | 7179.23 | 1794.809 | 372.8 |
| plain | hotspot:0.8 | 0.06666666666666667 | open | 70 | 0.1 | 42000.0 | 41087.7 | 0 | 1.8 | 1.0 | 1.1 | 255 | 1.1 | 0 | 0 | 0 | 9996.55 | 11639.69 | 2909.922 | 413.0 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 70 | 0.1 | 42000.0 | 35490.9 | 0 | 1.7 | 1.5 | 0.9 | 233 | 0.9 | 0 | 0 | 0 | 8634.85 | 10054.17 | 2513.543 | 385.3 |
| plain | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 52797.1 | 0 | 2.9 | 1.4 | 2.3 | 470 | 2.3 | 0 | 0 | 0 | 12838.23 | 14947.85 | 3736.962 | 549.3 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 45631.2 | 0 | 5.0 | 2.3 | 4.2 | 411 | 4.2 | 0 | 0 | 0 | 11095.75 | 12919.03 | 3229.759 | 487.0 |

Feasible range: 20 requests, hotspot:0.8, d 5, OLTP open loop, think 0.1 s

| passing: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | plain | none | none |

| plain: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | pass, 29496.7 tpm | FAIL, 90% completed, backlog +0.0071/s | FAIL, 65% completed, backlog +0.0105/s |

| long-ssi: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | FAIL, 10% completed, backlog +0.0174/s | FAIL, 10% completed, backlog +0.0174/s | FAIL, 10% completed, backlog +0.0174/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.0666667 | 1 / 3 | 29496.7 | 50 |
| long-ssi | 0.0666667 | 0 / 3 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 50 | 1 / 1 | 0.0666667 |
| plain | 70 | 0 / 1 | no feasible point |
| plain | 90 | 0 / 1 | no feasible point |
| long-ssi | 50 | 0 / 1 | no feasible point |
| long-ssi | 70 | 0 / 1 | no feasible point |
| long-ssi | 90 | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
