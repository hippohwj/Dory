| method | C | policy | d | llm | valid / runs | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 60.87 | 0.049 | 20.24 | 20.41 | 5 | 3141.3 | 0.012 | 14 | 0 | 0 | 1.0 | 0 |
| dory | 8 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 244.96 | 0.098 | 80.95 | 91.44 | 14.33 | 11969.7 | 0.018 | 62.71 | 0 | 0 | 1.0 | 0 |
| dory | 16 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 459.01 | 0.105 | 152.04 | 172.48 | 25.58 | 22608.2 | 0.019 | 118.38 | 0 | 0 | 1.0 | 0 |
| dory | 32 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 892.14 | 0.108 | 243.18 | 378.34 | 44.06 | 40058.1 | 0.019 | 214.01 | 0 | 0 | 1.0 | 0 |
| dory | 48 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 1345.8 | 0.107 | 329.2 | 614.44 | 63.04 | 58013.5 | 0.02 | 316.72 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | llm | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | hotspot:0.9 | 5.0 | fake | 1 | 0 | 0 | 0 | 0 | 0 | 5 |
| dory | 8 | hotspot:0.9 | 5.0 | fake | 5.88 | 0.08 | 0 | 4.67 | 4.79 | 0 | 19 |
| dory | 16 | hotspot:0.9 | 5.0 | fake | 11.4 | 0.06 | 0 | 10.29 | 10.33 | 0 | 45 |
| dory | 32 | hotspot:0.9 | 5.0 | fake | 20.76 | 0.05 | 0 | 19.57 | 19.71 | 0 | 92 |
| dory | 48 | hotspot:0.9 | 5.0 | fake | 30.58 | 0.12 | 0 | 29.19 | 29.46 | 0 | 233 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.
