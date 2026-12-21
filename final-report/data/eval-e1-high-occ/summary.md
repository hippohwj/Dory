| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 515 | hotspot:0.9 | 0.0 | fake | 4.266666666666667 | 0 | 1 / 1 | 62 | 453 | 453 | 0 | 12.0% | 3.6535 | FAIL | 220.47 | 256 | 245 | 93.46 | 102.35 | 20.67 | 19.72 | 2293 | 1.0 |
| long-cache | 515 | hotspot:0.9 | 0.0 | fake | 4.266666666666667 | 0 | 1 / 1 | 78 | 437 | 437 | 0 | 15.2% | 3.6151 | FAIL | 220.47 | 256 | 242 | 92.61 | 102.62 | 4.16 | 46.42 | 5672 | 1.0 |
| long-ssi | 1020 | hotspot:0.9 | 0.0 | fake | 8.533333333333333 | 0 | 1 / 1 | 89 | 931 | 931 | 0 | 8.7% | 7.8261 | FAIL | 219.42 | 256 | 764 | 97.66 | 102.44 | 11.69 | 10.73 | 2182 | 1.0 |
| long-cache | 1020 | hotspot:0.9 | 0.0 | fake | 8.533333333333333 | 0 | 1 / 1 | 101 | 919 | 919 | 0 | 9.9% | 7.7801 | FAIL | 219.42 | 256 | 770 | 97.99 | 103.13 | 4.11 | 20.5 | 4634 | 1.0 |

Feasible range: 515 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 4.26667 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 4.26667 | FAIL, 12% completed, backlog +3.6535/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 4.26667 | FAIL, 15% completed, backlog +3.6151/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 4.26667 | 0 / 1 | no feasible point |  |
| long-cache | 4.26667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 0 / 1 | no feasible point |

Feasible range: 1020 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 8.53333 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 8.53333 | FAIL, 9% completed, backlog +7.8261/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 8.53333 | FAIL, 10% completed, backlog +7.7801/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 8.53333 | 0 / 1 | no feasible point |  |
| long-cache | 8.53333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 256 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
