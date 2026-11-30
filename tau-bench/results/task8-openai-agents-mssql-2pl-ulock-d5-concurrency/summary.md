| method | C | policy | d | llm | valid / runs | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 1 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 60.44 | 0.05 | 20.09 | 20.25 | 5 | 3141.3 | 0.012 | 4 | 0 | 0 | 1.0 | 0 |
| long-ssi | 1 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 60.55 | 0.05 | 20.09 | 20.34 | 5 | 3141.3 | 0.015 | 4 | 0 | 0 | 1.0 | 0 |
| dory | 1 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 61.01 | 0.049 | 20.25 | 20.49 | 5 | 3141.3 | 0.014 | 14 | 0 | 0 | 1.0 | 0 |
| plain | 8 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 72.98 | 0.329 | 20.1 | 32.67 | 5 | 3143.8 | 0.023 | 4.42 | 10 | 0 | 0.292 | 0 |
| long-ssi | 8 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 237.22 | 0.101 | 66.49 | 85.58 | 5.42 | 3338 | 0.028 | 4.42 | 3 | 2 | 1.0 | 0 |
| dory | 8 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 245.65 | 0.098 | 87.3 | 91.32 | 14.42 | 12048.3 | 0.018 | 62.58 | 0 | 0 | 1.0 | 0 |
| plain | 16 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 76.44 | 0.628 | 20.09 | 36.15 | 5 | 3144.1 | 0.03 | 5.1 | 53 | 0 | 0.208 | 0 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 467.61 | 0.103 | 150.7 | 166.07 | 5.42 | 3338.4 | 0.039 | 4.42 | 6 | 4 | 1.0 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 461.16 | 0.104 | 152.25 | 183.1 | 24.88 | 21936.7 | 0.019 | 114.23 | 0 | 0 | 1.0 | 0 |
| plain | 32 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 75.07 | 1.279 | 20.09 | 34.46 | 5 | 3142.9 | 0.045 | 5.34 | 129 | 0 | 0.135 | 0 |
| long-ssi | 32 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 898.94 | 0.107 | 291.33 | 322.47 | 5.36 | 3320.7 | 0.054 | 4.36 | 10 | 7 | 1.0 | 0 |
| dory | 32 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 891.48 | 0.108 | 264.04 | 366.36 | 44.25 | 40238.5 | 0.019 | 211.27 | 0 | 0 | 1.0 | 0 |
| plain | 48 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 83.8 | 1.718 | 20.1 | 43.18 | 5 | 3144.5 | 0.063 | 5.93 | 278 | 0 | 0.153 | 0 |
| long-ssi | 48 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 1331.49 | 0.108 | 432.11 | 476.92 | 5.53 | 3409.4 | 0.066 | 4.53 | 21 | 17 | 1.0 | 0 |
| dory | 48 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 1338.14 | 0.108 | 345.52 | 668.41 | 63.44 | 58397.5 | 0.022 | 310.94 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | llm | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | fake | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory | 8 | hotspot:0.9 | 5.0 | fake | 5.79 | 0 | 0 | 4.71 | 4.79 | 0 | 19 |
| dory | 16 | hotspot:0.9 | 5.0 | fake | 10.98 | 0 | 0 | 9.94 | 9.98 | 0 | 37 |
| dory | 32 | hotspot:0.9 | 5.0 | fake | 20.71 | 0 | 0 | 19.62 | 19.71 | 0 | 75 |
| dory | 48 | hotspot:0.9 | 5.0 | fake | 30.5 | 0 | 0 | 29.24 | 29.5 | 0 | 186 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.
