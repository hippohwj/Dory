| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 160 | hotspot:0.9 | 0.0 | fake | 2.133333333333333 | 0 | 1 / 1 | 160 | 0 | 0 | 0 | 100.0% | 0.2014 | FAIL | 87.36 | 30 | 1 | 12.13 | 15.07 | 5 | 4.02 | 3 | 1.0 |
| dory-c2 | 160 | hotspot:0.9 | 0.0 | fake | 2.133333333333333 | 0 | 1 / 1 | 160 | 0 | 0 | 0 | 100.0% | 0.2179 | FAIL | 87.47 | 30 | 0 | 12.32 | 15.25 | 5 | 14.65 | 0 | 1.0 |
| plain | 515 | hotspot:0.9 | 0.0 | fake | 4.266666666666667 | 0 | 1 / 1 | 515 | 0 | 0 | 0 | 100.0% | 0.1597 | pass | 132.15 | 58 | 4 | 12.24 | 15.09 | 5 | 4.05 | 24 | 1.0 |
| long-ssi | 515 | hotspot:0.9 | 0.0 | fake | 4.266666666666667 | 0 | 1 / 1 | 62 | 453 | 453 | 0 | 12.0% | 3.6375 | FAIL | 220.47 | 256 | 247 | 93.1 | 102.46 | 20.49 | 19.57 | 2272 | 1.0 |
| dory-c2 | 515 | hotspot:0.9 | 0.0 | fake | 4.266666666666667 | 0 | 1 / 1 | 169 | 346 | 346 | 0 | 32.8% | 3.4511 | FAIL | 215.29 | 256 | 185 | 85.34 | 109.62 | 4.94 | 38.29 | 0 | 1.0 |
| plain | 1020 | hotspot:0.9 | 0.0 | fake | 8.533333333333333 | 0 | 1 / 1 | 1020 | 0 | 0 | 0 | 100.0% | 0.3735 | pass | 133.91 | 116 | 28 | 12.52 | 15.52 | 5 | 4.7 | 713 | 1.0 |
| long-ssi | 1020 | hotspot:0.9 | 0.0 | fake | 8.533333333333333 | 0 | 1 / 1 | 89 | 931 | 931 | 0 | 8.7% | 7.803 | FAIL | 219.42 | 256 | 758 | 97.71 | 102.83 | 11.33 | 10.36 | 2108 | 1.0 |
| dory-c2 | 1020 | hotspot:0.9 | 0.0 | fake | 8.533333333333333 | 0 | 1 / 1 | 45 | 975 | 975 | 0 | 4.4% | 7.9598 | FAIL | 219.42 | 256 | 777 | 105.25 | 116.81 | 3.8 | 15.87 | 0 | 1.0 |
| plain | 1020 | hotspot:0.9 | 0.0 | fake | 17.06666666666667 | 0 | 0 / 1 | 793 | 227 | 227 | 0 | 77.8% | 13.1496 | FAIL | 155.9 | 256 | 768 | 63.48 | 100.13 | 4.79 | 20.05 | 16557 | 1.0 |
| dory-c2 | 1020 | hotspot:0.9 | 0.0 | fake | 17.06666666666667 | 0 | 1 / 1 | 36 | 984 | 984 | 0 | 3.5% | 16.8692 | FAIL | 159.71 | 256 | 778 | 102.81 | 111.33 | 2.61 | 11.4 | 0 | 1.0 |

| method | policy | rate /s | OLTP threads | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory-c2 | hotspot:0.9 | 2.133333333333333 | 0 | 1.1 | 0.1 | 0.1 | 0 | 0 | 0 | 5 |
| dory-c2 | hotspot:0.9 | 4.266666666666667 | 0 | 5.2 | 4.04 | 3.43 | 0 | 0.84 | 0 | 5 |
| dory-c2 | hotspot:0.9 | 8.533333333333333 | 0 | 1.32 | 0.9 | 0.69 | 0.03 | 0.37 | 0 | 5 |
| dory-c2 | hotspot:0.9 | 17.06666666666667 | 0 | 1.14 | 0.71 | 0.52 | 0.03 | 0.38 | 0 | 5 |

Feasible range: 160 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 2.13333 | none |

| plain: rate /s | no OLTP |
|---|---|
| 2.13333 | FAIL, 100% completed, backlog +0.2014/s |

| dory-c2: rate /s | no OLTP |
|---|---|
| 2.13333 | FAIL, 100% completed, backlog +0.2179/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 2.13333 | 0 / 1 | no feasible point |  |
| dory-c2 | 2.13333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | no OLTP | 0 / 1 | no feasible point |
| dory-c2 | no OLTP | 0 / 1 | no feasible point |

Feasible range: 515 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 4.26667 | plain |

| plain: rate /s | no OLTP |
|---|---|
| 4.26667 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 4.26667 | FAIL, 12% completed, backlog +3.6375/s |

| dory-c2: rate /s | no OLTP |
|---|---|
| 4.26667 | FAIL, 33% completed, backlog +3.4511/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 4.26667 | 1 / 1 | only without OLTP |  |
| long-ssi | 4.26667 | 0 / 1 | no feasible point |  |
| dory-c2 | 4.26667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | no OLTP | 1 / 1 | 4.26667 |
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| dory-c2 | no OLTP | 0 / 1 | no feasible point |

Feasible range: 1020 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 8.53333 | plain |
| 17.0667 | none |

| plain: rate /s | no OLTP |
|---|---|
| 8.53333 | pass |
| 17.0667 | FAIL, 78% completed, backlog +13.1496/s |

| long-ssi: rate /s | no OLTP |
|---|---|
| 8.53333 | FAIL, 9% completed, backlog +7.803/s |
| 17.0667 |  |

| dory-c2: rate /s | no OLTP |
|---|---|
| 8.53333 | FAIL, 4% completed, backlog +7.9598/s |
| 17.0667 | FAIL, 4% completed, backlog +16.8692/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 8.53333 | 1 / 1 | only without OLTP |  |
| plain | 17.0667 | 0 / 1 | no feasible point |  |
| long-ssi | 8.53333 | 0 / 1 | no feasible point |  |
| long-ssi | 17.0667 | 0 / 0 | not judged |  |
| dory-c2 | 8.53333 | 0 / 1 | no feasible point |  |
| dory-c2 | 17.0667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | no OLTP | 1 / 2 | 8.53333 |
| long-ssi | no OLTP | 0 / 1 | no feasible point |
| dory-c2 | no OLTP | 0 / 2 | no feasible point |

Invalid runs:

- plain w204-h0.9-d0-a17.0667-t0-fake-s0-20261220T192802Z: 49 business problems

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 256 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
