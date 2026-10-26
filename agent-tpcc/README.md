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

Dory tpcc-... a1 VALIDATE miss ...
Dory tpcc-... a1 REPAIR run the function ...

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
