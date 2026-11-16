| method | C | policy | d | r | think | valid / runs | requests | booked | not booked | booked share | timed out | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 1 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 3 | 3 | 0 | 1.0 | 0 | 60.29 | 0.05 | 20.09 | 20.11 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| long-ssi | 1 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 3 | 3 | 0 | 1.0 | 0 | 60.11 | 0.05 | 20.03 | 20.05 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| dory | 1 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 3 | 3 | 0 | 1.0 | 0 | 60.42 | 0.05 | 20.14 | 20.15 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| dory-facts | 1 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 3 | 3 | 0 | 1.0 | 0 | 60.37 | 0.05 | 20.12 | 20.14 | 4 | 14 | 0 | 0 | 1.0 | 0 |
| plain | 4 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 12 | 12 | 0 | 1.0 | 0 | 60.45 | 0.199 | 20.13 | 20.2 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| long-ssi | 4 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 12 | 12 | 0 | 1.0 | 0 | 60.3 | 0.199 | 20.09 | 20.13 | 4 | 4 | 0 | 0 | 1.0 | 0 |
| dory | 4 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 12 | 12 | 0 | 1.0 | 0 | 70.71 | 0.17 | 20.15 | 24.91 | 4.17 | 14.83 | 0 | 0 | 1.0 | 0 |
| dory-facts | 4 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 12 | 12 | 0 | 1.0 | 0 | 70.38 | 0.171 | 20.14 | 24.71 | 4.17 | 15.17 | 0 | 0 | 1.0 | 0 |
| plain | 8 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 24 | 24 | 0 | 1.0 | 0 | 60.97 | 0.394 | 20.26 | 20.46 | 4 | 4 | 0 | 0 | 0.958 | 0 |
| long-ssi | 8 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 24 | 24 | 0 | 1.0 | 0 | 90.34 | 0.266 | 20.1 | 48.58 | 4.92 | 5.17 | 7 | 3 | 1.0 | 0 |
| dory | 8 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 24 | 24 | 0 | 1.0 | 0 | 70.63 | 0.34 | 20.28 | 30.14 | 4.25 | 15.58 | 0 | 0 | 1.0 | 0 |
| dory-facts | 8 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 24 | 24 | 0 | 1.0 | 0 | 61.07 | 0.393 | 20.22 | 20.6 | 4 | 15.42 | 0 | 0 | 1.0 | 0 |
| plain | 16 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 46 | 2 | 0.958 | 0 | 61.1 | 0.786 | 20.13 | 20.71 | 4 | 4 | 0 | 0 | 0.978 | 0 |
| long-ssi | 16 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 105.44 | 0.455 | 20.24 | 35.34 | 4.71 | 4.92 | 11 | 4 | 1.0 | 0 |
| dory | 16 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 101.8 | 0.471 | 20.37 | 30.85 | 4.33 | 15.83 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | private | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 81.02 | 0.592 | 20.23 | 30.37 | 4.21 | 15.54 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | private | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory-facts | 1 | private | 5.0 | 1 | 0 | 0 | 0 | 0 | 0 | 4 |
| dory | 4 | private | 5.0 | 1.08 | 0 | 0 | 0.08 | 0.08 | 0 | 6 |
| dory-facts | 4 | private | 5.0 | 1.17 | 0.08 | 0.08 | 0.08 | 0.08 | 0 | 6 |
| dory | 8 | private | 5.0 | 1.21 | 0.08 | 0.08 | 0.12 | 0.12 | 0 | 6 |
| dory-facts | 8 | private | 5.0 | 1.17 | 0.04 | 0.04 | 0.12 | 0.12 | 0.25 | 4 |
| dory | 16 | private | 5.0 | 1.21 | 0.04 | 0.04 | 0.17 | 0.17 | 0 | 12 |
| dory-facts | 16 | private | 5.0 | 1.17 | 0.02 | 0.02 | 0.15 | 0.15 | 0.08 | 8 |

| method | C | policy | d | r | think | timed out | stale fare | b_oltp tpm | b_oltp p90 ms | lock wait ms | failed | skipped | hot λd | hot λd (seat, price) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 1 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 3.0 | 2.3 | 0.0 | 0 | 0 | 0.166 | 0.083 |
| long-ssi | 1 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 3.0 | 2.6 | 0.0 | 0 | 0 | 0.166 | 0.083 |
| dory | 1 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 3.0 | 1.9 | 0.0 | 0 | 0 | 0.165 | 0.083 |
| dory-facts | 1 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 3.0 | 2.0 | 0.0 | 0 | 0 | 0.166 | 0.083 |
| plain | 4 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 10.9 | 3.2 | 0.0 | 0 | 0 | 0.414 | 0.331 |
| long-ssi | 4 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 9.9 | 1878.4 | 0.0 | 0 | 0 | 0.332 | 0.249 |
| dory | 4 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 10.2 | 3.6 | 0.0 | 0 | 0 | 0.354 | 0.283 |
| dory-facts | 4 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 10.2 | 3.5 | 0.0 | 0 | 0 | 0.355 | 0.284 |
| plain | 8 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 25.6 | 3.5 | 0.0 | 0 | 0 | 0.41 | 0.328 |
| long-ssi | 8 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 21.9 | 545.5 | 0.0 | 0 | 0 | 0.277 | 0.221 |
| dory | 8 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 23.8 | 3.6 | 0.0 | 0 | 0 | 0.354 | 0.283 |
| dory-facts | 8 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 25.5 | 3.5 | 0.0 | 0 | 0 | 0.409 | 0.327 |
| plain | 16 | private | 5.0 | 1.0 | 15.0 | 0 | 2 | 54.0 | 3.3 | 0.0 | 0 | 0 | 0.327 | 0.246 |
| long-ssi | 16 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 54.6 | 3.8 | 0.0 | 0 | 0 | 0.284 | 0.142 |
| dory | 16 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 53.6 | 3.2 | 0.0 | 0 | 0 | 0.295 | 0.147 |
| dory-facts | 16 | private | 5.0 | 1.0 | 15.0 | 0 | 0 | 54.1 | 3.6 | 0.0 | 0 | 0 | 0.309 | 0.247 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

r: b_oltp threads per worker (0: the run without b_oltp, the baseline); think: their mean think time, s. requests: the requests of the runs; booked: those that booked; not booked: the others (rejected, agent errors, failed, timed out); booked share: booked ÷ requests. timed out: requests that reached their deadline, which does not make a run with b_oltp invalid. stale fare: requests plain's booking rejected because the price changed after its search (payment amount does not add up). b_oltp tpm: b_oltp transactions done per minute; p90 ms: their latency, lock waits and retries included; lock wait ms: the mean wait for their row in this process; failed: still failing after their retries; skipped: holds that found no two seats. hot λd: b_oltp's committed writes per second on the hottest row times d; (seat, price): seat_hold and price_change only, the writes that change what the agents read.
