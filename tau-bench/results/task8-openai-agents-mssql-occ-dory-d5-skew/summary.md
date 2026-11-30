| method | C | policy | d | llm | valid / runs | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 30 | hotspot:0 | 5.0 | fake | 1 / 1 | 0 | 75.93 | 1.185 | 20.88 | 31.07 | 5.29 | 3416.7 | 0.068 | 15.53 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.25 | 5.0 | fake | 1 / 1 | 0 | 217.44 | 0.414 | 22.1 | 127.15 | 8.09 | 6061.8 | 0.043 | 29.67 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.5 | 5.0 | fake | 1 / 1 | 0 | 512.9 | 0.175 | 33.61 | 285.6 | 20.43 | 17725.4 | 0.026 | 93.23 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.75 | 5.0 | fake | 1 / 1 | 0 | 677.93 | 0.133 | 152.0 | 330.27 | 31.14 | 27848.1 | 0.022 | 147.6 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 839.08 | 0.107 | 263.67 | 336.45 | 44.04 | 40041.7 | 0.02 | 213.42 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:1 | 5.0 | fake | 1 / 1 | 0 | 954.17 | 0.094 | 294.29 | 367.06 | 53.06 | 48552.6 | 0.019 | 259.72 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | llm | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 30 | hotspot:0 | 5.0 | fake | 1.17 | 0.02 | 0 | 0.14 | 0.14 | 0 | 7 |
| dory | 30 | hotspot:0.25 | 5.0 | fake | 2.59 | 0.04 | 0 | 1.54 | 1.54 | 0 | 33 |
| dory | 30 | hotspot:0.5 | 5.0 | fake | 8.82 | 0.03 | 0.01 | 7.73 | 7.79 | 0 | 73 |
| dory | 30 | hotspot:0.75 | 5.0 | fake | 14.19 | 0.01 | 0 | 13.09 | 13.18 | 0 | 93 |
| dory | 30 | hotspot:0.9 | 5.0 | fake | 20.78 | 0.07 | 0 | 19.53 | 19.71 | 0 | 81 |
| dory | 30 | hotspot:1 | 5.0 | fake | 25.28 | 0.07 | 0 | 24.07 | 24.21 | 0 | 81 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.
