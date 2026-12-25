| method | K | N | C | policy | llm | valid / runs | agent errors | batch s | latency mean s | p50 s | p95 s | LLM calls / task | tokens / task | cached prompt share | model s / call | db steps / task | 40001s | unchanged | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 1 | 4 | 16 | hotspot:0.9 | fake | 1 / 1 | 0 | 41.92 | 12.16 | 11.83 | 15.29 | 5 | 6413.2 |  | 0.016 | 4.04 | 2 | 0 | 1.0 |
| long-ssi | 1 | 4 | 16 | hotspot:0.9 | fake | 1 / 1 | 0 | 470.29 | 93.4 | 34.13 | 389.24 | 35.25 | 44561.2 |  | 0.011 | 34.25 | 363 | 0 | 1.0 |
| dory-c2 | 1 | 4 | 16 | hotspot:0.9 | fake | 1 / 1 | 0 | 42.6 | 12.39 | 12.23 | 15.43 | 5 | 6413.2 |  | 0.015 | 15.54 | 0 | 0 | 1.0 |
| plain | 3 | 6 | 16 | hotspot:0.9 | fake | 1 / 1 | 0 | 56.84 | 16.68 | 16.33 | 20.11 | 7 | 10399.9 |  | 0.013 | 6.06 | 3 | 0 | 1.0 |
| long-ssi | 3 | 6 | 16 | hotspot:0.9 | fake | 1 / 1 | 0 | 686.57 | 139.14 | 57.16 | 545.63 | 55.75 | 81079.7 |  | 0.011 | 54.75 | 390 | 0 | 1.0 |
| dory-c2 | 3 | 6 | 16 | hotspot:0.9 | fake | 1 / 1 | 0 | 57.63 | 16.99 | 16.9 | 20.3 | 7 | 10399.9 |  | 0.014 | 28.77 | 0 | 0 | 1.0 |
| plain | 5 | 8 | 16 | hotspot:0.9 | fake | 1 / 1 | 0 | 69.9 | 21.27 | 20.87 | 24.9 | 9 | 14694.3 |  | 0.013 | 8 | 0 | 0 | 1.0 |
| long-ssi | 5 | 8 | 16 | hotspot:0.9 | fake | 1 / 1 | 0 | 852.51 | 179.75 | 78.53 | 690.04 | 74.33 | 118528.4 |  | 0.011 | 73.33 | 392 | 0 | 1.0 |
| dory-c2 | 5 | 8 | 16 | hotspot:0.9 | fake | 1 / 1 | 0 | 70.95 | 21.7 | 21.35 | 25.3 | 9 | 14694.3 |  | 0.014 | 46.56 | 0 | 0 | 1.0 |
| plain | 7 | 10 | 16 | hotspot:0.9 | fake | 1 / 1 | 0 | 83.15 | 25.7 | 25.46 | 28.98 | 11 | 19568.0 |  | 0.014 | 10.04 | 2 | 0 | 1.0 |
| long-ssi | 7 | 10 | 16 | hotspot:0.9 | fake | 1 / 1 | 0 | 1028.08 | 215.29 | 103.9 | 828.15 | 90.58 | 157322.7 |  | 0.011 | 89.58 | 382 | 0 | 1.0 |
| dory-c2 | 7 | 10 | 16 | hotspot:0.9 | fake | 1 / 1 | 0 | 84.59 | 26.3 | 26.17 | 29.37 | 11 | 19568.0 |  | 0.013 | 67.92 | 0 | 0 | 1.0 |

| method | K | N | validates / task | conflicts / task | unchanged | deviations / task | repairs / task | reused / task | max step executions |
|---|---|---|---|---|---|---|---|---|---|
| dory-c2 | 1 | 4 | 1.08 | 0.08 | 0.08 | 0 | 0 | 0 |  |
| dory-c2 | 3 | 6 | 1.1 | 0.1 | 0.1 | 0 | 0 | 0 |  |
| dory-c2 | 5 | 8 | 1.12 | 0.12 | 0.12 | 0 | 0 | 0 |  |
| dory-c2 | 7 | 10 | 1.15 | 0.15 | 0.15 | 0 | 0 | 0 |  |

K: the earlier reservations each customer holds, all opened; N = K + 3 LLM calls a task needs. batch s: the barrier's release to the last task's end. Latency: booked and rejected tasks, start to end, retries, repairs and waits included. LLM calls / task: reasoning executions (a call Dory reused is not one). tokens / task: prompt and completion tokens of the task's model calls; cached prompt share: the prompt tokens the API served from its prompt cache, over the calls that reported it. model s / call: the model's time per call. db steps / task: tool executions (Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures; unchanged: those whose retry returned the same results. consistent: the share of booked tasks whose search saw the inventory their booking changed. agent errors: tasks ended because an answer disagreed with the scripted one (any makes the run invalid).
