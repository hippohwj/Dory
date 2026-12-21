| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 130 | hotspot:0 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.0638 | FAIL | 145.98 | 18 | 1 | 13.81 | 23.84 | 5.71 | 4.71 | 23 | 1.0 |
| long-cache | 130 | hotspot:0 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.0392 | pass | 133.3 | 16 | 0 | 12.19 | 15.48 | 5 | 6.31 | 75 | 1.0 |
| long-ssi | 130 | hotspot:0.25 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 122 | 8 | 8 | 0 | 93.8% | 0.1594 | FAIL | 213.56 | 27 | 1 | 24.42 | 100.0 | 10.12 | 9.12 | 169 | 1.0 |
| long-cache | 130 | hotspot:0.25 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.0408 | pass | 133.28 | 16 | 0 | 12.42 | 15.56 | 5 | 12.09 | 263 | 1.0 |
| long-ssi | 130 | hotspot:0.5 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 81 | 49 | 49 | 0 | 62.3% | 0.4646 | FAIL | 220.0 | 48 | 35 | 53.14 | 100.0 | 21.1 | 20.1 | 554 | 1.0 |
| long-cache | 130 | hotspot:0.5 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 122 | 8 | 8 | 0 | 93.8% | 0.2343 | FAIL | 180.85 | 36 | 0 | 26.74 | 100.0 | 4.94 | 62.74 | 1917 | 1.0 |
| long-ssi | 130 | hotspot:0.75 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 60 | 70 | 70 | 0 | 46.2% | 0.7023 | FAIL | 218.13 | 48 | 62 | 69.86 | 100.01 | 23.7 | 22.71 | 653 | 1.0 |
| long-cache | 130 | hotspot:0.75 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 107 | 23 | 23 | 0 | 82.3% | 0.3942 | FAIL | 190.89 | 48 | 11 | 38.27 | 100.0 | 4.83 | 91.51 | 2866 | 1.0 |
| long-ssi | 130 | hotspot:1 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 22 | 108 | 108 | 0 | 16.9% | 0.9015 | FAIL | 220.94 | 48 | 78 | 93.16 | 100.01 | 26.74 | 25.75 | 770 | 1.0 |
| long-cache | 130 | hotspot:1 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 76 | 54 | 54 | 0 | 58.5% | 0.6734 | FAIL | 214.75 | 48 | 61 | 68.97 | 100.01 | 4.59 | 142.73 | 4559 | 1.0 |

Feasible range: 130 requests, hotspot:0, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | long-cache |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 100% completed, backlog +0.0638/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 1.06667 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 1.06667 | 0 / 1 | no feasible point |  |
| long-cache | 1.06667 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 1 / 1 | 1.06667 |

Feasible range: 130 requests, hotspot:0.25, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | long-cache |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 94% completed, backlog +0.1594/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 1.06667 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 1.06667 | 0 / 1 | no feasible point |  |
| long-cache | 1.06667 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 1 / 1 | 1.06667 |

Feasible range: 130 requests, hotspot:0.5, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 62% completed, backlog +0.4646/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 94% completed, backlog +0.2343/s |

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
| 1.06667 | FAIL, 46% completed, backlog +0.7023/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 82% completed, backlog +0.3942/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 1.06667 | 0 / 1 | no feasible point |  |
| long-cache | 1.06667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 0 / 1 | no feasible point |

Feasible range: 130 requests, hotspot:1, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 17% completed, backlog +0.9015/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 58% completed, backlog +0.6734/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 1.06667 | 0 / 1 | no feasible point |  |
| long-cache | 1.06667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| long-cache | no OLTP | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
