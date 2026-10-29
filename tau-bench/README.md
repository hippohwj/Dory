# τ² Agent Transaction Experiments

Experimental infrastructure for studying concurrency control for long-running LLM agents that interact with relational databases.

This project extends the τ² airline environment with real relational database backends, explicit transaction control, and concurrent workloads.

The current research focus is an OCC-based concurrency-control design for agent transactions.

## Motivation

A conventional database transaction is typically short. An agent transaction can instead contain seconds or minutes of reasoning between database operations:

```text
Read A
   ↓
LLM reasoning
   ↓
Read B
   ↓
LLM reasoning
   ↓
Write X
```

Treating the entire workflow as a conventional transaction creates different problems for pessimistic and optimistic concurrency control.

### Pessimistic Concurrency Control

If database reads acquire protection that remains necessary until commit, locks may be held across expensive LLM reasoning:

```text
BEGIN
  READ A
  ...
  LLM reasoning
  ...
  READ B
  ...
  LLM reasoning
  ...
  WRITE X
COMMIT
```

Concurrent transactions may therefore wait for agent-scale transaction lifetimes.

### Conventional Optimistic Concurrency Control

OCC avoids holding long-lived read locks while the agent is reasoning:

```text
snapshot
   ↓
read / reason / write privately
   ↓
validate
   ↓
commit or abort
```

However, if validation fails after a long agent workflow, restarting the entire transaction can discard expensive LLM computation.

For agent transactions, the cost of an abort is therefore not only database work. It may also include repeated inference, tool calls, and reasoning.

## Current Direction: OCC for Agent Transactions

Our current design starts from optimistic execution.

An agent operates on a consistent database snapshot and maintains tentative state privately during execution:

```text
                 committed database
                        |
                        v
                    snapshot S0
                        |
                        v
              private agent workspace
                        |
              +---------+---------+
              |                   |
            reads              tentative writes
              |                   |
              +------ reasoning --+
                        |
                        v
                    validation
                        |
                        v
                 atomic commit
```

Long-running reasoning is therefore separated from the short database operation required to publish the final state.

The key question is what should happen when validation determines that some state observed by the agent is no longer valid.

## Why Ordinary OCC Is Not Enough

Traditional OCC may restart an entire transaction when validation fails.

For a long-running agent, this can discard much more expensive computation than in a conventional database transaction.

Consider an agent execution with partially independent reasoning:

```text
Read A ----\
            → Reason 1 → Write X
Read B ----/

Read C --------→ Reason 2 → Write Y
```

Suppose the state observed by `Read A` is no longer valid at validation time.

The computation producing `Write X` may need to be reconsidered, but the independent computation producing `Write Y` does not necessarily need to be repeated.

Restarting the entire agent workflow discards both computations.

The research question is therefore:

> Can an OCC-based system identify which parts of an agent execution have been invalidated and recompute only the affected work?

## Dependency-Aware Execution

The proposed direction represents an agent execution using dependencies between database observations, reasoning steps, and actions.

For example:

```text
Read A ──┐
         ├──> Reason 1 ──> Write X
Read B ──┘

Read C ──────> Reason 2 ──> Write Y
```

This exposes an execution DAG rather than treating the complete agent history as one indivisible transaction.

If the database state corresponding to `Read A` changes, the system can use the dependency structure to identify the computation that depends on that observation:

```text
changed state
     |
     v
   Read A
     |
     v
  Reason 1
     |
     v
  Write X


Read C ──> Reason 2 ──> Write Y
             unaffected
```

The goal is to preserve unaffected computation while selectively recomputing the portion of the agent execution whose dependencies are no longer valid.

The exact dependency representation and validation algorithm are under active development.

## Execution Model

The intended execution model is:

```text
1. Obtain a consistent database snapshot.

2. Execute the agent optimistically:
      - database reads
      - LLM reasoning
      - tentative writes

3. Maintain tentative writes in a private workspace.

4. Record dependencies between observations, reasoning, and actions.

5. Validate the relevant database observations before publishing writes.

6. If validation succeeds:
      atomically install the writes.

   If validation fails:
      identify the affected portion of the execution,
      selectively recompute it,
      and validate again.
```

This design retains the non-blocking execution model of OCC while attempting to avoid the cost of restarting an entire long-running agent workflow.

## Experimental Baselines

The harness uses real DBMS concurrency-control mechanisms as baselines.

### MySQL / InnoDB

MySQL is accessed using `mysql.connector`.

The pessimistic serializable baseline uses InnoDB's locking-based `SERIALIZABLE` isolation.

This allows us to study the cost of maintaining database protection across long agent reasoning.

### PostgreSQL

PostgreSQL is accessed through ODBC using `pyodbc`.

PostgreSQL `SERIALIZABLE` provides an SSI-based serializable baseline. It allows reads to proceed without conventional blocking read locks while detecting serialization anomalies.

These baselines provide comparison points for the OCC-based design.

## Current Architecture

```text
                       τ² airline
                           |
                           v
                       LLM agent
                           |
                           v
                    Airline workload
                           |
                           v
                      DB interface
                     /            \
                    /              \
                   v                v
          mysql.connector         pyodbc
                   |                |
                   v                v
            MySQL / InnoDB     PostgreSQL
```

The selected backend also determines how the τ² airline state is materialized before an experiment.

## Relational τ² State

The τ² airline environment is materialized into relational tables including:

```text
users
user_payment_methods
user_saved_passengers

flights
flight_dates

reservations
reservation_flights
reservation_passengers
reservation_payments
```

This allows the agent and concurrent transactions to operate on a real shared DBMS state.

## Concurrent Workloads

Experiments combine a real τ² agent workflow with controlled concurrent transactions.

For example:

```text
Agent T1                          Concurrent T2

read reservation
      |
LLM reasoning
      |                         update reservation
read flight                            |
      |                              commit
LLM reasoning
      |
update reservation
      |
validate / commit
```

Concurrent modifications can be introduced at controlled points in the agent trajectory.

The experiments are designed to distinguish between:

- independent concurrent operations;
- changes that do not affect the agent's computation;
- changes that invalidate only part of an agent execution;
- changes that require broader recomputation.

## Metrics

The experimental harness is intended to measure both traditional database costs and agent-specific costs:

- end-to-end latency;
- throughput;
- lock waiting time;
- abort rate;
- retry rate;
- number of repeated LLM calls;
- repeated inference tokens;
- wasted reasoning time;
- amount of recomputed agent work.

A central goal is to determine whether dependency-aware selective recomputation can reduce the expensive work discarded by conventional transaction retry.

## Database Configuration

Select the backend with:

```bash
export TAU2_DB_BACKEND=mysql
```

or:

```bash
export TAU2_DB_BACKEND=postgres
```

### MySQL

```bash
export TAU2_MYSQL_HOST=localhost
export TAU2_MYSQL_PORT=3306
export TAU2_MYSQL_USER=root
export TAU2_MYSQL_PASSWORD='...'
export TAU2_MYSQL_DATABASE=tau2_airline
```

### PostgreSQL

```bash
export TAU2_POSTGRES_ODBC_DRIVER='PostgreSQL Unicode'
export TAU2_POSTGRES_HOST=localhost
export TAU2_POSTGRES_PORT=5432
export TAU2_POSTGRES_USER='<user>'
export TAU2_POSTGRES_PASSWORD=''
export TAU2_POSTGRES_DATABASE=tau2_airline
export TAU2_POSTGRES_MAINTENANCE_DATABASE=postgres
```

Credentials should be supplied through environment variables and should not be committed to the repository.

## Project Structure

```text
tau-bench/
├── external/
│   └── tau2-bench/
├── src/
│   ├── premise_bench/
│   │   ├── airline_to_mysql.py
│   │   ├── airline_to_odbc.py
│   │   ├── db_compat.py
│   │   ├── db_connect.py
│   │   ├── mysql_db_connect.py
│   │   ├── odbc_db_connect.py
│   │   └── task7_transactions.py
│   └── premise_cc/
├── tests/
├── pyproject.toml
└── uv.lock
```
## Execution Command
uv run tau2 run  --domain airline  --agent llm_agent  --agent-llm openrouter/deepseek/deepseek-v4-flash-0731  --user-llm openrouter/google/gemini-3.5-flash-lite  --task-ids 7  --num-trials 1

Some directory names still reflect earlier premise-based experiments and may be renamed as the OCC implementation stabilizes.

## Setup

The project uses Python 3.12 and `uv`.

```bash
uv sync
```

The τ² codebase is located under:

```text
external/tau2-bench
```

The corresponding database server and driver must also be installed for the backend being tested.

## Status

This is research prototype code under active development.

Current work focuses on:

establishing reproducible concurrency-control baselines for long-running agent transactions;
generating controlled concurrent τ² workloads;








## Running the Task 7 DBOS Concurrency-Control Baseline

This experiment runs multiple Task 7 airline workflows concurrently.
Each workflow upgrades two reservations within one serializable database
transaction. A background interference workload runs concurrently.

### Prerequisites

- Python 3.12
- PostgreSQL
- PostgreSQL ODBC driver
- PostgreSQL user with database creation and modification permissions
- `external/tau2-bench` source tree

On macOS, install the PostgreSQL ODBC driver:

```bash
brew install psqlodbc
```

Verify the installed driver name:

```bash
odbcinst -q -d
```

Common driver names include `PostgreSQL Unicode` and
`PostgreSQL Unicode(x64)`.

### Install Dependencies

From the `tau-bench` directory:

```bash
uv sync
```

Alternatively, using a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate

pip install -e external/tau2-bench
pip install -e .
pip install dbos pyodbc
```

### Configure PostgreSQL

Configure the airline database:

```bash
export TAU2_DB_BACKEND=postgres

export TAU2_POSTGRES_ODBC_DRIVER='PostgreSQL Unicode'
export TAU2_POSTGRES_HOST=127.0.0.1
export TAU2_POSTGRES_PORT=5432
export TAU2_POSTGRES_USER='<postgres-user>'
export TAU2_POSTGRES_PASSWORD='<postgres-password>'

export TAU2_POSTGRES_DATABASE=tau2_airline
export TAU2_POSTGRES_MAINTENANCE_DATABASE=postgres
```

Configure the DBOS system database:

```bash
export DBOS_SYSTEM_DATABASE_URL='postgresql://<postgres-user>:<postgres-password>@127.0.0.1:5432/dbos_system'
```

The application materializes the airline fixture into the configured
`tau2_airline` database before starting the experiment.

The DBOS system database must exist before the experiment starts:

```bash
createdb \
  -h 127.0.0.1 \
  -p 5432 \
  -U '<postgres-user>' \
  dbos_system
```

Skip this command if the database already exists.

### Run the Experiments

Run the **Serializable Long Transaction Baseline**:

```bash
PYTHONPATH=src:external/tau2-bench/src \
  uv run python -m premise_bench.task7_dbos_cc
```

Run the **No Workflow-Level CC Baseline**:

```bash
PYTHONPATH=src:external/tau2-bench/src \
  uv run python -m premise_bench.task7_isos
```

Each experiment uses the airline database and runs concurrent
reservation operations. The CC baseline places each candidate
workflow's operations within one serializable transaction.

### Experiment Configuration

The main workload parameters are defined near the bottom of
`src/premise_bench/task7_dbos_cc.py`:

```python
N = 6
INTERFERENCE_CONCURRENCY = 4
INTERFERENCE_REASONING_DELAY = 10
```

- `N`: Maximum number of concurrent candidate workflows.
- `INTERFERENCE_CONCURRENCY`: Number of background interference workers.
- `INTERFERENCE_REASONING_DELAY`: Simulated reasoning delay for
  interference transactions, in seconds.

The number of candidates is controlled by:

```python
candidates = load_update_candidates(5)
```

Change `5` to the desired number of candidate users.

### Experiment Output

The experiment reports:

- Number of successful and failed workflows.
- Workflow IDs and candidate reservation IDs.
- Database serialization failures.
- Background interference statistics.

The database is reset to the airline fixture before each experiment run.
