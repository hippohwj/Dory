# Correctness under concurrent updates (task 8)

Can a booking go wrong when the fare changes between the agent's search and its booking? Plain, Long-SSI and Dory
run the same schedules, and two offline checks judge what they committed.

- **Task.** Task 8 with a $400 budget: two seats up to a fare of $191, one from $209 on. The booking tool charges the
  fare at the time of booking.
- **Schedule.** A run is 10 rounds of 16 agents, one booking each. In a round the 16 searches and up to three seat
  holds, fare changes or retimings run one at a time, in an order drawn in advance (`manifests/`); then the agents
  decide and book. A fraction o of the agents book the same date: o = 0, 0.25, 0.5, 0.75, 1, five runs each, so 800
  bookings a method and point.
- **Methods.** One program of the OpenAI Agents SDK, with the same tools under every method: the model reads whether
  two seats, or one, are within the budget, and the fare is filled in when the booking tool runs (predicate pushdown
  and opaque variable binding). Plain commits each tool call by itself, Long-SSI runs the task in one transaction and
  again after a conflict, Dory runs it as one Dory workflow with early validation.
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
| LLM calls a task | 5.00 | 38.52 | 5.06 |
| Latency, mean / P95 (s) | 4.9 / 5.4 | 39.4 / 71.2 | 5.9 / 7.0 |

Plain's wrong bookings are exactly those whose fare changed after the search: 6, 28, 54, 123 and 178 of 800 as o goes
from 0 to 1. Long-SSI and Dory have no wrong booking and no conflict cycle at any o. Long-SSI runs the whole task again
after every conflict. Dory asks the model again, one call, only when the new fare changes what the model reads: for
48 of the 178 bookings whose fare changed, 5 + 48/800 = 5.06 calls a task; for the other 130 it charges the new fare
without a call.

Four controls ran once each: `disjoint` (own dates, no updates) and `serial` (one agent) have no wrong booking and no
cycle under any method; `agents-only` (o = 1, no updates) has cycles under Plain and no wrong booking; `retime-only`
(own dates, retimings only) has neither.

Dory's mean latency is about 1 s above Plain's, and conflicts are not the reason: it is 1.0 s in `disjoint` too, but
0.1 s in `serial`, with one agent. The gap is spread over the whole task and appears when 16 agents share one client
process; reading again and validating at the end take about 0.1 s of it.

A booking's confirmed amount is the one the agent's reply names. No customer confirms anything during a task.

## Files

`runs.jsonl` has a line a run, with its rounds and tasks: every number above comes from it. `summary.md` and
`summary.json` are made from it, `config.json` has the configurations (`main` is o = 1) and the methods' settings,
`manifests/` the schedules. The methods' own outputs are not kept here. All 87 runs were made on 2026-12-31 on one
machine and are valid.

From `tau-bench/`:

```bash
python plots/task8/plot_task8_correctness.py        # the figures, their CSV and the paper's table
PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \
    python -m premise_bench.task8_correctness_compare run --config main,o0,o0.25,o0.5,o0.75 --output DIR
```
