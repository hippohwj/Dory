| method | C | policy | d | llm | valid / runs | agent errors | batch s | correct / s | latency p50 s | p95 s | reasoning / req | tokens / req | model s / call | db steps / req | 40001s | unchanged | consistent | pool waits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 30 | hotspot:0.9 | 0.1 | fake | 1 / 1 | 0 | 99.4 | 0.905 | 2.97 | 86.73 | 40.38 | 51014.7 | 0.061 | 39.38 | 796 | 158 | 1.0 | 0 |
| long-cache | 30 | hotspot:0.9 | 0.1 | fake | 1 / 1 | 0 | 52.99 | 1.698 | 3.11 | 42.42 | 5 | 6412.3 | 0.051 | 42.4 | 864 | 258 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 0.25 | fake | 1 / 1 | 0 | 137.51 | 0.655 | 1.8 | 110.36 | 47.84 | 60433.7 | 0.024 | 46.84 | 964 | 128 | 1.0 | 0 |
| long-cache | 30 | hotspot:0.9 | 0.25 | fake | 1 / 1 | 0 | 48.57 | 1.853 | 2.78 | 39.37 | 5 | 6412.3 | 0.039 | 47.96 | 989 | 372 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 0.5 | fake | 1 / 1 | 0 | 188.34 | 0.478 | 2.77 | 150.75 | 53.89 | 68050.4 | 0.017 | 52.89 | 1100 | 125 | 1.0 | 0 |
| long-cache | 30 | hotspot:0.9 | 0.5 | fake | 1 / 1 | 0 | 71.21 | 1.264 | 4.16 | 49.73 | 5 | 6412.3 | 0.034 | 57.42 | 1202 | 491 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 1.0 | fake | 1 / 1 | 0 | 379.89 | 0.237 | 4.29 | 304.11 | 57.8 | 72984.6 | 0.015 | 56.8 | 1188 | 114 | 1.0 | 0 |
| long-cache | 30 | hotspot:0.9 | 1.0 | fake | 1 / 1 | 0 | 112.57 | 0.799 | 5.71 | 81.84 | 5 | 6412.3 | 0.035 | 70.09 | 1487 | 631 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 2.0 | fake | 1 / 1 | 0 | 655.52 | 0.137 | 8.48 | 447.34 | 69.27 | 87443.3 | 0.011 | 68.27 | 1446 | 180 | 1.0 | 0 |
| long-cache | 30 | hotspot:0.9 | 2.0 | fake | 1 / 1 | 0 | 189.81 | 0.474 | 15.99 | 142.73 | 5 | 6412.3 | 0.031 | 105.29 | 2279 | 1009 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 4.0 | fake | 1 / 1 | 0 | 1460.37 | 0.062 | 16.1 | 1183.31 | 71.71 | 90524.5 | 0.012 | 70.71 | 1501 | 379 | 1.0 | 0 |
| long-cache | 30 | hotspot:0.9 | 4.0 | fake | 1 / 1 | 0 | 359.88 | 0.25 | 21.71 | 287.77 | 5 | 6412.3 | 0.033 | 148.67 | 3255 | 1973 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 1816.22 | 0.05 | 20.1 | 1513.18 | 74.64 | 94220.4 | 0.013 | 73.64 | 1567 | 412 | 1.0 | 0 |
| long-cache | 30 | hotspot:0.9 | 5.0 | fake | 1 / 1 | 0 | 435.45 | 0.207 | 25.15 | 315.9 | 5 | 6412.3 | 0.029 | 183.2 | 4032 | 2684 | 1.0 | 0 |
| long-ssi | 30 | hotspot:0.9 | 8.0 | fake | 1 / 1 | 0 | 2780.37 | 0.032 | 32.1 | 2275.96 | 72.42 | 91421.2 | 0.013 | 71.42 | 1517 | 393 | 1.0 | 0 |
| long-cache | 30 | hotspot:0.9 | 8.0 | fake | 1 / 1 | 0 | 710.39 | 0.127 | 33.75 | 496.29 | 5 | 6412.3 | 0.039 | 241.2 | 5337 | 4065 | 1.0 | 0 |

batch s: the barrier's release to the last request's end, mean over the runs. correct / s: booked or rejected requests the business check finds no problem with, per second of the batch. Latency: booked and rejected requests, start to end, retries and waits included. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures (plain: tool transactions, long-ssi: whole attempts); unchanged: those whose retry returned the same results. consistent: the share of booked requests whose search saw the inventory their booking changed. Dory's unchanged: validate conflicts after which the next validate found no deviation.

llm: the model behind the reasoning calls (scripted: no model; fake: dory.FakeLLMServer answering the scripted answers; else a real model's name). agent errors: requests ended because a reasoning call's answer disagreed with the scripted one. tokens / req: prompt and completion tokens of the request's model calls. model s / call: the model's time per call, retries included; d is the least time of a call.
