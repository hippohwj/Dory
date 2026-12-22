| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory-c2 | 10 | hotspot:0.9 | 0.0 | fake | 0.03333333333333333 | 0 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0004 | pass | 281.36 | 1 | 0 | 11.64 | 14.14 | 5 | 14 | 0 | 1.0 |
| dory-c2 | 10 | hotspot:0.9 | 0.0 | fake | 0.06666666666666667 | 0 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0001 | pass | 146.36 | 1 | 0 | 11.64 | 14.13 | 5 | 14 | 0 | 1.0 |
| dory-c2 | 20 | hotspot:0.9 | 0.0 | fake | 0.1333333333333333 | 0 | 1 / 1 | 20 | 0 | 0 | 0 | 100.0% | 0.0008 | pass | 155.47 | 3 | 0 | 12.25 | 15.19 | 5 | 14 | 0 | 1.0 |
| dory-c2 | 35 | hotspot:0.9 | 0.0 | fake | 0.2666666666666667 | 0 | 1 / 1 | 35 | 0 | 0 | 0 | 100.0% | 0.0107 | pass | 140.06 | 5 | 0 | 12.28 | 15.39 | 5 | 14 | 0 | 1.0 |
| dory-c2 | 65 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0238 | pass | 131.61 | 9 | 0 | 12.36 | 15.69 | 5 | 14.18 | 0 | 1.0 |
| dory-c2 | 130 | hotspot:0.9 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.0388 | pass | 133.41 | 16 | 0 | 12.26 | 15.25 | 5 | 14.15 | 0 | 1.0 |
| dory-c2 | 160 | hotspot:0.9 | 0.0 | fake | 2.133333333333333 | 0 | 1 / 1 | 160 | 0 | 0 | 0 | 100.0% | 0.2093 | FAIL | 87.53 | 31 | 3 | 12.34 | 15.24 | 5 | 14.81 | 0 | 1.0 |

| method | policy | rate /s | OLTP threads | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory-c2 | hotspot:0.9 | 0.03333333333333333 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.9 | 0.06666666666666667 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.9 | 0.1333333333333333 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.9 | 0.2666666666666667 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.9 | 0.5333333333333333 | 0 | 1.05 | 0.05 | 0.05 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.9 | 1.066666666666667 | 0 | 1.03 | 0.03 | 0.03 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.9 | 2.133333333333333 | 0 | 1.12 | 0.11 | 0.11 | 0 | 0.01 | 0 | 5 |

Feasible range: 10 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.0333333 | all |
| 0.0666667 | all |

| dory-c2: rate /s | no OLTP |
|---|---|
| 0.0333333 | pass |
| 0.0666667 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-c2 | 0.0333333 | 1 / 1 | only without OLTP |  |
| dory-c2 | 0.0666667 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-c2 | no OLTP | 2 / 2 | 0.0666667 |

Feasible range: 20 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.133333 | all |

| dory-c2: rate /s | no OLTP |
|---|---|
| 0.133333 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-c2 | 0.133333 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-c2 | no OLTP | 1 / 1 | 0.133333 |

Feasible range: 35 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.266667 | all |

| dory-c2: rate /s | no OLTP |
|---|---|
| 0.266667 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-c2 | 0.266667 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-c2 | no OLTP | 1 / 1 | 0.266667 |

Feasible range: 65 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | all |

| dory-c2: rate /s | no OLTP |
|---|---|
| 0.533333 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-c2 | 0.533333 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-c2 | no OLTP | 1 / 1 | 0.533333 |

Feasible range: 130 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | all |

| dory-c2: rate /s | no OLTP |
|---|---|
| 1.06667 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-c2 | 1.06667 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-c2 | no OLTP | 1 / 1 | 1.06667 |

Feasible range: 160 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 2.13333 | none |

| dory-c2: rate /s | no OLTP |
|---|---|
| 2.13333 | FAIL, 100% completed, backlog +0.2093/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| dory-c2 | 2.13333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| dory-c2 | no OLTP | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 256 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
