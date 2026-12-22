| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory-c2 | 10 | hotspot:0.8 | 0.0 | fake | 0.03333333333333333 | 70 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0004 | pass | 281.41 | 1 | 0 | 11.7 | 14.18 | 5 | 14 | 0 | 1.0 |
| dory-c2 | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 50 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0001 | pass | 146.74 | 1 | 0 | 11.71 | 14.17 | 5 | 14 | 0 | 1.0 |
| dory-c2 | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 70 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0001 | pass | 146.41 | 1 | 0 | 11.72 | 14.36 | 5 | 14 | 0 | 1.0 |
| dory-c2 | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 90 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0001 | pass | 146.42 | 1 | 0 | 11.72 | 14.19 | 5 | 14 | 0 | 1.0 |
| dory-c2 | 15 | hotspot:0.8 | 0.0 | fake | 0.1 | 70 | 1 / 1 | 15 | 0 | 0 | 0 | 100.0% | 0.0017 | pass | 154.31 | 2 | 0 | 12.59 | 15.53 | 5 | 14 | 0 | 1.0 |
| dory-c2 | 20 | hotspot:0.8 | 0.0 | fake | 0.1333333333333333 | 70 | 1 / 1 | 20 | 0 | 0 | 0 | 100.0% | 0.0008 | pass | 155.51 | 3 | 0 | 12.29 | 15.23 | 5 | 14 | 0 | 1.0 |
| dory-c2 | 20 | hotspot:0.8 | 0.0 | fake | 0.1666666666666667 | 70 | 1 / 1 | 20 | 0 | 0 | 0 | 100.0% | 0.0055 | pass | 127.01 | 3 | 0 | 12.3 | 15.23 | 5 | 14 | 0 | 1.0 |
| dory-c2 | 25 | hotspot:0.8 | 0.0 | fake | 0.2 | 70 | 1 / 1 | 25 | 0 | 0 | 0 | 100.0% | 0.0078 | pass | 131.37 | 4 | 0 | 12.47 | 15.73 | 5 | 14 | 0 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory-c2 | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.1 | 42000.0 | 0 | 1.7 | 1.7 | 0.7 | 221 | 0.7 | 0 | 0 | 0 |  |  | 0.0 | 337.7 |
| dory-c2 | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.3 | 30000.1 | 0 | 2.0 | 1.8 | 1.0 | 158 | 1.0 | 0 | 0 | 0 |  |  | 0.0 | 331.4 |
| dory-c2 | hotspot:0.8 | 0.06666666666666667 | open | 70 | 0.1 | 42000.3 | 41999.9 | 0 | 2.2 | 1.8 | 1.3 | 222 | 1.3 | 0 | 0 | 0 |  |  | 0.0 | 333.2 |
| dory-c2 | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.2 | 53999.8 | 0 | 2.9 | 2.1 | 2.0 | 303 | 2.0 | 0 | 0 | 0 |  |  | 0.0 | 340.1 |
| dory-c2 | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 40825.9 | 0 | 2.6 | 1.9 | 1.7 | 248 | 1.7 | 0 | 0 | 0 |  |  | 0.0 | 353.8 |
| dory-c2 | hotspot:0.8 | 0.1333333333333333 | open | 70 | 0.1 | 42000.0 | 40511.8 | 0 | 2.1 | 2.0 | 1.1 | 176 | 1.1 | 0 | 0 | 0 |  |  | 0.0 | 302.6 |
| dory-c2 | hotspot:0.8 | 0.1666666666666667 | open | 70 | 0.1 | 42000.0 | 39681.0 | 0 | 2.3 | 2.2 | 1.4 | 196 | 1.4 | 0 | 0 | 0 |  |  | 0.0 | 293.2 |
| dory-c2 | hotspot:0.8 | 0.2 | open | 70 | 0.1 | 42000.0 | 39963.9 | 0 | 2.4 | 2.9 | 1.4 | 210 | 1.4 | 0 | 0 | 0 |  |  | 0.0 | 299.6 |

| method | policy | rate /s | OLTP threads | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory-c2 | hotspot:0.8 | 0.03333333333333333 | 70 | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.8 | 0.06666666666666667 | 50 | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.8 | 0.06666666666666667 | 70 | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.8 | 0.06666666666666667 | 90 | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.8 | 0.1 | 70 | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.8 | 0.1333333333333333 | 70 | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.8 | 0.1666666666666667 | 70 | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.8 | 0.2 | 70 | 1 | 0 | 0 | 0 | 0 | 0 | 5 |

Feasible range: 10 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0333333 |  | all |  |
| 0.0666667 | all | all | all |

| dory-c2: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0333333 |  | pass, 42000 tpm |  |
| 0.0666667 | pass, 30000.1 tpm | pass, 41999.9 tpm | pass, 53999.8 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-c2 | 0.0333333 | 1 / 1 | 42000 | 70 |
| dory-c2 | 0.0666667 | 3 / 3 | 53999.8 | 90 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-c2 | 50 | 1 / 1 | 0.0666667 |
| dory-c2 | 70 | 2 / 2 | 0.0666667 |
| dory-c2 | 90 | 1 / 1 | 0.0666667 |

Feasible range: 15 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.1 | all |

| dory-c2: rate /s | 70 threads |
|---|---|
| 0.1 | pass, 40825.9 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-c2 | 0.1 | 1 / 1 | 40825.9 | 70 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-c2 | 70 | 1 / 1 | 0.1 |

Feasible range: 20 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.133333 | all |
| 0.166667 | all |

| dory-c2: rate /s | 70 threads |
|---|---|
| 0.133333 | pass, 40511.8 tpm |
| 0.166667 | pass, 39681 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-c2 | 0.133333 | 1 / 1 | 40511.8 | 70 |
| dory-c2 | 0.166667 | 1 / 1 | 39681 | 70 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-c2 | 70 | 2 / 2 | 0.166667 |

Feasible range: 25 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.2 | all |

| dory-c2: rate /s | 70 threads |
|---|---|
| 0.2 | pass, 39963.9 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-c2 | 0.2 | 1 / 1 | 39963.9 | 70 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-c2 | 70 | 1 / 1 | 0.2 |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
