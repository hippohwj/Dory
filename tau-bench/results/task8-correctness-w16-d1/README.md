# Correctness under concurrent updates (task 8)

Can a booking go wrong when the fare changes between the agent's search and its booking? Plain, Long-SSI and Dory
run the same schedules, and two offline checks judge what they committed.

- **Task.** Task 8 with a $400 budget: two seats up to a fare of $191, one from $209 on. The booking tool charges the
  fare at the time of booking.
- **Schedule.** A run is 10 rounds of 16 agents, one booking each. In a round the 16 searches and up to three seat
  holds, fare changes or retimings run one at a time, in an order drawn in advance (`manifests/`); then the agents
  decide and book. A fraction o of the agents book the same date: o = 0, 0.25, 0.5, 0.75, 1, five runs each, so 800
  bookings a method and point.
- **Checks.** A booking is wrong (an invariant violation) if its charge differs from the amount the customer confirmed
  or exceeds the budget, or if its passenger count is wrong. A round has a conflict cycle if no serial order of its
  tasks and updates explains it.
- **Setting.** PostgreSQL, every transaction SERIALIZABLE; the scripted model, 1 s a call; a 300 s deadline.

## Results at o = 1

| | Plain | Long-SSI | Dory |
| --- | --- | --- | --- |
| Correct bookings | 622 of 800 (78%) | 800 of 800 | 800 of 800 |
| Wrong bookings a run (of 160) | 35.6 | 0 | 0 |
| Rounds with a conflict cycle | 50 of 50 | 0 of 50 | 0 of 50 |
| LLM calls a task | 4.00 | 29.14 | 4.22 |
| Latency, mean / P95 (s) | 5.8 / 6.8 | 38.0 / 69.6 | 6.1 / 7.3 |

Plain's wrong bookings are exactly those whose fare changed after the search: 6, 28, 54, 123 and 178 of 800 as o goes
from 0 to 1. Long-SSI and Dory have no wrong booking and no conflict cycle at any o. Long-SSI runs the whole task again
after every conflict. Dory finds a changed fare before it books and asks the model for that decision again, one call:
4 + 178/800 = 4.22 calls a task.

Four controls ran once each: `disjoint` (own dates, no updates) and `serial` (one agent) have no wrong booking and no
cycle under any method; `agents-only` (o = 1, no updates) has cycles under Plain and no wrong booking; `retime-only`
(own dates, retimings only) has neither.

## Files

`runs.jsonl` has a line a run, with its rounds and tasks: every number above comes from it. `summary.md` and
`summary.json` are made from it, `config.json` has the configurations (`main` is o = 1), `manifests/` the schedules.
The methods' own outputs are not kept here. Plain and Long-SSI ran on 2026-11-21, Dory on 2026-12-25 (commit 16b4851,
early validation on, `TASK8_EARLY_VALIDATION=repair`), on the same machine; all 87 runs are valid.

From `tau-bench/`:

```bash
python plots/task8/plot_task8_correctness.py        # the figures, their CSV and the paper's table
PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \
    python -m premise_bench.task8_correctness_compare run --config main,o0,o0.25,o0.5,o0.75 --output DIR
```
