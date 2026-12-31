| method | C | policy | d | r | think | valid / runs | requests | booked | not booked | booked share | timed out | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 1 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 3 | 3 | 0 | 1.0 | 0 | 60.38 | 0.05 | 20.12 | 20.15 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| long-ssi | 1 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 3 | 3 | 0 | 1.0 | 0 | 60.13 | 0.05 | 20.05 | 20.06 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| dory | 1 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 3 | 3 | 0 | 1.0 | 0 | 60.53 | 0.05 | 20.17 | 20.2 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| dory-facts | 1 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 3 | 3 | 0 | 1.0 | 0 | 60.48 | 0.05 | 20.15 | 20.17 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| plain | 4 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 12 | 12 | 0 | 1.0 | 0 | 60.73 | 0.198 | 20.23 | 20.28 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| long-ssi | 4 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 12 | 12 | 0 | 1.0 | 0 | 60.35 | 0.199 | 20.1 | 20.15 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| dory | 4 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 12 | 12 | 0 | 1.0 | 0 | 71.03 | 0.169 | 20.36 | 24.95 | 4.17 | 14.83 | 0 | 0 | 1.0 | 0 |
| dory-facts | 4 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 12 | 12 | 0 | 1.0 | 0 | 70.96 | 0.169 | 20.27 | 24.95 | 4.17 | 15.17 | 0 | 0 | 1.0 | 0 |
| plain | 8 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 24 | 24 | 0 | 1.0 | 0 | 61.39 | 0.391 | 20.4 | 20.58 | 4 | 4 | 0 | 0 | 0.958 | 0 |
| long-ssi | 8 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 24 | 24 | 0 | 1.0 | 0 | 125.45 | 0.191 | 20.19 | 50.11 | 5.29 | 5.67 | 10 | 3 | 1.0 | 0 |
| dory | 8 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 24 | 24 | 0 | 1.0 | 0 | 71.84 | 0.334 | 20.43 | 30.52 | 4.25 | 15.25 | 0 | 0 | 1.0 | 0 |
| dory-facts | 8 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 24 | 24 | 0 | 1.0 | 0 | 62.13 | 0.386 | 20.63 | 21.01 | 4 | 15.42 | 0 | 0 | 1.0 | 0 |
| plain | 16 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 45 | 3 | 0.938 | 0 | 62.21 | 0.772 | 20.36 | 21.18 | 4 | 4 | 0 | 0 | 0.978 | 0 |
| long-ssi | 16 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 105.46 | 0.455 | 20.23 | 35.24 | 4.65 | 4.83 | 10 | 4 | 1.0 | 0 |
| dory | 16 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 112.35 | 0.427 | 20.3 | 30.48 | 4.38 | 16.04 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 81.99 | 0.585 | 20.61 | 30.82 | 4.21 | 15.46 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | private | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory-facts | 1 | private | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory | 4 | private | 5.0 | 1.08 | 0 | 0 | 0.08 | 0.08 | 0 | 6 |
| dory-facts | 4 | private | 5.0 | 1.17 | 0.08 | 0.08 | 0.08 | 0.08 | 0 | 6 |
| dory | 8 | private | 5.0 | 1.12 | 0 | 0 | 0.12 | 0.12 | 0 | 6 |
| dory-facts | 8 | private | 5.0 | 1.17 | 0.04 | 0.04 | 0.12 | 0.12 | 0.25 | 4 |
| dory | 16 | private | 5.0 | 1.23 | 0.04 | 0.04 | 0.19 | 0.19 | 0 | 12 |
| dory-facts | 16 | private | 5.0 | 1.15 | 0 | 0 | 0.15 | 0.15 | 0.08 | 8 |

| method | C | policy | d | r | think | timed out | stale fare | b_oltp tpm | b_oltp p90 ms | lock wait ms | failed | skipped | hot λd | hot λd (seat, price) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 1 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 3.0 | 3.4 | 0.0 | 0 | 0 | 0.166 | 0.083 |
| long-ssi | 1 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 3.0 | 2.7 | 0.0 | 0 | 0 | 0.166 | 0.083 |
| dory | 1 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 3.0 | 3.2 | 0.0 | 0 | 0 | 0.165 | 0.083 |
| dory-facts | 1 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 3.0 | 2.9 | 0.0 | 0 | 0 | 0.165 | 0.083 |
| plain | 4 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 10.9 | 3.7 | 0.0 | 0 | 0 | 0.412 | 0.329 |
| long-ssi | 4 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 9.9 | 1917.8 | 0.0 | 0 | 0 | 0.331 | 0.249 |
| dory | 4 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 10.1 | 3.4 | 0.0 | 0 | 0 | 0.352 | 0.282 |
| dory-facts | 4 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 10.1 | 4.1 | 0.0 | 0 | 0 | 0.352 | 0.282 |
| plain | 8 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 26.4 | 3.5 | 0.0 | 0 | 0 | 0.407 | 0.326 |
| long-ssi | 8 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 25.3 | 3.7 | 0.0 | 0 | 0 | 0.239 | 0.159 |
| dory | 8 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 24.2 | 5.0 | 0.0 | 0 | 0 | 0.348 | 0.278 |
| dory-facts | 8 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 26.1 | 4.9 | 0.0 | 0 | 0 | 0.402 | 0.322 |
| plain | 16 | private | 5.0 | 1.0 | 15.0 | 0 | 3 | 55.0 | 4.0 | 0.0 | 0 | 0 | 0.321 | 0.241 |
| long-ssi | 16 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 54.6 | 3.7 | 0.0 | 0 | 0 | 0.284 | 0.142 |
| dory | 16 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 57.1 | 3.4 | 0.0 | 0 | 0 | 0.267 | 0.134 |
| dory-facts | 16 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 54.1 | 4.1 | 0.0 | 0 | 0 | 0.305 | 0.244 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

r: b_oltp threads per worker (0: the run without b_oltp, the baseline); think: their mean think time, s. requests: the requests of the runs; booked: those that booked; not booked: the others (rejected, agent errors, failed, timed out); booked share: booked ÷ requests. timed out: requests that reached their deadline, which does not make a run with b_oltp invalid. stale fare: requests plain's booking rejected because the price changed after its search (payment amount does not add up). b_oltp tpm: b_oltp transactions done per minute; p90 ms: their latency, lock waits and retries included; lock wait ms: the mean wait for their row in this process; failed: still failing after their retries; skipped: holds that found no two seats. hot λd: b_oltp's committed writes per second on the hottest row times d; (seat, price): seat_hold and price_change only, the writes that change what the agents read.
