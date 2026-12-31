| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 130 | hotspot:0 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.0388 | pass | 133.27 | 16 | 0 | 12.12 | 15.09 | 5 | 4 | 0 | 1.0 |
| long-ssi | 130 | hotspot:0 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.0677 | FAIL | 141.92 | 18 | 0 | 13.97 | 24.98 | 5.77 | 4.77 | 25 | 1.0 |
| dory-c2 | 130 | hotspot:0 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.0403 | pass | 133.36 | 16 | 0 | 12.22 | 15.18 | 5 | 15 | 0 | 1.0 |
| plain | 130 | hotspot:0.25 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.0371 | pass | 133.27 | 16 | 0 | 12.11 | 15.08 | 5 | 4 | 0 | 1.0 |
| long-ssi | 130 | hotspot:0.25 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.1645 | FAIL | 319.7 | 29 | 0 | 30.99 | 159.74 | 12.29 | 11.29 | 237 | 1.0 |
| dory-c2 | 130 | hotspot:0.25 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.0418 | pass | 133.36 | 16 | 0 | 12.21 | 15.18 | 5 | 15 | 0 | 1.0 |
| plain | 130 | hotspot:0.5 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.0371 | pass | 133.27 | 16 | 0 | 12.11 | 15.09 | 5 | 4 | 0 | 1.0 |
| long-ssi | 130 | hotspot:0.5 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 99 | 31 | 31 | 0 | 76.1% | 0.484 | FAIL | 417.19 | 65 | 2 | 120.18 | 300.0 | 45.53 | 44.58 | 1339 | 1.0 |
| dory-c2 | 130 | hotspot:0.5 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.0403 | pass | 133.36 | 16 | 1 | 12.22 | 15.18 | 5 | 15.03 | 0 | 1.0 |
| plain | 130 | hotspot:0.75 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.0388 | pass | 133.26 | 16 | 1 | 12.12 | 15.12 | 5 | 4 | 0 | 1.0 |
| long-ssi | 130 | hotspot:0.75 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 81 | 49 | 49 | 0 | 62.3% | 0.6812 | FAIL | 419.07 | 84 | 0 | 164.6 | 300.0 | 62.64 | 61.68 | 1908 | 1.0 |
| dory-c2 | 130 | hotspot:0.75 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.0403 | pass | 133.36 | 16 | 0 | 12.22 | 15.18 | 5 | 15.1 | 0 | 1.0 |
| plain | 130 | hotspot:1 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.0388 | pass | 133.27 | 16 | 0 | 12.11 | 15.09 | 5 | 4 | 0 | 1.0 |
| long-ssi | 130 | hotspot:1 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 42 | 88 | 88 | 0 | 32.3% | 0.9665 | FAIL | 420.94 | 118 | 2 | 247.17 | 300.01 | 91.68 | 90.8 | 2872 | 1.0 |
| dory-c2 | 130 | hotspot:1 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.0403 | pass | 133.36 | 16 | 1 | 12.22 | 15.21 | 5 | 15.13 | 0 | 1.0 |

| method | policy | rate /s | OLTP threads | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory-c2 | hotspot:0 | 1.066666666666667 | 0 | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.25 | 1.066666666666667 | 0 | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.5 | 1.066666666666667 | 0 | 1.01 | 0.01 | 0.01 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.75 | 1.066666666666667 | 0 | 1.02 | 0.02 | 0.02 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:1 | 1.066666666666667 | 0 | 1.02 | 0.02 | 0.02 | 0 | 0 | 0 |  |

Feasible range: 130 requests, hotspot:0, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | plain, dory-c2 |

| plain: rate /s | no OLTP |
|---|---|
| 1.06667 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 100% completed, backlog +0.0677/s |

| dory-c2: rate /s | no OLTP |
|---|---|
| 1.06667 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 1.06667 | 1 / 1 | only without OLTP |  |
| long-ssi | 1.06667 | 0 / 1 | no feasible point |  |
| dory-c2 | 1.06667 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | no OLTP | 1 / 1 | 1.06667 |
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| dory-c2 | no OLTP | 1 / 1 | 1.06667 |

Feasible range: 130 requests, hotspot:0.25, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | plain, dory-c2 |

| plain: rate /s | no OLTP |
|---|---|
| 1.06667 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 100% completed, backlog +0.1645/s |

| dory-c2: rate /s | no OLTP |
|---|---|
| 1.06667 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 1.06667 | 1 / 1 | only without OLTP |  |
| long-ssi | 1.06667 | 0 / 1 | no feasible point |  |
| dory-c2 | 1.06667 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | no OLTP | 1 / 1 | 1.06667 |
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| dory-c2 | no OLTP | 1 / 1 | 1.06667 |

Feasible range: 130 requests, hotspot:0.5, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | plain, dory-c2 |

| plain: rate /s | no OLTP |
|---|---|
| 1.06667 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 76% completed, backlog +0.484/s |

| dory-c2: rate /s | no OLTP |
|---|---|
| 1.06667 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 1.06667 | 1 / 1 | only without OLTP |  |
| long-ssi | 1.06667 | 0 / 1 | no feasible point |  |
| dory-c2 | 1.06667 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | no OLTP | 1 / 1 | 1.06667 |
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| dory-c2 | no OLTP | 1 / 1 | 1.06667 |

Feasible range: 130 requests, hotspot:0.75, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | plain, dory-c2 |

| plain: rate /s | no OLTP |
|---|---|
| 1.06667 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 62% completed, backlog +0.6812/s |

| dory-c2: rate /s | no OLTP |
|---|---|
| 1.06667 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 1.06667 | 1 / 1 | only without OLTP |  |
| long-ssi | 1.06667 | 0 / 1 | no feasible point |  |
| dory-c2 | 1.06667 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | no OLTP | 1 / 1 | 1.06667 |
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| dory-c2 | no OLTP | 1 / 1 | 1.06667 |

Feasible range: 130 requests, hotspot:1, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | plain, dory-c2 |

| plain: rate /s | no OLTP |
|---|---|
| 1.06667 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 32% completed, backlog +0.9665/s |

| dory-c2: rate /s | no OLTP |
|---|---|
| 1.06667 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 1.06667 | 1 / 1 | only without OLTP |  |
| long-ssi | 1.06667 | 0 / 1 | no feasible point |  |
| dory-c2 | 1.06667 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | no OLTP | 1 / 1 | 1.06667 |
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| dory-c2 | no OLTP | 1 / 1 | 1.06667 |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 or 256 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
