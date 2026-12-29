| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory-c2 | 10 | hotspot:0.8 | 0.0 | fake | 0.01666666666666667 | 1500 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0001 | pass | 551.43 | 1 | 0 | 11.74 | 14.16 | 5 | 14 | 0 | 1.0 |
| dory-c2 | 40 | hotspot:0.8 | 0.0 | fake | 0.3333333333333333 | 1500 | 1 / 1 | 40 | 0 | 0 | 0 | 100.0% | 0.0122 | pass | 129.9 | 6 | 0 | 12.34 | 15.3 | 5 | 14.03 | 0 | 1.0 |
| dory-c2 | 80 | hotspot:0.8 | 0.0 | fake | 0.6666666666666666 | 1500 | 1 / 1 | 80 | 0 | 0 | 0 | 100.0% | 0.0232 | pass | 131.62 | 10 | 0 | 12.41 | 15.29 | 5 | 14 | 0 | 1.0 |
| dory-c2 | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0394 | pass | 133.31 | 15 | 1 | 12.43 | 15.32 | 5 | 14 | 0 | 1.0 |
| dory-c2 | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 500 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0394 | pass | 133.36 | 15 | 1 | 12.43 | 15.36 | 5 | 14 | 0 | 1.0 |
| dory-c2 | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1000 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0394 | pass | 133.32 | 15 | 0 | 12.42 | 15.34 | 5 | 14 | 0 | 1.0 |
| dory-c2 | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1500 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0414 | pass | 133.29 | 15 | 1 | 12.42 | 15.57 | 5 | 14 | 0 | 1.0 |
| dory-c2 | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 2000 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0418 | pass | 133.33 | 15 | 1 | 12.47 | 15.59 | 5 | 14.01 | 0 | 1.0 |
| dory-c2 | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 2500 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0414 | pass | 133.32 | 15 | 1 | 12.53 | 15.73 | 5 | 14.03 | 0 | 1.0 |
| dory-c2 | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 3000 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0414 | pass | 133.32 | 15 | 1 | 12.48 | 15.66 | 5 | 14.01 | 0 | 1.0 |
| dory-c2 | 160 | hotspot:0.8 | 0.0 | fake | 1.333333333333333 | 1500 | 1 / 1 | 160 | 0 | 0 | 0 | 100.0% | 0.0565 | pass | 131.92 | 20 | 3 | 12.4 | 15.32 | 5 | 14 | 0 | 1.0 |
| dory-c2 | 160 | hotspot:0.8 | 0.0 | fake | 1.666666666666667 | 1500 | 1 / 1 | 160 | 0 | 0 | 0 | 100.0% | 0.1093 | FAIL | 108.27 | 25 | 2 | 12.49 | 15.47 | 5 | 14.03 | 0 | 1.0 |
| dory-c2 | 160 | hotspot:0.8 | 0.0 | fake | 2.0 | 1500 | 1 / 1 | 160 | 0 | 0 | 0 | 100.0% | 0.1709 | FAIL | 92.47 | 30 | 4 | 12.54 | 15.37 | 5 | 14.03 | 0 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory-c2 | hotspot:0.8 | 0.01666666666666667 | open | 1500 | 1.0 | 90000.0 | 68090.3 | 218028 | 73684.2 | 151955.2 | 73683.4 | 218028 | 71415.0 | 0 | 0 | 0 |  |  | 0.0 | 1192.4 |
| dory-c2 | hotspot:0.8 | 0.3333333333333333 | open | 1500 | 1.0 | 90000.0 | 69836.5 | 28653 | 14481.7 | 32838.4 | 14480.7 | 38999 | 13087.0 | 0 | 0 | 0 |  |  | 0.0 | 279.2 |
| dory-c2 | hotspot:0.8 | 0.6666666666666666 | open | 1500 | 1.0 | 90000.0 | 68956.6 | 28574 | 16187.8 | 35087.9 | 16186.7 | 41619 | 14799.0 | 0 | 0 | 0 |  |  | 0.0 | 286.5 |
| dory-c2 | hotspot:0.8 | 1.0 | open | 1 | 1.0 | 60.0 | 54.0 | 0 | 4.4 | 6.5 | 0.3 | 0 | 0.3 | 0 | 0 | 0 |  |  | 0.0 | 0.8 |
| dory-c2 | hotspot:0.8 | 1.0 | open | 500 | 1.0 | 30000.0 | 26989.8 | 0 | 2.9 | 9.5 | 1.6 | 68 | 1.6 | 0 | 0 | 0 |  |  | 0.0 | 70.8 |
| dory-c2 | hotspot:0.8 | 1.0 | open | 1000 | 1.0 | 60000.0 | 54000.5 | 0 | 80.5 | 458.4 | 79.3 | 594 | 79.3 | 0 | 0 | 0 |  |  | 0.0 | 110.7 |
| dory-c2 | hotspot:0.8 | 1.0 | open | 1500 | 1.0 | 90000.0 | 72210.5 | 19461 | 13191.6 | 28809.3 | 13190.6 | 33976 | 12187.0 | 0 | 0 | 0 |  |  | 0.0 | 184.4 |
| dory-c2 | hotspot:0.8 | 1.0 | open | 2000 | 1.0 | 120000.0 | 71633.5 | 80381 | 28258.8 | 60856.7 | 28257.9 | 94278 | 23105.7 | 0 | 0 | 0 |  |  | 0.0 | 290.9 |
| dory-c2 | hotspot:0.8 | 1.0 | open | 2500 | 1.0 | 150000.0 | 71867.0 | 139607 | 36812.2 | 79459.7 | 36811.4 | 152919 | 26806.7 | 0 | 0 | 0 |  |  | 0.0 | 360.6 |
| dory-c2 | hotspot:0.8 | 1.0 | open | 3000 | 1.0 | 180000.0 | 78109.8 | 185410 | 40152.7 | 86456.3 | 40151.9 | 199004 | 27497.4 | 0 | 0 | 0 |  |  | 0.0 | 389.9 |
| dory-c2 | hotspot:0.8 | 1.333333333333333 | open | 1500 | 1.0 | 90000.0 | 66060.3 | 34565 | 17991.0 | 39175.9 | 17989.9 | 46736 | 16052.9 | 0 | 0 | 0 |  |  | 0.0 | 343.4 |
| dory-c2 | hotspot:0.8 | 1.666666666666667 | open | 1500 | 1.0 | 90000.0 | 63692.3 | 28897 | 16178.2 | 35106.0 | 16177.1 | 40288 | 14149.8 | 0 | 0 | 0 |  |  | 0.0 | 238.0 |
| dory-c2 | hotspot:0.8 | 2.0 | open | 1500 | 1.0 | 90000.0 | 62533.6 | 23497 | 14447.5 | 31332.4 | 14446.4 | 35616 | 12554.5 | 0 | 0 | 0 |  |  | 0.0 | 185.7 |

| method | policy | rate /s | OLTP threads | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory-c2 | hotspot:0.8 | 0.01666666666666667 | 1500 | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 0.3333333333333333 | 1500 | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 0.6666666666666666 | 1500 | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 1.0 | 1 | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 1.0 | 500 | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 1.0 | 1000 | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 1.0 | 1500 | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 1.0 | 2000 | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 1.0 | 2500 | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 1.0 | 3000 | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 1.333333333333333 | 1500 | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 1.666666666666667 | 1500 | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 2.0 | 1500 | 1 | 0 | 0 | 0 | 0 | 0 |  |

Feasible range: 10 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1500 threads |
|---|---|
| 0.0166667 | all |

| dory-c2: rate /s | 1500 threads |
|---|---|
| 0.0166667 | pass, 68090.3 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-c2 | 0.0166667 | 1 / 1 | 68090.3 | 1500 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-c2 | 1500 | 1 / 1 | 0.0166667 |

Feasible range: 40 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1500 threads |
|---|---|
| 0.333333 | all |

| dory-c2: rate /s | 1500 threads |
|---|---|
| 0.333333 | pass, 69836.5 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-c2 | 0.333333 | 1 / 1 | 69836.5 | 1500 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-c2 | 1500 | 1 / 1 | 0.333333 |

Feasible range: 80 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1500 threads |
|---|---|
| 0.666667 | all |

| dory-c2: rate /s | 1500 threads |
|---|---|
| 0.666667 | pass, 68956.6 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-c2 | 0.666667 | 1 / 1 | 68956.6 | 1500 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-c2 | 1500 | 1 / 1 | 0.666667 |

Feasible range: 120 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1 thread | 500 threads | 1000 threads | 1500 threads | 2000 threads | 2500 threads | 3000 threads |
|---|---|---|---|---|---|---|---|
| 1 | all | all | all | all | all | all | all |

| dory-c2: rate /s | 1 thread | 500 threads | 1000 threads | 1500 threads | 2000 threads | 2500 threads | 3000 threads |
|---|---|---|---|---|---|---|---|
| 1 | pass, 54 tpm | pass, 26989.8 tpm | pass, 54000.5 tpm | pass, 72210.5 tpm | pass, 71633.5 tpm | pass, 71867 tpm | pass, 78109.8 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-c2 | 1 | 7 / 7 | 78109.8 | 3000 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-c2 | 1 | 1 / 1 | 1 |
| dory-c2 | 500 | 1 / 1 | 1 |
| dory-c2 | 1000 | 1 / 1 | 1 |
| dory-c2 | 1500 | 1 / 1 | 1 |
| dory-c2 | 2000 | 1 / 1 | 1 |
| dory-c2 | 2500 | 1 / 1 | 1 |
| dory-c2 | 3000 | 1 / 1 | 1 |

Feasible range: 160 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1500 threads |
|---|---|
| 1.33333 | all |
| 1.66667 | none |
| 2 | none |

| dory-c2: rate /s | 1500 threads |
|---|---|
| 1.33333 | pass, 66060.3 tpm |
| 1.66667 | FAIL, 100% completed, backlog +0.1093/s |
| 2 | FAIL, 100% completed, backlog +0.1709/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-c2 | 1.33333 | 1 / 1 | 66060.3 | 1500 |
| dory-c2 | 1.66667 | 0 / 1 | no feasible point |  |
| dory-c2 | 2 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-c2 | 1500 | 1 / 3 | 1.33333 |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 256 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
