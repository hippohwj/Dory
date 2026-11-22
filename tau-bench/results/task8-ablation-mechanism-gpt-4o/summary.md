Latency and outcomes:

| condition | injected | agent | line | a | llm | valid / runs | tasks | booked | rejected | agent errors | failed | timed out | y all s | p95 s | max s | y booked s | task 1 s | task 2 s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| w1-priv-d0 | after_review_3/price_change | react | C2 | 8 | gpt-4o | 3 / 3 | 3 | 3 | 0 | 0 | 0 | 0 | 30.61 | 35.33 | 36.06 | 30.61 | 30.61 |  | 1.0 |
| w1-priv-d0 | after_review_3/price_change | react | C3 | 8 | gpt-4o | 3 / 3 | 3 | 3 | 0 | 0 | 0 | 0 | 21.61 | 25.1 | 25.4 | 21.61 | 21.61 |  | 1.0 |
| w1-priv-d0 | after_search/price_change | workflow | C0 | 8 | gpt-4o | 3 / 3 | 3 | 3 | 0 | 0 | 0 | 0 | 30.48 | 33.21 | 33.52 | 30.48 | 30.48 |  | 1.0 |
| w1-priv-d0 | after_search/price_change | workflow | C1 | 8 | gpt-4o | 3 / 3 | 3 | 3 | 0 | 0 | 0 | 0 | 21.3 | 23.9 | 24.04 | 21.3 | 21.3 |  | 1.0 |
| w1-priv-d0 | after_search/seat_hold | react | C1 | 8 | gpt-4o | 3 / 3 | 3 | 3 | 0 | 0 | 0 | 0 | 36.13 | 36.8 | 36.81 | 36.13 | 36.13 |  | 1.0 |
| w1-priv-d0 | after_search/seat_hold | react | C2 | 8 | gpt-4o | 3 / 3 | 3 | 3 | 0 | 0 | 0 | 0 | 16.53 | 18.22 | 18.42 | 16.53 | 16.53 |  | 1.0 |
| w1-priv-d0 | after_search/seat_hold | workflow | C1 | 8 | gpt-4o | 3 / 3 | 3 | 3 | 0 | 0 | 0 | 0 | 18.06 | 20.79 | 21.09 | 18.06 | 18.06 |  | 1.0 |
| w1-priv-d0 | after_search/seat_hold | workflow | C2 | 8 | gpt-4o | 3 / 3 | 3 | 3 | 0 | 0 | 0 | 0 | 16.45 | 17.72 | 17.78 | 16.45 | 16.45 |  | 1.0 |

Work per task:

| condition | injected | agent | line | a | LLM executions | first runs | reruns | reused | claimed | validates | repairs | early checks | early misses | early repairs | db steps outside V | tokens | prompt tokens | cached share | model s / call | 429s | retry wait s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| w1-priv-d0 | after_review_3/price_change | react | C2 | 8 | 18 | 10 | 8 | 0 | 2 | 2 | 1 | 0 | 0 | 0 | 19 | 38585.3 | 37556 | 0.761 | 1.673 | 0 | 0.0 |
| w1-priv-d0 | after_review_3/price_change | react | C3 | 8 | 13 | 5 | 8 | 0 | 2 | 1 | 1 | 14 | 1 | 1 | 14 | 24990.3 | 24327 | 0.816 | 1.635 | 0 | 0.0 |
| w1-priv-d0 | after_search/price_change | workflow | C0 | 8 | 18 | 10 | 8 | 0 | 2 | 2 | 1 | 0 | 0 | 0 | 19 | 27794.7 | 26790 | 0.645 | 1.662 | 0 | 0.0 |
| w1-priv-d0 | after_search/price_change | workflow | C1 | 8 | 12 | 10 | 2 | 6 | 2 | 2 | 1 | 0 | 0 | 0 | 19 | 18687.7 | 17838 | 0.737 | 1.739 | 0 | 0.0 |
| w1-priv-d0 | after_search/seat_hold | react | C1 | 8 | 18 | 10 | 8 | 0 | 2 | 2 | 1 | 0 | 0 | 0 | 19 | 37266.7 | 36158 | 0.697 | 1.962 | 0 | 1.0 |
| w1-priv-d0 | after_search/seat_hold | react | C2 | 8 | 10 | 10 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 10 | 20092.3 | 19503 | 0.685 | 1.623 | 0 | 0.0 |
| w1-priv-d0 | after_search/seat_hold | workflow | C1 | 8 | 11 | 10 | 1 | 7 | 2 | 2 | 1 | 0 | 0 | 0 | 19 | 18038 | 17241 | 0.755 | 1.603 | 0 | 0.0 |
| w1-priv-d0 | after_search/seat_hold | workflow | C2 | 8 | 10 | 10 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 10 | 14702.7 | 14122 | 0.728 | 1.616 | 0 | 0.0 |

Exposure windows:

| condition | agent | line | a | window s | fare changes / window | windows with a change | fare returned | seat holds / window | commits after an early miss | s / call | hot fare changes / s | x planned |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| w1-priv-d0 | react | C2 | 8 | 14.99 |  |  | 0 |  | 0 | 1.673 |  |  |
| w1-priv-d0 | react | C3 | 8 | 14.62 |  |  | 0 |  | 0 | 1.635 |  |  |
| w1-priv-d0 | workflow | C0 | 8 | 13.8 |  |  | 0 |  | 0 | 1.662 |  |  |
| w1-priv-d0 | workflow | C1 | 8 | 4.21 |  |  | 0 |  | 0 | 1.739 |  |  |
| w1-priv-d0 | react | C1 | 8 | 17.57 |  |  | 0 |  | 0 | 1.981 |  |  |
| w1-priv-d0 | react | C2 | 8 | 14.49 |  |  | 0 |  | 0 | 1.624 |  |  |
| w1-priv-d0 | workflow | C1 | 8 | 2.45 |  |  | 0 |  | 0 | 1.603 |  |  |
| w1-priv-d0 | workflow | C2 | 8 | 13.95 |  |  | 0 |  | 0 | 1.616 |  |  |

Mechanism tests (one task, one injected write): LLM executions and validates, measured / expected.

| case | agent | line | seed | outcome | LLM executions | validates | as expected | stages that differ |
|---|---|---|---|---|---|---|---|---|
| early validation | react | C2 | 0 | booked | 18 / 18 | 2 / 2 | yes |  |
| early validation | react | C2 | 1 | booked | 18 / 18 | 2 / 2 | yes |  |
| early validation | react | C2 | 2 | booked | 18 / 18 | 2 / 2 | yes |  |
| early validation | react | C3 | 0 | booked | 13 / 13 | 1 / 1 | yes |  |
| early validation | react | C3 | 1 | booked | 13 / 13 | 1 / 1 | yes |  |
| early validation | react | C3 | 2 | booked | 13 / 13 | 1 / 1 | yes |  |
| selective repair | workflow | C0 | 0 | booked | 18 / 18 | 2 / 2 | yes |  |
| selective repair | workflow | C0 | 1 | booked | 18 / 18 | 2 / 2 | yes |  |
| selective repair | workflow | C0 | 2 | booked | 18 / 18 | 2 / 2 | yes |  |
| selective repair | workflow | C1 | 0 | booked | 12 / 12 | 2 / 2 | yes |  |
| selective repair | workflow | C1 | 1 | booked | 12 / 12 | 2 / 2 | yes |  |
| selective repair | workflow | C1 | 2 | booked | 12 / 12 | 2 / 2 | yes |  |
| observation reduction, react | react | C1 | 0 | booked | 18 / 18 | 2 / 2 | yes |  |
| observation reduction, react | react | C1 | 1 | booked | 18 / 18 | 2 / 2 | yes |  |
| observation reduction, react | react | C1 | 2 | booked | 18 / 18 | 2 / 2 | yes |  |
| observation reduction, react | react | C2 | 0 | booked | 10 / 10 | 1 / 1 | yes |  |
| observation reduction, react | react | C2 | 1 | booked | 10 / 10 | 1 / 1 | yes |  |
| observation reduction, react | react | C2 | 2 | booked | 10 / 10 | 1 / 1 | yes |  |
| observation reduction, workflow | workflow | C1 | 0 | booked | 11 / 11 | 2 / 2 | yes |  |
| observation reduction, workflow | workflow | C1 | 1 | booked | 11 / 11 | 2 / 2 | yes |  |
| observation reduction, workflow | workflow | C1 | 2 | booked | 11 / 11 | 2 / 2 | yes |  |
| observation reduction, workflow | workflow | C2 | 0 | booked | 10 / 10 | 1 / 1 | yes |  |
| observation reduction, workflow | workflow | C2 | 1 | booked | 10 / 10 | 1 / 1 | yes |  |
| observation reduction, workflow | workflow | C2 | 2 | booked | 10 / 10 | 1 / 1 | yes |  |

a: the LLM calls after the search. y: a task's latency, start to end, retries, repairs and waits included, over all tasks (a timed-out task counts with its latency, about the deadline) and over booked tasks; task 1 and task 2: each worker's first and second task. LLM executions: reasoning calls made (a call Dory reused or claimed is not one), split into the first attempt's prepare (first runs) and every later run (reruns). validates, repairs, early checks, misses and repairs, db steps outside V: Dory's events per task. 429s and retry wait: the model API's rate limits and the time spent waiting to retry. Window: from the search's observation that the committing V validated to that V's commit, per completed task; fare changes and seat holds: b_oltp's commits on the task's row inside it; fare returned: windows whose fare changed and came back to the value the search saw; commits after an early miss: in C2-observe, an early check found the search changed and the V of the same run matched it. x planned: the hot row's fare changes per second times a times the seconds per call (s / call: a call's whole time). pairs.csv: per step of the stack, the two lines over the seeds both ran validly, the paired difference (second minus first) and its standard deviation.
