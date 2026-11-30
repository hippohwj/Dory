| method | C | policy | d | llm | valid / runs | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 1 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 60.43 | 0.05 | 20.1 | 20.24 | 5 | 3141.3 | 0.012 | 4 | 0 | 0 | 1.0 | 0 |
| long-ssi | 1 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 60.44 | 0.05 | 20.08 | 20.27 | 5 | 3141.3 | 0.012 | 4 | 0 | 0 | 1.0 | 0 |
| plain | 8 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 60.96 | 0.394 | 20.11 | 20.72 | 5 | 3143.8 | 0.023 | 5.54 | 37 | 0 | 0.25 | 0 |
| long-ssi | 8 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 454.14 | 0.053 | 20.1 | 306.53 | 22.33 | 12503.9 | 0.014 | 21.33 | 104 | 27 | 1.0 | 0 |
| plain | 16 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 61.74 | 0.777 | 20.09 | 21.39 | 5 | 3144.1 | 0.028 | 6.62 | 126 | 0 | 0.167 | 0 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 950.66 | 0.05 | 20.1 | 727.12 | 40.83 | 22512.0 | 0.015 | 39.83 | 430 | 117 | 1.0 | 0 |
| plain | 32 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 65.26 | 1.471 | 20.09 | 23.31 | 5 | 3142.9 | 0.044 | 7.5 | 336 | 0 | 0.135 | 0 |
| long-ssi | 32 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 1909.79 | 0.05 | 20.09 | 1578.52 | 80.71 | 44024.9 | 0.014 | 79.71 | 1817 | 457 | 1.0 | 0 |
| plain | 48 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 71.89 | 2.003 | 20.09 | 26.33 | 5 | 3144.5 | 0.053 | 8.09 | 589 | 0 | 0.132 | 0 |
| long-ssi | 48 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 2800.45 | 0.051 | 20.1 | 2298.71 | 115.89 | 63055.3 | 0.015 | 114.89 | 3992 | 940 | 1.0 | 0 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.
