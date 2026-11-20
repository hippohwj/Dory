| method | C | policy | d | llm | r | think | valid / runs | requests | booked | not booked | booked share | timed out | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 16 | hotspot:0 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 0 | 36.63 | 1.31 | 6.65 | 12.33 | 4.75 | 5575.7 | 1.592 | 5 | 12 | 3 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.25 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 48 | 0 | 1.0 | 0 | 0 | 120.38 | 0.399 | 7.26 | 77.61 | 10.25 | 11306.3 | 1.582 | 12.33 | 100 | 20 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.5 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 30 | 18 | 0.625 | 18 | 0 | 294.08 | 0.102 | 6.7 | 86.7 | 35.44 | 36957.6 | 1.449 | 46.25 | 519 | 111 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.75 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 25 | 23 | 0.521 | 23 | 0 | 301.6 | 0.083 | 9.61 | 88.7 | 39.92 | 41351.7 | 1.454 | 52.29 | 593 | 139 | 1.0 | 0 |
| long-ssi | 16 | hotspot:0.9 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 10 | 38 | 0.208 | 38 | 0 | 303.51 | 0.033 | 10.25 | 80.57 | 54.54 | 56277.4 | 1.433 | 72.17 | 843 | 172 | 1.0 | 0 |
| long-ssi | 16 | hotspot:1 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 4 | 44 | 0.083 | 44 | 0 | 303.15 | 0.013 | 77.78 | 90.15 | 64.67 | 66497.6 | 1.37 | 85.67 | 1008 | 151 | 1.0 | 0 |

| method | C | policy | d | llm | r | think | timed out | stale fare | b_oltp tpm | b_oltp p90 ms | lock wait ms | failed | skipped | hot λd | hot λd (seat, price) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 16 | hotspot:0 | 0.0 | gpt-4o | 1.0 | 15.0 | 0 | 0 | 57.3 | 93.9 | 0.0 | 0 | 0 | 0.0 | 0.0 |
| long-ssi | 16 | hotspot:0.25 | 0.0 | gpt-4o | 1.0 | 15.0 | 0 | 0 | 56.3 | 42.1 | 0.1 | 0 | 0 | 0.0 | 0.0 |
| long-ssi | 16 | hotspot:0.5 | 0.0 | gpt-4o | 1.0 | 15.0 | 18 | 0 | 55.9 | 36.5 | 22.7 | 0 | 0 | 0.0 | 0.0 |
| long-ssi | 16 | hotspot:0.75 | 0.0 | gpt-4o | 1.0 | 15.0 | 23 | 0 | 55.9 | 7.0 | 35.3 | 0 | 0 | 0.0 | 0.0 |
| long-ssi | 16 | hotspot:0.9 | 0.0 | gpt-4o | 1.0 | 15.0 | 38 | 0 | 56.1 | 6.1 | 0.0 | 0 | 0 | 0.0 | 0.0 |
| long-ssi | 16 | hotspot:1 | 0.0 | gpt-4o | 1.0 | 15.0 | 44 | 0 | 56.2 | 6.6 | 8.3 | 0 | 0 | 0.0 | 0.0 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.

r: b_oltp threads per worker (0: the run without b_oltp, the baseline); think: their mean think time, s. requests: the requests of the runs; booked: those that booked; not booked: the others (rejected, agent errors, failed, timed out); booked share: booked ÷ requests. timed out: requests that reached their deadline, which does not make a run with b_oltp invalid. stale fare: requests plain's booking rejected because the price changed after its search (payment amount does not add up). b_oltp tpm: b_oltp transactions done per minute; p90 ms: their latency, lock waits and retries included; lock wait ms: the mean wait for their row in this process; failed: still failing after their retries; skipped: holds that found no two seats. hot λd: b_oltp's committed writes per second on the hottest row times d; (seat, price): seat_hold and price_change only, the writes that change what the agents read.
