| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 16 | hotspot:0.9 | 0.0 | fake | 0.1333333333333333 | 0 | 1 / 1 | 16 | 0 | 0 | 0 | 100.0% | 0.0042 | pass | 124.2 | 3 | 0 | 12.36 | 15.31 | 5 | 4 | 0 | 1.0 |
| long-ssi | 16 | hotspot:0.9 | 0.0 | fake | 0.1333333333333333 | 0 | 1 / 1 | 16 | 0 | 0 | 0 | 100.0% | 0.0298 | FAIL | 168.08 | 5 | 0 | 29.96 | 61.43 | 11.75 | 10.75 | 27 | 1.0 |
| dory-c2 | 16 | hotspot:0.9 | 0.0 | fake | 0.1333333333333333 | 0 | 1 / 1 | 16 | 0 | 0 | 0 | 100.0% | 0.0042 | pass | 124.33 | 3 | 0 | 12.5 | 15.43 | 5 | 14 | 0 | 1.0 |
| plain | 64 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 64 | 0 | 0 | 0 | 100.0% | 0.0243 | pass | 130.6 | 9 | 1 | 12.26 | 15.37 | 5 | 4 | 0 | 1.0 |
| long-ssi | 64 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 27 | 37 | 37 | 0 | 42.2% | 0.3757 | FAIL | 215.51 | 43 | 1 | 73.87 | 100.01 | 29.2 | 28.25 | 409 | 1.0 |
| dory-c2 | 64 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 64 | 0 | 0 | 0 | 100.0% | 0.0209 | pass | 130.76 | 9 | 0 | 12.47 | 15.83 | 5 | 14.12 | 0 | 1.0 |

| method | policy | rate /s | OLTP threads | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory-c2 | hotspot:0.9 | 0.1333333333333333 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.9 | 0.5333333333333333 | 0 | 1.03 | 0.03 | 0.03 | 0 | 0 | 0 | 5 |

Feasible range: 16 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.133333 | plain, dory-c2 |

| plain: rate /s | no OLTP |
|---|---|
| 0.133333 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.133333 | FAIL, 100% completed, backlog +0.0298/s |

| dory-c2: rate /s | no OLTP |
|---|---|
| 0.133333 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.133333 | 1 / 1 | only without OLTP |  |
| long-ssi | 0.133333 | 0 / 1 | no feasible point |  |
| dory-c2 | 0.133333 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | no OLTP | 1 / 1 | 0.133333 |
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| dory-c2 | no OLTP | 1 / 1 | 0.133333 |

Feasible range: 64 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | plain, dory-c2 |

| plain: rate /s | no OLTP |
|---|---|
| 0.533333 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 42% completed, backlog +0.3757/s |

| dory-c2: rate /s | no OLTP |
|---|---|
| 0.533333 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.533333 | 1 / 1 | only without OLTP |  |
| long-ssi | 0.533333 | 0 / 1 | no feasible point |  |
| dory-c2 | 0.533333 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | no OLTP | 1 / 1 | 0.533333 |
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| dory-c2 | no OLTP | 1 / 1 | 0.533333 |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
