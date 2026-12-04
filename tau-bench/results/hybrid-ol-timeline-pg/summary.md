| method | requests | policy | d | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 160 | hotspot:0 | 5.0 | 0.5 | 4 | 1 / 1 | 97 | 63 | 0 | 100.0% | -0.0002 | pass | 398.09 | 11 | 0 | 20.09 | 20.1 | 4 | 4 | 0 | 0.577 |
| long-ssi | 160 | hotspot:0 | 5.0 | 0.5 | 4 | 1 / 1 | 31 | 129 | 129 | 17.9% | 0.4269 | FAIL | 678.01 | 48 | 109 | 275.72 | 300.02 | 31.47 | 41.08 | 1538 | 1.0 |

| method | policy | rate /s | loop | threads | think | done tpm | alone tpm | of alone | requests from s | tpm before | tpm with requests | of before | latency avg ms | p95 ms | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | hotspot:0 | 0.5 | closed | 4 | 0.25 | 942.1 | 945.5 | 0.996 | 60.0 | 952.0 | 943.6 | 0.991 | 1.3 | 1.9 | 0.0 | 0 | 0 | 63 | 6.89 | 13.97 | 3.492 |
| long-ssi | hotspot:0 | 0.5 | closed | 4 | 0.25 | 932.5 | 945.5 | 0.986 | 60.0 | 953.0 | 913.2 | 0.958 | 7.7 | 1.8 | 0.9 | 0 | 0 | 0 | 6.79 | 13.92 | 3.481 |

OLTP alone

| policy | loop | threads | think | seconds | done tpm | latency avg ms | p95 ms | row wait avg ms | failed | skipped | rows | row writes /s | E avg | E max | valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hotspot:0 | closed | 4 | 0.25 | 380.001 | 945.471 | 1.139 | 1.638 | 0.007 | 0 | 0 | 61 | 0.345558 | 6.9112 | 14.1579 | yes |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 40 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, closed loop: threads that each think (think seconds on average), run one transaction and think again, so a slow transaction holds its thread back. done tpm: transactions that ran, per minute. latency: a transaction from its start to its end, the wait for its row and retries included; row wait: the time before it had its row.

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d. alone tpm: the same OLTP transactions with no request beside them, in a run of its own length; of alone: done tpm as a share of it (think times are random, so a few percent either way say nothing).

requests from s: the first request arrives this many seconds after the release, and the OLTP transactions run alone until then. tpm before: the OLTP transactions done a minute in that time; tpm with requests: from the first arrival to the last; of before: the second as a share of the first. timeline.csv has each run with OLTP transactions in steps of 5 s.


OLTP alone: the OLTP transactions of a configuration with no request beside them. threads: the OLTP threads. done tpm: transactions that ran, per minute. latency: a transaction from its start to its end; row wait: the time before it had its row. rows: the rows the requests name. row writes /s: the committed writes a second on a request's row, averaged over the requests. E: those writes times the time a request takes without conflicts (4 d): how many times a request's row changes while the request runs; avg over the requests, max the hottest row's.
