| method | C | policy | d | llm | valid / runs | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 30 | hotspot:0 | 5.0 | fake | 1 / 1 | 0 | 91.63 | 0.982 | 25.31 | 35.49 | 5.2 | 3332.7 | 0.048 | 15 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0 | 5.0 | fake | 1 / 1 | 0 | 81.25 | 1.108 | 25.36 | 29.86 | 5 | 2691.1 | 0.044 | 15.27 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.25 | 5.0 | fake | 1 / 1 | 0 | 223.1 | 0.403 | 27.16 | 116.63 | 7.82 | 5809.5 | 0.034 | 28.24 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | fake | 1 / 1 | 0 | 80.36 | 1.12 | 25.54 | 28.44 | 5 | 2690.9 | 0.044 | 18.24 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.5 | 5.0 | fake | 1 / 1 | 0 | 508.92 | 0.177 | 38.19 | 314.81 | 20.64 | 17923.9 | 0.021 | 92.36 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | fake | 1 / 1 | 0 | 88.26 | 1.02 | 25.56 | 34.94 | 5 | 2690.6 | 0.041 | 26.69 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.75 | 5.0 | fake | 1 / 1 | 0 | 672.34 | 0.134 | 177.38 | 327.39 | 30.76 | 27483.1 | 0.019 | 142.96 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | fake | 1 / 1 | 0 | 90.89 | 0.99 | 26.17 | 36.66 | 5 | 2690.5 | 0.046 | 33.16 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 834.21 | 0.108 | 250.36 | 402.22 | 43.4 | 39431.8 | 0.016 | 206.36 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 128.4 | 0.701 | 26.02 | 71.2 | 5 | 2690.4 | 0.047 | 61.22 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:1 | 5.0 | fake | 1 / 1 | 0 | 955.52 | 0.094 | 280.82 | 387.22 | 51 | 46615.1 | 0.017 | 244.67 | 0 | 0 | 1.0 | 0 |
| dory-facts | 30 | hotspot:1 | 5.0 | fake | 1 / 1 | 0 | 125.2 | 0.719 | 25.77 | 72.0 | 5 | 2690.4 | 0.051 | 65.73 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | llm | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 30 | hotspot:0 | 5.0 | fake | 1.1 | 0 | 0 | 0.1 | 0.1 | 0 | 7 |
| dory-facts | 30 | hotspot:0 | 5.0 | fake | 1.13 | 0.01 | 0 | 0.12 | 0.12 | 0.24 | 5 |
| dory | 30 | hotspot:0.25 | 5.0 | fake | 2.43 | 0.02 | 0 | 1.41 | 1.41 | 0 | 31 |
| dory-facts | 30 | hotspot:0.25 | 5.0 | fake | 1.41 | 0.02 | 0 | 0.39 | 0.39 | 0.78 | 5 |
| dory | 30 | hotspot:0.5 | 5.0 | fake | 8.84 | 0.02 | 0 | 7.82 | 7.82 | 0 | 71 |
| dory-facts | 30 | hotspot:0.5 | 5.0 | fake | 2.24 | 0.14 | 0 | 1.1 | 1.1 | 2.17 | 5 |
| dory | 30 | hotspot:0.75 | 5.0 | fake | 13.91 | 0.03 | 0 | 12.88 | 12.88 | 0 | 89 |
| dory-facts | 30 | hotspot:0.75 | 5.0 | fake | 2.9 | 0.32 | 0 | 1.58 | 1.58 | 3.08 | 5 |
| dory | 30 | hotspot:0.9 | 5.0 | fake | 20.29 | 0.09 | 0 | 19.2 | 19.2 | 0 | 109 |
| dory-facts | 30 | hotspot:0.9 | 5.0 | fake | 6.44 | 1.77 | 0 | 3.68 | 3.68 | 7.27 | 5 |
| dory | 30 | hotspot:1 | 5.0 | fake | 24.1 | 0.1 | 0 | 23 | 23 | 0 | 117 |
| dory-facts | 30 | hotspot:1 | 5.0 | fake | 6.48 | 1.43 | 0 | 4.04 | 4.04 | 7.86 | 5 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.
