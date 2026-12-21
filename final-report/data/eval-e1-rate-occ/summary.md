| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 10 | hotspot:0.9 | 0.0 | fake | 0.03333333333333333 | 0 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0 | pass | 281.25 | 1 | 0 | 11.51 | 14.02 | 5 | 4 | 0 | 1.0 |
| long-cache | 10 | hotspot:0.9 | 0.0 | fake | 0.03333333333333333 | 0 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0 | pass | 281.25 | 1 | 0 | 11.51 | 14.02 | 5 | 4 | 0 | 1.0 |
| long-ssi | 10 | hotspot:0.9 | 0.0 | fake | 0.06666666666666667 | 0 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | 0.0012 | pass | 146.25 | 1 | 0 | 11.51 | 14.02 | 5 | 4 | 0 | 1.0 |
| long-cache | 10 | hotspot:0.9 | 0.0 | fake | 0.06666666666666667 | 0 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | 0.0012 | pass | 146.26 | 1 | 0 | 11.51 | 14.02 | 5 | 4 | 0 | 1.0 |
| long-ssi | 20 | hotspot:0.9 | 0.0 | fake | 0.1333333333333333 | 0 | 1 / 1 | 19 | 1 | 1 | 0 | 95.0% | 0.032 | FAIL | 180.29 | 7 | 0 | 32.33 | 83.65 | 13.4 | 12.4 | 43 | 1.0 |
| long-cache | 20 | hotspot:0.9 | 0.0 | fake | 0.1333333333333333 | 0 | 1 / 1 | 20 | 0 | 0 | 0 | 100.0% | 0.002 | pass | 155.37 | 3 | 0 | 12.15 | 15.09 | 5 | 7 | 15 | 1.0 |
| long-ssi | 35 | hotspot:0.9 | 0.0 | fake | 0.2666666666666667 | 0 | 1 / 1 | 24 | 11 | 11 | 0 | 68.6% | 0.1566 | FAIL | 207.73 | 20 | 0 | 60.7 | 100.0 | 24.89 | 23.89 | 180 | 1.0 |
| long-cache | 35 | hotspot:0.9 | 0.0 | fake | 0.2666666666666667 | 0 | 1 / 1 | 35 | 0 | 0 | 0 | 100.0% | 0.0117 | pass | 139.95 | 5 | 0 | 12.71 | 16.26 | 5 | 27.43 | 205 | 1.0 |
| long-ssi | 65 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 28 | 37 | 37 | 0 | 43.1% | 0.3685 | FAIL | 220.0 | 43 | 0 | 75.1 | 100.0 | 31.17 | 30.17 | 444 | 1.0 |
| long-cache | 65 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 61 | 4 | 4 | 0 | 93.8% | 0.1229 | FAIL | 153.7 | 18 | 0 | 25.9 | 96.26 | 4.94 | 76.31 | 1179 | 1.0 |
| long-ssi | 130 | hotspot:0.9 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 40 | 90 | 90 | 0 | 30.8% | 0.8218 | FAIL | 220.0 | 48 | 70 | 84.51 | 100.01 | 25.91 | 24.92 | 733 | 1.0 |
| long-cache | 130 | hotspot:0.9 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 94 | 36 | 36 | 0 | 72.3% | 0.566 | FAIL | 210.07 | 48 | 48 | 57.49 | 100.0 | 4.74 | 130.26 | 4137 | 1.0 |
| long-ssi | 160 | hotspot:0.9 | 0.0 | fake | 2.133333333333333 | 0 | 1 / 1 | 37 | 123 | 123 | 0 | 23.1% | 1.8771 | FAIL | 174.53 | 48 | 108 | 90.2 | 100.01 | 19 | 18 | 634 | 1.0 |
| long-cache | 160 | hotspot:0.9 | 0.0 | fake | 2.133333333333333 | 0 | 1 / 1 | 78 | 82 | 82 | 0 | 48.8% | 1.645 | FAIL | 173.97 | 48 | 103 | 78.53 | 100.0 | 4.51 | 112.72 | 4427 | 1.0 |

Feasible range: 10 requests, hotspot:0.9, d 0, fake, no OLTP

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

Feasible range: 20 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.133333 | long-cache |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.133333 | FAIL, 95% completed, backlog +0.032/s |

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

Feasible range: 35 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.266667 | long-cache |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.266667 | FAIL, 69% completed, backlog +0.1566/s |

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

Feasible range: 65 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 43% completed, backlog +0.3685/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 94% completed, backlog +0.1229/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.533333 | 0 / 1 | no feasible point |  |
| long-cache | 0.533333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 0 / 1 | no feasible point |

Feasible range: 130 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 31% completed, backlog +0.8218/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 72% completed, backlog +0.566/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 1.06667 | 0 / 1 | no feasible point |  |
| long-cache | 1.06667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 0 / 1 | no feasible point |

Feasible range: 160 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 2.13333 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 2.13333 | FAIL, 23% completed, backlog +1.8771/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 2.13333 | FAIL, 49% completed, backlog +1.645/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 2.13333 | 0 / 1 | no feasible point |  |
| long-cache | 2.13333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
