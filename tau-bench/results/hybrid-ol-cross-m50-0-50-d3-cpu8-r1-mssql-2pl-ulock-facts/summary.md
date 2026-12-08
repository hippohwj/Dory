| method | requests | policy | d | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi-facts | 10 | hotspot:0.8 | 3.0 | 0.03333333333333333 | 70 | 1 / 1 | 10 | 0 | 0 | 100.0% | -0.0007 | pass | 282.08 | 1 | 0 | 12.67 | 15.25 | 4 | 4 | 0 | 1.0 |
| long-ssi-facts | 20 | hotspot:0.8 | 3.0 | 0.06666666666666667 | 50 | 1 / 1 | 20 | 0 | 0 | 100.0% | -0.0003 | pass | 297.08 | 2 | 0 | 12.34 | 12.36 | 4 | 4 | 0 | 1.0 |
| long-ssi-facts | 20 | hotspot:0.8 | 3.0 | 0.06666666666666667 | 70 | 1 / 1 | 20 | 0 | 0 | 100.0% | -0.0003 | pass | 297.08 | 2 | 0 | 12.37 | 12.41 | 4 | 4 | 0 | 1.0 |
| long-ssi-facts | 20 | hotspot:0.8 | 3.0 | 0.06666666666666667 | 90 | 1 / 1 | 20 | 0 | 0 | 100.0% | -0.0003 | pass | 297.09 | 2 | 1 | 12.38 | 12.54 | 4 | 4 | 0 | 1.0 |
| long-ssi-facts | 30 | hotspot:0.8 | 3.0 | 0.1 | 70 | 1 / 1 | 30 | 0 | 0 | 100.0% | 0.0 | pass | 302.12 | 2 | 0 | 12.29 | 12.15 | 4 | 4 | 0 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi-facts | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.1 | 42000.0 | 0 | 1431.5 | 5358.9 | 1430.1 | 3816 | 1430.1 | 0 | 0 | 0 | 6880.79 | 7550.99 | 1887.748 | 428.6 |
| long-ssi-facts | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.1 | 29800.5 | 995 | 1570.1 | 5445.1 | 1568.2 | 2596 | 1570.8 | 0 | 0 | 0 | 4344.11 | 5057.63 | 1264.408 | 431.6 |
| long-ssi-facts | hotspot:0.8 | 0.06666666666666667 | open | 70 | 0.1 | 42000.1 | 40733.6 | 6311 | 4397.1 | 11213.6 | 4395.4 | 7698 | 4367.4 | 0 | 0 | 0 | 5915.91 | 6885.72 | 1721.431 | 483.1 |
| long-ssi-facts | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.1 | 43085.4 | 54364 | 25776.7 | 65740.6 | 25775.3 | 54716 | 23311.7 | 0 | 0 | 0 | 6024.21 | 6991.7 | 1747.925 | 519.9 |
| long-ssi-facts | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 33483.9 | 41266 | 26107.3 | 73741.2 | 26105.5 | 46034 | 23322.7 | 0 | 0 | 0 | 4470.23 | 5308.75 | 1327.188 | 541.3 |

Feasible range: 10 requests, hotspot:0.8, d 3, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.0333333 | all |

| long-ssi-facts: rate /s | 70 threads |
|---|---|
| 0.0333333 | pass, 42000 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi-facts | 0.0333333 | 1 / 1 | 42000 | 70 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi-facts | 70 | 1 / 1 | 0.0333333 |

Feasible range: 20 requests, hotspot:0.8, d 3, OLTP open loop, think 0.1 s

| passing: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | all | all | all |

| long-ssi-facts: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | pass, 29800.5 tpm | pass, 40733.6 tpm | pass, 43085.4 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi-facts | 0.0666667 | 3 / 3 | 43085.4 | 90 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi-facts | 50 | 1 / 1 | 0.0666667 |
| long-ssi-facts | 70 | 1 / 1 | 0.0666667 |
| long-ssi-facts | 90 | 1 / 1 | 0.0666667 |

Feasible range: 30 requests, hotspot:0.8, d 3, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.1 | all |

| long-ssi-facts: rate /s | 70 threads |
|---|---|
| 0.1 | pass, 33483.9 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi-facts | 0.1 | 1 / 1 | 33483.9 | 70 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi-facts | 70 | 1 / 1 | 0.1 |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
