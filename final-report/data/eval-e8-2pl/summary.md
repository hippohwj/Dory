| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.03333333333333333 | 70 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0 | pass | 281.26 | 1 | 0 | 11.52 | 14.02 | 5 | 4 | 0 | 1.0 |
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 50 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | 0.0012 | pass | 146.25 | 1 | 0 | 11.52 | 14.02 | 5 | 4 | 0 | 1.0 |
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 70 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | 0.0012 | pass | 146.26 | 1 | 0 | 11.52 | 14.02 | 5 | 4 | 0 | 1.0 |
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 90 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | 0.0012 | pass | 146.26 | 1 | 0 | 11.55 | 14.02 | 5 | 4 | 0 | 1.0 |
| long-ssi | 15 | hotspot:0.8 | 0.0 | fake | 0.1 | 70 | 1 / 1 | 15 | 0 | 0 | 0 | 100.0% | 0.0029 | pass | 154.18 | 2 | 0 | 12.43 | 15.37 | 5 | 4 | 0 | 1.0 |
| long-ssi | 20 | hotspot:0.8 | 0.0 | fake | 0.1333333333333333 | 70 | 1 / 1 | 20 | 0 | 0 | 0 | 100.0% | 0.0033 | pass | 155.37 | 3 | 0 | 12.21 | 15.07 | 5 | 4 | 0 | 1.0 |
| long-ssi | 20 | hotspot:0.8 | 0.0 | fake | 0.1666666666666667 | 70 | 1 / 1 | 20 | 0 | 0 | 0 | 100.0% | 0.0073 | pass | 127.53 | 3 | 0 | 12.61 | 15.06 | 5 | 4 | 0 | 1.0 |
| long-ssi | 25 | hotspot:0.8 | 0.0 | fake | 0.2 | 70 | 1 / 1 | 25 | 0 | 0 | 0 | 100.0% | 0.0166 | FAIL | 138.89 | 4 | 0 | 14.15 | 18.81 | 5 | 4 | 0 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.1 | 42000.0 | 0 | 964.9 | 4621.8 | 963.7 | 4225 | 963.7 | 0 | 0 | 0 |  |  | 0.0 | 491.0 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.3 | 29985.6 | 36 | 1311.9 | 4957.4 | 1310.2 | 3010 | 1310.8 | 0 | 0 | 0 |  |  | 0.0 | 9.7 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 70 | 0.1 | 42000.2 | 41212.6 | 1961 | 1983.6 | 5702.0 | 1982.1 | 4217 | 1990.3 | 0 | 0 | 0 |  |  | 0.0 | 338.7 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.3 | 47146.9 | 17065 | 8685.6 | 19779.0 | 8684.3 | 18133 | 8411.8 | 0 | 0 | 0 |  |  | 0.0 | 344.4 |
| long-ssi | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 33515.8 | 18823 | 14303.7 | 29772.9 | 14302.1 | 20479 | 13366.5 | 0 | 0 | 0 |  |  | 0.0 | 356.4 |
| long-ssi | hotspot:0.8 | 0.1333333333333333 | open | 70 | 0.1 | 42000.0 | 33529.6 | 18126 | 10826.2 | 29579.9 | 10824.5 | 18672 | 8790.7 | 0 | 0 | 0 |  |  | 0.0 | 299.1 |
| long-ssi | hotspot:0.8 | 0.1666666666666667 | open | 70 | 0.1 | 42000.0 | 24161.3 | 32586 | 21315.4 | 55323.7 | 21313.6 | 32588 | 12688.0 | 0 | 0 | 0 |  |  | 0.0 | 296.4 |
| long-ssi | hotspot:0.8 | 0.2 | open | 70 | 0.1 | 42000.0 | 17957.8 | 45870 | 32041.9 | 84755.5 | 32040.0 | 45872 | 8882.4 | 0 | 0 | 0 |  |  | 0.0 | 300.0 |

Feasible range: 10 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0333333 |  | all |  |
| 0.0666667 | all | all | all |

| long-ssi: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0333333 |  | pass, 42000 tpm |  |
| 0.0666667 | pass, 29985.6 tpm | pass, 41212.6 tpm | pass, 47146.9 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.0333333 | 1 / 1 | 42000 | 70 |
| long-ssi | 0.0666667 | 3 / 3 | 47146.9 | 90 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 50 | 1 / 1 | 0.0666667 |
| long-ssi | 70 | 2 / 2 | 0.0666667 |
| long-ssi | 90 | 1 / 1 | 0.0666667 |

Feasible range: 15 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.1 | all |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.1 | pass, 33515.8 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.1 | 1 / 1 | 33515.8 | 70 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 70 | 1 / 1 | 0.1 |

Feasible range: 20 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.133333 | all |
| 0.166667 | all |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.133333 | pass, 33529.6 tpm |
| 0.166667 | pass, 24161.3 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.133333 | 1 / 1 | 33529.6 | 70 |
| long-ssi | 0.166667 | 1 / 1 | 24161.3 | 70 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 70 | 2 / 2 | 0.166667 |

Feasible range: 25 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.2 | none |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.2 | FAIL, 100% completed, backlog +0.0166/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.2 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 70 | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
