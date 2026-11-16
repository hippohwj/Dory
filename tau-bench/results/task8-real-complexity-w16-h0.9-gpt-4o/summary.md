| method | K | N | C | policy | llm | valid / runs | agent errors | batch s | latency mean s | p50 s | p95 s | LLM calls / task | tokens / task | cached prompt share | model s / call | db steps / task | 40001s | unchanged | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 7 | 10 | 16 | hotspot:0.9 | gpt-4o | 1 / 1 | 0 | 606.78 | 122.14 | 71.19 | 449.44 | 79.94 | 136497.0 | 0.623 | 1.433 | 87.71 | 373 | 0 | 1.0 |
| dory | 7 | 10 | 16 | hotspot:0.9 | gpt-4o | 1 / 1 | 0 | 199.4 | 45.54 | 37.17 | 108.93 | 24.33 | 65212.5 | 0.532 | 1.829 | 267.33 | 0 | 0 | 1.0 |

| method | K | N | validates / task | conflicts / task | unchanged | deviations / task | repairs / task | reused / task | max step executions |
|---|---|---|---|---|---|---|---|---|---|
| dory | 7 | 10 | 8.27 | 0.1 | 0 | 7.17 | 7.17 | 0 | 78 |

K: the earlier reservations each customer holds, all opened; N = K + 3 LLM calls a task needs. batch s: the barrier's release to the last task's end. Latency: booked and rejected tasks, start to end, retries, repairs and waits included. LLM calls / task: reasoning executions (a call Dory reused is not one). tokens / task: prompt and completion tokens of the task's model calls; cached prompt share: the prompt tokens the API served from its prompt cache, over the calls that reported it. model s / call: the model's time per call. db steps / task: tool executions (Dory: prepare, repair, re-executions inside later db steps and validate's replays). 40001s: serialization failures; unchanged: those whose retry returned the same results. consistent: the share of booked tasks whose search saw the inventory their booking changed. agent errors: tasks ended because an answer disagreed with the scripted one (any makes the run invalid).
