Latency and outcomes:

| condition | injected | agent | line | a | llm | valid / runs | tasks | booked | rejected | agent errors | failed | timed out | y all s | p95 s | max s | y booked s | task 1 s | task 2 s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| w16-priv-d0 |  | react | C0 | 8 | gpt-4o | 1 / 1 | 32 | 32 | 0 | 0 | 0 | 0 | 14.48 | 17.33 | 18.82 | 14.48 | 14.63 | 14.33 | 1.0 |
| w16-priv-d0 |  | react | C3 | 8 | gpt-4o | 1 / 1 | 32 | 32 | 0 | 0 | 0 | 0 | 15.56 | 21.16 | 22.63 | 15.56 | 15.4 | 15.71 | 1.0 |
| w16-priv-d0 |  | workflow | C0 | 8 | gpt-4o | 1 / 1 | 32 | 32 | 0 | 0 | 0 | 0 | 14.56 | 17.19 | 17.89 | 14.56 | 14.27 | 14.86 | 1.0 |
| w16-priv-d0 |  | workflow | C3 | 8 | gpt-4o | 1 / 1 | 32 | 32 | 0 | 0 | 0 | 0 | 14.33 | 16.68 | 23.0 | 14.33 | 13.76 | 14.9 | 1.0 |

Work per task:

| condition | injected | agent | line | a | LLM executions | first runs | reruns | reused | claimed | validates | repairs | early checks | early misses | early repairs | db steps outside V | tokens | prompt tokens | cached share | model s / call | 429s | retry wait s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| w16-priv-d0 |  | react | C0 | 8 | 10 | 10 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 10 | 19294.4 | 18713.8 | 0.266 | 1.4 | 0 | 0.0 |
| w16-priv-d0 |  | react | C3 | 8 | 10 | 10 | 0 | 0 | 0 | 1 | 0 | 9 | 0 | 0 | 10 | 20106.3 | 19514.8 | 0.232 | 1.513 | 0 | 0.0 |
| w16-priv-d0 |  | workflow | C0 | 8 | 10 | 10 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 10 | 14591.9 | 14010 | 0.254 | 1.413 | 0 | 0.0 |
| w16-priv-d0 |  | workflow | C3 | 8 | 10 | 10 | 0 | 0 | 0 | 1 | 0 | 9 | 0 | 0 | 10 | 14729.0 | 14139 | 0.415 | 1.39 | 0 | 0.0 |

Exposure windows:

| condition | agent | line | a | window s | fare changes / window | windows with a change | fare returned | seat holds / window | commits after an early miss | s / call | hot fare changes / s | x planned |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| w16-priv-d0 | react | C0 | 8 | 11.81 |  |  | 0 |  | 0 | 1.4 |  |  |
| w16-priv-d0 | react | C3 | 8 | 13.05 |  |  | 0 |  | 0 | 1.513 |  |  |
| w16-priv-d0 | workflow | C0 | 8 | 12.28 |  |  | 0 |  | 0 | 1.413 |  |  |
| w16-priv-d0 | workflow | C3 | 8 | 11.83 |  |  | 0 |  | 0 | 1.39 |  |  |

a: the LLM calls after the search. y: a task's latency, start to end, retries, repairs and waits included, over all tasks (a timed-out task counts with its latency, about the deadline) and over booked tasks; task 1 and task 2: each worker's first and second task. LLM executions: reasoning calls made (a call Dory reused or claimed is not one), split into the first attempt's prepare (first runs) and every later run (reruns). validates, repairs, early checks, misses and repairs, db steps outside V: Dory's events per task. 429s and retry wait: the model API's rate limits and the time spent waiting to retry. Window: from the search's observation that the committing V validated to that V's commit, per completed task; fare changes and seat holds: b_oltp's commits on the task's row inside it; fare returned: windows whose fare changed and came back to the value the search saw; commits after an early miss: in C2-observe, an early check found the search changed and the V of the same run matched it. x planned: the hot row's fare changes per second times a times the seconds per call (s / call: a call's whole time). pairs.csv: per step of the stack, the two lines over the seeds both ran validly, the paired difference (second minus first) and its standard deviation.
