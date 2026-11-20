| method | C | policy | d | llm | r | think | valid / runs | requests | booked | not booked | booked share | timed out | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 16 | hotspot:0 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 0 | 52.07 | 0.922 | 8.2 | 33.99 | 5.56 | 6422.7 | 1.712 | 6.08 | 25 | 16 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.25 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 0 | 71.41 | 0.672 | 9.6 | 38.24 | 5.31 | 6164.2 | 1.572 | 5.75 | 21 | 14 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.5 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 46 | 2 | 0.958 | 2 | 0 | 148.63 | 0.309 | 32.78 | 57.67 | 4.44 | 5107.1 | 1.603 | 4.69 | 10 | 7 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.75 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 0 | 152.73 | 0.314 | 46.9 | 53.46 | 4.46 | 5241.4 | 1.589 | 4.62 | 8 | 5 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.9 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 47 | 1 | 0.979 | 1 | 0 | 181.35 | 0.259 | 55.44 | 64.37 | 4.25 | 4962.8 | 1.615 | 4.4 | 6 | 4 | 1.0 | 0 |
| long-ssi | 16 | hotspot:1 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 47 | 1 | 0.979 | 1 | 0 | 204.01 | 0.23 | 60.98 | 66.81 | 4.12 | 4840.4 | 1.739 | 4.19 | 3 | 3 | 1.0 | 0 |

| method | C | policy | d | llm | r | think | timed out | stale fare | b_oltp tpm | b_oltp p90 ms | lock wait ms | failed | skipped | hot λd | hot λd (seat, price) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 16 | hotspot:0 | 0.0 | gpt-4o | 1.0 | 15.0 | 0 | 0 | 53.0 | 1703.9 | 0.0 | 0 | 0 | 0.0 | 0.0 |
| long-ssi | 16 | hotspot:0.25 | 0.0 | gpt-4o | 1.0 | 15.0 | 0 | 0 | 48.7 | 7657.1 | 800.7 | 0 | 0 | 0.0 | 0.0 |
| long-ssi | 16 | hotspot:0.5 | 0.0 | gpt-4o | 1.0 | 15.0 | 2 | 0 | 25.4 | 43606.6 | 16549.7 | 0 | 0 | 0.0 | 0.0 |
| long-ssi | 16 | hotspot:0.75 | 0.0 | gpt-4o | 1.0 | 15.0 | 0 | 0 | 23.6 | 45335.2 | 20127.7 | 0 | 0 | 0.0 | 0.0 |
| long-ssi | 16 | hotspot:0.9 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 | 0 | 17.9 | 52443.2 | 29700.7 | 0 | 0 | 0.0 | 0.0 |
| long-ssi | 16 | hotspot:1 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 | 0 | 17.4 | 49750.2 | 32384.0 | 0 | 0 | 0.0 | 0.0 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.

r: b_oltp threads per worker (0: the run without b_oltp, the baseline); think: their mean think time, s. requests: the requests of the runs; booked: those that booked; not booked: the others (rejected, agent errors, failed, timed out); booked share: booked ÷ requests. timed out: requests that reached their deadline, which does not make a run with b_oltp invalid. stale fare: requests plain's booking rejected because the price changed after its search (payment amount does not add up). b_oltp tpm: b_oltp transactions done per minute; p90 ms: their latency, lock waits and retries included; lock wait ms: the mean wait for their row in this process; failed: still failing after their retries; skipped: holds that found no two seats. hot λd: b_oltp's committed writes per second on the hottest row times d; (seat, price): seat_hold and price_change only, the writes that change what the agents read.
