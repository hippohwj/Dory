| method | C | policy | d | r | think | valid / runs | requests | booked | not booked | booked share | timed out | batch s | correct / s | latency p50 s | p95 s | reasoning / req | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 16 | hotspot:0 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 45 | 3 | 0.938 | 0 | 61.73 | 0.778 | 20.23 | 21.03 | 4 | 4.02 | 1 | 0 | 0.867 | 0 |
| long-ssi | 16 | hotspot:0 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 185.69 | 0.258 | 20.44 | 65.18 | 6.4 | 7.17 | 38 | 14 | 1.0 | 0 |
| dory | 16 | hotspot:0 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 112.11 | 0.428 | 20.59 | 31.58 | 4.62 | 17.21 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 82.57 | 0.581 | 20.53 | 30.86 | 4.29 | 16.79 | 0 | 0 | 1.0 | 0 |
| plain | 16 | hotspot:0.25 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 42 | 6 | 0.875 | 0 | 62.19 | 0.772 | 20.37 | 21.23 | 4 | 4.06 | 3 | 0 | 0.81 | 0 |
| long-ssi | 16 | hotspot:0.25 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 5030.6 | 0.01 | 20.34 | 3262.68 | 85.71 | 112.92 | 1307 | 214 | 1.0 | 0 |
| dory | 16 | hotspot:0.25 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 233.62 | 0.205 | 20.62 | 134.56 | 7 | 29.38 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.25 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 81.39 | 0.59 | 20.63 | 30.93 | 4.33 | 19.42 | 0 | 0 | 1.0 | 0 |
| plain | 16 | hotspot:0.5 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 33 | 15 | 0.688 | 0 | 61.72 | 0.778 | 20.22 | 20.91 | 4 | 4.1 | 5 | 0 | 0.455 | 0 |
| long-ssi | 16 | hotspot:0.5 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 18 | 30 | 0.375 | 30 | 16200.39 | 0.001 | 20.26 | 83.34 | 601.12 | 800.79 | 9584 | 648 | 1.0 | 0 |
| dory | 16 | hotspot:0.5 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 1250.71 | 0.038 | 80.9 | 853.77 | 40.88 | 203.29 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 112.34 | 0.427 | 23.17 | 40.39 | 5.42 | 33.75 | 0 | 0 | 1.0 | 0 |
| plain | 16 | hotspot:0.75 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 28 | 20 | 0.583 | 0 | 61.77 | 0.777 | 20.28 | 21.22 | 4 | 4.23 | 11 | 0 | 0.5 | 0 |
| dory | 16 | hotspot:0.75 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 1939.0 | 0.025 | 149.28 | 1045.92 | 59.54 | 295.96 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.75 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 132.26 | 0.363 | 23.33 | 55.6 | 6.1 | 35.25 | 0 | 0 | 1.0 | 0 |
| plain | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 25 | 23 | 0.521 | 0 | 61.73 | 0.778 | 20.31 | 20.95 | 4 | 4.12 | 6 | 0 | 0.2 | 0 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 6 | 42 | 0.125 | 42 | 16200.48 | 0.0 | 20.29 | 54.13 | 839.04 | 1118.25 | 13402 | 645 | 1.0 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 2064.91 | 0.023 | 222.5 | 834.92 | 59.94 | 300.21 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 261.64 | 0.183 | 38.03 | 118.81 | 10.69 | 68.67 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory | 16 | hotspot:0 | 5.0 | 1.33 | 0.02 | 0.02 | 0.31 | 0.31 | 0 | 12 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1.29 | 0.02 | 0.02 | 0.27 | 0.27 | 0.25 | 8 |
| dory | 16 | hotspot:0.25 | 5.0 | 2.56 | 0.04 | 0.02 | 1.52 | 1.52 | 0.04 | 32 |
| dory-facts | 16 | hotspot:0.25 | 5.0 | 1.56 | 0.06 | 0.06 | 0.5 | 0.5 | 0.67 | 8 |
| dory | 16 | hotspot:0.5 | 5.0 | 20.12 | 0.23 | 0 | 18.9 | 18.9 | 0.29 | 221 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 3 | 0.19 | 0 | 1.77 | 1.81 | 2.12 | 10 |
| dory | 16 | hotspot:0.75 | 5.0 | 29.29 | 0.1 | 0 | 28.19 | 28.19 | 0.08 | 325 |
| dory-facts | 16 | hotspot:0.75 | 5.0 | 3.19 | 0.12 | 0 | 2.06 | 2.06 | 1.96 | 14 |
| dory | 16 | hotspot:0.9 | 5.0 | 29.75 | 0.29 | 0 | 28.46 | 28.46 | 0.25 | 264 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 6.5 | 0.42 | 0 | 5.08 | 5.08 | 3.46 | 28 |

| method | C | policy | d | r | think | timed out | stale fare | b_oltp tpm | b_oltp p90 ms | lock wait ms | failed | skipped | hot λd | hot λd (seat, price) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 16 | hotspot:0 | 5.0 | 1.0 | 15.0 | 0 | 3 | 55.4 | 4.0 | 0.0 | 0 | 0 | 0.405 | 0.324 |
| long-ssi | 16 | hotspot:0 | 5.0 | 1.0 | 15.0 | 0 | 0 | 56.5 | 3.9 | 0.0 | 0 | 0 | 0.296 | 0.188 |
| dory | 16 | hotspot:0 | 5.0 | 1.0 | 15.0 | 0 | 0 | 57.3 | 3.3 | 0.0 | 0 | 0 | 0.357 | 0.223 |
| dory-facts | 16 | hotspot:0 | 5.0 | 1.0 | 15.0 | 0 | 0 | 53.8 | 6.0 | 0.0 | 0 | 0 | 0.363 | 0.303 |
| plain | 16 | hotspot:0.25 | 5.0 | 1.0 | 15.0 | 0 | 6 | 55.0 | 4.7 | 0.0 | 0 | 0 | 0.804 | 0.643 |
| long-ssi | 16 | hotspot:0.25 | 5.0 | 1.0 | 15.0 | 0 | 0 | 64.9 | 2.8 | 0.6 | 0 | 0 | 1.115 | 0.73 |
| dory | 16 | hotspot:0.25 | 5.0 | 1.0 | 15.0 | 0 | 0 | 55.5 | 3.5 | 0.0 | 0 | 0 | 0.877 | 0.599 |
| dory-facts | 16 | hotspot:0.25 | 5.0 | 1.0 | 15.0 | 0 | 0 | 53.8 | 5.4 | 0.0 | 0 | 0 | 0.737 | 0.553 |
| plain | 16 | hotspot:0.5 | 5.0 | 1.0 | 15.0 | 0 | 15 | 55.4 | 4.1 | 0.0 | 0 | 0 | 2.997 | 2.106 |
| long-ssi | 16 | hotspot:0.5 | 5.0 | 1.0 | 15.0 | 30 | 0 | 64.0 | 2.7 | 0.0 | 0 | 0 | 3.335 | 2.203 |
| dory | 16 | hotspot:0.5 | 5.0 | 1.0 | 15.0 | 0 | 0 | 63.8 | 3.1 | 0.0 | 0 | 0 | 3.366 | 2.175 |
| dory-facts | 16 | hotspot:0.5 | 5.0 | 1.0 | 15.0 | 0 | 0 | 57.1 | 3.9 | 0.0 | 0 | 0 | 3.026 | 2.092 |
| plain | 16 | hotspot:0.75 | 5.0 | 1.0 | 15.0 | 0 | 20 | 55.4 | 4.5 | 0.0 | 0 | 0 | 3.561 | 2.59 |
| dory | 16 | hotspot:0.75 | 5.0 | 1.0 | 15.0 | 0 | 0 | 65.3 | 2.5 | 0.0 | 0 | 0 | 3.917 | 2.512 |
| dory-facts | 16 | hotspot:0.75 | 5.0 | 1.0 | 15.0 | 0 | 0 | 56.3 | 4.2 | 0.0 | 0 | 0 | 3.591 | 2.382 |
| plain | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 23 | 55.4 | 4.3 | 0.0 | 0 | 0 | 4.212 | 3.078 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 42 | 0 | 64.0 | 2.6 | 0.0 | 0 | 0 | 4.647 | 3.087 |
| dory | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 65.3 | 3.0 | 0.0 | 0 | 0 | 4.717 | 3.027 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | 1.0 | 15.0 | 0 | 0 | 56.9 | 3.9 | 0.0 | 0 | 0 | 3.975 | 2.427 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

r: b_oltp threads per worker (0: the run without b_oltp, the baseline); think: their mean think time, s. requests: the requests of the runs; booked: those that booked; not booked: the others (rejected, agent errors, failed, timed out); booked share: booked ÷ requests. timed out: requests that reached their deadline, which does not make a run with b_oltp invalid. stale fare: requests plain's booking rejected because the price changed after its search (payment amount does not add up). b_oltp tpm: b_oltp transactions done per minute; p90 ms: their latency, lock waits and retries included; lock wait ms: the mean wait for their row in this process; failed: still failing after their retries; skipped: holds that found no two seats. hot λd: b_oltp's committed writes per second on the hottest row times d; (seat, price): seat_hold and price_change only, the writes that change what the agents read.
