| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 35 | hotspot:0.8 | 0.0 | fake | 0.2666666666666667 | 0 | 1 / 1 | 26 | 9 | 9 | 0 | 74.3% | 0.1224 | FAIL | 210.79 | 17 | 0 | 47.31 | 100.0 | 19.49 | 18.49 | 133 | 1.0 |
| long-cache | 35 | hotspot:0.8 | 0.0 | fake | 0.2666666666666667 | 0 | 1 / 1 | 35 | 0 | 0 | 0 | 100.0% | 0.0127 | pass | 139.96 | 5 | 0 | 12.56 | 15.37 | 5 | 21.94 | 157 | 1.0 |
| long-ssi | 65 | hotspot:0.8 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 34 | 31 | 31 | 0 | 52.3% | 0.3432 | FAIL | 220.0 | 41 | 0 | 67.47 | 100.0 | 27.91 | 26.91 | 388 | 1.0 |
| long-cache | 65 | hotspot:0.8 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0878 | FAIL | 153.46 | 14 | 0 | 20.61 | 60.32 | 5 | 59.82 | 907 | 1.0 |
| long-ssi | 130 | hotspot:0.8 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 46 | 84 | 84 | 0 | 35.4% | 0.7489 | FAIL | 220.94 | 85 | 1 | 76.16 | 100.01 | 31.58 | 30.58 | 910 | 1.0 |
| long-cache | 130 | hotspot:0.8 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 97 | 33 | 33 | 0 | 74.6% | 0.5186 | FAIL | 202.04 | 62 | 2 | 51.02 | 100.0 | 4.75 | 121.23 | 3842 | 1.0 |
| long-ssi | 160 | hotspot:0.8 | 0.0 | fake | 2.133333333333333 | 0 | 1 / 1 | 48 | 112 | 112 | 0 | 30.0% | 1.6921 | FAIL | 174.53 | 127 | 3 | 78.21 | 100.01 | 32.04 | 31.06 | 1146 | 1.0 |
| long-cache | 160 | hotspot:0.8 | 0.0 | fake | 2.133333333333333 | 0 | 1 / 1 | 78 | 82 | 82 | 0 | 48.8% | 1.5357 | FAIL | 174.53 | 117 | 7 | 69.6 | 100.05 | 4.52 | 113.71 | 4460 | 1.0 |

Feasible range: 35 requests, hotspot:0.8, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.266667 | long-cache |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.266667 | FAIL, 74% completed, backlog +0.1224/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 0.266667 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.266667 | 0 / 1 | no feasible point |  |
| long-cache | 0.266667 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 1 / 1 | 0.266667 |

Feasible range: 65 requests, hotspot:0.8, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 52% completed, backlog +0.3432/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 100% completed, backlog +0.0878/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.533333 | 0 / 1 | no feasible point |  |
| long-cache | 0.533333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 0 / 1 | no feasible point |

Feasible range: 130 requests, hotspot:0.8, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 35% completed, backlog +0.7489/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 75% completed, backlog +0.5186/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 1.06667 | 0 / 1 | no feasible point |  |
| long-cache | 1.06667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 0 / 1 | no feasible point |

Feasible range: 160 requests, hotspot:0.8, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 2.13333 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 2.13333 | FAIL, 30% completed, backlog +1.6921/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 2.13333 | FAIL, 49% completed, backlog +1.5357/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 2.13333 | 0 / 1 | no feasible point |  |
| long-cache | 2.13333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 256 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
