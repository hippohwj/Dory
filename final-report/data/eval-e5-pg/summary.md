| method | C | policy | d | llm | valid / runs | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 30 | hotspot:0.9 | 0.1 | fake | 1 / 1 | 0 | 29.86 | 3.014 | 0.7 | 19.92 | 5 | 6412.3 | 0.055 | 9.72 | 515 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 0.1 | fake | 1 / 1 | 0 | 99.92 | 0.901 | 2.55 | 87.9 | 37.22 | 47037.2 | 0.101 | 36.22 | 725 | 0 | 1.0 | 0 |
| dory-c2 | 30 | hotspot:0.9 | 0.1 | fake | 1 / 1 | 0 | 21.62 | 4.163 | 5.45 | 11.77 | 5 | 6412.3 | 0.047 | 14.82 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 0.25 | fake | 1 / 1 | 0 | 23.41 | 3.845 | 1.61 | 16.26 | 5 | 6412.3 | 0.07 | 9.63 | 507 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 0.25 | fake | 1 / 1 | 0 | 148.4 | 0.606 | 3.27 | 123.33 | 42.64 | 53879.4 | 0.119 | 41.64 | 847 | 0 | 1.0 | 0 |
| dory-c2 | 30 | hotspot:0.9 | 0.25 | fake | 1 / 1 | 0 | 24.5 | 3.674 | 5.79 | 11.58 | 5 | 6412.3 | 0.06 | 14.93 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 0.5 | fake | 1 / 1 | 0 | 21.0 | 4.286 | 2.49 | 11.01 | 5 | 6412.3 | 0.068 | 8.19 | 377 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 0.5 | fake | 1 / 1 | 0 | 197.59 | 0.455 | 4.75 | 166.66 | 47.22 | 59645.3 | 0.068 | 46.22 | 950 | 0 | 1.0 | 0 |
| dory-c2 | 30 | hotspot:0.9 | 0.5 | fake | 1 / 1 | 0 | 25.55 | 3.523 | 5.38 | 12.35 | 5 | 6412.3 | 0.053 | 15.2 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 1.0 | fake | 1 / 1 | 0 | 15.36 | 5.861 | 4.27 | 6.64 | 5 | 6412.3 | 0.037 | 6.6 | 234 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 1.0 | fake | 1 / 1 | 0 | 408.84 | 0.22 | 4.56 | 333.53 | 55.22 | 69737.4 | 0.058 | 54.22 | 1130 | 0 | 1.0 | 0 |
| dory-c2 | 30 | hotspot:0.9 | 1.0 | fake | 1 / 1 | 0 | 27.87 | 3.229 | 6.26 | 9.6 | 5 | 6412.3 | 0.054 | 14.64 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 2.0 | fake | 1 / 1 | 0 | 26.67 | 3.374 | 8.06 | 9.85 | 5 | 6412.3 | 0.032 | 6.04 | 184 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 2.0 | fake | 1 / 1 | 0 | 700.79 | 0.128 | 8.75 | 580.32 | 57.58 | 72702.6 | 0.036 | 56.58 | 1183 | 0 | 1.0 | 0 |
| dory-c2 | 30 | hotspot:0.9 | 2.0 | fake | 1 / 1 | 0 | 31.5 | 2.857 | 8.57 | 12.86 | 5 | 6412.3 | 0.044 | 14.47 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 4.0 | fake | 1 / 1 | 0 | 50.17 | 1.794 | 16.07 | 17.7 | 5 | 6412.3 | 0.03 | 5.77 | 159 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 4.0 | fake | 1 / 1 | 0 | 1324.8 | 0.068 | 16.2 | 1117.31 | 55.44 | 70012.0 | 0.052 | 54.44 | 1135 | 0 | 1.0 | 0 |
| dory-c2 | 30 | hotspot:0.9 | 4.0 | fake | 1 / 1 | 0 | 52.53 | 1.713 | 16.21 | 19.72 | 5 | 6412.3 | 0.045 | 14 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 62.28 | 1.445 | 20.07 | 21.77 | 5 | 6412.3 | 0.032 | 5.91 | 172 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 1658.23 | 0.054 | 20.18 | 1361.16 | 55.27 | 69787.1 | 0.065 | 54.27 | 1131 | 0 | 1.0 | 0 |
| dory-c2 | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 64.94 | 1.386 | 20.21 | 23.72 | 5 | 6412.3 | 0.041 | 14 | 0 | 0 | 1.0 | 0 |
| plain | 30 | hotspot:0.9 | 8.0 | fake | 1 / 1 | 0 | 98.27 | 0.916 | 32.09 | 33.85 | 5 | 6412.3 | 0.033 | 5.96 | 176 | 0 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 8.0 | fake | 1 / 1 | 0 | 2587.45 | 0.035 | 32.25 | 2149.11 | 55.36 | 69902.4 | 0.056 | 54.36 | 1133 | 0 | 1.0 | 0 |
| dory-c2 | 30 | hotspot:0.9 | 8.0 | fake | 1 / 1 | 0 | 101.16 | 0.89 | 32.25 | 36.0 | 5 | 6412.3 | 0.053 | 14 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | llm | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dory-c2 | 30 | hotspot:0.9 | 0.1 | fake | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | 30 | hotspot:0.9 | 0.25 | fake | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | 30 | hotspot:0.9 | 0.5 | fake | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | 30 | hotspot:0.9 | 1.0 | fake | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | 30 | hotspot:0.9 | 2.0 | fake | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | 30 | hotspot:0.9 | 4.0 | fake | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | 30 | hotspot:0.9 | 5.0 | fake | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | 30 | hotspot:0.9 | 8.0 | fake | 1 | 0 | 0 | 0 | 0 | 0 |  |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.
