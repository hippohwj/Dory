| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 65 | hotspot:0.9 | 0.0 | fake | 0.5333333333333333 | 0 | 1 / 1 | 65 | 0 | 0 | 0 | 100.0% | 0.3272 | FAIL | 349.0 | 42 | 0 | 116.51 | 253.84 | 5.66 | 4.66 | 12 | 1.0 |
| long-ssi | 130 | hotspot:0.5 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 111 | 19 | 19 | 0 | 85.4% | 0.6228 | FAIL | 398.44 | 84 | 1 | 139.59 | 300.8 | 6.72 | 5.87 | 72 | 1.0 |
| long-ssi | 130 | hotspot:0.75 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 83 | 47 | 47 | 0 | 63.8% | 0.7686 | FAIL | 419.07 | 98 | 0 | 191.08 | 300.57 | 5.67 | 4.85 | 41 | 1.0 |
| long-ssi | 130 | hotspot:1 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 66 | 64 | 64 | 0 | 50.8% | 0.8823 | FAIL | 420.94 | 108 | 1 | 226.64 | 300.67 | 4.46 | 3.6 | 3 | 1.0 |
| long-ssi | 160 | hotspot:0.9 | 0.0 | fake | 2.133333333333333 | 0 | 1 / 1 | 48 | 112 | 112 | 0 | 30.0% | 1.9279 | FAIL | 374.54 | 147 | 0 | 256.7 | 301.0 | 5.37 | 4.77 | 69 | 1.0 |

Feasible range: 65 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.533333 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.533333 | FAIL, 100% completed, backlog +0.3272/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.533333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |

Feasible range: 130 requests, hotspot:0.5, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 85% completed, backlog +0.6228/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 1.06667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |

Feasible range: 130 requests, hotspot:0.75, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 64% completed, backlog +0.7686/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 1.06667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |

Feasible range: 130 requests, hotspot:1, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 51% completed, backlog +0.8823/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 1.06667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |

Feasible range: 160 requests, hotspot:0.9, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 2.13333 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 2.13333 | FAIL, 30% completed, backlog +1.9279/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 2.13333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | no OLTP | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 256 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
