| method | C | policy | d | llm | valid / runs | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 1 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 60.32 | 0.05 | 20.09 | 20.14 | 5 | 3141.3 | 0.013 | 4 | 0 | 0 | 1.0 | 0 |
| long-ssi | 1 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 60.25 | 0.05 | 20.07 | 20.11 | 5 | 3141.3 | 0.01 | 4 | 0 | 0 | 1.0 | 0 |
| dory | 1 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 60.62 | 0.049 | 20.2 | 20.24 | 5 | 3141.3 | 0.011 | 14 | 0 | 0 | 1.0 | 0 |
| plain | 8 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 60.6 | 0.396 | 20.08 | 20.41 | 5 | 3143.8 | 0.019 | 4.62 | 15 | 0 | 0.25 | 0 |
| long-ssi | 8 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 444.77 | 0.054 | 20.16 | 333.79 | 17.67 | 9988 | 0.023 | 16.67 | 76 | 0 | 1.0 | 0 |
| dory | 8 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 243.92 | 0.098 | 91.08 | 92.0 | 14.58 | 12205.4 | 0.016 | 61.92 | 0 | 0 | 1.0 | 0 |
| plain | 16 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 61.24 | 0.784 | 20.1 | 20.99 | 5 | 3144.1 | 0.035 | 4.69 | 33 | 0 | 0.167 | 0 |
| long-ssi | 16 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 867.04 | 0.055 | 20.28 | 704.65 | 32.5 | 18004.2 | 0.041 | 31.5 | 330 | 0 | 1.0 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 460.64 | 0.104 | 143.92 | 174.0 | 25.04 | 22094.4 | 0.018 | 114.21 | 0 | 0 | 1.0 | 0 |
| plain | 32 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 62.25 | 1.542 | 20.08 | 21.6 | 5 | 3142.9 | 0.045 | 5.33 | 128 | 0 | 0.135 | 0 |
| long-ssi | 32 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 1753.44 | 0.055 | 20.54 | 1414.33 | 58.68 | 32133.4 | 0.077 | 57.67 | 1288 | 1 | 1.0 | 0 |
| dory | 32 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 899.83 | 0.107 | 264.9 | 424.83 | 46.15 | 42029.6 | 0.019 | 220.65 | 0 | 0 | 1.0 | 0 |
| plain | 48 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 66.65 | 2.161 | 20.08 | 24.09 | 5 | 3144.5 | 0.064 | 6.58 | 371 | 0 | 0.132 | 0 |
| long-ssi | 48 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 2633.59 | 0.055 | 20.17 | 2147.9 | 85.67 | 46725.7 | 0.123 | 84.67 | 2904 | 0 | 1.0 | 0 |
| dory | 48 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 1375.19 | 0.105 | 389.38 | 602.89 | 66.43 | 61231.5 | 0.027 | 324.68 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | llm | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | fake | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory | 8 | hotspot:0.9 | 5.0 | fake | 5.79 | 0 | 0 | 4.79 | 4.79 | 0 | 21 |
| dory | 16 | hotspot:0.9 | 5.0 | fake | 11.02 | 0 | 0 | 10.02 | 10.02 | 0 | 37 |
| dory | 32 | hotspot:0.9 | 5.0 | fake | 21.74 | 0.17 | 0 | 20.57 | 20.57 | 0 | 93 |
| dory | 48 | hotspot:0.9 | 5.0 | fake | 32.23 | 0.51 | 0 | 30.72 | 30.72 | 0 | 155 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.
