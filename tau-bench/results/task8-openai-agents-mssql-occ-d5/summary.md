| method | C | policy | d | llm | valid / runs | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 1 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 60.43 | 0.05 | 20.1 | 20.24 | 5 | 3141.3 | 0.012 | 4 | 0 | 0 | 1.0 | 0 |
| long-ssi | 1 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 60.44 | 0.05 | 20.08 | 20.27 | 5 | 3141.3 | 0.012 | 4 | 0 | 0 | 1.0 | 0 |
| dory | 1 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 60.87 | 0.049 | 20.24 | 20.41 | 5 | 3141.3 | 0.012 | 14 | 0 | 0 | 1.0 | 0 |
| plain | 8 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 60.96 | 0.394 | 20.11 | 20.72 | 5 | 3143.8 | 0.023 | 5.54 | 37 | 0 | 0.25 | 0 |
| long-ssi | 8 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 454.14 | 0.053 | 20.1 | 306.53 | 22.33 | 12503.9 | 0.014 | 21.33 | 104 | 27 | 1.0 | 0 |
| dory | 8 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 244.96 | 0.098 | 80.95 | 91.44 | 14.33 | 11969.7 | 0.018 | 62.71 | 0 | 0 | 1.0 | 0 |
| plain | 16 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 61.74 | 0.777 | 20.09 | 21.39 | 5 | 3144.1 | 0.028 | 6.62 | 126 | 0 | 0.167 | 0 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 950.66 | 0.05 | 20.1 | 727.12 | 40.83 | 22512.0 | 0.015 | 39.83 | 430 | 117 | 1.0 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 459.01 | 0.105 | 152.04 | 172.48 | 25.58 | 22608.2 | 0.019 | 118.38 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0 | 5.0 | fake | 1 / 1 | 0 | 62.17 | 1.448 | 20.15 | 21.55 | 5 | 3143.7 | 0.058 | 4.02 | 2 | 0 | 0.878 | 0 |
| long-ssi | 30 | hotspot:0 | 5.0 | fake | 1 / 1 | 0 | 121.83 | 0.739 | 20.67 | 51.73 | 6.47 | 3936.1 | 0.044 | 5.47 | 33 | 10 | 1.0 | 0 |
| dory | 30 | hotspot:0 | 5.0 | fake | 1 / 1 | 0 | 75.93 | 1.185 | 20.88 | 31.07 | 5.29 | 3416.7 | 0.068 | 15.53 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.25 | 5.0 | fake | 1 / 1 | 0 | 62.02 | 1.451 | 20.14 | 21.5 | 5 | 3143.3 | 0.057 | 4.06 | 5 | 0 | 0.711 | 0 |
| long-ssi | 30 | hotspot:0.25 | 5.0 | fake | 1 / 1 | 0 | 416.93 | 0.216 | 20.98 | 248.04 | 13.93 | 7967.5 | 0.026 | 12.93 | 201 | 50 | 1.0 | 0 |
| dory | 30 | hotspot:0.25 | 5.0 | fake | 1 / 1 | 0 | 217.44 | 0.414 | 22.1 | 127.15 | 8.09 | 6061.8 | 0.043 | 29.67 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.5 | 5.0 | fake | 1 / 1 | 0 | 62.59 | 1.438 | 20.25 | 21.92 | 5 | 3143.1 | 0.05 | 5.62 | 146 | 0 | 0.456 | 0 |
| long-ssi | 30 | hotspot:0.5 | 5.0 | fake | 1 / 1 | 0 | 1069.23 | 0.084 | 21.08 | 782.57 | 39.13 | 21576.7 | 0.017 | 38.13 | 768 | 198 | 1.0 | 0 |
| dory | 30 | hotspot:0.5 | 5.0 | fake | 1 / 1 | 0 | 512.9 | 0.175 | 33.61 | 285.6 | 20.43 | 17725.4 | 0.026 | 93.23 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.75 | 5.0 | fake | 1 / 1 | 0 | 63.07 | 1.427 | 20.46 | 21.92 | 5 | 3143.0 | 0.052 | 6.93 | 264 | 0 | 0.311 | 0 |
| long-ssi | 30 | hotspot:0.75 | 5.0 | fake | 1 / 1 | 0 | 1464.56 | 0.061 | 20.81 | 1194.1 | 62.69 | 34289.3 | 0.017 | 61.69 | 1298 | 352 | 1.0 | 0 |
| dory | 30 | hotspot:0.75 | 5.0 | fake | 1 / 1 | 0 | 677.93 | 0.133 | 152.0 | 330.27 | 31.14 | 27848.1 | 0.022 | 147.6 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 65.02 | 1.384 | 20.09 | 23.15 | 5 | 3142.9 | 0.05 | 7.53 | 318 | 0 | 0.133 | 0 |
| long-ssi | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 1772.2 | 0.051 | 20.1 | 1427.23 | 71.31 | 38948.2 | 0.015 | 70.31 | 1492 | 378 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 839.08 | 0.107 | 263.67 | 336.45 | 44.04 | 40041.7 | 0.02 | 213.42 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:1 | 5.0 | fake | 1 / 1 | 0 | 63.61 | 1.415 | 20.09 | 22.96 | 5 | 3142.8 | 0.048 | 8.03 | 363 | 0 | 0.033 | 0 |
| long-ssi | 30 | hotspot:1 | 5.0 | fake | 1 / 1 | 0 | 2013.45 | 0.045 | 20.09 | 1668.71 | 82.33 | 44899.4 | 0.016 | 81.33 | 1740 | 435 | 1.0 | 0 |
| dory | 30 | hotspot:1 | 5.0 | fake | 1 / 1 | 0 | 954.17 | 0.094 | 294.29 | 367.06 | 53.06 | 48552.6 | 0.019 | 259.72 | 0 | 0 | 1.0 | 0 |
| plain | 32 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 65.26 | 1.471 | 20.09 | 23.31 | 5 | 3142.9 | 0.044 | 7.5 | 336 | 0 | 0.135 | 0 |
| long-ssi | 32 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 1909.79 | 0.05 | 20.09 | 1578.52 | 80.71 | 44024.9 | 0.014 | 79.71 | 1817 | 457 | 1.0 | 0 |
| dory | 32 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 892.14 | 0.108 | 243.18 | 378.34 | 44.06 | 40058.1 | 0.019 | 214.01 | 0 | 0 | 1.0 | 0 |
| plain | 48 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 71.89 | 2.003 | 20.09 | 26.33 | 5 | 3144.5 | 0.053 | 8.09 | 589 | 0 | 0.132 | 0 |
| long-ssi | 48 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 2800.45 | 0.051 | 20.1 | 2298.71 | 115.89 | 63055.3 | 0.015 | 114.89 | 3992 | 940 | 1.0 | 0 |
| dory | 48 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 1345.8 | 0.107 | 329.2 | 614.44 | 63.04 | 58013.5 | 0.02 | 316.72 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | llm | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | fake | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory | 8 | hotspot:0.9 | 5.0 | fake | 5.88 | 0.08 | 0 | 4.67 | 4.79 | 0 | 19 |
| dory | 16 | hotspot:0.9 | 5.0 | fake | 11.4 | 0.06 | 0 | 10.29 | 10.33 | 0 | 45 |
| dory | 30 | hotspot:0 | 5.0 | fake | 1.17 | 0.02 | 0 | 0.14 | 0.14 | 0 | 7 |
| dory | 30 | hotspot:0.25 | 5.0 | fake | 2.59 | 0.04 | 0 | 1.54 | 1.54 | 0 | 33 |
| dory | 30 | hotspot:0.5 | 5.0 | fake | 8.82 | 0.03 | 0.01 | 7.73 | 7.79 | 0 | 73 |
| dory | 30 | hotspot:0.75 | 5.0 | fake | 14.19 | 0.01 | 0 | 13.09 | 13.18 | 0 | 93 |
| dory | 30 | hotspot:0.9 | 5.0 | fake | 20.78 | 0.07 | 0 | 19.53 | 19.71 | 0 | 81 |
| dory | 30 | hotspot:1 | 5.0 | fake | 25.28 | 0.07 | 0 | 24.07 | 24.21 | 0 | 81 |
| dory | 32 | hotspot:0.9 | 5.0 | fake | 20.76 | 0.05 | 0 | 19.57 | 19.71 | 0 | 92 |
| dory | 48 | hotspot:0.9 | 5.0 | fake | 30.58 | 0.12 | 0 | 29.19 | 29.46 | 0 | 233 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.
