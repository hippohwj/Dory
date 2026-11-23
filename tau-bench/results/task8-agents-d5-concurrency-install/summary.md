| method | C | policy | d | llm | valid / runs | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 75.58 | 0.04 | 25.18 | 25.22 | 5 | 3141.3 | 0.013 | 14 | 0 | 0 | 1.0 | 0 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 75.52 | 0.04 | 25.17 | 25.18 | 5 | 2689 | 0.011 | 14 | 0 | 0 | 1.0 | 0 |
| dory | 8 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 239.17 | 0.1 | 75.79 | 87.1 | 13.17 | 10865.7 | 0.018 | 54.83 | 0 | 0 | 1.0 | 0 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 79.08 | 0.303 | 25.3 | 28.06 | 5 | 2691.2 | 0.025 | 26.83 | 0 | 0 | 1.0 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 454.02 | 0.106 | 143.1 | 223.81 | 24.58 | 21662.2 | 0.017 | 111.92 | 0 | 0 | 1.0 | 0 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 86.46 | 0.555 | 25.37 | 34.63 | 5 | 2691.5 | 0.033 | 34.62 | 0 | 0 | 1.0 | 0 |
| dory | 32 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 889.47 | 0.108 | 252.45 | 433.52 | 45.67 | 41577.0 | 0.018 | 218.04 | 0 | 0 | 1.0 | 0 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 138.6 | 0.693 | 28.07 | 84.22 | 5 | 2690.5 | 0.061 | 68.4 | 0 | 0 | 1.0 | 0 |
| dory | 48 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 1374.2 | 0.105 | 304.63 | 878.06 | 64.6 | 59492.9 | 0.028 | 314.9 | 0 | 0 | 1.0 | 0 |
| dory-facts | 48 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 229.36 | 0.628 | 33.31 | 170.71 | 5 | 2692.1 | 0.069 | 107.19 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | llm | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | fake | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory-facts | 1 | hotspot:0.9 | 5.0 | fake | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory | 8 | hotspot:0.9 | 5.0 | fake | 5.08 | 0 | 0 | 4.08 | 4.08 | 0 | 25 |
| dory-facts | 8 | hotspot:0.9 | 5.0 | fake | 2.42 | 0.25 | 0 | 1.17 | 1.17 | 2.33 | 5 |
| dory | 16 | hotspot:0.9 | 5.0 | fake | 10.79 | 0 | 0 | 9.79 | 9.79 | 0 | 57 |
| dory-facts | 16 | hotspot:0.9 | 5.0 | fake | 3.1 | 0.38 | 0 | 1.73 | 1.73 | 3.42 | 5 |
| dory | 32 | hotspot:0.9 | 5.0 | fake | 21.44 | 0.1 | 0 | 20.33 | 20.33 | 0 | 123 |
| dory-facts | 32 | hotspot:0.9 | 5.0 | fake | 7.22 | 2.04 | 0 | 4.18 | 4.18 | 8.17 | 5 |
| dory | 48 | hotspot:0.9 | 5.0 | fake | 31.25 | 0.45 | 0 | 29.8 | 29.8 | 0 | 217 |
| dory-facts | 48 | hotspot:0.9 | 5.0 | fake | 9.92 | 1.92 | 0 | 7 | 7 | 12.29 | 5 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.
