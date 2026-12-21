| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 10 | hotspot:0.9 | 0.0 | fake | 0.03333333333333333 | 0 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0 | pass | 281.24 | 1 | 0 | 11.49 | 14.01 | 5 | 4 | 0 | 1.0 |
| long-ssi | 10 | hotspot:0.9 | 0.0 | fake | 0.03333333333333333 | 0 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0 | pass | 281.24 | 1 | 0 | 11.49 | 14.01 | 5 | 4 | 0 | 1.0 |
| dory-c2 | 10 | hotspot:0.9 | 0.0 | fake | 0.03333333333333333 | 0 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0 | pass | 281.36 | 1 | 0 | 11.6 | 14.11 | 5 | 14 | 0 | 1.0 |
| plain | 10 | hotspot:0.9 | 0.0 | fake | 0.06666666666666667 | 0 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | 0.0012 | pass | 146.24 | 1 | 0 | 11.49 | 14.01 | 5 | 4 | 0 | 1.0 |
| long-ssi | 10 | hotspot:0.9 | 0.0 | fake | 0.06666666666666667 | 0 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | 0.0012 | pass | 146.24 | 1 | 0 | 11.49 | 14.01 | 5 | 4 | 0 | 1.0 |
| dory-c2 | 10 | hotspot:0.9 | 0.0 | fake | 0.06666666666666667 | 0 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | 0.0012 | pass | 146.34 | 1 | 0 | 11.6 | 14.13 | 5 | 14 | 0 | 1.0 |
| plain | 20 | hotspot:0.9 | 0.0 | fake | 0.1333333333333333 | 0 | 1 / 1 | 20 | 0 | 0 | 0 | 100.0% | 0.003 | pass | 155.36 | 3 | 0 | 12.12 | 15.06 | 5 | 4 | 0 | 1.0 |
| long-ssi | 20 | hotspot:0.9 | 0.0 | fake | 0.1333333333333333 | 0 | 1 / 1 | 19 | 1 | 1 | 0 | 95.0% | 0.0456 | FAIL | 189.62 | 8 | 0 | 39.98 | 78.26 | 16.1 | 15.1 | 56 | 1.0 |
| dory-c2 | 20 | hotspot:0.9 | 0.0 | fake | 0.1333333333333333 | 0 | 1 / 1 | 20 | 0 | 0 | 0 | 100.0% | 0.002 | pass | 155.47 | 3 | 0 | 12.22 | 15.17 | 5 | 14 | 0 | 1.0 |
| plain | 35 | hotspot:0.9 | 0.0 | fake | 0.2666666666666667 | 0 | 1 / 1 | 35 | 0 | 0 | 0 | 100.0% | 0.0098 | pass | 139.93 | 5 | 0 | 12.14 | 15.26 | 5 | 4 | 0 | 1.0 |
| long-ssi | 35 | hotspot:0.9 | 0.0 | fake | 0.2666666666666667 | 0 | 1 / 1 | 23 | 12 | 12 | 0 | 65.7% | 0.1519 | FAIL | 200.93 | 20 | 0 | 58.21 | 100.0 | 23.11 | 22.14 | 165 | 1.0 |
| dory-c2 | 35 | hotspot:0.9 | 0.0 | fake | 0.2666666666666667 | 0 | 1 / 1 | 35 | 0 | 0 | 0 | 100.0% | 0.0122 | pass | 140.03 | 5 | 0 | 12.25 | 15.36 | 5 | 14 | 0 | 1.0 |
| plain | 65 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0231 | pass | 131.48 | 9 | 0 | 12.21 | 15.33 | 5 | 4 | 0 | 1.0 |
| long-ssi | 65 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 27 | 38 | 38 | 0 | 41.5% | 0.3751 | FAIL | 220.0 | 43 | 0 | 75.67 | 100.0 | 30.11 | 29.12 | 429 | 1.0 |
| dory-c2 | 65 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.0237 | pass | 131.58 | 9 | 0 | 12.34 | 15.44 | 5 | 14.06 | 0 | 1.0 |
| plain | 130 | hotspot:0.9 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.0388 | pass | 133.27 | 16 | 0 | 12.11 | 15.08 | 5 | 4 | 0 | 1.0 |
| long-ssi | 130 | hotspot:0.9 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 39 | 91 | 91 | 0 | 30.0% | 0.8269 | FAIL | 220.0 | 48 | 70 | 83.48 | 100.01 | 24.92 | 23.95 | 697 | 1.0 |
| dory-c2 | 130 | hotspot:0.9 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 130 | 0 | 0 | 0 | 100.0% | 0.0403 | pass | 133.4 | 16 | 0 | 12.26 | 15.25 | 5 | 14.15 | 0 | 1.0 |
| plain | 160 | hotspot:0.9 | 0.0 | fake | 2.133333333333333 | 0 | 1 / 1 | 160 | 0 | 0 | 0 | 100.0% | 0.2014 | FAIL | 87.36 | 30 | 0 | 12.13 | 15.07 | 5 | 4.01 | 2 | 1.0 |
| long-ssi | 160 | hotspot:0.9 | 0.0 | fake | 2.133333333333333 | 0 | 1 / 1 | 36 | 124 | 124 | 0 | 22.5% | 1.8814 | FAIL | 174.54 | 48 | 109 | 90.57 | 100.01 | 18.38 | 17.41 | 608 | 1.0 |
| dory-c2 | 160 | hotspot:0.9 | 0.0 | fake | 2.133333333333333 | 0 | 1 / 1 | 160 | 0 | 0 | 0 | 100.0% | 0.2129 | FAIL | 87.46 | 30 | 0 | 12.3 | 15.25 | 5 | 14.5 | 0 | 1.0 |

| method | policy | rate /s | OLTP threads | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory-c2 | hotspot:0.9 | 0.03333333333333333 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.9 | 0.06666666666666667 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.9 | 0.1333333333333333 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.9 | 0.2666666666666667 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.9 | 0.5333333333333333 | 0 | 1.02 | 0.02 | 0.02 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.9 | 1.066666666666667 | 0 | 1.02 | 0.02 | 0.02 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.9 | 2.133333333333333 | 0 | 1.07 | 0.07 | 0.07 | 0 | 0 | 0 | 5 |

Feasible range: 10 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.0333333 | all |
| 0.0666667 | all |

| plain: rate /s | no OLTP |
|---|---|
| 0.0333333 | pass |
| 0.0666667 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.0333333 | pass |
| 0.0666667 | pass |

| dory-c2: rate /s | no OLTP |
|---|---|
| 0.0333333 | pass |
| 0.0666667 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.0333333 | 1 / 1 | only without OLTP |  |
| plain | 0.0666667 | 1 / 1 | only without OLTP |  |
| long-ssi | 0.0333333 | 1 / 1 | only without OLTP |  |
| long-ssi | 0.0666667 | 1 / 1 | only without OLTP |  |
| dory-c2 | 0.0333333 | 1 / 1 | only without OLTP |  |
| dory-c2 | 0.0666667 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | no OLTP | 2 / 2 | 0.0666667 |
| long-ssi | no OLTP | 2 / 2 | 0.0666667 |
| dory-c2 | no OLTP | 2 / 2 | 0.0666667 |

Feasible range: 20 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.133333 | plain, dory-c2 |

| plain: rate /s | no OLTP |
|---|---|
| 0.133333 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.133333 | FAIL, 95% completed, backlog +0.0456/s |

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

Feasible range: 35 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.266667 | plain, dory-c2 |

| plain: rate /s | no OLTP |
|---|---|
| 0.266667 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.266667 | FAIL, 66% completed, backlog +0.1519/s |

| dory-c2: rate /s | no OLTP |
|---|---|
| 0.266667 | pass |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.266667 | 1 / 1 | only without OLTP |  |
| long-ssi | 0.266667 | 0 / 1 | no feasible point |  |
| dory-c2 | 0.266667 | 1 / 1 | only without OLTP |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | no OLTP | 1 / 1 | 0.266667 |
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| dory-c2 | no OLTP | 1 / 1 | 0.266667 |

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

Feasible range: 130 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | plain, dory-c2 |

| plain: rate /s | no OLTP |
|---|---|
| 1.06667 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 30% completed, backlog +0.8269/s |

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

Feasible range: 160 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 2.13333 | none |

| plain: rate /s | no OLTP |
|---|---|
| 2.13333 | FAIL, 100% completed, backlog +0.2014/s |

| long-ssi: rate /s | no OLTP |
|---|---|
| 2.13333 | FAIL, 22% completed, backlog +1.8814/s |

| dory-c2: rate /s | no OLTP |
|---|---|
| 2.13333 | FAIL, 100% completed, backlog +0.2129/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 2.13333 | 0 / 1 | no feasible point |  |
| long-ssi | 2.13333 | 0 / 1 | no feasible point |  |
| dory-c2 | 2.13333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | no OLTP | 0 / 1 | no feasible point |
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| dory-c2 | no OLTP | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
