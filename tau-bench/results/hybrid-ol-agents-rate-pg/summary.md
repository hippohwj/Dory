| method | requests | policy | d | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 144 | hotspot:0.8 | 5.0 | 0.225 | 0 | 1 / 1 | 144 | 0 | 0 |  |  |  | 657.6 | 9 | 0 | 20.1 | 20.11 | 4 | 4 | 0 | 0.41 |
| long-ssi | 144 | hotspot:0.8 | 5.0 | 0.225 | 0 | 1 / 1 | 69 | 75 | 75 |  |  |  | 922.52 | 48 | 55 | 196.95 | 300.02 | 27.69 | 36 | 1179 | 1.0 |

long-ssi w16-h0.8-d5-ar0.05-0.4x80-t0 (w16-h0.8-d5-ar0.05-0.4x80-t0-s0-20261206T035500Z), a level 80 s:

| from s | rate /min | arrived | completed | completed /min | booked | timed out | failed | in progress | hot date arrived | hot date completed |
|---|---|---|---|---|---|---|---|---|---|---|
| 0.0 | 3.0 | 4 | 3 | 2.25 | 3 | 0 | 0 | 1 | 3 | 2 |
| 80.0 | 6.0 | 8 | 4 | 3.0 | 4 | 0 | 0 | 5 | 6 | 3 |
| 160.0 | 9.0 | 12 | 5 | 3.75 | 5 | 0 | 0 | 12 | 12 | 4 |
| 240.0 | 12.0 | 16 | 8 | 6.0 | 8 | 0 | 0 | 20 | 10 | 4 |
| 320.0 | 15.0 | 20 | 7 | 5.25 | 7 | 0 | 0 | 33 | 17 | 4 |
| 400.0 | 18.0 | 24 | 10 | 7.5 | 10 | 1 | 0 | 46 | 20 | 4 |
| 480.0 | 21.0 | 28 | 6 | 4.5 | 6 | 9 | 0 | 59 | 24 | 4 |
| 560.0 | 24.0 | 32 | 6 | 4.5 | 6 | 7 | 0 | 78 | 26 | 4 |

plain w16-h0.8-d5-ar0.05-0.4x80-t0 (w16-h0.8-d5-ar0.05-0.4x80-t0-s0-20261206T041032Z), a level 80 s:

| from s | rate /min | arrived | completed | completed /min | booked | timed out | failed | in progress | hot date arrived | hot date completed |
|---|---|---|---|---|---|---|---|---|---|---|
| 0.0 | 3.0 | 4 | 3 | 2.25 | 3 | 0 | 0 | 1 | 3 | 2 |
| 80.0 | 6.0 | 8 | 7 | 5.25 | 7 | 0 | 0 | 2 | 6 | 6 |
| 160.0 | 9.0 | 12 | 11 | 8.25 | 11 | 0 | 0 | 3 | 12 | 10 |
| 240.0 | 12.0 | 16 | 15 | 11.25 | 15 | 0 | 0 | 4 | 10 | 11 |
| 320.0 | 15.0 | 20 | 19 | 14.25 | 19 | 0 | 0 | 5 | 17 | 16 |
| 400.0 | 18.0 | 24 | 23 | 17.25 | 23 | 0 | 0 | 6 | 20 | 17 |
| 480.0 | 21.0 | 28 | 27 | 20.25 | 27 | 0 | 0 | 7 | 24 | 24 |
| 560.0 | 24.0 | 32 | 31 | 23.25 | 31 | 0 | 0 | 8 | 26 | 26 |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 40 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

A ramp: the requests' arrival rate rises a level at a time within one run, and the run's rate /s is the ramp's average; such a run is not judged. arrived: the requests whose arrival is in the level; completed (booked or rejected), booked, timed out and failed: those that ended in it, so a request counts where it ended; completed /min: the completed ones a minute; in progress: arrived and not ended at the level's end; hot date: the same on the date most requests want.

