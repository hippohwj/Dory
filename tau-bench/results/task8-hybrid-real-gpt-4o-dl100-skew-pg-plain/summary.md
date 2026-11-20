| method | C | policy | d | llm | r | think | valid / runs | requests | booked | not booked | booked share | timed out | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 16 | hotspot:0 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 47 | 1 | 0.979 | 0 | 0 | 24.96 | 1.923 | 6.88 | 9.33 | 4 | 4789.5 | 1.704 | 4 | 0 | 0 | 0.957 | 0 |
| plain | 16 | hotspot:0.25 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 46 | 2 | 0.958 | 0 | 0 | 24.59 | 1.952 | 7.04 | 9.54 | 4 | 4785.4 | 1.741 | 4 | 0 | 0 | 0.804 | 0 |
| plain | 16 | hotspot:0.5 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 31 | 17 | 0.646 | 0 | 0 | 24.04 | 1.997 | 6.71 | 8.84 | 4 | 4692.6 | 1.645 | 4.02 | 1 | 0 | 0.677 | 0 |
| plain | 16 | hotspot:0.75 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 30 | 18 | 0.625 | 0 | 0 | 25.25 | 1.901 | 7.07 | 9.18 | 4 | 4686.8 | 1.723 | 4 | 0 | 0 | 0.567 | 0 |
| plain | 16 | hotspot:0.9 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 27 | 21 | 0.562 | 0 | 0 | 26.39 | 1.819 | 6.89 | 8.96 | 4 | 4669.2 | 1.71 | 4.02 | 1 | 0 | 0.259 | 0 |
| plain | 16 | hotspot:1 | 0.0 | gpt-4o | 1.0 | 15.0 | 1 / 1 | 48 | 19 | 29 | 0.396 | 0 | 0 | 25.28 | 1.899 | 7.0 | 8.96 | 4 | 4616.6 | 1.689 | 4 | 0 | 0 | 0.211 | 0 |

| method | C | policy | d | llm | r | think | timed out | stale fare | b_oltp tpm | b_oltp p90 ms | lock wait ms | failed | skipped | hot λd | hot λd (seat, price) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 16 | hotspot:0 | 0.0 | gpt-4o | 1.0 | 15.0 | 0 | 1 | 60.1 | 6.7 | 0.0 | 0 | 0 | 0.0 | 0.0 |
| plain | 16 | hotspot:0.25 | 0.0 | gpt-4o | 1.0 | 15.0 | 0 | 2 | 61.0 | 7.5 | 0.0 | 0 | 0 | 0.0 | 0.0 |
| plain | 16 | hotspot:0.5 | 0.0 | gpt-4o | 1.0 | 15.0 | 0 | 17 | 59.9 | 7.8 | 0.0 | 0 | 0 | 0.0 | 0.0 |
| plain | 16 | hotspot:0.75 | 0.0 | gpt-4o | 1.0 | 15.0 | 0 | 18 | 59.4 | 6.8 | 0.0 | 0 | 0 | 0.0 | 0.0 |
| plain | 16 | hotspot:0.9 | 0.0 | gpt-4o | 1.0 | 15.0 | 0 | 21 | 59.1 | 7.8 | 0.0 | 0 | 0 | 0.0 | 0.0 |
| plain | 16 | hotspot:1 | 0.0 | gpt-4o | 1.0 | 15.0 | 0 | 29 | 59.3 | 7.2 | 0.0 | 0 | 0 | 0.0 | 0.0 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.

r: b_oltp threads per worker (0: the run without b_oltp, the baseline); think: their mean think time, s. requests: the requests of the runs; booked: those that booked; not booked: the others (rejected, agent errors, failed, timed out); booked share: booked ÷ requests. timed out: requests that reached their deadline, which does not make a run with b_oltp invalid. stale fare: requests plain's booking rejected because the price changed after its search (payment amount does not add up). b_oltp tpm: b_oltp transactions done per minute; p90 ms: their latency, lock waits and retries included; lock wait ms: the mean wait for their row in this process; failed: still failing after their retries; skipped: holds that found no two seats. hot λd: b_oltp's committed writes per second on the hottest row times d; (seat, price): seat_hold and price_change only, the writes that change what the agents read.
