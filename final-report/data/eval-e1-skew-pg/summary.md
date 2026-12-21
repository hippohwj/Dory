| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 65 | hotspot:0 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0231 | pass | 131.48 | 9 | 0 | 12.21 | 15.33 | 5 | 4 | 0 | 1.0 |
| long-ssi | 65 | hotspot:0 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0314 | FAIL | 131.48 | 10 | 0 | 13.15 | 21.37 | 5.37 | 4.37 | 6 | 1.0 |
| dory-c2 | 65 | hotspot:0 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0243 | pass | 131.59 | 9 | 0 | 12.33 | 15.43 | 5 | 14 | 0 | 1.0 |
| plain | 65 | hotspot:0.25 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0231 | pass | 131.48 | 9 | 0 | 12.21 | 15.32 | 5 | 4 | 0 | 1.0 |
| long-ssi | 65 | hotspot:0.25 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0377 | FAIL | 173.76 | 11 | 0 | 16.54 | 44.47 | 6.72 | 5.72 | 28 | 1.0 |
| dory-c2 | 65 | hotspot:0.25 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0243 | pass | 131.58 | 9 | 0 | 12.33 | 15.47 | 5 | 14.12 | 0 | 1.0 |
| plain | 65 | hotspot:0.5 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0231 | pass | 131.48 | 9 | 0 | 12.21 | 15.33 | 5 | 4 | 0 | 1.0 |
| long-ssi | 65 | hotspot:0.5 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 46 | 19 | 19 | 0 | 70.8% | 0.2112 | FAIL | 206.88 | 27 | 0 | 46.84 | 100.0 | 18.68 | 17.69 | 235 | 1.0 |
| dory-c2 | 65 | hotspot:0.5 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0243 | pass | 131.58 | 9 | 0 | 12.33 | 15.54 | 5 | 14.12 | 0 | 1.0 |
| plain | 65 | hotspot:0.75 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0231 | pass | 131.48 | 9 | 0 | 12.21 | 15.33 | 5 | 4 | 0 | 1.0 |
| long-ssi | 65 | hotspot:0.75 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 37 | 28 | 28 | 0 | 56.9% | 0.3126 | FAIL | 216.25 | 38 | 0 | 62.17 | 100.0 | 24.51 | 23.52 | 330 | 1.0 |
| dory-c2 | 65 | hotspot:0.75 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0243 | pass | 131.58 | 9 | 0 | 12.34 | 15.49 | 5 | 14.12 | 0 | 1.0 |
| plain | 65 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0231 | pass | 131.48 | 9 | 0 | 12.21 | 15.33 | 5 | 4 | 0 | 1.0 |
| long-ssi | 65 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 27 | 38 | 38 | 0 | 41.5% | 0.3751 | FAIL | 220.0 | 43 | 0 | 75.51 | 100.0 | 29.68 | 28.69 | 421 | 1.0 |
| dory-c2 | 65 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0243 | pass | 131.59 | 9 | 0 | 12.34 | 15.5 | 5 | 14.06 | 0 | 1.0 |
| plain | 65 | hotspot:1 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0231 | pass | 131.48 | 9 | 0 | 12.21 | 15.33 | 5 | 4 | 0 | 1.0 |
| long-ssi | 65 | hotspot:1 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 21 | 44 | 44 | 0 | 32.3% | 0.4135 | FAIL | 216.25 | 48 | 0 | 83.94 | 100.01 | 33.62 | 32.62 | 490 | 1.0 |
| dory-c2 | 65 | hotspot:1 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0243 | pass | 131.58 | 9 | 0 | 12.33 | 15.44 | 5 | 14.06 | 0 | 1.0 |

| method | policy | rate /s | OLTP threads | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory-c2 | hotspot:0 | 0.5333333333333333 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.25 | 0.5333333333333333 | 0 | 1.03 | 0.03 | 0.03 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.5 | 0.5333333333333333 | 0 | 1.02 | 0.02 | 0.02 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.75 | 0.5333333333333333 | 0 | 1.03 | 0.03 | 0.03 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.9 | 0.5333333333333333 | 0 | 1.02 | 0.02 | 0.02 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:1 | 0.5333333333333333 | 0 | 1.02 | 0.02 | 0.02 | 0 | 0 | 0 | 5 |

Feasible range: 65 requests, hotspot:0, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | plain, dory-c2 |

| plain: rate /s | no OLTP |
|---|---|
| 0.533333 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 100% completed, backlog +0.0314/s |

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

Feasible range: 65 requests, hotspot:0.25, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | plain, dory-c2 |

| plain: rate /s | no OLTP |
|---|---|
| 0.533333 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 100% completed, backlog +0.0377/s |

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

Feasible range: 65 requests, hotspot:0.5, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | plain, dory-c2 |

| plain: rate /s | no OLTP |
|---|---|
| 0.533333 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 71% completed, backlog +0.2112/s |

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

Feasible range: 65 requests, hotspot:0.75, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | plain, dory-c2 |

| plain: rate /s | no OLTP |
|---|---|
| 0.533333 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 57% completed, backlog +0.3126/s |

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

Feasible range: 65 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | plain, dory-c2 |

| plain: rate /s | no OLTP |
|---|---|
| 0.533333 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 42% completed, backlog +0.3751/s |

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

Feasible range: 65 requests, hotspot:1, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | plain, dory-c2 |

| plain: rate /s | no OLTP |
|---|---|
| 0.533333 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 32% completed, backlog +0.4135/s |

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
