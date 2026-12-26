| method | C | policy | d | llm | valid / runs | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 30 | hotspot:0.9 | 0.25 | fake | 1 / 1 | 0 | 181.3 | 0.496 | 34.38 | 128.81 | 35.93 | 32276.9 | 0.015 | 212.1 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 0.5 | fake | 1 / 1 | 0 | 197.51 | 0.456 | 34.11 | 160.47 | 34.41 | 30811.9 | 0.018 | 198.02 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 1.0 | fake | 1 / 1 | 0 | 212.4 | 0.424 | 37.09 | 139.37 | 33.09 | 29547.3 | 0.016 | 188.74 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 2.0 | fake | 1 / 1 | 0 | 345.63 | 0.26 | 56.4 | 217.34 | 37.06 | 33391.9 | 0.014 | 219.83 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 4.0 | fake | 1 / 1 | 0 | 665.76 | 0.135 | 191.72 | 278.35 | 42.34 | 38417.0 | 0.012 | 255.6 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 826.78 | 0.109 | 248.3 | 319.84 | 42.61 | 38666.4 | 0.013 | 257.24 | 0 | 0 | 1.0 | 0 |
| dory | 30 | hotspot:0.9 | 8.0 | fake | 1 / 1 | 0 | 1313.08 | 0.069 | 417.69 | 509.82 | 43.77 | 39758.8 | 0.013 | 264.76 | 0 | 0 | 1.0 | 0 |

| method | C | policy | d | llm | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 30 | hotspot:0.9 | 0.25 | fake | 29.44 | 0 | 0 | 14.22 | 16.71 | 0 |  |
| dory | 30 | hotspot:0.9 | 0.5 | fake | 27.02 | 0 | 0 | 13.01 | 16.4 | 0 |  |
| dory | 30 | hotspot:0.9 | 1.0 | fake | 25.42 | 0 | 0 | 12.21 | 15.88 | 0 |  |
| dory | 30 | hotspot:0.9 | 2.0 | fake | 31.91 | 0 | 0 | 15.46 | 16.6 | 0 |  |
| dory | 30 | hotspot:0.9 | 4.0 | fake | 37.86 | 0.06 | 0 | 18.4 | 18.94 | 0 |  |
| dory | 30 | hotspot:0.9 | 5.0 | fake | 38.1 | 0.03 | 0 | 18.53 | 19.08 | 0 |  |
| dory | 30 | hotspot:0.9 | 8.0 | fake | 39.26 | 0.03 | 0 | 19.11 | 19.66 | 0 |  |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.
