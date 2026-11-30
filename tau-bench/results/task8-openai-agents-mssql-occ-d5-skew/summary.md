| method | C | policy | d | llm | valid / runs | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 30 | hotspot:0 | 5.0 | fake | 1 / 1 | 0 | 62.17 | 1.448 | 20.15 | 21.55 | 5 | 3143.7 | 0.058 | 4.02 | 2 | 0 | 0.878 | 0 |
| long-ssi | 30 | hotspot:0 | 5.0 | fake | 1 / 1 | 0 | 121.83 | 0.739 | 20.67 | 51.73 | 6.47 | 3936.1 | 0.044 | 5.47 | 33 | 10 | 1.0 | 0 |
| plain | 30 | hotspot:0.25 | 5.0 | fake | 1 / 1 | 0 | 62.02 | 1.451 | 20.14 | 21.5 | 5 | 3143.3 | 0.057 | 4.06 | 5 | 0 | 0.711 | 0 |
| long-ssi | 30 | hotspot:0.25 | 5.0 | fake | 1 / 1 | 0 | 416.93 | 0.216 | 20.98 | 248.04 | 13.93 | 7967.5 | 0.026 | 12.93 | 201 | 50 | 1.0 | 0 |
| plain | 30 | hotspot:0.5 | 5.0 | fake | 1 / 1 | 0 | 62.59 | 1.438 | 20.25 | 21.92 | 5 | 3143.1 | 0.05 | 5.62 | 146 | 0 | 0.456 | 0 |
| long-ssi | 30 | hotspot:0.5 | 5.0 | fake | 1 / 1 | 0 | 1069.23 | 0.084 | 21.08 | 782.57 | 39.13 | 21576.7 | 0.017 | 38.13 | 768 | 198 | 1.0 | 0 |
| plain | 30 | hotspot:0.75 | 5.0 | fake | 1 / 1 | 0 | 63.07 | 1.427 | 20.46 | 21.92 | 5 | 3143.0 | 0.052 | 6.93 | 264 | 0 | 0.311 | 0 |
| long-ssi | 30 | hotspot:0.75 | 5.0 | fake | 1 / 1 | 0 | 1464.56 | 0.061 | 20.81 | 1194.1 | 62.69 | 34289.3 | 0.017 | 61.69 | 1298 | 352 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 65.02 | 1.384 | 20.09 | 23.15 | 5 | 3142.9 | 0.05 | 7.53 | 318 | 0 | 0.133 | 0 |
| long-ssi | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 1772.2 | 0.051 | 20.1 | 1427.23 | 71.31 | 38948.2 | 0.015 | 70.31 | 1492 | 378 | 1.0 | 0 |
| plain | 30 | hotspot:1 | 5.0 | fake | 1 / 1 | 0 | 63.61 | 1.415 | 20.09 | 22.96 | 5 | 3142.8 | 0.048 | 8.03 | 363 | 0 | 0.033 | 0 |
| long-ssi | 30 | hotspot:1 | 5.0 | fake | 1 / 1 | 0 | 2013.45 | 0.045 | 20.09 | 1668.71 | 82.33 | 44899.4 | 0.016 | 81.33 | 1740 | 435 | 1.0 | 0 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.
