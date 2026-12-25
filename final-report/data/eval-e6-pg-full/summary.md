| method | K | N | C | policy | llm | valid / runs | agent errors | batch s | latency mean s | p50 s | p95 s | LLM calls / task | tokens / task | cached prompt share | model s / call | db steps / task | 40001s | unchanged | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | 4 | 16 | hotspot:0.9 | fake | 1 / 1 | 0 | 241.83 | 48.82 | 30.44 | 148.42 | 18.12 | 15458.4 | 0.0 | 0.009 | 91.94 | 0 | 0 | 1.0 |
| dory | 3 | 6 | 16 | hotspot:0.9 | fake | 1 / 1 | 0 | 244.64 | 52.72 | 35.83 | 144.92 | 19.35 | 21357.9 | 0.0 | 0.013 | 146.92 | 0 | 0 | 1.0 |
| dory | 5 | 8 | 16 | hotspot:0.9 | fake | 1 / 1 | 0 | 235.97 | 58.6 | 47.41 | 135.41 | 21.67 | 28072.5 | 0.0 | 0.012 | 212.94 | 0 | 0 | 1.0 |
| dory | 7 | 10 | 16 | hotspot:0.9 | fake | 1 / 1 | 0 | 263.65 | 58.25 | 37.78 | 149.54 | 21.6 | 31202.8 | 0.0 | 0.012 | 244.67 | 0 | 0 | 1.0 |

| method | K | N | validates / task | conflicts / task | unchanged | deviations / task | repairs / task | reused / task | max step executions |
|---|---|---|---|---|---|---|---|---|---|
| dory | 1 | 4 | 11.6 | 0.02 | 0 | 5.29 | 7.83 | 0 |  |
| dory | 3 | 6 | 11.17 | 0.08 | 0 | 5.04 | 7.31 | 0 |  |
| dory | 5 | 8 | 11.31 | 0.1 | 0 | 5.1 | 7.56 | 0 |  |
| dory | 7 | 10 | 9.67 | 0.08 | 0 | 4.29 | 6.31 | 0 |  |

K: the earlier reservations each customer holds, all opened; N = K + 3 LLM calls a task needs. batch s: the barrier's release to the last task's end. Latency: booked and rejected tasks, start to end, retries, repairs and waits included. LLM calls / task: reasoning executions (a call Dory reused is not one). tokens / task: prompt and completion tokens of the task's model calls; cached prompt share: the prompt tokens the API served from its prompt cache, over the calls that reported it. model s / call: the model's time per call. db steps / task: tool executions (Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures; unchanged: those whose retry returned the same results. consistent: the share of booked tasks whose search saw the inventory their booking changed. agent errors: tasks ended because an answer disagreed with the scripted one (any makes the run invalid).
