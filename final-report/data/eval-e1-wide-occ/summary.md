| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 130 | hotspot:0.5 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 82 | 48 | 48 | 0 | 63.1% | 0.4508 | FAIL | 220.0 | 57 | 2 | 51.0 | 100.0 | 21.25 | 20.25 | 558 | 1.0 |
| long-cache | 130 | hotspot:0.5 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 124 | 6 | 6 | 0 | 95.4% | 0.2126 | FAIL | 194.31 | 33 | 1 | 27.92 | 98.45 | 4.95 | 65.17 | 1994 | 1.0 |
| long-ssi | 130 | hotspot:0.75 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 60 | 70 | 70 | 0 | 46.2% | 0.6455 | FAIL | 219.07 | 76 | 1 | 65.95 | 100.01 | 27.39 | 26.39 | 770 | 1.0 |
| long-cache | 130 | hotspot:0.75 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 106 | 24 | 24 | 0 | 81.5% | 0.4045 | FAIL | 191.63 | 53 | 4 | 39.92 | 100.0 | 4.82 | 96.93 | 3042 | 1.0 |
| long-ssi | 130 | hotspot:0.9 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 40 | 90 | 90 | 0 | 30.8% | 0.7686 | FAIL | 220.0 | 89 | 3 | 79.65 | 100.01 | 32.76 | 31.78 | 956 | 1.0 |
| long-cache | 130 | hotspot:0.9 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 92 | 38 | 38 | 0 | 70.8% | 0.5143 | FAIL | 209.42 | 63 | 1 | 53.57 | 100.0 | 4.73 | 128.12 | 4068 | 1.0 |
| long-ssi | 130 | hotspot:1 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 22 | 108 | 108 | 0 | 16.9% | 0.8969 | FAIL | 220.94 | 101 | 2 | 91.77 | 100.01 | 37.9 | 36.91 | 1132 | 1.0 |
| long-cache | 130 | hotspot:1 | 0.0 | fake | 1.066666666666667 | 0 | 1 / 1 | 71 | 59 | 59 | 0 | 54.6% | 0.6842 | FAIL | 218.24 | 82 | 6 | 72.69 | 100.03 | 4.57 | 161.07 | 5155 | 1.0 |
| long-ssi | 160 | hotspot:0.9 | 0.0 | fake | 2.133333333333333 | 0 | 1 / 1 | 36 | 124 | 124 | 0 | 22.5% | 1.8179 | FAIL | 174.53 | 138 | 3 | 84.56 | 100.03 | 34.21 | 33.22 | 1242 | 1.0 |
| long-cache | 160 | hotspot:0.9 | 0.0 | fake | 2.133333333333333 | 0 | 1 / 1 | 59 | 101 | 101 | 0 | 36.9% | 1.6864 | FAIL | 173.6 | 130 | 9 | 77.8 | 100.7 | 4.4 | 103.81 | 4074 | 1.0 |

Feasible range: 130 requests, hotspot:0.5, d 0, fake, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 1.06667 | none |

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 63% completed, backlog +0.4508/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 95% completed, backlog +0.2126/s |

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
| 1.06667 | FAIL, 46% completed, backlog +0.6455/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 82% completed, backlog +0.4045/s |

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

| long-ssi: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 31% completed, backlog +0.7686/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 71% completed, backlog +0.5143/s |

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
| 1.06667 | FAIL, 17% completed, backlog +0.8969/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 1.06667 | FAIL, 55% completed, backlog +0.6842/s |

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
| 2.13333 | FAIL, 22% completed, backlog +1.8179/s |

| long-cache: rate /s | no OLTP |
|---|---|
| 2.13333 | FAIL, 37% completed, backlog +1.6864/s |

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
