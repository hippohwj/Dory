| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.03333333333333333 | 0 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0 | pass | 281.26 | 1 | 0 | 11.51 | 14.02 | 5 | 4 | 0 | 1.0 |
| long-cache | 10 | hotspot:0.8 | 0.0 | fake | 0.03333333333333333 | 0 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0 | pass | 281.26 | 1 | 0 | 11.52 | 14.04 | 5 | 4 | 0 | 1.0 |
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 0 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | 0.0012 | pass | 146.26 | 1 | 0 | 11.52 | 14.03 | 5 | 4 | 0 | 1.0 |
| long-cache | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 0 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | 0.0012 | pass | 146.26 | 1 | 0 | 11.52 | 14.05 | 5 | 4 | 0 | 1.0 |
| long-ssi | 15 | hotspot:0.8 | 0.0 | fake | 0.1 | 0 | 1 / 1 | 14 | 1 | 1 | 0 | 93.3% | 0.0221 | FAIL | 171.62 | 4 | 0 | 27.95 | 58.68 | 11.27 | 10.27 | 24 | 1.0 |
| long-cache | 15 | hotspot:0.8 | 0.0 | fake | 0.1 | 0 | 1 / 1 | 15 | 0 | 0 | 0 | 100.0% | 0.0029 | pass | 154.17 | 2 | 0 | 12.42 | 15.39 | 5 | 5.6 | 6 | 1.0 |

Feasible range: 10 requests, hotspot:0.8, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.0333333 | all |
| 0.0666667 | all |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.0333333 | pass |
| 0.0666667 | pass |

| long-cache: rate /s | no OLTP |
|---|---|
| 0.0333333 | pass |
| 0.0666667 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.0333333 | 1 / 1 | only without OLTP |  |
| long-ssi | 0.0666667 | 1 / 1 | only without OLTP |  |
| long-cache | 0.0333333 | 1 / 1 | only without OLTP |  |
| long-cache | 0.0666667 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 2 / 2 | 0.0666667 |
| long-cache | no OLTP | 2 / 2 | 0.0666667 |

Feasible range: 15 requests, hotspot:0.8, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.1 | long-cache |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.1 | FAIL, 93% completed, backlog +0.0221/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 0.1 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.1 | 0 / 1 | no feasible point |  |
| long-cache | 0.1 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 1 / 1 | 0.1 |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
