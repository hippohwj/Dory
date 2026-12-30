| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 20 | hotspot:0.9 | 0.0 | fake | 0.1333333333333333 | 0 | 1 / 1 | 20 | 0 | 0 | 0 | 100.0% | 0.0369 | FAIL | 189.12 | 7 | 0 | 35.09 | 93.48 | 14.6 | 13.6 | 48 | 1.0 |
| long-ssi | 35 | hotspot:0.9 | 0.0 | fake | 0.2666666666666667 | 0 | 1 / 1 | 35 | 0 | 0 | 0 | 100.0% | 0.1583 | FAIL | 313.98 | 20 | 1 | 89.29 | 196.61 | 36.09 | 35.09 | 272 | 1.0 |
| long-ssi | 65 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 47 | 18 | 18 | 0 | 72.3% | 0.3922 | FAIL | 416.25 | 47 | 0 | 171.9 | 300.0 | 66.48 | 65.51 | 1009 | 1.0 |
| long-cache | 65 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.1325 | FAIL | 163.39 | 20 | 0 | 28.55 | 109.31 | 5 | 81.97 | 1267 | 1.0 |
| long-ssi | 130 | hotspot:0.25 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.1583 | FAIL | 305.8 | 27 | 0 | 29.79 | 136.36 | 12.2 | 11.2 | 234 | 1.0 |
| long-ssi | 130 | hotspot:0.5 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 103 | 27 | 27 | 0 | 79.2% | 0.4749 | FAIL | 419.07 | 63 | 1 | 115.01 | 300.0 | 44.75 | 43.78 | 1311 | 1.0 |
| long-cache | 130 | hotspot:0.5 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.2368 | FAIL | 203.75 | 36 | 0 | 30.03 | 108.91 | 5 | 71.29 | 2187 | 1.0 |
| long-ssi | 130 | hotspot:0.75 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 82 | 48 | 48 | 0 | 63.1% | 0.6754 | FAIL | 419.07 | 84 | 0 | 165.65 | 300.0 | 63.82 | 62.85 | 1943 | 1.0 |
| long-cache | 130 | hotspot:0.75 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.4352 | FAIL | 257.19 | 57 | 4 | 56.02 | 169.47 | 5 | 125.75 | 3957 | 1.0 |
| long-cache | 130 | hotspot:0.9 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 128 | 2 | 2 | 0 | 98.5% | 0.5908 | FAIL | 315.32 | 74 | 3 | 92.91 | 228.79 | 4.98 | 196.55 | 6260 | 1.0 |
| long-ssi | 130 | hotspot:1 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 45 | 85 | 85 | 0 | 34.6% | 0.9615 | FAIL | 420.94 | 118 | 1 | 247.51 | 300.01 | 93.92 | 93.05 | 2954 | 1.0 |
| long-cache | 130 | hotspot:1 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 127 | 3 | 3 | 0 | 97.7% | 0.6985 | FAIL | 372.58 | 89 | 0 | 132.79 | 294.26 | 4.98 | 260.98 | 8354 | 1.0 |
| long-ssi | 160 | hotspot:0.9 | 0.0 | fake | 2.133333333333333 | 0 | 1 / 1 | 58 | 102 | 102 | 0 | 36.2% | 1.8221 | FAIL | 374.53 | 138 | 2 | 229.94 | 300.01 | 86.12 | 85.22 | 3311 | 1.0 |
| long-cache | 160 | hotspot:0.9 | 0.0 | fake | 2.133333333333333 | 0 | 1 / 1 | 124 | 36 | 36 | 0 | 77.5% | 1.6364 | FAIL | 372.19 | 125 | 9 | 174.37 | 300.0 | 4.79 | 259.56 | 10254 | 1.0 |

Feasible range: 20 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.133333 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.133333 | FAIL, 100% completed, backlog +0.0369/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.133333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |

Feasible range: 35 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.266667 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.266667 | FAIL, 100% completed, backlog +0.1583/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.266667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |

Feasible range: 65 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 72% completed, backlog +0.3922/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 100% completed, backlog +0.1325/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.533333 | 0 / 1 | no feasible point |  |
| long-cache | 0.533333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 0 / 1 | no feasible point |

Feasible range: 130 requests, hotspot:0.25, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 100% completed, backlog +0.1583/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 1.06667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |

Feasible range: 130 requests, hotspot:0.5, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 79% completed, backlog +0.4749/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 100% completed, backlog +0.2368/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 1.06667 | 0 / 1 | no feasible point |  |
| long-cache | 1.06667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 0 / 1 | no feasible point |

Feasible range: 130 requests, hotspot:0.75, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 63% completed, backlog +0.6754/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 100% completed, backlog +0.4352/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 1.06667 | 0 / 1 | no feasible point |  |
| long-cache | 1.06667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 0 / 1 | no feasible point |

Feasible range: 130 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | none |

| long-cache: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 98% completed, backlog +0.5908/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-cache | 1.06667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-cache | no OLTP | 0 / 1 | no feasible point |

Feasible range: 130 requests, hotspot:1, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 35% completed, backlog +0.9615/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 98% completed, backlog +0.6985/s |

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
| 2.13333 | FAIL, 36% completed, backlog +1.8221/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 2.13333 | FAIL, 78% completed, backlog +1.6364/s |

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
