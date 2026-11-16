| method | C | policy | d | r | think | valid / runs | requests | booked | not booked | booked share | timed out | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 1 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 3 | 3 | 0 | 1.0 | 0 | 60.32 | 0.05 | 20.1 | 20.13 | 4 | 4 | 0 | 0 | 0.667 | 0 |
| long-ssi | 1 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 3 | 3 | 0 | 1.0 | 0 | 90.22 | 0.033 | 35.07 | 35.1 | 6 | 6.67 | 2 | 0 | 1.0 | 0 |
| dory | 1 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 3 | 3 | 0 | 1.0 | 0 | 70.55 | 0.043 | 20.17 | 29.24 | 4.67 | 17.33 | 0 | 0 | 1.0 | 0 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 3 | 3 | 0 | 1.0 | 0 | 60.54 | 0.05 | 20.19 | 20.19 | 4 | 17.33 | 0 | 0 | 1.0 | 0 |
| plain | 4 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 12 | 8 | 4 | 0.667 | 0 | 60.76 | 0.198 | 20.27 | 20.31 | 4 | 4.5 | 6 | 0 | 0.5 | 0 |
| long-ssi | 4 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 12 | 12 | 0 | 1.0 | 0 | 4132.03 | 0.003 | 420.5 | 3369.9 | 163.75 | 217 | 639 | 109 | 1.0 | 0 |
| dory | 4 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 12 | 12 | 0 | 1.0 | 0 | 364.28 | 0.033 | 40.54 | 217.97 | 15.5 | 73.17 | 0 | 0 | 1.0 | 0 |
| dory-facts | 4 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 12 | 12 | 0 | 1.0 | 0 | 80.98 | 0.148 | 20.46 | 35.34 | 4.83 | 29.5 | 0 | 0 | 1.0 | 0 |
| plain | 8 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 24 | 17 | 7 | 0.708 | 0 | 60.87 | 0.394 | 20.14 | 20.54 | 4 | 4.67 | 16 | 0 | 0.294 | 0 |
| long-ssi | 8 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 24 | 4 | 20 | 0.167 | 20 | 16200.29 | 0.0 | 20.17 | 4419.81 | 837.08 | 1115.5 | 6682 | 620 | 1.0 | 0 |
| dory | 8 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 24 | 24 | 0 | 1.0 | 0 | 859.62 | 0.028 | 95.92 | 667.91 | 39.33 | 194.42 | 0 | 0 | 1.0 | 0 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 24 | 24 | 0 | 1.0 | 0 | 81.57 | 0.294 | 20.38 | 38.34 | 4.46 | 31.5 | 0 | 0 | 1.0 | 0 |
| plain | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 24 | 24 | 0.5 | 0 | 61.97 | 0.775 | 20.4 | 21.1 | 4 | 4.21 | 10 | 0 | 0.208 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 2247.33 | 0.021 | 214.92 | 1128.43 | 81.06 | 405.62 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 202.62 | 0.237 | 43.22 | 117.23 | 10.88 | 66.6 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | 1.33 | 0 | 0 | 0.33 | 0.33 | 0 | 6 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1.33 | 0 | 0 | 0.33 | 0.33 | 0.67 | 4 |
| dory | 4 | hotspot:0.9 | 5.0 | 7.17 | 0.42 | 0 | 5.75 | 5.75 | 0 | 44 |
| dory-facts | 4 | hotspot:0.9 | 5.0 | 2.67 | 0.25 | 0 | 1.42 | 1.42 | 2 | 7 |
| dory | 8 | hotspot:0.9 | 5.0 | 19 | 0.12 | 0 | 17.88 | 17.88 | 0.17 | 156 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 2.79 | 0.21 | 0 | 1.58 | 1.58 | 2.71 | 8 |
| dory | 16 | hotspot:0.9 | 5.0 | 40.25 | 0.19 | 0.02 | 39.06 | 39.06 | 0.15 | 310 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 6.31 | 0.29 | 0 | 5 | 5.02 | 3.08 | 29 |

| method | C | policy | d | r | think | timed out | stale fare | b_oltp tpm | b_oltp p90 ms | lock wait ms | failed | skipped | hot λd | hot λd (seat, price) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 1 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 3.0 | 2.8 | 0.0 | 0 | 0 | 0.249 | 0.166 |
| long-ssi | 1 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 2.0 | 1696.3 | 0.0 | 0 | 0 | 0.166 | 0.111 |
| dory | 1 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 2.6 | 2.7 | 0.0 | 0 | 0 | 0.213 | 0.142 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 3.0 | 2.6 | 0.0 | 0 | 0 | 0.248 | 0.165 |
| plain | 4 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 4 | 10.9 | 3.8 | 0.0 | 0 | 0 | 0.741 | 0.494 |
| long-ssi | 4 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 16.0 | 2.8 | 1.1 | 0 | 0 | 1.127 | 0.739 |
| dory | 4 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 14.0 | 3.3 | 0.0 | 0 | 0 | 1.016 | 0.604 |
| dory-facts | 4 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 10.4 | 5.5 | 0.0 | 0 | 0 | 0.741 | 0.494 |
| plain | 8 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 7 | 25.6 | 4.5 | 0.0 | 0 | 0 | 1.971 | 1.478 |
| long-ssi | 8 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 20 | 0 | 32.0 | 2.8 | 0.0 | 0 | 0 | 2.334 | 1.559 |
| dory | 8 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 31.3 | 3.4 | 0.0 | 0 | 0 | 2.251 | 1.437 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 22.8 | 5.3 | 0.0 | 0 | 0 | 1.716 | 1.226 |
| plain | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 24 | 55.2 | 4.6 | 0.9 | 0 | 0 | 4.196 | 3.066 |
| dory | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 65.6 | 2.8 | 0.0 | 0 | 0 | 4.737 | 3.061 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 56.9 | 4.8 | 0.0 | 0 | 0 | 3.998 | 2.468 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

r: b_oltp threads per worker (0: the run without b_oltp, the baseline); think: their mean think time, s. requests: the requests of the runs; booked: those that booked; not booked: the others (rejected, agent errors, failed, timed out); booked share: booked ÷ requests. timed out: requests that reached their deadline, which does not make a run with b_oltp invalid. stale fare: requests plain's booking rejected because the price changed after its search (payment amount does not add up). b_oltp tpm: b_oltp transactions done per minute; p90 ms: their latency, lock waits and retries included; lock wait ms: the mean wait for their row in this process; failed: still failing after their retries; skipped: holds that found no two seats. hot λd: b_oltp's committed writes per second on the hottest row times d; (seat, price): seat_hold and price_change only, the writes that change what the agents read.
