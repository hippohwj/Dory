| method | C | policy | d | llm | valid / runs | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 30 | hotspot:0 | 5.0 | fake | 1 / 1 | 0 | 76.5 | 1.176 | 25.1 | 25.94 | 5 | 3143.7 | 0.051 | 4.01 | 1 | 0 | 0.878 | 0 |
| long-ssi | 30 | hotspot:0 | 5.0 | fake | 1 / 1 | 0 | 151.14 | 0.595 | 25.31 | 50.29 | 5.88 | 3632.6 | 0.05 | 4.84 | 19 | 3 | 1.0 | 0 |
| dory | 30 | hotspot:0 | 5.0 | fake | 1 / 1 | 0 | 98.69 | 0.912 | 25.4 | 35.7 | 5.24 | 3374.6 | 0.041 | 15.31 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0 | 5.0 | fake | 1 / 1 | 0 | 80.1 | 1.124 | 25.35 | 28.69 | 5 | 2691.1 | 0.045 | 15.31 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.25 | 5.0 | fake | 1 / 1 | 0 | 76.52 | 1.176 | 25.3 | 25.87 | 5 | 3143.3 | 0.048 | 4.16 | 14 | 0 | 0.711 | 0 |
| long-ssi | 30 | hotspot:0.25 | 5.0 | fake | 1 / 1 | 0 | 503.47 | 0.179 | 25.36 | 303.47 | 10.96 | 6357.9 | 0.039 | 9.96 | 134 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.25 | 5.0 | fake | 1 / 1 | 0 | 220.9 | 0.407 | 26.13 | 112.18 | 7.76 | 5746.9 | 0.033 | 28.04 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | fake | 1 / 1 | 0 | 82.28 | 1.094 | 25.61 | 30.17 | 5 | 2690.9 | 0.047 | 18.6 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.5 | 5.0 | fake | 1 / 1 | 0 | 76.71 | 1.173 | 25.2 | 25.97 | 5 | 3143.1 | 0.045 | 4.99 | 89 | 0 | 0.456 | 0 |
| long-ssi | 30 | hotspot:0.5 | 5.0 | fake | 1 / 1 | 0 | 1253.61 | 0.072 | 25.41 | 936.75 | 29.31 | 16271.9 | 0.047 | 28.31 | 547 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.5 | 5.0 | fake | 1 / 1 | 0 | 508.76 | 0.177 | 39.97 | 290.7 | 19.8 | 17125.8 | 0.021 | 88.04 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | fake | 1 / 1 | 0 | 86.79 | 1.037 | 25.85 | 32.01 | 5 | 2690.6 | 0.041 | 28.4 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.75 | 5.0 | fake | 1 / 1 | 0 | 76.63 | 1.175 | 25.21 | 26.03 | 5 | 3143.0 | 0.042 | 5.06 | 95 | 0 | 0.311 | 0 |
| long-ssi | 30 | hotspot:0.75 | 5.0 | fake | 1 / 1 | 0 | 1619.19 | 0.056 | 25.34 | 1323.04 | 42.91 | 23616.3 | 0.052 | 41.91 | 853 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.75 | 5.0 | fake | 1 / 1 | 0 | 672.04 | 0.134 | 167.68 | 354.14 | 31.31 | 28009 | 0.019 | 145.87 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | fake | 1 / 1 | 0 | 106.26 | 0.847 | 26.98 | 50.05 | 5 | 2690.5 | 0.046 | 49.11 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 76.71 | 1.173 | 25.08 | 26.29 | 5 | 3142.9 | 0.043 | 5.42 | 128 | 0 | 0.133 | 0 |
| long-ssi | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 2020.04 | 0.045 | 25.12 | 1642.79 | 56.11 | 30743.5 | 0.048 | 55.11 | 1150 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 840.41 | 0.107 | 250.56 | 391.2 | 43.69 | 39707.2 | 0.019 | 207.71 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 120.18 | 0.749 | 25.91 | 66.58 | 5 | 2690.4 | 0.044 | 56.44 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:1 | 5.0 | fake | 1 / 1 | 0 | 77.16 | 1.166 | 25.08 | 26.72 | 5 | 3142.8 | 0.041 | 6.31 | 208 | 0 | 0.033 | 0 |
| long-ssi | 30 | hotspot:1 | 5.0 | fake | 1 / 1 | 0 | 2307.09 | 0.039 | 25.12 | 1913.14 | 63.53 | 34753.9 | 0.057 | 62.53 | 1317 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:1 | 5.0 | fake | 1 / 1 | 0 | 950.18 | 0.095 | 278.5 | 368.92 | 51.09 | 46698 | 0.018 | 244.93 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:1 | 5.0 | fake | 1 / 1 | 0 | 137.84 | 0.653 | 26.5 | 78.09 | 5 | 2690.4 | 0.053 | 70.36 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | llm | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 30 | hotspot:0 | 5.0 | fake | 1.14 | 0.02 | 0 | 0.12 | 0.12 | 0 | 7 |
| dory-facts | 30 | hotspot:0 | 5.0 | fake | 1.14 | 0.02 | 0 | 0.12 | 0.12 | 0.24 | 5 |
| dory | 30 | hotspot:0.25 | 5.0 | fake | 2.42 | 0.04 | 0 | 1.38 | 1.38 | 0 | 33 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | fake | 1.49 | 0.08 | 0 | 0.41 | 0.41 | 0.82 | 5 |
| dory | 30 | hotspot:0.5 | 5.0 | fake | 8.41 | 0.01 | 0 | 7.4 | 7.4 | 0 | 75 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | fake | 2.47 | 0.27 | 0 | 1.2 | 1.2 | 2.34 | 5 |
| dory | 30 | hotspot:0.75 | 5.0 | fake | 14.21 | 0.06 | 0 | 13.16 | 13.16 | 0 | 81 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | fake | 4.57 | 0.81 | 0 | 2.76 | 2.76 | 5.39 | 5 |
| dory | 30 | hotspot:0.9 | 5.0 | fake | 20.37 | 0.02 | 0 | 19.34 | 19.34 | 0 | 121 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | fake | 5.68 | 1.37 | 0 | 3.31 | 3.31 | 6.41 | 5 |
| dory | 30 | hotspot:1 | 5.0 | fake | 24.14 | 0.1 | 0 | 23.04 | 23.04 | 0 | 113 |
| dory-facts | 30 | hotspot:1 | 5.0 | fake | 7.01 | 1.61 | 0 | 4.4 | 4.4 | 8.46 | 5 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.
