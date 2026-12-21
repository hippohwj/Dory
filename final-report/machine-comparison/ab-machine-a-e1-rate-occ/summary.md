| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 16 | hotspot:0.9 | 0.0 | fake | 0.1333333333333333 | 0 | 1 / 1 | 16 | 0 | 0 | 0 | 100.0% | 0.0401 | FAIL | 176.81 | 6 | 0 | 33.48 | 79.36 | 13.5 | 12.5 | 34 | 1.0 |
| long-cache | 16 | hotspot:0.9 | 0.0 | fake | 0.1333333333333333 | 0 | 1 / 1 | 16 | 0 | 0 | 0 | 100.0% | 0.0042 | pass | 124.25 | 3 | 0 | 12.39 | 15.34 | 5 | 6.25 | 9 | 1.0 |
| long-ssi | 64 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 28 | 36 | 36 | 0 | 43.8% | 0.3729 | FAIL | 218.13 | 43 | 2 | 74.02 | 100.01 | 30.61 | 29.61 | 430 | 1.0 |
| long-cache | 64 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 63 | 1 | 1 | 0 | 98.4% | 0.1108 | FAIL | 162.62 | 17 | 0 | 24.37 | 74.16 | 4.98 | 73.31 | 1110 | 1.0 |

Feasible range: 16 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.133333 | long-cache |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.133333 | FAIL, 100% completed, backlog +0.0401/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 0.133333 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.133333 | 0 / 1 | no feasible point |  |
| long-cache | 0.133333 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 1 / 1 | 0.133333 |

Feasible range: 64 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 44% completed, backlog +0.3729/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 98% completed, backlog +0.1108/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.533333 | 0 / 1 | no feasible point |  |
| long-cache | 0.533333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
