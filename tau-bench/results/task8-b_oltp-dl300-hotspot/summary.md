| method | C | policy | d | r | think | valid / runs | requests | booked | not booked | booked share | timed out | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 1 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 3 | 3 | 0 | 1.0 | 0 | 60.26 | 0.05 | 20.09 | 20.11 | 4 | 4 | 0 | 0 | 0.667 | 0 |
| long-ssi | 1 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 3 | 3 | 0 | 1.0 | 0 | 90.16 | 0.033 | 35.04 | 35.07 | 6 | 6.67 | 2 | 0 | 1.0 | 0 |
| dory | 1 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 3 | 3 | 0 | 1.0 | 0 | 70.31 | 0.043 | 20.1 | 29.14 | 4.67 | 17.33 | 0 | 0 | 1.0 | 0 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 3 | 3 | 0 | 1.0 | 0 | 60.53 | 0.05 | 20.17 | 20.2 | 4 | 17.33 | 0 | 0 | 1.0 | 0 |
| plain | 4 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 12 | 8 | 4 | 0.667 | 0 | 60.39 | 0.199 | 20.09 | 20.22 | 4 | 4.33 | 4 | 0 | 0.5 | 0 |
| long-ssi | 4 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 12 | 6 | 6 | 0.5 | 6 | 685.19 | 0.009 | 60.12 | 196.84 | 38.08 | 49.75 | 140 | 25 | 1.0 | 0 |
| dory | 4 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 12 | 12 | 0 | 1.0 | 0 | 252.59 | 0.048 | 25.28 | 156.89 | 11.5 | 53.17 | 0 | 0 | 1.0 | 0 |
| dory-facts | 4 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 12 | 12 | 0 | 1.0 | 0 | 80.54 | 0.149 | 20.42 | 35.19 | 5.08 | 27.67 | 0 | 0 | 1.0 | 0 |
| plain | 8 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 24 | 17 | 7 | 0.708 | 0 | 60.53 | 0.396 | 20.1 | 20.32 | 4 | 4.38 | 9 | 0 | 0.294 | 0 |
| long-ssi | 8 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 24 | 3 | 21 | 0.125 | 21 | 900.25 | 0.003 | 20.14 | 20.17 | 52.75 | 69.42 | 399 | 56 | 1.0 | 0 |
| dory | 8 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 24 | 12 | 12 | 0.5 | 12 | 822.57 | 0.015 | 65.49 | 182.93 | 38.08 | 187.58 | 0 | 0 | 1.0 | 0 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 24 | 24 | 0 | 1.0 | 0 | 98.17 | 0.244 | 20.96 | 40.38 | 4.75 | 35.08 | 0 | 0 | 1.0 | 0 |
| plain | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 21 | 27 | 0.438 | 0 | 61.9 | 0.775 | 20.35 | 21.16 | 4 | 4.33 | 16 | 0 | 0.238 | 0 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 6 | 42 | 0.125 | 42 | 900.38 | 0.007 | 20.19 | 46.42 | 52.79 | 69.48 | 800 | 58 | 1.0 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 23 | 25 | 0.479 | 25 | 900.64 | 0.026 | 90.78 | 268.2 | 42.77 | 211.54 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 197.97 | 0.242 | 37.89 | 95.37 | 9.69 | 60.96 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | 1.33 | 0 | 0 | 0.33 | 0.33 | 0 | 6 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1.33 | 0 | 0 | 0.33 | 0.33 | 0.67 | 4 |
| dory | 4 | hotspot:0.9 | 5.0 | 5.17 | 0.42 | 0 | 3.75 | 3.75 | 0 | 42 |
| dory-facts | 4 | hotspot:0.9 | 5.0 | 2.42 | 0.08 | 0 | 1.33 | 1.33 | 1.58 | 7 |
| dory | 8 | hotspot:0.9 | 5.0 | 18.29 | 0.21 | 0 | 17.83 | 17.58 | 0 | 60 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 3.17 | 0.29 | 0 | 1.88 | 1.88 | 2.96 | 8 |
| dory | 16 | hotspot:0.9 | 5.0 | 20.77 | 0.06 | 0 | 20.25 | 20.23 | 0.17 | 60 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 5.69 | 0.25 | 0 | 4.44 | 4.44 | 3.1 | 20 |

| method | C | policy | d | r | think | timed out | stale fare | b_oltp tpm | b_oltp p90 ms | lock wait ms | failed | skipped | hot λd | hot λd (seat, price) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 1 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 3.0 | 3.0 | 0.0 | 0 | 0 | 0.249 | 0.166 |
| long-ssi | 1 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 2.0 | 1672.6 | 0.0 | 0 | 0 | 0.166 | 0.111 |
| dory | 1 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 2.6 | 2.2 | 0.0 | 0 | 0 | 0.213 | 0.142 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 3.0 | 3.1 | 0.0 | 0 | 0 | 0.248 | 0.165 |
| plain | 4 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 4 | 10.9 | 2.9 | 0.0 | 0 | 0 | 0.745 | 0.497 |
| long-ssi | 4 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 6 | 0 | 13.6 | 2.7 | 6.8 | 0 | 0 | 1.0 | 0.642 |
| dory | 4 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 11.4 | 3.0 | 0.0 | 0 | 0 | 0.871 | 0.495 |
| dory-facts | 4 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 10.4 | 4.1 | 0.0 | 0 | 0 | 0.745 | 0.497 |
| plain | 8 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 7 | 25.8 | 3.0 | 0.0 | 0 | 0 | 1.982 | 1.487 |
| long-ssi | 8 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 21 | 0 | 30.9 | 2.4 | 0.0 | 0 | 0 | 2.227 | 1.422 |
| dory | 8 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 12 | 0 | 30.9 | 2.1 | 0.0 | 0 | 0 | 2.231 | 1.422 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 23.2 | 3.5 | 0.0 | 0 | 0 | 1.783 | 1.273 |
| plain | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 27 | 55.3 | 3.6 | 0.0 | 0 | 0 | 4.2 | 3.07 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 42 | 0 | 63.8 | 2.1 | 0.0 | 0 | 0 | 4.609 | 2.993 |
| dory | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 25 | 0 | 63.9 | 2.4 | 0.0 | 0 | 0 | 4.613 | 2.998 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 56.4 | 3.2 | 0.0 | 0 | 0 | 3.965 | 2.45 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

r: b_oltp threads per worker (0: the run without b_oltp, the baseline); think: their mean think time, s. requests: the requests of the runs; booked: those that booked; not booked: the others (rejected, agent errors, failed, timed out); booked share: booked ÷ requests. timed out: requests that reached their deadline, which does not make a run with b_oltp invalid. stale fare: requests plain's booking rejected because the price changed after its search (payment amount does not add up). b_oltp tpm: b_oltp transactions done per minute; p90 ms: their latency, lock waits and retries included; lock wait ms: the mean wait for their row in this process; failed: still failing after their retries; skipped: holds that found no two seats. hot λd: b_oltp's committed writes per second on the hottest row times d; (seat, price): seat_hold and price_change only, the writes that change what the agents read.
