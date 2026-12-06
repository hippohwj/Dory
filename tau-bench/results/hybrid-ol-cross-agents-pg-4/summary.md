| method | requests | policy | d | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 48 | hotspot:0.8 | 5.0 | 0.06666666666666667 | 0 | 1 / 1 | 48 | 0 | 0 | 100.0% | -0.0 | pass | 725.1 | 2 | 0 | 20.11 | 20.12 | 4 | 4 | 0 | 1.0 |
| long-ssi | 48 | hotspot:0.8 | 5.0 | 0.06666666666666667 | 0 | 1 / 1 | 45 | 3 | 3 | 92.5% | 0.006 | FAIL | 780.83 | 7 | 0 | 72.15 | 237.28 | 12.94 | 15.98 | 144 | 1.0 |

Feasible range: 48 requests, hotspot:0.8, d 5, no OLTP

| passing: rate /s | no OLTP |
|---|---|
| 0.0666667 | plain |

| plain: rate /s | no OLTP |
|---|---|
| 0.0666667 | pass |

| long-ssi: rate /s | no OLTP |
|---|---|
| 0.0666667 | FAIL, 92% completed, backlog +0.006/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.0666667 | 1 / 1 | only without OLTP |  |
| long-ssi | 0.0666667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | no OLTP | 1 / 1 | 0.0666667 |
| long-ssi | no OLTP | 0 / 1 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 120 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
