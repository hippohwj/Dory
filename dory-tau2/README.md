# Dory on τ²-bench

τ²-bench ([sierra-research/tau2-bench](https://github.com/sierra-research/tau2-bench)) runs an LLM agent against a simulated user on a domain's tools. This package runs every τ² simulation as one Dory workflow on PostgreSQL: the whole conversation, the user simulator's turns included, is one transaction whose tool calls commit together, once, or not at all. τ² itself is not changed. The adapter (`dory_tau2/_adapter.py`) replaces two of its functions while the process runs (`Orchestrator.run`, `generate()`) and gives each simulation's orchestrator an environment of its own. τ² evaluates the committed simulation as it would without Dory.

| τ² | Dory |
| --- | --- |
| one simulation, `Orchestrator.run` | `DoryRuntime.run`. Every run of the workflow function (prepare, each repair) is a new orchestrator on the same agent, user and task, starting the conversation from the beginning |
| `tau2/<domain>/<task>/<simulation ID>` | workflow ID; a new UUID per run is the execution ID |
| `generate()` of the agent and of the user simulator | compute steps, named by `call_name` (`agent_response`, `user_simulator_response`) |
| `Environment.get_response`, one tool call | a db step, named by the tool: τ²'s own tool on SQL tables |
| the orchestrator's loop, the agent's and the user's state, the messages | workflow code |
| the airline database | a copy of its own per simulation (below) |

Dory's memo compares messages by what the model sees (role, content, tool calls), not by timestamps, costs or token counts. A model reply's tool calls pass the lineage of the agent step that made them on to the db step. The user simulator rebuilds its messages, so its calls carry no lineage and Dory compares their input instead.

τ²'s agent sends the whole conversation with every model call. So after a deviation, every later agent call sees the change and runs again. Repair claims the steps before the first deviation, plus the user simulator's calls whose input did not change.

## The airline domain on SQL tables

`dory_tau2/airline.py` holds τ²'s airline database in the nine tables of `../tau-bench/src/premise_bench/airline_to_odbc.py`, with two extra columns that keep τ²'s order: `user_payment_methods.method_index` and `reservations.user_index`. Free-text columns are TEXT. `SQLAirlineTools` are τ²'s `AirlineTools`. For each tool call they read the rows the call can look at into a `FlightDB` of their own, run τ²'s tool method on it, and write back only the rows that changed, and only once the method has returned. So results, error messages and writes are τ²'s.

A key is read the way τ² resolves it: the exact key, otherwise the stripped key, otherwise every key that matches it after case and accent folding. `tests/test_airline.py` checks this against τ²'s in-memory tools for every task's gold actions and for 2,000 random calls, right and wrong.

τ² starts every simulation from the same database; its IDs for new reservations (`HATHAT`, `HATHAU`, `HATHAV`) and certificates assume that. So `Store` gives each simulation a copy, made from a template that `setup` writes from τ²'s `db.json`:

- **PostgreSQL**: the template is a schema (`tau2_airline`). Each simulation gets a schema copied from it, dropped afterwards (`--keep` keeps it). One Dory runtime serves them all, and its `dory_meta` tables are in the same database.
- **SQLite**: the template is a file, and each simulation a copy of it. For tests and for trying things out.

With `--isolation shared`, every simulation works on the template itself, as concurrent agents on one airline would. τ²'s evaluation still replays each simulation on a fresh in-memory database.

## Install

Python 3.12 or later, as τ² requires. τ² is installed from a checkout, so that its data directory comes with it:

```bash
git clone https://github.com/sierra-research/tau2-bench && git -C tau2-bench checkout 0c69df4
pip install -e tau2-bench -e ../dory-core -e '.[postgresql]' pytest pytest-timeout
```

## Commands

```bash
export DORY_TAU2_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB
python -m dory_tau2 setup                                   # the template, and Dory's tables

# τ²'s own run, every simulation on Dory; every argument after the Dory ones goes to `tau2 run`
python -m dory_tau2 run --verify --domain airline --agent-llm MODEL --user-llm MODEL \
    --num-trials 4 --max-concurrency 8 --save-to airline-dory
tau2 run --domain airline --agent-llm MODEL --user-llm MODEL --num-trials 4 --max-concurrency 8 \
    --save-to airline-tau2                                  # the same without Dory

python -m dory_tau2 report airline-dory --baseline airline-tau2   # rewards, pass^k, what Dory did

python -m dory_tau2 oracle                                  # all 50 tasks with the oracle model, both ways
```

`run` refuses `--workers`, whose processes would run without Dory. `--verify` compares each simulation's tables after the commit with τ²'s in-memory database after the same tool calls. `report` takes a `results.json` or a run name under τ²'s `data/simulations/`.

`oracle` needs no real model. A `dory.FakeLLMServer` answers as `dory_tau2.oracle.Oracle`: as the user it asks for the task, then hangs up; as the agent it makes the task's gold tool calls, then tells the user the task's `communicate_info`. It runs all 50 airline tasks without Dory and on Dory (on a SQLite file unless `--database-url` is given), with τ²'s substring communicate scorer, and prints both reports. Every task should get reward 1.0 both ways, with the same model calls and `tables_match_tau2 50/50`.

Each simulation's `info["dory"]` records its workflow ID, `attempts`, `validates`, `repairs`, `deviations`, `claimed_steps`, `reused_model_calls`, `function_runs` (prepares and repairs), `model_calls` by step name (the calls actually made, in every run), `tool_runs` (executions of tool calls' db steps, replays in V included), `tokens`, and with `--verify` also `tables_match_tau2`. The simulation's `agent_cost` and `user_cost` are what its model calls cost when they were made.

## The task-7 contention experiment

`dory_tau2/task7/` runs the contention workload of the earlier AoD experiment (branch `hack-result`, `tau-bench/AOD_TASK7.md`) with Dory built in three ways. It writes the report in the style of that branch's `tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z/comparison.md`: the same metrics, tables and figures.

| Method | How it runs the workload |
| --- | --- |
| `dory-tau2` | The foreground is τ²'s orchestrator on this package's adapter. The background calls the Dory Runtime interface directly. |
| `dory-dbos` | An ordinary DBOS application with Dory on (`../dory-dbos`): `@DBOS.workflow(dory=True)`, model calls in `@DBOS.step(dory=True)` through the OpenAI client, SQL in `@ds.transaction()`. |
| `dory-langgraph` | Ordinary LangGraph graphs wrapped by `dory_langgraph` (`../dory-langgraph`): model nodes `{"dory": "compute"}` with `ChatOpenAI`, SQL nodes `{"dory": "db"}`. |

The workload has 17 workflows, released together after a seeded 0–50 ms jitter:

- **The foreground** is τ² airline task 7, played by the reference's scripted model: 8 agent and 3 user calls of 10 s each. It looks up the user and both reservations, upgrades XEHM4B to business, and cancels XEHM4B and 59XX6W.
- **Sixteen background workflows** each read the flight and the reservation, reason about each (two 10 s calls whose inputs do not change), then read a hot counter and write it plus one. Even workers raise the business price of HAT005 / 2024-05-20, odd workers 59XX6W's baggage count.

Three choices make the conflicts: all workflows start together, all background workflows reach validate together (each prepare is the same two 10 s calls, about 20.7 s), and each type's workers read and write one row. A workflow that loses either meets a serialization failure in V or, when another committed first, a replayed `read_counter` that deviates; repair then reruns the two counter steps and reuses the reasoning. The k-th to commit validates about 2k times. The foreground reads these rows only after about 40 s, when the background has finished. The skew is fixed at its extreme: no option sets the number of hot rows or how workers spread over them. `--workers` sets the writers per row (half of them each), `--reasoning-delay` when they reach validate; the 50 ms jitter is `Params.arrival_jitter`.

Dory validates again as long as others commit on the database, and fails a step whose result changed though nothing was committed (`dory-core/dory/_progress.py`). `--dory-max-validations` and `--max-step-deviations` cap it the old way. Every method has a 1800 s deadline and runs on a fresh copy of the airline tables.

Model calls are counted and timed where they are made: the scripted `dory.FakeLLMServer` for the foreground, the reasoning function for the background. Dory's attempts, conflicts, deviation rollbacks, repairs, memo reuses and the times of its phases (prepare, each V, repair, backoff) come from Dory's DEBUG events (`task7/trace.py`). The checks are the reference's: receipts against commits, no lost counter updates, each committed foreground tool call replayed on τ²'s in-memory tools, and the foreground's database goals.

```bash
PYTHONPATH=$PWD/../dory-dbos:$PWD:$PWD/../dory-langgraph \
    python -m dory_tau2.task7 run --database-url postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB
python -m dory_tau2.task7 report results/task7-...           # rebuild comparison.md from the JSON
```

Three runs of 2026-10-26 with the reference's settings are in `results/`:

- `task7-postgres-10s-progress-20261026T054533Z` uses Dory's progress rule. All 17 workflows commit with each method, in about 114 s. Its `figures/with_reference.csv` adds the reference's Long and AoD rows (from its `figures/task_type_metrics.csv`) to the plotted values; the diagrams doc's task-7 charts are drawn from it.
- `task7-postgres-10s-20261026T043414Z` caps Dory the old way: 8 validates, and 8 deviations of a step. Of the 16 background workflows, 8 or 9 commit; the others use up their validates on the hot counter.
- `task7-postgres-10s-dory-default-deviations-20261026T042149Z` keeps the old fixed defaults: 8 validates, and 3 deviations. Ten background workflows of each method fail as NONDETERMINISTIC_STEP, though their read changed only because others committed. This is why Dory now asks whether anyone committed.

`run` writes `manifest.json`, `<method>.json` per method and `comparison.md` with `figures/` into a new directory (default `results/task7-<time>`). `figures/` holds the reference's four figures, drawn the same way (PNG and PDF), and the raw data as CSV: `task_type_metrics.csv` (the plotted values, the reference's columns), `task_metrics.csv` (one row per workflow) and `transactions.csv` (one row per validation transaction). It needs PostgreSQL, a role that may create databases (DBOS's system database for the run), `dory-dbos` ahead of any other `dbos` on the path, `langgraph`, `langchain-openai`, `openai` and `matplotlib`. `--methods`, `--workers`, `--scripted-delay`, `--reasoning-delay`, `--seed`, `--dory-max-validations`, `--max-step-deviations` and `--deadline` change the settings.

## Tests

```bash
PYTHONPATH=$PWD python -m pytest -q tests                  # SQLite; the PostgreSQL tests skip
DORY_TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB PYTHONPATH=$PWD python -m pytest -q tests
```

- `test_airline.py`: the tables hold τ²'s database exactly, order included. Every task's gold actions, and 2,000 random tool calls, get τ²'s replies and leave τ²'s database. Tools write only the rows that change.
- `test_simulation.py`: tasks 7, 8 and 11 under the oracle get τ²'s reward and messages in one attempt. Nothing is visible before the commit. In task 8, another transaction takes a seat of the searched flight while the agent reads the search: validate finds the deviation and repair claims the six steps before it. The agent is asked again twice, the user's goodbye is claimed, and the booking lands on the new seat count. Other domains are refused, and after `uninstall()` τ² runs as before. What Dory did is counted also when the application raised the dory logger's level after an earlier simulation.
- `test_cli.py`: the oracle check of two tasks, its report, and `run`'s refusal of `--workers`.
- `test_task7.py`: the scripted model plays the reference's conversation. Dory's events become the reference's metrics: attempts, conflicts, deviation rollbacks, repairs, reuses and phase times. On PostgreSQL, the three methods run a small version of the workload: every workflow commits, every check passes and the report is written. That test needs `dory-dbos` and `dory-langgraph` on the path, as `run` does.

## Limits

Only the airline domain runs on SQL tables, with τ²'s half-duplex `Orchestrator`, text messages and no regional (multilingual) settings. Other domains, solo mode and audio are refused. τ²'s retry of a failed simulation is a new simulation, and so a new workflow. Under `--isolation shared`, τ²'s fixed IDs for new reservations make concurrent bookings conflict, and τ²'s evaluation does not see the other simulations' writes.
