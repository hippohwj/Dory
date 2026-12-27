| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 65 | hotspot:0.8 | 0.0 | fake | 0.5333333333333333 | 70 | 1 / 1 | 41 | 24 | 24 | 0 | 63.1% | 0.292 | FAIL | 220.0 | 37 | 0 | 68.1 | 100.43 | 4.89 | 3.97 | 4 | 1.0 |
| long-ssi | 130 | hotspot:0.8 | 0.0 | fake | 1.066666666666667 | 70 | 1 / 1 | 35 | 95 | 95 | 0 | 26.9% | 0.8469 | FAIL | 220.94 | 102 | 0 | 85.05 | 100.84 | 4.63 | 3.88 | 21 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | hotspot:0.8 | 0.5333333333333333 | open | 70 | 0.1 | 42000.2 | 5861.8 | 63791 | 116361.5 | 204469.0 | 116355.4 | 63795 | 1590.7 | 0 | 0 | 0 |  |  | 0.0 | 338.4 |
| long-ssi | hotspot:0.8 | 1.066666666666667 | open | 70 | 0.1 | 42000.2 | 5326.8 | 65670 | 121424.6 | 206519.0 | 121411.6 | 65677 | 3897.4 | 0 | 0 | 0 |  |  | 0.0 | 395.6 |

Feasible range: 65 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.533333 | none |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.533333 | FAIL, 63% completed, backlog +0.292/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.533333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 70 | 0 / 1 | no feasible point |

Feasible range: 130 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 1.06667 | none |

| long-ssi: rate /s | 70 threads |
|---|---|
| 1.06667 | FAIL, 27% completed, backlog +0.8469/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 1.06667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 70 | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 256 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
