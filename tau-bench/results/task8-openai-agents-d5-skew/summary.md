| method | C | policy | d | llm | valid / runs | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 30 | hotspot:0 | 5.0 | fake | 1 / 1 | 0 | 61.98 | 1.452 | 20.18 | 21.25 | 5 | 3143.7 | 0.051 | 4 | 0 | 0 | 0.878 | 0 |
| long-ssi | 30 | hotspot:0 | 5.0 | fake | 1 / 1 | 0 | 102.24 | 0.88 | 20.79 | 41.54 | 6.06 | 3728.6 | 0.068 | 5.02 | 23 | 3 | 1.0 | 0 |
| dory | 30 | hotspot:0 | 5.0 | fake | 1 / 1 | 0 | 75.9 | 1.186 | 20.67 | 30.85 | 5.31 | 3437.8 | 0.056 | 15.56 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.25 | 5.0 | fake | 1 / 1 | 0 | 62.22 | 1.446 | 20.28 | 21.37 | 5 | 3143.3 | 0.055 | 4.11 | 10 | 0 | 0.711 | 0 |
| long-ssi | 30 | hotspot:0.25 | 5.0 | fake | 1 / 1 | 0 | 426.91 | 0.211 | 20.88 | 264.92 | 11.81 | 6825.9 | 0.056 | 10.8 | 153 | 1 | 1.0 | 0 |
| dory | 30 | hotspot:0.25 | 5.0 | fake | 1 / 1 | 0 | 218.27 | 0.412 | 22.32 | 121.81 | 8.04 | 6019.8 | 0.044 | 29.31 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.5 | 5.0 | fake | 1 / 1 | 0 | 62.11 | 1.449 | 20.12 | 21.6 | 5 | 3143.1 | 0.061 | 4.3 | 27 | 0 | 0.456 | 0 |
| long-ssi | 30 | hotspot:0.5 | 5.0 | fake | 1 / 1 | 0 | 997.97 | 0.09 | 20.81 | 740.67 | 29.04 | 16125.8 | 0.059 | 28.04 | 541 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.5 | 5.0 | fake | 1 / 1 | 0 | 511.94 | 0.176 | 38.44 | 263.6 | 20.04 | 17359 | 0.023 | 89.27 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.75 | 5.0 | fake | 1 / 1 | 0 | 62.45 | 1.441 | 20.2 | 21.59 | 5 | 3143.0 | 0.056 | 4.93 | 84 | 0 | 0.311 | 0 |
| long-ssi | 30 | hotspot:0.75 | 5.0 | fake | 1 / 1 | 0 | 1354.14 | 0.066 | 20.75 | 1085.26 | 44.02 | 24213.1 | 0.071 | 43.02 | 878 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.75 | 5.0 | fake | 1 / 1 | 0 | 680.09 | 0.132 | 148.77 | 313.26 | 30.4 | 27146.7 | 0.02 | 141.22 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 62.78 | 1.433 | 20.1 | 22.04 | 5 | 3142.9 | 0.051 | 6.27 | 204 | 0 | 0.133 | 0 |
| long-ssi | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 1659.61 | 0.054 | 20.35 | 1342.32 | 55.89 | 30617.7 | 0.069 | 54.89 | 1145 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 847.84 | 0.106 | 246.32 | 377.43 | 43.64 | 39664.5 | 0.019 | 208.33 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:1 | 5.0 | fake | 1 / 1 | 0 | 62.02 | 1.451 | 20.09 | 21.62 | 5 | 3142.8 | 0.053 | 5.39 | 125 | 0 | 0.033 | 0 |
| long-ssi | 30 | hotspot:1 | 5.0 | fake | 1 / 1 | 0 | 1864.09 | 0.048 | 20.13 | 1546.9 | 63.8 | 34893.6 | 0.067 | 62.8 | 1323 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:1 | 5.0 | fake | 1 / 1 | 0 | 962.52 | 0.094 | 298.49 | 383.71 | 53.33 | 48820.8 | 0.019 | 256.38 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | llm | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 30 | hotspot:0 | 5.0 | fake | 1.16 | 0 | 0 | 0.16 | 0.16 | 0 | 7 |
| dory | 30 | hotspot:0.25 | 5.0 | fake | 2.54 | 0.02 | 0 | 1.52 | 1.52 | 0 | 33 |
| dory | 30 | hotspot:0.5 | 5.0 | fake | 8.53 | 0.01 | 0 | 7.52 | 7.52 | 0 | 57 |
| dory | 30 | hotspot:0.75 | 5.0 | fake | 13.74 | 0.04 | 0 | 12.7 | 12.7 | 0 | 69 |
| dory | 30 | hotspot:0.9 | 5.0 | fake | 20.56 | 0.23 | 0 | 19.32 | 19.32 | 0 | 95 |
| dory | 30 | hotspot:1 | 5.0 | fake | 25.32 | 0.16 | 0 | 24.17 | 24.17 | 0 | 95 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.
