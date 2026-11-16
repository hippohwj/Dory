| method | K | N | C | policy | llm | valid / runs | agent errors | batch s | latency mean s | p50 s | p95 s | LLM calls / task | tokens / task | cached prompt share | model s / call | db steps / task | 40001s | unchanged | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 1 | 4 | 16 | hotspot:0.9 | gpt-4o | 1 / 1 | 0 | 21.01 | 6.19 | 6.07 | 8.09 | 4 | 4796.8 | 0.0 | 1.506 | 4.12 | 6 | 0 | 0.188 |
| long-ssi | 1 | 4 | 16 | hotspot:0.9 | gpt-4o | 1 / 1 | 0 | 228.24 | 42.26 | 12.79 | 182.79 | 26 | 27704.8 | 0.328 | 1.323 | 33.33 | 352 | 0 | 1.0 |
| dory | 1 | 4 | 16 | hotspot:0.9 | gpt-4o | 1 / 1 | 0 | 154.77 | 34.23 | 26.5 | 110.16 | 19.83 | 32747.5 | 0.272 | 1.701 | 93.25 | 0 | 0 | 1.0 |
| dory-facts | 1 | 4 | 16 | hotspot:0.9 | gpt-4o | 1 / 1 | 0 | 18.55 | 5.48 | 5.45 | 6.75 | 4 | 4183.8 | 0.267 | 1.318 | 24.58 | 0 | 0 | 1.0 |
| plain | 3 | 6 | 16 | hotspot:0.9 | gpt-4o | 1 / 1 | 0 | 31.36 | 9.19 | 9.1 | 11.3 | 6 | 8497.6 | 0.0 | 1.501 | 6.02 | 1 | 0 | 0.167 |
| long-ssi | 3 | 6 | 16 | hotspot:0.9 | gpt-4o | 1 / 1 | 0 | 378.91 | 69.72 | 24.04 | 302.77 | 42.25 | 54157.9 | 0.446 | 1.374 | 49.5 | 348 | 0 | 1.0 |
| dory | 3 | 6 | 16 | hotspot:0.9 | gpt-4o | 1 / 1 | 0 | 174.45 | 40.09 | 30.3 | 98.58 | 21.83 | 44917.9 | 0.602 | 1.805 | 153.79 | 0 | 0 | 1.0 |
| dory-facts | 3 | 6 | 16 | hotspot:0.9 | gpt-4o | 1 / 1 | 0 | 29.63 | 9.06 | 8.94 | 10.41 | 6 | 7905.2 | 0.0 | 1.466 | 43.08 | 0 | 0 | 1.0 |
| plain | 5 | 8 | 16 | hotspot:0.9 | gpt-4o | 1 / 1 | 0 | 39.57 | 11.94 | 11.97 | 14.45 | 8 | 12932.4 | 0.512 | 1.465 | 8.06 | 3 | 0 | 0.208 |
| long-ssi | 5 | 8 | 16 | hotspot:0.9 | gpt-4o | 1 / 1 | 0 | 484.96 | 88.42 | 29.92 | 372.44 | 58.31 | 86650.1 | 0.51 | 1.375 | 65.5 | 345 | 0 | 1.0 |
| dory | 5 | 8 | 16 | hotspot:0.9 | gpt-4o | 1 / 1 | 0 | 180.63 | 38.56 | 29.44 | 93.28 | 21.33 | 50059.8 | 0.691 | 1.772 | 191.67 | 0 | 0 | 1.0 |
| dory-facts | 5 | 8 | 16 | hotspot:0.9 | gpt-4o | 1 / 1 | 0 | 45.07 | 12.72 | 12.63 | 15.25 | 8 | 12365.7 | 0.028 | 1.541 | 70.46 | 0 | 0 | 1.0 |
| plain | 7 | 10 | 16 | hotspot:0.9 | gpt-4o | 1 / 1 | 0 | 47.6 | 14.74 | 14.74 | 17.0 | 10 | 18358.5 | 0.412 | 1.449 | 10.08 | 4 | 0 | 0.229 |
| long-ssi | 7 | 10 | 16 | hotspot:0.9 | gpt-4o | 1 / 1 | 0 | 606.78 | 122.14 | 71.19 | 449.44 | 79.94 | 136497.0 | 0.623 | 1.433 | 87.71 | 373 | 0 | 1.0 |
| dory | 7 | 10 | 16 | hotspot:0.9 | gpt-4o | 1 / 1 | 0 | 199.4 | 45.54 | 37.17 | 108.93 | 24.33 | 65212.5 | 0.532 | 1.829 | 267.33 | 0 | 0 | 1.0 |
| dory-facts | 7 | 10 | 16 | hotspot:0.9 | gpt-4o | 1 / 1 | 0 | 48.18 | 14.69 | 14.54 | 16.8 | 10 | 17822.2 | 0.375 | 1.413 | 103.54 | 0 | 0 | 1.0 |

| method | K | N | validates / task | conflicts / task | unchanged | deviations / task | repairs / task | reused / task | max step executions |
|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | 4 | 8.92 | 0 | 0 | 7.92 | 7.92 | 0 | 72 |
| dory-facts | 1 | 4 | 2.04 | 0.04 | 0 | 1 | 1 | 2 | 4 |
| dory | 3 | 6 | 8.94 | 0.02 | 0 | 7.92 | 7.92 | 0 | 64 |
| dory-facts | 3 | 6 | 2 | 0.04 | 0 | 0.96 | 0.96 | 1.92 | 6 |
| dory | 5 | 8 | 7.71 | 0.04 | 0 | 6.67 | 6.67 | 0 | 66 |
| dory-facts | 5 | 8 | 2.21 | 0.1 | 0 | 1.1 | 1.1 | 2.21 | 8 |
| dory | 7 | 10 | 8.27 | 0.1 | 0 | 7.17 | 7.17 | 0 | 78 |
| dory-facts | 7 | 10 | 2.42 | 0.17 | 0 | 1.25 | 1.25 | 2.5 | 10 |

K: the earlier reservations each customer holds, all opened; N = K + 3 LLM calls a task needs. batch s: the barrier's release to the last task's end. Latency: booked and rejected tasks, start to end, retries, repairs and waits included. LLM calls / task: reasoning executions (a call Dory reused is not one). tokens / task: prompt and completion tokens of the task's model calls; cached prompt share: the prompt tokens the API served from its prompt cache, over the calls that reported it. model s / call: the model's time per call. db steps / task: tool executions (Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures; unchanged: those whose retry returned the same results. consistent: the share of booked tasks whose search saw the inventory their booking changed. agent errors: tasks ended because an answer disagreed with the scripted one (any makes the run invalid).
