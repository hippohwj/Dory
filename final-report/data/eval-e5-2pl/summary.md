| method | C | policy | d | llm | valid / runs | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 30 | hotspot:0.9 | 0.1 | fake | 1 / 1 | 0 | 36.95 | 2.436 | 8.75 | 22.26 | 5.33 | 6819.0 | 0.033 | 4.33 | 9 | 8 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 0.25 | fake | 1 / 1 | 0 | 60.77 | 1.481 | 18.43 | 27.64 | 5.49 | 7001.6 | 0.024 | 4.49 | 14 | 13 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 0.5 | fake | 1 / 1 | 0 | 101.47 | 0.887 | 30.23 | 44.29 | 5.29 | 6762.9 | 0.026 | 4.29 | 8 | 7 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 1.0 | fake | 1 / 1 | 0 | 175.96 | 0.511 | 58.65 | 64.78 | 5.19 | 6643.7 | 0.026 | 4.19 | 5 | 4 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 2.0 | fake | 1 / 1 | 0 | 347.56 | 0.259 | 105.71 | 127.33 | 5.37 | 6858.7 | 0.022 | 4.37 | 10 | 8 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 4.0 | fake | 1 / 1 | 0 | 656.09 | 0.137 | 217.2 | 241.96 | 5.19 | 6643.6 | 0.025 | 4.19 | 5 | 4 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 836.0 | 0.108 | 277.39 | 301.68 | 5.92 | 7518.3 | 0.02 | 4.92 | 27 | 26 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 8.0 | fake | 1 / 1 | 0 | 1313.89 | 0.068 | 417.29 | 481.88 | 5.31 | 6795.5 | 0.03 | 4.31 | 8 | 7 | 1.0 | 0 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.
