| method | C | policy | d | llm | r | think | valid / runs | requests | booked | not booked | booked share | timed out | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 16 | hotspot:0 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 0 | 32.65 | 1.47 | 8.96 | 15.43 | 4.69 | 5511.6 | 1.706 | 4.92 | 11 | 1 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.25 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 0 | 116.67 | 0.411 | 8.91 | 66.25 | 9.75 | 10789.2 | 1.583 | 11.67 | 92 | 17 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.5 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 27 | 21 | 0.562 | 21 | 0 | 300.18 | 0.09 | 9.44 | 71.1 | 34.67 | 35926.0 | 1.458 | 45.23 | 507 | 134 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.75 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 21 | 27 | 0.438 | 27 | 0 | 300.22 | 0.07 | 10.64 | 55.39 | 41.52 | 43003.5 | 1.444 | 54.54 | 624 | 127 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.9 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 14 | 34 | 0.292 | 34 | 0 | 301.26 | 0.046 | 21.57 | 85.63 | 53.67 | 55398.6 | 1.374 | 70.85 | 825 | 204 | 1.0 | 0 |
| long-ssi | 16 | hotspot:1 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 6 | 42 | 0.125 | 42 | 0 | 304.66 | 0.02 | 68.05 | 80.72 | 62.58 | 64352.9 | 1.371 | 82.88 | 974 | 190 | 1.0 | 0 |

| method | C | policy | d | llm | r | think | timed out | stale fare | b_oltp tpm | b_oltp p90 ms | lock wait ms | failed | skipped | hot λd | hot λd (seat, price) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 16 | hotspot:0 | 0.0 | gpt-4o | 1.0 | 15.0 | 0 | 0 | 44.1 | 357.3 | 0.0 | 5 | 0 | 0.0 | 0.0 |
| long-ssi | 16 | hotspot:0.25 | 0.0 | gpt-4o | 1.0 | 15.0 | 0 | 0 | 53.5 | 11.1 | 0.0 | 5 | 0 | 0.0 | 0.0 |
| long-ssi | 16 | hotspot:0.5 | 0.0 | gpt-4o | 1.0 | 15.0 | 21 | 0 | 54.6 | 9.6 | 5.0 | 10 | 0 | 0.0 | 0.0 |
| long-ssi | 16 | hotspot:0.75 | 0.0 | gpt-4o | 1.0 | 15.0 | 27 | 0 | 54.4 | 9.8 | 4.4 | 11 | 0 | 0.0 | 0.0 |
| long-ssi | 16 | hotspot:0.9 | 0.0 | gpt-4o | 1.0 | 15.0 | 34 | 0 | 54.6 | 9.7 | 3.1 | 9 | 0 | 0.0 | 0.0 |
| long-ssi | 16 | hotspot:1 | 0.0 | gpt-4o | 1.0 | 15.0 | 42 | 0 | 55.1 | 10.2 | 4.4 | 5 | 0 | 0.0 | 0.0 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.

r: b_oltp threads per worker (0: the run without b_oltp, the baseline); think: their mean think time, s. requests: the requests of the runs; booked: those that booked; not booked: the others (rejected, agent errors, failed, timed out); booked share: booked ÷ requests. timed out: requests that reached their deadline, which does not make a run with b_oltp invalid. stale fare: requests plain's booking rejected because the price changed after its search (payment amount does not add up). b_oltp tpm: b_oltp transactions done per minute; p90 ms: their latency, lock waits and retries included; lock wait ms: the mean wait for their row in this process; failed: still failing after their retries; skipped: holds that found no two seats. hot λd: b_oltp's committed writes per second on the hottest row times d; (seat, price): seat_hold and price_change only, the writes that change what the agents read.
