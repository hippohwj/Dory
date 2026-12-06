| method | requests | policy | d | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 24 | hotspot:0.8 | 5.0 | 0.03333333333333333 | 70 | 1 / 1 | 1 | 23 | 0 | 100.0% | -0.0001 | pass | 710.11 | 1 | 0 | 20.11 | 20.12 | 4 | 4.17 | 4 | 1.0 |
| long-ssi | 24 | hotspot:0.8 | 5.0 | 0.03333333333333333 | 70 | 1 / 1 | 6 | 18 | 18 | 30.0% | 0.007 | FAIL | 820.8 | 11 | 0 | 264.67 | 300.03 | 51.83 | 68.21 | 392 | 1.0 |
| plain | 48 | hotspot:0.8 | 5.0 | 0.06666666666666667 | 50 | 1 / 1 | 0 | 48 | 0 | 100.0% | -0.0 | pass | 725.11 | 2 | 0 | 20.11 | 20.13 | 4 | 4.15 | 7 |  |
| long-ssi | 48 | hotspot:0.8 | 5.0 | 0.06666666666666667 | 50 | 1 / 1 | 10 | 38 | 38 | 25.0% | 0.0145 | FAIL | 860.76 | 21 | 0 | 267.69 | 300.03 | 52.44 | 68.94 | 790 | 1.0 |
| plain | 48 | hotspot:0.8 | 5.0 | 0.06666666666666667 | 70 | 1 / 1 | 0 | 48 | 0 | 100.0% | -0.0 | pass | 725.11 | 2 | 0 | 20.15 | 20.32 | 4 | 4.38 | 18 |  |
| long-ssi | 48 | hotspot:0.8 | 5.0 | 0.06666666666666667 | 70 | 1 / 1 | 10 | 38 | 38 | 25.0% | 0.0145 | FAIL | 860.72 | 21 | 0 | 268.43 | 301.94 | 52.12 | 69.1 | 769 | 1.0 |
| plain | 48 | hotspot:0.8 | 5.0 | 0.06666666666666667 | 90 | 1 / 1 | 2 | 46 | 0 | 100.0% | -0.0 | pass | 725.11 | 2 | 0 | 20.14 | 20.15 | 4 | 4.23 | 11 | 0.5 |
| long-ssi | 48 | hotspot:0.8 | 5.0 | 0.06666666666666667 | 90 | 1 / 1 | 10 | 38 | 38 | 25.0% | 0.0145 | FAIL | 885.02 | 21 | 0 | 270.97 | 300.04 | 52.88 | 70.31 | 828 | 1.0 |
| plain | 72 | hotspot:0.8 | 5.0 | 0.1 | 70 | 1 / 1 | 7 | 65 | 0 | 100.0% | 0.0 | pass | 730.11 | 3 | 0 | 20.12 | 20.14 | 4 | 4.14 | 10 | 0.143 |
| long-ssi | 72 | hotspot:0.8 | 5.0 | 0.1 | 70 | 1 / 1 | 14 | 58 | 58 | 23.3% | 0.0219 | FAIL | 910.02 | 31 | 0 | 273.52 | 301.97 | 53.24 | 70.26 | 1211 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.1 | 42000.0 | 0 | 1.9 | 1.2 | 1.2 | 357 | 1.2 | 0 | 0 | 23 | 9823.21 | 11671.42 | 2917.854 | 582.3 |
| long-ssi | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.0 | 36841.8 | 0 | 3.6 | 2.1 | 2.6 | 372 | 2.6 | 0 | 0 | 0 | 8616.78 | 10238.0 | 2559.501 | 582.5 |
| plain | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.0 | 29788.5 | 0 | 1.4 | 1.2 | 0.7 | 199 | 0.7 | 0 | 0 | 48 | 6927.55 | 8271.61 | 2067.904 | 465.7 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.0 | 25094.1 | 0 | 2.3 | 1.7 | 1.4 | 304 | 1.4 | 0 | 0 | 0 | 5835.82 | 6968.07 | 1742.018 | 557.4 |
| plain | hotspot:0.8 | 0.06666666666666667 | open | 70 | 0.1 | 42000.0 | 41703.9 | 0 | 2.1 | 1.4 | 1.4 | 438 | 1.4 | 0 | 0 | 48 | 9703.41 | 11586.21 | 2896.552 | 647.4 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 70 | 0.1 | 42000.0 | 35133.2 | 0 | 4.8 | 2.5 | 3.8 | 499 | 3.8 | 0 | 0 | 0 | 8174.57 | 9760.73 | 2440.182 | 712.6 |
| plain | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 53619.1 | 0 | 2.5 | 1.4 | 1.8 | 516 | 1.8 | 0 | 0 | 46 | 12478.55 | 14899.93 | 3724.982 | 613.6 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 43931.0 | 0 | 3979.9 | 11915.0 | 3978.7 | 10107 | 3978.7 | 0 | 0 | 0 | 10223.88 | 12207.75 | 3051.938 | 961.1 |
| plain | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 41418.0 | 0 | 2.2 | 1.3 | 1.4 | 410 | 1.4 | 0 | 0 | 65 | 9008.06 | 11129.69 | 2782.421 | 647.0 |
| long-ssi | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 33229.8 | 0 | 7.6 | 4.5 | 6.4 | 497 | 6.4 | 0 | 0 | 0 | 7227.21 | 8929.4 | 2232.35 | 750.6 |

Feasible range: 24 requests, hotspot:0.8, d 5, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.0333333 | plain |

| plain: rate /s | 70 threads |
|---|---|
| 0.0333333 | pass, 42000 tpm |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.0333333 | FAIL, 30% completed, backlog +0.007/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.0333333 | 1 / 1 | 42000 | 70 |
| long-ssi | 0.0333333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 70 | 1 / 1 | 0.0333333 |
| long-ssi | 70 | 0 / 1 | no feasible point |

Feasible range: 48 requests, hotspot:0.8, d 5, OLTP open loop, think 0.1 s

| passing: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | plain | plain | plain |

| plain: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | pass, 29788.5 tpm | pass, 41703.9 tpm | pass, 53619.1 tpm |

| long-ssi: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0666667 | FAIL, 25% completed, backlog +0.0145/s | FAIL, 25% completed, backlog +0.0145/s | FAIL, 25% completed, backlog +0.0145/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.0666667 | 3 / 3 | 53619.1 | 90 |
| long-ssi | 0.0666667 | 0 / 3 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 50 | 1 / 1 | 0.0666667 |
| plain | 70 | 1 / 1 | 0.0666667 |
| plain | 90 | 1 / 1 | 0.0666667 |
| long-ssi | 50 | 0 / 1 | no feasible point |
| long-ssi | 70 | 0 / 1 | no feasible point |
| long-ssi | 90 | 0 / 1 | no feasible point |

Feasible range: 72 requests, hotspot:0.8, d 5, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.1 | plain |

| plain: rate /s | 70 threads |
|---|---|
| 0.1 | pass, 41418 tpm |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.1 | FAIL, 23% completed, backlog +0.0219/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.1 | 1 / 1 | 41418 | 70 |
| long-ssi | 0.1 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 70 | 1 / 1 | 0.1 |
| long-ssi | 70 | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 120 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
