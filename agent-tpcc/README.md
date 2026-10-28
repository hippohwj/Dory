# TPC-C Dory Agent

This example runs a Dory-enabled supply-chain agent against a PostgreSQL TPC-C database.

The agent currently operates on:

```text
Warehouse: 1
District:  1
Customer:  2

These values are defined in mini_dory_agent.py.

## Requirements

- Python 3.11+
- PostgreSQL
- go-tpc
- An OpenAI-compatible API endpoint

## Install dependencies

Run the following commands from the repository root:

cd agent-tpcc

python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
pip install -e ../dory-core -e ../dory-dbos

## Configure the model and databases

Create or update agent-tpcc/.env:

OPENAI_BASE_URL=https://your-openai-compatible-endpoint/v1
OPENROUTER_API_KEY=your-api-key
OPENAI_MODEL=your-model-name

TPCC_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@127.0.0.1:5432/tpcc
DORY_SYSTEM_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@127.0.0.1:5432/dbos_system

If the local PostgreSQL server does not require a password:

TPCC_DATABASE_URL=postgresql+psycopg://USER@127.0.0.1:5432/tpcc
DORY_SYSTEM_DATABASE_URL=postgresql+psycopg://USER@127.0.0.1:5432/dbos_system

Replace USER and PASSWORD with the local PostgreSQL credentials.

Load the environment before running the agent:

set -a
source .env
set +a

## Create the databases

Create the TPC-C and DBOS system databases using the appropriate PostgreSQL user:

createdb -h 127.0.0.1 -p 5432 -U USER tpcc
createdb -h 127.0.0.1 -p 5432 -U USER dbos_system

Replace USER with the local PostgreSQL user.

## Prepare the TPC-C database

Choose the number of warehouses to load. For example, to create 20 warehouses:

go-tpc tpcc prepare \
  -d postgres \
  -H 127.0.0.1 \
  -P 5432 \
  -U USER \
  -D tpcc \
  --conn-params sslmode=disable \
  --warehouses 20

The warehouse count can be changed:

--warehouses 10

or:

--warehouses 50

The current agent uses Warehouse 1, so the prepared database must contain at least one warehouse.

## Run the agent without concurrent TPC-C traffic

From the agent-tpcc directory:

set -a
source .env
set +a

PYTHONPATH=../dory-dbos:../dory-core \
  .venv/bin/python mini_dory_agent.py

To display Dory PREPARE, VALIDATE, and REPAIR logs:

set -a
source .env
set +a

DORY_LOG_LEVEL=DEBUG \
PYTHONPATH=../dory-dbos:../dory-core \
  .venv/bin/python mini_dory_agent.py

## Run the agent with concurrent go-tpc traffic

Open two terminal windows.

### Terminal 1: run go-tpc

cd agent-tpcc

go-tpc tpcc run \
  -d postgres \
  -H 127.0.0.1 \
  -P 5432 \
  -U USER \
  -D tpcc \
  --conn-params sslmode=disable \
  --warehouses 20 \
  -T 4 \
  --time 300s

Replace USER with the local PostgreSQL user.

The workload parameters can be changed:

--warehouses 20   Number of warehouses used by go-tpc
-T 4              Number of concurrent worker threads
--time 300s       Workload duration

The --warehouses value must not exceed the number of warehouses loaded by go-tpc tpcc prepare.

### Terminal 2: run the Dory agent

cd agent-tpcc

set -a
source .env
set +a

DORY_LOG_LEVEL=DEBUG \
PYTHONPATH=../dory-dbos:../dory-core \
  .venv/bin/python mini_dory_agent.py

The agent and go-tpc now access the same tpcc database concurrently.

## Expected Dory output

A successful Dory execution includes messages similar to:

Dory tpcc-... a1 PREPARE run the function
Dory tpcc-... a1 PREPARE memo complete
Dory tpcc-... a1 VALIDATE begin V
Dory tpcc-... a1 VALIDATE commit
Dory tpcc-... committed SUCCESS in attempt 1

If the database changes between PREPARE and VALIDATE, Dory may run a REPAIR phase:

Dory tpcc-... a1 VALIDATE others committed since it read 12:new_order_step
Dory tpcc-... a1 VALIDATE deviation at step 12: roll back V
Dory tpcc-... a1 REPAIR run the function, deviations at steps 12
Dory tpcc-... a1 REPAIR run outside V 12:new_order_step: ...
Dory tpcc-... a1 REPAIR reuse 13:_tool_message: input unchanged
Dory tpcc-... a1 REPAIR reuse 14:_model_turn: input unchanged
Dory tpcc-... committed SUCCESS in attempt 1

(Step numbers depend on the tools the model calls.)

The workflow result carries the order ID (`order_id`) and the whole NewOrder result (`new_order`).

## Concurrent NewOrder traffic and Dory

Every NewOrder on (W1, D1), go-tpc's included, increments the district's `d_next_o_id`, the counter the agent's NewOrder allocates its order ID from. Dory validates by re-executing the workflow's db steps in one SERIALIZABLE transaction, so a NewOrder that commits after the agent's is a deviation, and repair runs again what depends on it. The Dory agent is written so that this costs a database round trip and no model call:

- The NewOrder is one db step (`new_order_step` in `mini_dory_tools.py`), as TPC-C defines it. Each Dory db step runs in a transaction of its own that is rolled back until the workflow commits, so an order ID allocated by one step would not be reserved for the next.
- The model never sees values that move with every concurrent NewOrder: `place_new_order` returns the order without its ID and without the stock left after it, and `find_alternative_warehouses` returns a stock level (high, medium, low), not the quantity, which changes on far fewer of the NewOrders that order the item there. A model call whose input changed must run again before Dory can commit, and under go-tpc another NewOrder commits while it runs; with an unchanged input repair reuses the call's output.
- `max_validations` is not set: while others commit on the database Dory validates again, until `WORKFLOW_DEADLINE` (the whole workflow). `AGENT_TIMEOUT` bounds one run of the agent loop.

## Test the Dory agent under concurrent NewOrder traffic, without go-tpc

`repro/` runs the Dory agent unchanged against a small TPC-C database (3 warehouses, the subset of go-tpc's columns the agent uses), a scripted model (`dory.FakeLLMServer`, five turns) and writer threads that commit NewOrders while the agent runs: on (W1, D1), the agent's district, at `--rate` per second, go-tpc's share for that district; and with `--stock-rate`, on (W2, D1) and (W3, D1), each ordering one of the two items whose stock the scripted model checks there. `--rate` and `--stock-rate` take one or more values, and every pair of them is a cell that runs `--runs` times. Each run reloads the business database (it is dropped and reloaded), so point `TPCC_DATABASE_URL` at a database of its own. The full test:

set -a
source .env
set +a

cd repro

PYTHONPATH=../../dory-dbos:../../dory-core \
  ../.venv/bin/python run_repro.py --rate 0 0.5 2 --stock-rate 0 0.2 0.5 --runs 5

After each run, with the writers stopped, `checks.py` checks the database: the TPC-C consistency conditions NewOrder can break (clause 3.3.2, conditions 2 to 4: an order ID taken twice or skipped, an order without all its lines), the stock counters against the order lines written since the load, the customer's new orders against the one the workflow reported, and Dory's row in `dory_meta.workflow_status`. A run passes when the workflow committed and the checks found no problem; the exit status is 1 when a run did not pass.

The results go to `repro/results/<UTC time>/` (or `--out`):

- `summary.md`: per cell, the runs that passed and the median (min-max) of model calls, repairs, validates, conflicts in V, seconds and the writers' commits; then the runs that did not pass, with their problems.
- `runs.jsonl`: a line per run, with Dory's outcome, attempts, validates, repairs, the steps that deviated and the conflicts (from its DEBUG events), the model calls, the writers' commits and failures, the time, the order ID, Dory's workflow status and the problems.
- `config.json`: the settings and the commit; `events.log`: Dory's DEBUG events and the agent's output.

`--latency LOW HIGH` sets the model's latency (3-5 s by default); `--seed` the writers' seeds, the same for run n of every cell.

## The contention experiment of the AoD report

`repro/contention.py` runs the Dory agent in the structure and with the settings of the earlier AoD report's contention experiment (branch hack-result, `tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z`), and reports its metrics per task type. The agent is the foreground workflow; 16 background Dory workflows are released with it, each with two reasoning stages and then a NewOrder: the even ones on (W1, D1), the agent's district, taking order IDs from the same `d_next_o_id`; the odd ones on (W2, D1) or (W3, D1), ordering an item whose stock the agent checks there. 10 s per model call and per reasoning stage, seed 0, arrival jitter 0-0.05 s, at most 8 attempts, deadline 1800 s:

cd repro

PYTHONPATH=../../dory-dbos:../../dory-core \
  ../.venv/bin/python contention.py --seed 0

Per task type it reports submitted, committed and given-up workflows, end-to-end time, goodput (committed workflows per second of the whole experiment and of the type's own window), validations and how they ended, the time spent in validations that rolled back and the model calls made; then it checks the database (TPC-C conditions 2-4, the stock counters, the agent's order, and the orders on each district against the workflows that committed). The results go to `repro/results/contention-<UTC time>/`: `summary.md`, `task_type_metrics.csv` (the report's columns), `run.json` and `events.log`. Each run uses a DBOS system database of its own, dropped afterwards. Dory's business connection pool gets a connection for every workflow (`--pool-size`, by default the background workflows plus 2, at least 20): a validation or a db step outside V that waits for a row lock holds its connection, and with Dory's default pool of 20 more than 20 workflows committing on one district at once wait for connections and fail after 30 s.

`repro/sweep.py` runs the experiment at rising concurrency, one process per number of background workflows and seed, and summarizes conflicts, latency and throughput per task type:

PYTHONPATH=../../dory-dbos:../../dory-core \
  ../.venv/bin/python sweep.py --workers 0 4 8 16 32 64 --seeds 0 1 2

Its results go to `repro/results/sweep-<UTC time>/`: one directory per run, `sweep.csv` (a row per run and task type) and `summary.md` (the mean over the seeds).

## Reset the TPC-C database

The repository includes reset_tpcc.sh. It recreates the tpcc database and prepares 20 warehouses.

Review its PostgreSQL username and connection settings before running it:

./reset_tpcc.sh

Warning: this deletes the existing tpcc database and all of its data.


## Running the DBOS Baseline

The DBOS baseline uses the OpenAI Agents SDK and DBOS durable workflows to execute TPC-C supply chain tasks. Each database tool runs in an independent short transaction, without Dory's workflow-level validation and repair.

### 1. Set Up the Python Environment

From the `agent-tpcc` directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install dbos dbos-openai-agents openai-agents sqlalchemy "psycopg[binary]"
```

If `.venv` already exists, simply activate it.

### 2. Configure the LLM

The baseline uses an OpenAI-compatible API, such as OpenRouter.

```bash
export OPENROUTER_API_KEY="<your-api-key>"
export OPENAI_BASE_URL="https://openrouter.ai/api/v1"
export OPENAI_MODEL="<your-model-id>"
```

### 3. Configure PostgreSQL

Ensure PostgreSQL is running and the following databases exist:

- `tpcc` — TPC-C workload data.
- `dbos_system` — DBOS workflow metadata.

Update the PostgreSQL connection settings in the code if necessary.

### 4. Run the Agent

```bash
python dbos_agent.py
```

To verify the dependencies:

```bash
python -c "import dbos, dbos_openai_agents, agents; print('Dependencies OK')"
```

**Note:** This baseline provides durable workflow execution
