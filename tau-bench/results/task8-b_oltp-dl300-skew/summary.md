| method | C | policy | d | r | think | valid / runs | requests | booked | not booked | booked share | timed out | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 16 | hotspot:0 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 45 | 3 | 0.938 | 0 | 61.96 | 0.775 | 20.41 | 21.05 | 4 | 4.04 | 2 | 0 | 0.867 | 0 |
| long-ssi | 16 | hotspot:0 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 185.61 | 0.259 | 20.41 | 65.15 | 6.4 | 7.17 | 38 | 14 | 1.0 | 0 |
| dory | 16 | hotspot:0 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 101.61 | 0.472 | 20.29 | 37.21 | 4.58 | 16.92 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 82.14 | 0.584 | 20.3 | 30.72 | 4.31 | 17.08 | 0 | 0 | 1.0 | 0 |
| plain | 16 | hotspot:0.25 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 42 | 6 | 0.875 | 0 | 61.7 | 0.778 | 20.27 | 20.97 | 4 | 4.02 | 1 | 0 | 0.81 | 0 |
| long-ssi | 16 | hotspot:0.25 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 40 | 8 | 0.833 | 8 | 370.31 | 0.108 | 20.34 | 66.11 | 15.25 | 19.04 | 183 | 36 | 1.0 | 0 |
| dory | 16 | hotspot:0.25 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 295.6 | 0.162 | 20.47 | 209.19 | 9.29 | 40.96 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.25 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 81.22 | 0.591 | 20.28 | 31.13 | 4.33 | 19.58 | 0 | 0 | 1.0 | 0 |
| plain | 16 | hotspot:0.5 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 47 | 1 | 0.979 | 0 | 60.97 | 0.787 | 20.16 | 20.68 | 4 | 4.44 | 21 | 0 | 0.319 | 0 |
| long-ssi | 16 | hotspot:0.5 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 18 | 30 | 0.375 | 30 | 900.31 | 0.02 | 20.23 | 59.97 | 39.67 | 51.81 | 583 | 62 | 1.0 | 0 |
| dory | 16 | hotspot:0.5 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 36 | 12 | 0.75 | 12 | 691.18 | 0.052 | 30.6 | 258.25 | 25.96 | 126.23 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 165.17 | 0.291 | 33.84 | 66.89 | 6.71 | 42.1 | 0 | 0 | 1.0 | 0 |
| plain | 16 | hotspot:0.75 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 28 | 20 | 0.583 | 0 | 61.52 | 0.78 | 20.18 | 21.03 | 4 | 4.04 | 2 | 0 | 0.5 | 0 |
| long-ssi | 16 | hotspot:0.75 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 14 | 34 | 0.292 | 34 | 900.24 | 0.016 | 20.15 | 55.4 | 43.75 | 57.31 | 651 | 83 | 1.0 | 0 |
| dory | 16 | hotspot:0.75 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 35 | 13 | 0.729 | 13 | 900.2 | 0.039 | 46.96 | 257.62 | 29.25 | 143.25 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.75 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 132.09 | 0.363 | 23.13 | 58.84 | 6.29 | 38.12 | 0 | 0 | 1.0 | 0 |
| plain | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 26 | 22 | 0.542 | 0 | 61.44 | 0.781 | 20.21 | 20.82 | 4 | 4.29 | 14 | 0 | 0.192 | 0 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 6 | 42 | 0.125 | 42 | 900.34 | 0.007 | 20.22 | 46.47 | 52.81 | 69.5 | 800 | 60 | 1.0 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 23 | 25 | 0.479 | 25 | 900.65 | 0.026 | 120.75 | 253.03 | 42.79 | 211.92 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 198.04 | 0.242 | 40.3 | 98.06 | 9.71 | 57.79 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 16 | hotspot:0 | 5.0 | 1.29 | 0 | 0 | 0.29 | 0.29 | 0 | 12 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1.29 | 0 | 0 | 0.29 | 0.29 | 0.27 | 8 |
| dory | 16 | hotspot:0.25 | 5.0 | 3.77 | 0.12 | 0 | 2.65 | 2.65 | 0 | 50 |
| dory-facts | 16 | hotspot:0.25 | 5.0 | 1.56 | 0.02 | 0 | 0.54 | 0.54 | 0.75 | 8 |
| dory | 16 | hotspot:0.5 | 5.0 | 12.29 | 0 | 0 | 11.54 | 11.54 | 0.04 | 60 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 3.88 | 0.21 | 0.02 | 2.65 | 2.67 | 2.58 | 14 |
| dory | 16 | hotspot:0.75 | 5.0 | 13.96 | 0.04 | 0 | 13.19 | 13.19 | 0 | 60 |
| dory-facts | 16 | hotspot:0.75 | 5.0 | 3.48 | 0.15 | 0 | 2.33 | 2.33 | 2.15 | 14 |
| dory | 16 | hotspot:0.9 | 5.0 | 20.85 | 0.12 | 0 | 20.25 | 20.25 | 0.08 | 60 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 5.44 | 0.25 | 0 | 4.19 | 4.19 | 2.62 | 20 |

| method | C | policy | d | r | think | timed out | stale fare | b_oltp tpm | b_oltp p90 ms | lock wait ms | failed | skipped | hot λd | hot λd (seat, price) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 16 | hotspot:0 | 5.0 | 1.0 | 15.0 | 0 | 3 | 55.2 | 4.9 | 0.0 | 0 | 0 | 0.403 | 0.323 |
| long-ssi | 16 | hotspot:0 | 5.0 | 1.0 | 15.0 | 0 | 0 | 56.6 | 5.1 | 0.0 | 0 | 0 | 0.296 | 0.189 |
| dory | 16 | hotspot:0 | 5.0 | 1.0 | 15.0 | 0 | 0 | 53.7 | 4.2 | 0.0 | 0 | 0 | 0.295 | 0.148 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1.0 | 15.0 | 0 | 0 | 54.0 | 5.5 | 0.0 | 0 | 0 | 0.365 | 0.304 |
| plain | 16 | hotspot:0.25 | 5.0 | 1.0 | 15.0 | 0 | 6 | 55.4 | 4.1 | 0.0 | 0 | 0 | 0.81 | 0.648 |
| long-ssi | 16 | hotspot:0.25 | 5.0 | 1.0 | 15.0 | 8 | 0 | 59.1 | 2.5 | 3.2 | 0 | 0 | 0.905 | 0.54 |
| dory | 16 | hotspot:0.25 | 5.0 | 1.0 | 15.0 | 0 | 0 | 56.4 | 2.8 | 0.0 | 0 | 0 | 0.846 | 0.524 |
| dory-facts | 16 | hotspot:0.25 | 5.0 | 1.0 | 15.0 | 0 | 0 | 53.9 | 3.3 | 0.0 | 0 | 0 | 0.739 | 0.554 |
| plain | 16 | hotspot:0.5 | 5.0 | 1.0 | 15.0 | 0 | 1 | 54.1 | 4.0 | 0.0 | 0 | 0 | 3.034 | 2.132 |
| long-ssi | 16 | hotspot:0.5 | 5.0 | 1.0 | 15.0 | 30 | 0 | 63.8 | 2.4 | 0.0 | 0 | 0 | 3.293 | 2.155 |
| dory | 16 | hotspot:0.5 | 5.0 | 1.0 | 15.0 | 12 | 0 | 63.4 | 2.6 | 0.0 | 0 | 0 | 3.291 | 2.105 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 1.0 | 15.0 | 0 | 0 | 54.9 | 3.3 | 0.0 | 0 | 0 | 2.755 | 1.847 |
| plain | 16 | hotspot:0.75 | 5.0 | 1.0 | 15.0 | 0 | 20 | 54.6 | 4.2 | 0.0 | 0 | 0 | 3.576 | 2.601 |
| long-ssi | 16 | hotspot:0.75 | 5.0 | 1.0 | 15.0 | 34 | 0 | 63.8 | 2.4 | 0.0 | 0 | 0 | 3.81 | 2.477 |
| dory | 16 | hotspot:0.75 | 5.0 | 1.0 | 15.0 | 13 | 0 | 63.9 | 2.8 | 0.0 | 0 | 0 | 3.81 | 2.477 |
| dory-facts | 16 | hotspot:0.75 | 5.0 | 1.0 | 15.0 | 0 | 0 | 56.3 | 3.5 | 0.0 | 0 | 0 | 3.596 | 2.385 |
| plain | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 22 | 54.7 | 3.3 | 0.0 | 0 | 0 | 4.15 | 3.011 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 42 | 0 | 63.8 | 2.3 | 0.0 | 0 | 0 | 4.609 | 2.993 |
| dory | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 25 | 0 | 63.9 | 2.2 | 0.0 | 0 | 0 | 4.613 | 2.998 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 56.4 | 3.3 | 0.0 | 0 | 0 | 3.964 | 2.449 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

r: b_oltp threads per worker (0: the run without b_oltp, the baseline); think: their mean think time, s. requests: the requests of the runs; booked: those that booked; not booked: the others (rejected, agent errors, failed, timed out); booked share: booked ÷ requests. timed out: requests that reached their deadline, which does not make a run with b_oltp invalid. stale fare: requests plain's booking rejected because the price changed after its search (payment amount does not add up). b_oltp tpm: b_oltp transactions done per minute; p90 ms: their latency, lock waits and retries included; lock wait ms: the mean wait for their row in this process; failed: still failing after their retries; skipped: holds that found no two seats. hot λd: b_oltp's committed writes per second on the hottest row times d; (seat, price): seat_hold and price_change only, the writes that change what the agents read.
