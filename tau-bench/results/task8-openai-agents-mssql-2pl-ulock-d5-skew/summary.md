| method | C | policy | d | llm | valid / runs | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 30 | hotspot:0 | 5.0 | fake | 1 / 1 | 0 | 73.02 | 1.233 | 20.36 | 32.12 | 5 | 3143.7 | 0.052 | 4.93 | 84 | 0 | 0.889 | 0 |
| long-ssi | 30 | hotspot:0 | 5.0 | fake | 1 / 1 | 0 | 159.08 | 0.566 | 20.44 | 76.16 | 7 | 4223.5 | 0.063 | 6 | 45 | 38 | 1.0 | 0 |
| dory | 30 | hotspot:0 | 5.0 | fake | 1 / 1 | 0 | 81.11 | 1.11 | 20.45 | 30.78 | 5.26 | 3384.8 | 0.056 | 20.37 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.25 | 5.0 | fake | 1 / 1 | 0 | 72.2 | 1.246 | 20.14 | 31.35 | 5 | 3143.3 | 0.056 | 5.07 | 96 | 0 | 0.722 | 0 |
| long-ssi | 30 | hotspot:0.25 | 5.0 | fake | 1 / 1 | 0 | 252.53 | 0.356 | 30.57 | 109.03 | 7.34 | 4405.3 | 0.052 | 6.34 | 53 | 41 | 1.0 | 0 |
| dory | 30 | hotspot:0.25 | 5.0 | fake | 1 / 1 | 0 | 227.6 | 0.395 | 22.32 | 118.64 | 7.89 | 5873.1 | 0.046 | 29.42 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.5 | 5.0 | fake | 1 / 1 | 0 | 77.26 | 1.165 | 20.1 | 36.8 | 5 | 3143.1 | 0.045 | 5.24 | 112 | 0 | 0.467 | 0 |
| long-ssi | 30 | hotspot:0.5 | 5.0 | fake | 1 / 1 | 0 | 532.34 | 0.169 | 102.8 | 216.54 | 6.5 | 3932.5 | 0.046 | 5.5 | 35 | 29 | 1.0 | 0 |
| dory | 30 | hotspot:0.5 | 5.0 | fake | 1 / 1 | 0 | 516.07 | 0.174 | 36.61 | 244.22 | 19.64 | 16979.0 | 0.025 | 89.96 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.75 | 5.0 | fake | 1 / 1 | 0 | 73.63 | 1.222 | 20.12 | 33.08 | 5 | 3143.0 | 0.06 | 5 | 90 | 0 | 0.333 | 0 |
| long-ssi | 30 | hotspot:0.75 | 5.0 | fake | 1 / 1 | 0 | 684.65 | 0.131 | 198.52 | 291.57 | 6.33 | 3846.6 | 0.05 | 5.33 | 31 | 27 | 1.0 | 0 |
| dory | 30 | hotspot:0.75 | 5.0 | fake | 1 / 1 | 0 | 679.38 | 0.132 | 144.51 | 295.72 | 29.43 | 26233.5 | 0.022 | 139.06 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 81.98 | 1.098 | 20.09 | 41.57 | 5 | 3142.9 | 0.038 | 5.29 | 116 | 0 | 0.144 | 0 |
| long-ssi | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 823.93 | 0.109 | 266.23 | 311.46 | 5.22 | 3246.6 | 0.053 | 4.22 | 6 | 5 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 841.54 | 0.107 | 254.2 | 332.07 | 42.93 | 38991.8 | 0.02 | 205.73 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:1 | 5.0 | fake | 1 / 1 | 0 | 79.42 | 1.133 | 20.09 | 39.01 | 5 | 3142.8 | 0.043 | 5.07 | 96 | 0 | 0.033 | 0 |
| long-ssi | 30 | hotspot:1 | 5.0 | fake | 1 / 1 | 0 | 922.94 | 0.098 | 301.23 | 301.69 | 5.13 | 3198.4 | 0.053 | 4.13 | 4 | 4 | 1.0 | 0 |
| dory | 30 | hotspot:1 | 5.0 | fake | 1 / 1 | 0 | 953.39 | 0.094 | 296.73 | 378.83 | 53.07 | 48566.1 | 0.015 | 254.87 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | llm | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 30 | hotspot:0 | 5.0 | fake | 1.56 | 0 | 0 | 0.13 | 0.56 | 0 | 7 |
| dory | 30 | hotspot:0.25 | 5.0 | fake | 2.5 | 0.01 | 0 | 1.44 | 1.49 | 0 | 35 |
| dory | 30 | hotspot:0.5 | 5.0 | fake | 8.56 | 0 | 0 | 7.32 | 7.56 | 0 | 53 |
| dory | 30 | hotspot:0.75 | 5.0 | fake | 13.44 | 0 | 0 | 12.22 | 12.44 | 0 | 63 |
| dory | 30 | hotspot:0.9 | 5.0 | fake | 20.13 | 0 | 0 | 18.97 | 19.13 | 0 | 71 |
| dory | 30 | hotspot:1 | 5.0 | fake | 25.03 | 0 | 0 | 24.03 | 24.03 | 0 | 85 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.
