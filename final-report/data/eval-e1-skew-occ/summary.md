| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 65 | hotspot:0 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0317 | FAIL | 131.49 | 10 | 0 | 13.25 | 21.38 | 5.43 | 4.43 | 7 | 1.0 |
| long-cache | 65 | hotspot:0 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0231 | pass | 131.5 | 9 | 0 | 12.29 | 15.34 | 5 | 6.22 | 36 | 1.0 |
| long-ssi | 65 | hotspot:0.25 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0386 | FAIL | 178.74 | 11 | 0 | 16.64 | 37.84 | 6.85 | 5.85 | 30 | 1.0 |
| long-cache | 65 | hotspot:0.25 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0218 | pass | 131.52 | 9 | 0 | 12.31 | 15.65 | 5 | 6.4 | 39 | 1.0 |
| long-ssi | 65 | hotspot:0.5 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 46 | 19 | 19 | 0 | 70.8% | 0.2212 | FAIL | 203.22 | 28 | 1 | 47.64 | 100.0 | 19.65 | 18.65 | 249 | 1.0 |
| long-cache | 65 | hotspot:0.5 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0322 | FAIL | 131.61 | 10 | 0 | 13.95 | 20.7 | 5 | 32.31 | 460 | 1.0 |
| long-ssi | 65 | hotspot:0.75 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 37 | 28 | 28 | 0 | 56.9% | 0.3023 | FAIL | 203.13 | 37 | 0 | 59.62 | 100.0 | 24.78 | 23.78 | 334 | 1.0 |
| long-cache | 65 | hotspot:0.75 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0568 | FAIL | 144.97 | 12 | 0 | 17.78 | 37.73 | 5 | 49.54 | 740 | 1.0 |
| long-ssi | 65 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 29 | 36 | 36 | 0 | 44.6% | 0.3651 | FAIL | 217.45 | 43 | 0 | 73.12 | 100.0 | 30.32 | 29.32 | 431 | 1.0 |
| long-cache | 65 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 63 | 2 | 2 | 0 | 96.9% | 0.1312 | FAIL | 159.39 | 19 | 1 | 26.96 | 73.64 | 4.98 | 79.45 | 1227 | 1.0 |
| long-ssi | 65 | hotspot:1 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 21 | 44 | 44 | 0 | 32.3% | 0.4137 | FAIL | 220.0 | 48 | 1 | 84.52 | 100.01 | 34.92 | 33.92 | 509 | 1.0 |
| long-cache | 65 | hotspot:1 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 62 | 3 | 3 | 0 | 95.4% | 0.1608 | FAIL | 178.86 | 23 | 0 | 34.47 | 95.58 | 4.97 | 101.11 | 1580 | 1.0 |

Feasible range: 65 requests, hotspot:0, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | long-cache |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 100% completed, backlog +0.0317/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 0.533333 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.533333 | 0 / 1 | no feasible point |  |
| long-cache | 0.533333 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 1 / 1 | 0.533333 |

Feasible range: 65 requests, hotspot:0.25, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | long-cache |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 100% completed, backlog +0.0386/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 0.533333 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.533333 | 0 / 1 | no feasible point |  |
| long-cache | 0.533333 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 1 / 1 | 0.533333 |

Feasible range: 65 requests, hotspot:0.5, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 71% completed, backlog +0.2212/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 100% completed, backlog +0.0322/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.533333 | 0 / 1 | no feasible point |  |
| long-cache | 0.533333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 0 / 1 | no feasible point |

Feasible range: 65 requests, hotspot:0.75, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 57% completed, backlog +0.3023/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 100% completed, backlog +0.0568/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.533333 | 0 / 1 | no feasible point |  |
| long-cache | 0.533333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 0 / 1 | no feasible point |

Feasible range: 65 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 45% completed, backlog +0.3651/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 97% completed, backlog +0.1312/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.533333 | 0 / 1 | no feasible point |  |
| long-cache | 0.533333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 0 / 1 | no feasible point |

Feasible range: 65 requests, hotspot:1, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 32% completed, backlog +0.4137/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 95% completed, backlog +0.1608/s |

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
