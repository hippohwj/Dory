| method | C | policy | d | llm | valid / runs | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 1 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 75.26 | 0.04 | 25.08 | 25.1 | 5 | 3141.3 | 0.013 | 4 | 0 | 0 | 1.0 | 0 |
| long-ssi | 1 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 75.22 | 0.04 | 25.07 | 25.08 | 5 | 3141.3 | 0.011 | 4 | 0 | 0 | 1.0 | 0 |
| dory | 1 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 75.56 | 0.04 | 25.19 | 25.2 | 5 | 3141.3 | 0.012 | 14 | 0 | 0 | 1.0 | 0 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 75.56 | 0.04 | 25.19 | 25.2 | 5 | 2689 | 0.011 | 14 | 0 | 0 | 1.0 | 0 |
| plain | 8 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 75.56 | 0.318 | 25.08 | 25.37 | 5 | 3143.8 | 0.022 | 4.33 | 8 | 0 | 0.25 | 0 |
| long-ssi | 8 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 554.06 | 0.043 | 25.09 | 415.81 | 17.17 | 9714.5 | 0.023 | 16.17 | 73 | 0 | 1.0 | 0 |
| dory | 8 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 239.92 | 0.1 | 66.38 | 124.59 | 13.33 | 11022.5 | 0.018 | 56.33 | 0 | 0 | 1.0 | 0 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 78.4 | 0.306 | 25.3 | 27.67 | 5 | 2691.2 | 0.021 | 27.67 | 0 | 0 | 1.0 | 0 |
| plain | 16 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 76.03 | 0.631 | 25.08 | 25.77 | 5 | 3144.1 | 0.035 | 4.98 | 47 | 0 | 0.167 | 0 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 1069.22 | 0.045 | 25.1 | 854.52 | 31.08 | 17233.1 | 0.033 | 30.08 | 313 | 0 | 1.0 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 453.81 | 0.106 | 136.74 | 213.75 | 24.54 | 21623.5 | 0.016 | 111.79 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 85.09 | 0.564 | 25.38 | 33.6 | 5 | 2691.5 | 0.034 | 33.62 | 0 | 0 | 1.0 | 0 |
| plain | 32 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 77.48 | 1.239 | 25.08 | 26.97 | 5 | 3142.9 | 0.041 | 6.28 | 219 | 0 | 0.135 | 0 |
| long-ssi | 32 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 2174.29 | 0.044 | 25.12 | 1784.21 | 58.17 | 31848.2 | 0.056 | 57.17 | 1276 | 0 | 1.0 | 0 |
| dory | 32 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 889.65 | 0.108 | 262.57 | 470.21 | 46 | 41892.6 | 0.018 | 219.38 | 0 | 0 | 1.0 | 0 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 128.44 | 0.747 | 26.18 | 74.96 | 5 | 2690.5 | 0.057 | 58.83 | 0 | 0 | 1.0 | 0 |
| plain | 48 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 79.88 | 1.803 | 25.08 | 28.86 | 5 | 3144.5 | 0.065 | 6.27 | 327 | 0 | 0.132 | 0 |
| long-ssi | 48 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 3237.71 | 0.044 | 25.15 | 2739.35 | 88.67 | 48346.3 | 0.082 | 87.67 | 3012 | 0 | 1.0 | 0 |
| dory | 48 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 1368.4 | 0.105 | 312.05 | 893.31 | 64.5 | 59402.3 | 0.028 | 314 | 0 | 0 | 1.0 | 0 |
| dory-facts | 48 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 264.69 | 0.544 | 40.23 | 200.67 | 5 | 2692.1 | 0.092 | 125.07 | 0 | 0 | 1.0 | 2 |

| method | C | policy | d | llm | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | fake | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | fake | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory | 8 | hotspot:0.9 | 5.0 | fake | 5.33 | 0.17 | 0 | 4.17 | 4.17 | 0 | 33 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | fake | 2.33 | 0.08 | 0 | 1.25 | 1.25 | 2.5 | 5 |
| dory | 16 | hotspot:0.9 | 5.0 | fake | 10.79 | 0.02 | 0 | 9.77 | 9.77 | 0 | 65 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | fake | 3.02 | 0.33 | 0 | 1.69 | 1.69 | 3.25 | 5 |
| dory | 32 | hotspot:0.9 | 5.0 | fake | 21.55 | 0.05 | 0 | 20.5 | 20.5 | 0 | 123 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | fake | 5.71 | 1.23 | 0 | 3.48 | 3.48 | 6.8 | 5 |
| dory | 48 | hotspot:0.9 | 5.0 | fake | 31.08 | 0.33 | 0 | 29.75 | 29.75 | 0 | 233 |
| dory-facts | 48 | hotspot:0.9 | 5.0 | fake | 11.9 | 2.59 | 0 | 8.31 | 8.31 | 14.74 | 5 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.
