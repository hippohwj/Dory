Latency and outcomes:

| condition | injected | agent | line | a | llm | valid / runs | tasks | booked | rejected | agent errors | failed | timed out | y all s | p95 s | max s | y booked s | task 1 s | task 2 s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| w16-h0.9-d0-r1-k28-pf |  | react | C2 | 8 | gpt-4o | 2 / 2 | 64 | 60 | 0 | 4 | 0 | 0 | 70.04 | 137.85 | 156.28 | 72.52 | 83.46 | 56.62 | 1.0 |
| w16-h0.9-d0-r1-k28-pf |  | react | C2-observe | 8 | gpt-4o | 1 / 1 | 32 | 31 | 0 | 1 | 0 | 0 | 55.42 | 91.41 | 125.06 | 56.83 | 67.51 | 43.34 | 1.0 |
| w16-h0.9-d0-r1-k28-pf |  | react | C3 | 8 | gpt-4o | 2 / 2 | 64 | 62 | 0 | 2 | 0 | 0 | 46.23 | 68.51 | 83.12 | 46.51 | 51.95 | 40.52 | 1.0 |
| w16-h0.9-d0-r1-k28-pf |  | workflow | C1 | 8 | gpt-4o | 1 / 1 | 32 | 31 | 0 | 1 | 0 | 0 | 42.89 | 93.64 | 127.5 | 43.02 | 55.66 | 30.12 | 1.0 |

Work per task:

| condition | injected | agent | line | a | LLM executions | first runs | reruns | reused | claimed | validates | repairs | early checks | early misses | early repairs | db steps outside V | tokens | prompt tokens | cached share | model s / call | 429s | retry wait s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| w16-h0.9-d0-r1-k28-pf |  | react | C2 | 8 | 43.83 | 9.95 | 33.88 | 0 | 9.03 | 5.31 | 4.3 | 0 | 0 | 0 | 48.06 | 98339.1 | 95785.7 | 0.381 | 1.566 | 0 | 0.0 |
| w16-h0.9-d0-r1-k28-pf |  | react | C2-observe | 8 | 36.56 | 9.91 | 26.66 | 0 | 6.97 | 4.38 | 3.38 | 38.91 | 14.06 | 0 | 39.91 | 81393.5 | 79286.2 | 0.618 | 1.484 | 0 | 0.0 |
| w16-h0.9-d0-r1-k28-pf |  | react | C3 | 8 | 31.7 | 6.16 | 25.55 | 0.42 | 10.88 | 1.52 | 5.44 | 41.61 | 5.05 | 5.05 | 37.56 | 61557.8 | 60179.9 | 0.402 | 1.425 | 0 | 0.0 |
| w16-h0.9-d0-r1-k28-pf |  | workflow | C1 | 8 | 23.66 | 10 | 13.66 | 51.97 | 16.44 | 9.34 | 8.22 | 0 | 0 | 0 | 83.84 | 47363.4 | 44376.4 | 0.188 | 1.656 | 0 | 0.0 |

Exposure windows:

| condition | agent | line | a | window s | fare changes / window | windows with a change | fare returned | seat holds / window | commits after an early miss | s / call | hot fare changes / s | x planned |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| w16-h0.9-d0-r1-k28-pf | react | C2 | 8 | 12.55 | 0.433 | 0.2 | 12 | 2.25 | 0 | 1.566 | 0.1302 | 1.63 |
| w16-h0.9-d0-r1-k28-pf | react | C2-observe | 8 | 12.64 | 0.129 | 0.065 | 2 | 1.645 | 1 | 1.485 | 0.1259 | 1.5 |
| w16-h0.9-d0-r1-k28-pf | react | C3 | 8 | 11.39 | 0 | 0.0 | 0 | 1.855 | 0 | 1.425 | 0.1517 | 1.73 |
| w16-h0.9-d0-r1-k28-pf | workflow | C1 | 8 | 3.34 | 0.065 | 0.032 | 1 | 0.29 | 0 | 1.656 | 0.1365 | 1.81 |

Steps of the stack (paired on the manifest; difference = second - first; y all, s):

| condition | agent | a | step | pairs | first | second | difference | sd | min | max | note |
|---|---|---|---|---|---|---|---|---|---|---|---|
| w16-h0.9-d0-r1-k28-pf | react | 8 | C2 -> C3 | 2 | 70.04 | 46.23 | -23.81 | 18.01 | -36.54 | -11.07 |  |
| w16-h0.9-d0-r1-k28-pf | react | 8 | C2 -> C2-observe | 1 | 78.34 | 55.42 | -22.91 |  | -22.91 | -22.91 |  |

a: the LLM calls after the search. y: a task's latency, start to end, retries, repairs and waits included, over all tasks (a timed-out task counts with its latency, about the deadline) and over booked tasks; task 1 and task 2: each worker's first and second task. LLM executions: reasoning calls made (a call Dory reused or claimed is not one), split into the first attempt's prepare (first runs) and every later run (reruns). validates, repairs, early checks, misses and repairs, db steps outside V: Dory's events per task. 429s and retry wait: the model API's rate limits and the time spent waiting to retry. Window: from the search's observation that the committing V validated to that V's commit, per completed task; fare changes and seat holds: b_oltp's commits on the task's row inside it; fare returned: windows whose fare changed and came back to the value the search saw; commits after an early miss: in C2-observe, an early check found the search changed and the V of the same run matched it. x planned: the hot row's fare changes per second times a times the seconds per call (s / call: a call's whole time). pairs.csv: per step of the stack, the two lines over the seeds both ran validly, the paired difference (second minus first) and its standard deviation.
