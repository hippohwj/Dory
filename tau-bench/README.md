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
uv add dbos pyodbc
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

## Running Task 8

Task 8 runs many customers' requests at once. Each customer asks the
agent to book the same flight as an earlier trip (ORD→PHL on HAT271) on
a new date, for two passengers if both fit the $500 budget. The
agent is a program of the OpenAI Agents SDK
(`src/premise_bench/task8_openai_agents.py`): a request makes four
database tool calls (`get_user_details`, `get_reservation_details`,
`search_direct_flight`, `book_reservation`) and five model calls
(`lookup_user`, `pick_history`, `search_params`, `confirm_booking`,
`final_response`). The same agent runs under these methods
(`--variant`):

| method | how a request runs |
|---|---|
| `plain` | the SDK alone; each tool call is a SERIALIZABLE transaction of its own |
| `long-ssi` | the whole request is one SERIALIZABLE transaction, run again after a serialization failure |
| `long-cache` | `long-ssi` with a cache in front of the model: a request seen before is answered at once |
| `dory` | on Dory (`../dory-openai-agents`); every model call reads the tools' whole results |
| `dory-c2a` | `dory` with predicate pushdown: the model reads the fare and whether the seats suffice |
| `dory-c2` | `dory` with predicate pushdown and opaque variable binding: the model reads conditions, and the fare is filled in when the booking commits. The report's Dory |

`TASK8_OBSERVING=c2` gives `plain` and `long-ssi` the tools of `dory-c2`.

`src/premise_bench/task8_common.py` holds what the methods share
(fixtures, manifests, tools, the model, the checks), and
`src/premise_bench/task8_compare.py` runs them side by side
(`task8_openai_agents_compare` with the fake model as its default). Their
module docstrings describe every option. The versions on DBOS, which this
program replaced, are in the history up to b766982.

`results/` holds only what the final report (`../final-report`) uses: the
recorded calls of the LLM replay (`eval-calibration-gpt-4o`) and the real
models' call latencies behind its Figure 7 (b) (`task8-real-w30-h0.9*`);
and the paper's correctness experiment (`task8-correctness-w16-d1`, with a
README of its own).
The result sets of the experiments before it that this file names
(`results/task8-*`, `results/hybrid-ol-*`), their run scripts
(`results/*-run.sh`) and their figures (`plots/task8/figures/`) are in the
repository's history: `git checkout d7698f7 -- tau-bench/results/<name>`
brings one back.

### Prerequisites

Those of Task 7, and:

- PostgreSQL 16 or later.
- A role that can create databases: Task 8 creates its business
  database and its fixture template.
- At least 116 usable connections (`max_connections` minus
  `superuser_reserved_connections`): two pools of 53 for up to 48
  workers, plus 10.
- This repository's Dory. From `tau-bench/`, after `uv sync` (which
  removes them again):

```bash
uv pip install -e ../dory-core -e ../dory-openai-agents -e ../toolspec
```

### Configure

The server is the one the `TAU2_POSTGRES_*` variables name, as for
Task 7. Task 8 picks its own databases, so `TAU2_POSTGRES_DATABASE` is
not used:

```bash
export TAU2_DB_BACKEND=postgres
export TAU2_POSTGRES_ODBC_DRIVER='PostgreSQL Unicode'
export TAU2_POSTGRES_HOST=127.0.0.1
export TAU2_POSTGRES_PORT=5432
export TAU2_POSTGRES_USER='<postgres-user>'
export TAU2_POSTGRES_PASSWORD='<postgres-password>'
export TAU2_POSTGRES_MAINTENANCE_DATABASE=postgres

export TASK8_DATABASE=tau2_task8   # the default; its template is tau2_task8_template
export PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec
```

### Check the Environment and Build the Fixtures

```bash
uv run python -m premise_bench.task8_common check-env
uv run python -m premise_bench.task8_common build-template
```

`check-env` prints each check (the ODBC driver, the
server's version, the role, the connections) and fails if one fails.
`build-template` loads db.json, adds Task 8's flight dates, customers and
physical design, and keeps the result as the template that every run
copies. It keeps a template of the current fixture version; `--force`
rebuilds it.

### Run a Comparison

Run one of the predefined matrices (`pilot`, `primary`, `zipf`,
`concurrency`, `sensitivity`; the b_oltp stages are below):

```bash
uv run python -m premise_bench.task8_compare run --stage pilot \
  --output results/task8-pilot
```

or a matrix of your own:

```bash
uv run python -m premise_bench.task8_compare run \
  --workers 10,40 --policies private,hotspot:0.9 \
  --reasoning-seconds 1 --seeds 0,1 \
  --output results/task8-example
```

- `--workers`: concurrent workers (at most 48), each running
  `--requests-per-worker` requests (4 by default, or the stage's) in sequence; at most 160
  requests in all.
- `--policies`: which date each request books on. `private`: a date of
  its own; `hotspot:h`: one hot date with probability h, otherwise one of
  64 shared dates; `zipf:theta`: the 64 shared dates by a Zipf law.
- `--reasoning-seconds`: d, the time one reasoning call takes.
- `--seeds`: one manifest per seed and configuration, which every method
  runs.
- `--methods`: a subset of the methods above.
- `--resume`: keep the runs already complete in `--output` and run the
  rest.

Each method runs in a process of its own, on a business database reset
from the template. `summarize DIR... --output OUT` aggregates the runs of
one or more output directories again.

### Choose the Model

`--llm` picks what answers the reasoning calls:

| `--llm` | what answers | what it needs |
|---|---|---|
| `scripted` (default) | the scripted answer, after d seconds, in the process; every result so far | nothing |
| `fake` | `dory.FakeLLMServer` in the method's process, over the OpenAI chat completions API with Task 8's prompts; it answers the scripted answers | the `openai` package (litellm brings it) |
| `real` | any OpenAI-compatible model, with the same prompts | `--llm-model`, `--llm-base-url` (unless the API is api.openai.com), the key in `TASK8_LLM_API_KEY` or `OPENAI_API_KEY` |

Every answer except `final_response`'s must agree with the scripted one
(a decision not to book may give its reason in its own words); otherwise
the request ends as `agent_error` before it books anything. With `fake`
and `real`, d is the least time a call takes; with `real`,
`--reasoning-seconds` defaults to 0.

Keep the API key in the environment only, never in code or in a
committed file. A run records the model's name and settings, but not the
base URL or the key.

```bash
export TASK8_LLM_API_KEY='<api-key>'
uv run python -m premise_bench.task8_compare run --llm real \
  --llm-model gpt-4o-mini \
  --llm-base-url 'https://<resource>.openai.azure.com/openai/v1/' \
  --workers 2 --requests-per-worker 1 --policies private --seeds 0 \
  --output results/task8-real-example
```

For Azure OpenAI the base URL is the resource's `/openai/v1/` endpoint
and the model is the deployment's name. The other settings come from the
environment:

| variable | default | meaning |
|---|---|---|
| `TASK8_LLM_TEMPERATURE` | `0` | `none` leaves it out of the request, for models that take only their default |
| `TASK8_LLM_JSON_MODE` | `1` | `response_format` json_object; `0` leaves it out |
| `TASK8_LLM_EXTRA_BODY` | `{}` | a JSON object merged into each request (`max_tokens`, ...) |
| `TASK8_LLM_TIMEOUT` | `120` | seconds per HTTP request |
| `TASK8_LLM_MAX_RETRIES` | `3` | retries after a connection error, 429 or 5xx, within the request's deadline |

A real model's calls cost money. A request makes 5 calls, and more when
long-ssi runs it again or Dory repairs it, so a run makes at least 5 ×
workers × requests per worker calls for each method, seed and
configuration, plus retries.

Before a sweep, check the model on a few requests, with every booking
rolled back:

```bash
TASK8_LLM=real TASK8_LLM_MODEL=gpt-4o-mini \
  TASK8_LLM_BASE_URL='https://<resource>.openai.azure.com/openai/v1/' \
  uv run python -m premise_bench.task8_common model-check --requests 2 --views full
```

It makes at most 4 calls per request and view, plus retries
(`TASK8_LLM_MAX_RETRIES=0` for none; `--views full,facts` and 4 requests
by default: up to 32 calls), prints one line per request (its
outcome, time, calls, tokens and retries) and fails unless every request
booked as Task 8 expects. `TASK8_LLM=fake` runs the same check without a
real model.

### Run with Concurrent OLTP (b_oltp)

`--b-oltp-ratio` and `--b-oltp-think` run short airline transactions
beside the agents, on the same database
(`src/premise_bench/task8_b_oltp.py`, on the framework
`src/premise_bench/b_oltp.py`): ratio × workers threads, closed loop like
TPC-C's terminals, each waiting an exponential think time (its mean is
the think time, in seconds) before every transaction. A transaction runs
on the HAT271 row of a request drawn from the manifest, so b_oltp follows
the policy's skew:

| kind | share | what it changes on that row |
|---|---|---|
| `seat_hold` | 34% | holds or releases 2 economy seats (each row holds 0 to 20) |
| `price_change` | 33% | moves the economy price one step on 0.9, 1.0, 1.1, 1.2, 1.35 × $174 |
| `ops_retime` | 33% | sets the two estimated times, which the agents do not read |

Every transaction is SERIALIZABLE; a row has one b_oltp transaction at a
time (a lock per row in the method's process), and a serialization
failure is retried up to 3 times. Each ratio is a configuration of its
own; ratio 0 is the run without b_oltp, with the keys, records and
validity rule of the existing experiment.

```bash
uv run python -m premise_bench.task8_compare run --stage b_oltp-private \
  --output results/task8-b-oltp-private
```

| stage | fixed | swept |
|---|---|---|
| `b_oltp-smoke` | 8 workers, private, ratio 1, think 15 s | one point |
| `b_oltp-private` | private, think 15 s | workers 1, 4, 8, 16; ratio 0 and 1 |
| `b_oltp-hotspot` | hotspot:0.9, think 15 s | workers 1, 4, 8, 16; ratio 0 and 1 |
| `b_oltp-skew` | 16 workers, think 15 s | hotspot:0, 0.25, 0.5, 0.75, 0.9; ratio 0 and 1 |

The b_oltp stages run 3 requests per worker and d = 5 s, as the v5
results did, and a 300 s deadline: a request that keeps failing ends as
timed out instead of holding its worker (`--requests-per-worker` and
`--deadline` override them). The think time is 15 s, TPC-C Payment's keying time (3 s)
and mean think time (12 s) as one exponential wait. The hottest row's λd
(λ: b_oltp's writes per second on a request's row; d: one reasoning
call's time) is then about 0.11 on private at every worker count and
grows with the workers on hotspot:0.9, to about 4.8 at 16. A matrix of your own works the same way:

```bash
uv run python -m premise_bench.task8_compare run \
  --workers 8 --policies private --reasoning-seconds 5 --requests-per-worker 3 \
  --deadline 300 --b-oltp-ratio 0,1 --b-oltp-think 15 \
  --output results/task8-b-oltp-example
```

The server needs the threads' connections on top of the 116. A run with
b_oltp also writes `runs/<method>-<run ID>.b_oltp_events.jsonl.gz` (one
line per transaction); its config, run and request lines record the
settings (`b_oltp`), each run line b_oltp's summary (`b_oltp_summary`:
throughput, latency, lock waits, failures, the hottest row's λd) and
`b_oltp_check` (the seats each row holds add up, every price is on its
ladder, nothing else in `flight_dates` changed), and the records carry
`search_price` for the consistency check. A timed-out request does not
make a run with b_oltp invalid; a b_oltp problem does. The summary adds
r, think, the requests, how many booked and did not (rejected, agent
errors, failed, timed out), the booked share (booked ÷ requests) and
timed-out columns and a b_oltp table (stale fares, b_oltp tpm, latency,
lock waits, the hottest row's λd).

### Run the Hybrid Open Loop (hybrid-ol)

hybrid-ol is the hybrid above (the agents with the OLTP transactions
beside them) with the agents' requests open loop: they are sent at a
fixed rate, a fixed number per unit of time, whether the ones before them
have ended or not. The OLTP transactions beside them are closed loop, as
in the hybrid, or open loop too. It is a family of its own, in new files
(`src/premise_bench/task8_hybrid_ol.py`, `task8_hybrid_ol_compare.py`;
its methods are the final report's, `task8_eval_method.py`); the closed-loop hybrid, its stages and its
results are not changed.

- **Requests.** The manifest is Task 8's (workers × requests per worker
  requests, up to the fixtures' 160; no worker runs them). They arrive
  at a fixed rate, `--arrival-rate` requests a second: one every
  1 ÷ rate seconds, the first when the run starts, in the order (task,
  worker). Each starts at its arrival whatever else is running, as long
  as fewer than 48 (the pools' size) are in flight; past that it waits
  its turn in arrival order. A request's deadline and its latency count
  from its arrival, the wait included.
- **OLTP transactions, closed loop** (`--oltp-loop closed`). The
  hybrid's own runner, unchanged: `--oltp-streams` threads that each
  think (`--oltp-think` seconds on average), run one transaction and
  think again, so a transaction that waits for an agent's lock holds its
  thread back and the throughput falls.
- **OLTP transactions, open loop** (`--oltp-loop open`, the default
  without a stage). `--oltp-streams` arrival streams that send in turn,
  each one transaction every `--oltp-think` seconds: a fixed
  streams ÷ think transactions a second (16 streams and 15 s: 64 a
  minute, one every 0.9375 s). Stream i's k-th transaction is the one
  b_oltp's thread i runs k-th with the same seed, and it arrives at the
  same time under every method. A row runs its transactions one at a
  time in the order they arrived, each row on a connection of its own;
  when the last request ends, a running transaction completes and what
  is still queued is recorded as `unfinished`. Latency counts from the
  planned arrival, the wait in the row's queue included.
- **No OLTP.** `--oltp-streams 0` runs the requests alone.

`--arrival-rate` and `--oltp-streams` are lists, so one invocation runs
a grid of points, and `--resume` adds points to a directory.

#### Whether a run keeps up

A method's throughput or latency alone says little here: a method that
completes no request leaves the OLTP transactions undisturbed. So each
run is judged first. Of the requests that arrive after the warm-up
(`--warmup`, 40 s), a run **passes** when

| measure | limit |
|---|---|
| completion: the share that ends booked or rejected (not timed out, not failed) | at least 99% (`--pass-completion`) |
| growth of the backlog (requests arrived and not ended, sampled every 5 s until the last arrival; the slope of a line through the samples) | at most 5% of the arrival rate (`--pass-backlog-growth`) |

Example: at 0.4 requests a second, 144 requests arrive after the
warm-up and 143 complete (99.3%); the backlog stays near 8 with a slope
of 0.002 a second against a limit of 0.02: pass.

The methods are then compared by where they pass: at each arrival rate
the most OLTP transactions done a minute among the passing points, and
at each OLTP thread count the largest passing rate. A method that
passes nowhere has no feasible point in the tested range, which is not
a throughput of 0. `summarize --warmup`, `--pass-completion` and
`--pass-backlog-growth` judge recorded runs again with other limits.

Each run also records the conflict exposure E: the committed OLTP
writes a second on a request's row times the time a request takes
without conflicts (4 d), so how many times its row changes while it
runs.

#### Stages

| stage | requests | arrival rate | OLTP | methods |
|---|---|---|---|---|
| `hybrid-ol-smoke` | 8 × 3, private | 0.4 /s | open loop, 8 streams, 15 s each (32 a minute) | all four |
| `hybrid-ol-skew` | 16 × 3, hotspot:0 to 1 | 0.8 /s | open loop, 16 streams, 15 s each (64 a minute) | all four |
| `hybrid-ol-cal-oltp` | 16 × 10, hotspot:0 | none: the OLTP transactions alone | closed loop, think 5 s; 1, 2, 4, 8, 12, 16, 24, 36, 48 threads, 300 s each | none |
| `hybrid-ol-cal-agents` | 16 × 10, hotspot:0 | 0.1, 0.2, 0.3, 0.4, 0.5 /s | none | plain, long-ssi |
| `hybrid-ol-pilot` | 16 × 10, hotspot:0 | 0.1, 0.2, 0.4 /s | closed loop, think 5 s; 4, 12, 36 threads | plain, long-ssi |
| `hybrid-ol-grid` | 16 × 10, hotspot:0 | 0.1, 0.2, 0.3, 0.4, 0.5 /s | closed loop, think 5 s; 4, 8, 12, 16, 24, 36, 48 threads | plain, long-ssi |
| `hybrid-ol-timeline` | 16 × 10, hotspot:0 | 0.5 /s, from 60 s after the release | closed loop, think 0.25 s; 4 threads | plain, long-ssi |
| `hybrid-ol-cross` | 4 × 5, hotspot:0.8 | 4 a minute | open loop, 500, 700 and 900 a second, for 5 minutes | plain, long-ssi |

All stages have d = 5 s (a request takes 20 s without conflicts), seed 0
and a 300 s deadline (`hybrid-ol-cross` 100 s). The capacity stages and the stage over time run
the methods without Dory: plain (no transaction around a request) and
long-ssi (one long transaction, which is lock-based on SQL Server and
optimistic on its memory-optimized tables). plain has not been run on
SQL Server, so there these stages run with `--methods long-ssi`; the
Dory methods are still there for `--methods`. In the capacity stages (`hybrid-ol-cal-oltp` to
`hybrid-ol-grid`) T threads
with a think time of 5 s offer about 12 T transactions a minute, and
160 requests at 0.5 a second arrive over 318 s, so a rate above 0.5
leaves little to judge. The pilot's nine points are among the grid's,
so a grid run with `--resume` in the pilot's directory keeps them.

```bash
# The OLTP transactions alone: what each thread count does a minute, and E.
uv run python -m premise_bench.task8_hybrid_ol_compare oltp --stage hybrid-ol-cal-oltp \
  --output results/hybrid-ol-capacity
# The requests alone, then the grid; each adds its runs to the directory.
uv run python -m premise_bench.task8_hybrid_ol_compare run --stage hybrid-ol-cal-agents \
  --output results/hybrid-ol-capacity
uv run python -m premise_bench.task8_hybrid_ol_compare run --stage hybrid-ol-grid --resume \
  --output results/hybrid-ol-capacity
# More points where the methods part, added to the same grid.
uv run python -m premise_bench.task8_hybrid_ol_compare run --stage hybrid-ol-grid --resume \
  --arrival-rate 0.35,0.45 --oltp-streams 20,28 --output results/hybrid-ol-capacity
```

The `oltp` command writes `oltp_alone.jsonl` and `oltp_alone.md`; with
them in a summarized directory the summary also shows each run's OLTP
throughput as a share of the one alone, and the largest passing rate at
which that share stays at 95%. A directory keeps one request count,
model, OLTP loop, think time and mix; rates and thread counts may differ
between invocations.

#### The OLTP transactions over time

`--arrival-start S` lets the requests enter S seconds after the release:
the OLTP transactions begin at the release and run alone until then, and
the warm-up counts from the first arrival. The stage
`hybrid-ol-timeline` uses it to show what the requests do to the OLTP
transactions beside them, in the form of a throughput-collapse figure.
Its OLTP transactions are open loop as its requests are: 4 streams that
each send one every 0.25 s (16 a second, whatever the database does) run
for a minute, then the 160 requests arrive at 0.5 a second.

```bash
# The OLTP transactions alone for 380 s (as long as the requests take to arrive), then plain and long-ssi.
uv run python -m premise_bench.task8_hybrid_ol_compare oltp --stage hybrid-ol-timeline \
  --output results/hybrid-ol-timeline-pg
uv run python -m premise_bench.task8_hybrid_ol_compare run --stage hybrid-ol-timeline \
  --output results/hybrid-ol-timeline-pg
# On SQL Server (with the seat rows read under update locks, and on memory-optimized tables): the same two
# commands with --methods long-ssi on the second, into results/hybrid-ol-timeline-mssql-2pl-ulock and
# results/hybrid-ol-timeline-mssql-occ.
python plots/task8/plot_task8_hybrid_ol_timeline.py   # needs numpy and matplotlib
```

Every run with OLTP transactions writes `timeline.csv`: a row per run
and 5 s step from the release to the last request's end, with the OLTP
transactions done and failed in the step, the requests that arrived,
ended and completed in it, and the requests in progress at its end; an
OLTP-alone run has rows too, as method `oltp-alone`. The summary's OLTP
table shows the transactions a minute before the requests entered and
with them. Such runs are no points of the feasible-range grids.

`results/hybrid-ol-timeline-run.sh pg|2pl|occ` runs the two commands
for one of the three result sets in the repository (scripted model, one
run a line; each set without `model_calls.jsonl` and `runs/`).

The plot script reads the directories
`results/hybrid-ol-timeline-pg`,
`results/hybrid-ol-timeline-mssql-2pl-ulock` (SQL Server with the
seat rows read under update locks) and
`results/hybrid-ol-timeline-mssql-occ` (SQL Server's memory-optimized
tables) and draws one figure with four lines: Plain and Long-SSI on
PostgreSQL, Long-2PL and Long-OCC (the long transaction on the two
kinds of SQL Server tables). It shows the OLTP throughput in steps of
20 s as a percentage of the same step of the run alone on the same
database (the transactions arrive at the same times in both), with the
level without interference and a mark where the agents enter. A step
counts the transactions that ended in it, so one that waits behind an
agent's lock is missing from the step it arrived in and counted in the
step it ran in.

#### The OLTP transactions alone at a rising rate

The stage `hybrid-ol-oltp-rate` has no request: the OLTP transactions
alone, open loop, in one run whose arrival rate rises a level every
10 s, from 150 to 3600 transactions a second in steps of 150 (a ramp),
to see where the throughput they complete stops following the rate and
whether it falls. Its manifest is the capacity stages' at
`hotspot:0.8`, so four of five transactions want one row, and a row
runs its transactions one at a time. What is still queued at a level's
end goes on into the next level.

The run measures an upper limit of the setup it runs in, not the
database's best. Its commits do not wait for the log's flush
(`--oltp-durability relaxed`, the stage's setting: after the run
database's reset, PostgreSQL's `synchronous_commit = off` or SQL
Server's `DELAYED_DURABILITY = FORCED` is set on that database alone),
so the disk's flush rate plays no part; and the result set's run script
limits the database server's container to one processor, the client
beside it on the others.

```bash
DB_CONTAINER=<the database server's container> results/hybrid-ol-oltp-rate-run.sh pg    # or 2pl, occ: one set at a time
python plots/task8/plot_task8_hybrid_ol_oltp_rate.py   # needs numpy and matplotlib
```

`--oltp-ramp R[,R...]` and `--ramp-seconds S` give other levels; a
ramp takes the place of `--oltp-think`, and the run lasts to the last
level's end. `oltp_alone.md` has the run level by level: the
transactions that arrived in a level and those that were done in it
(a transaction that waited counts in the level it ran in, however long
it waited), a second, on all rows and on the row with the most
arrivals.

The plot script draws a line for each database whose result set exists
(`results/hybrid-ol-oltp-rate-pg`, `-mssql-2pl-ulock`, `-mssql-occ`):
the transactions done in a level a second against the arrival rate,
with each line's name and the number of its highest point.
Without agents the methods are the databases: plain and long-ssi run
the same OLTP transactions on PostgreSQL, so they are one line there.

#### The requests alone at a rising rate

The stage `hybrid-ol-agents-rate` is that stage's counterpart for the
agents' requests: the requests alone, no OLTP transaction beside them,
open loop, in one run a method whose arrival rate rises a level every
80 s, from 0.05 to 0.4 requests a second in steps of 0.05 (3 to 24 a
minute), to see where the requests a method completes stop following
the rate. Its manifest is 16 × 9 requests at `hotspot:0.8`, so four of
five requests want one date. A request takes 20 s without conflicts
(d 5 s), so a level is four of those; the ramp sends 4, 8, ..., 32
requests a level, 144, and the fixtures hold 160, which is what keeps
the rates this low. The settings of the run are the OLTP stage's:
commits that do not wait for the log's flush (`--durability relaxed`,
the stage's setting) and, through the result set's run script, the
database server's container limited to one processor.

```bash
DB_CONTAINER=<the database server's container> results/hybrid-ol-agents-rate-run.sh pg    # or 2pl, occ
python plots/task8/plot_task8_hybrid_ol_agents_rate.py   # needs numpy and matplotlib
```

`--arrival-ramp R[,R...]` and `--ramp-seconds S` give other levels, in
place of `--arrival-rate`: one request every 1 ÷ R seconds from a
level's begin, and the ramp must send as many requests as the manifest
has. A run on a ramp has the ramp's average as its rate and is not
judged for keeping up; `summary.md` has it level by level: the requests
that arrived in a level, and those that completed (booked or rejected),
timed out or failed in it (a request counts in the level it ended in),
those still running at its end, and the same on the date most requests
want. A request that is still running when the ramp ends runs on to its
end or its deadline, and is in no level.

The plot script draws a line for each method whose run exists: Plain
and Long-SSI from `results/hybrid-ol-agents-rate-pg`, Long-2PL from
`-mssql-2pl-ulock` and Long-OCC from `-mssql-occ` (the long transaction
on SQL Server, `--methods long-ssi`): the requests completed in a level
a minute against the arrival rate, with each line's name and the number
of its highest point.

#### The hybrid at fixed rates

The stage `hybrid-ol-cross` is the hybrid itself in the two rate stages'
setting (`hotspot:0.8`, commits that do not wait for the log's flush;
the run script gives the database server all the machine's processors,
`CPUS=1` one as in the rate stages, and a set run with another number
than one has `cpu<N>` in its name): the requests and the OLTP
transactions both open loop, each at a fixed arrival rate. A run is one
point (requests a minute, OLTP transactions a second) of a cross of
five:

| point | requests | OLTP transactions |
|---|---|---|
| A1 | 4 a minute | 500 a second |
| A2 (the centre) | 4 a minute | 700 a second |
| A3 | 4 a minute | 900 a second |
| T1 | 2 a minute | 700 a second |
| T3 | 6 a minute | 700 a second |

A run takes 5 minutes of arrivals, all of them measured (`--warmup 0
--measure 300`, the stage's settings: no warm-up), and then nothing more
arrives, no OLTP transaction either (`--oltp-seconds 300`: the OLTP
transactions arrive for the 5 minutes also when the last request ends
before them), while the requests still under way end, at most the stage's
100 s deadline after their arrival. The requests a minute are workers × 5 over those 5
minutes (2, 4 and 6 workers at 2, 4 and 6 a minute: 10, 20 and 30
requests); the OLTP transactions are 50, 70 and 90 streams that each
send one every 0.1 s. Four of five OLTP transactions change the row most
requests want, since they are drawn on the rows the requests name.

What a point gives is the pair measured in those 5 minutes: the
requests completed a minute (booked or rejected; a request that times
out is not completed) and the OLTP transactions done a second (run to
their end: committed, or a hold that found no seats). A request takes
20 s at least and the first arrives at the run's begin, so the ones that
arrive in the last 20 s end after the measured time: at most 10, 19 and
28 of the 10, 20 and 30 requests complete in it (2.0, 3.8 and 5.6 a
minute). A run line's
`measured` has them, with what became of the requests that arrived in
the measured time (the shares that completed and that timed out, their
latency: mean, P95, P99), the OLTP transactions' latency from their
planned arrival, both backlogs at its begin and end, and how long the
requests' own database transactions were open: every transaction on the
business database that is not an OLTP transaction, from its begin to its
commit or rollback. The OLTP transactions have two latencies there:
`latency_ms` of the ones that arrived in the measured time, whenever
they ended (one left unfinished counts the time it had waited), and
`done_latency_ms` of the ones done in it. Compare runs by what was done
in the measured time, so with `done_per_second` and `done_latency_ms`:
only there does every run have both loads. A run goes on until its last
request ends, and what its OLTP transactions do after the 5 minutes
depends on that: with requests that retry until they time out the
queued transactions run for up to 100 s more, with requests that ended
at once they are left unfinished. At a point where fewer transactions
are done than arrive the backlog grows for as long as the run lasts, so
neither latency is a steady value there; read the transactions done a
second. `python -m premise_bench.task8_hybrid_ol_compare remeasure
DIRECTORY...` writes the `measured` of a set's run lines again from the
run's records in `runs/`, for sets run before a field of it existed.

```bash
DB_CONTAINER=<the database server's container> results/hybrid-ol-cross-run.sh pg A2    # or 2pl, occ; A1, A3, T1, T3
python plots/task8/plot_task8_hybrid_ol_cross.py   # needs numpy and matplotlib
```

The run script runs one point in one of the three databases into
`results/hybrid-ol-cross-r<REP>-<set>` (`REP` is the repetition's
number, 1 by default; a set's directory takes its points one after the
other), and also what each load does alone at the cross's rates: the
points `agents-2`, `agents-4` and `agents-6` (the requests alone) and
`oltp` (the OLTP transactions alone, 300 s a rate). The lines are Plain
and Long-SSI on PostgreSQL (the methods plain and long-ssi: no
transaction around the request, and one long transaction) and the long
transaction on SQL Server: Long-2PL with the seat rows read under update
locks, Long-OCC on memory-optimized tables (`--methods long-ssi`). The
plot script writes a row a run
(`plots/task8/figures/task8-hybrid-ol-cross.csv`) and draws the five
points as asked for (Figure 0), the requests completed against
the OLTP rate (Figure 1, the A-line), the OLTP transactions done against
the requests' rate (Figure 2, the T-line), and the points by what was
measured, a panel a line (Figure 3) and all lines in one (Figure 4),
and the LLM calls per succeeded task at the A-line's and the T-line's
points (Figure 5: the model calls of the requests that ended in the
measured time, timed-out ones included, over those of them booked).

`HOTSPOT=0.5` before the run script runs a point with that share of the
requests, and so of the transactions, on the one date in place of the
stage's 0.8, into `results/hybrid-ol-cross-h0.5-r<REP>-<set>`; the plot
script draws such a share's sets with `--hotspot 0.5`, as figures of
their own (`task8-hybrid-ol-cross-h0.5-*`). `AGENTS=1` runs A1, A2 and A3
with that many requests a minute in place of 4 (the set's name then has
`a1` before `r<REP>`; the plot script does not draw those).
`MIX=seat_hold:49.995,price_change:0.01,ops_retime:49.995` runs the OLTP
transactions with those weights of their kinds in place of the default
34, 33 and 33 (the runner's `--oltp-mix`: numbers that add up to 100, a
kind not named gets 0; the open loop takes decimals, for a kind rarer
than one transaction in a hundred); the set's name then has `m` and the
three weights before the rest
(`results/hybrid-ol-cross-m49.995-0.01-49.995-r<REP>-<set>`); the plot
script draws such a mix's sets with `--mix 49.995-0.01-49.995`
(`task8-hybrid-ol-cross-m49.995-0.01-49.995-*`; sets that hold the A-line
only give Figures 1, 3 and 4). `OLTP=1500` runs a point with that many
OLTP transactions a second in place of its own (`o1500` before
`r<REP>`): a multiple of 10, a rate below 10 (`OLTP=0.1`, one transaction
every 10 s, sent by one stream), or 0 for no OLTP transaction at all;
and `MODEL_SECONDS=3` runs with model calls that take 3 s in
place of the stage's 5, so that a request takes 12 s without conflicts
(`d3` after the mix); the plot script draws such sets with
`--model-seconds 3` (with `--mix 50-0-50`:
`task8-hybrid-ol-cross-m50-0-50-d3-*`), A2 also from the sweep's set at
700 a second below (`...-d3-o700-r<REP>-<set>`, the same point); of a
line's runs at a point it keeps one with procedures, else the one on the
most processors (the table's `oltp_procedures` and `cpus` columns).
`PROCEDURES=1` (the set `occ` only, with a `MIX` of `seat_hold` and
`ops_retime`) runs the OLTP transactions as natively compiled
procedures, SQL Server's interface for short transactions on
memory-optimized tables: each transaction is one call of its procedure
on a cursor the row's connection keeps, in autocommit, doing what the
hybrid's statements do (the runner's `--oltp-procedures`; the `oltp`
command takes it too). The set's name has `proc` before the processors
(`results/hybrid-ol-cross-m50-0-50-d3-proc-cpu8-o1200-r1-mssql-occ`).
In the sweep's plot script below such a set takes the place of its
line's other runs at that rate (the table's `oltp_procedures` column).
`plots/task8/plot_task8_hybrid_ol_oltp_sweep.py` draws a sweep of the
OLTP rate at 4 requests a minute, the sets
`results/hybrid-ol-cross-m50-0-50-d3-o<RATE>-r<REP>-<set>` by default
(`--mix`, `--model-seconds`), at OLTP rates up to 1200 a second: the
requests completed a minute, the OLTP transactions done a second, the
latency of the ones done in the measured time (mean and P95) and the LLM
calls per succeeded task (the model calls of the requests that ended in
the measured time over those of them booked), each against the OLTP
rate, and a table with a row a run
(`task8-hybrid-ol-oltp-sweep-m50-0-50-d3*`); a point where more than 5%
fewer transactions are done than arrive is marked in the table and left
out of the latency figures, and one where no task succeeded is left out
of the LLM calls' figure. A set run on more
processors (`cpu<N>` in its name) gives points of its line like any
other (the table's `cpus` column says how many); a set with `proc` in
its name takes the place of its line's other runs at that rate.

The OLTP transactions alone at the settings of the sweep and the cross
with no price change, at eight processors, are their baseline: the
`oltp` command at 100, 200, 400, 500, 600, 700, 800, 900, 1000 and 1200
transactions a second, 300 s each, with the database server on all
eight of the machine's processors, on the three databases
(`results/hybrid-ol-cross-m50-0-50-d3-cpu8-oltp-pg`,
`...-d3-cpu8-oltp-mssql-2pl-ulock` and, with the procedures,
`...-d3-proc-cpu8-oltp-mssql-occ`):

```bash
uv run python -m premise_bench.task8_hybrid_ol_compare oltp --stage hybrid-ol-cross \
  --oltp-streams 10,20,40,50,60,70,80,90,100,120 --oltp-mix seat_hold:50,ops_retime:50 \
  --reasoning-seconds 3 --oltp-durability relaxed --seconds 300 \
  --output results/hybrid-ol-cross-m50-0-50-d3-cpu8-oltp-pg
# on SQL Server: with TASK8_MSSQL_UPDATE_LOCKS=1 into ...-d3-cpu8-oltp-mssql-2pl-ulock, and with
# TASK8_MSSQL_TABLES=memory and --oltp-procedures into ...-d3-proc-cpu8-oltp-mssql-occ
```

There is no request, so `--reasoning-seconds 3` sets only the request
time of the exposure (4 d, 12 s) and the key's `d3`. `oltp_alone.md`
has a row a rate (done a minute, the mean and P95 latency, the row
wait, the exposure) and `timeline.csv` each run in 5 s steps. All three
databases do every transaction that arrives, up to 1200 a second (at
1200 PostgreSQL's client sent 99.9% of the arrivals in the 300 s).

#### Other rates

The first two stages keep the settings of the hybrid's closed-loop
stages and a rate of workers ÷ 20 s. The rate is a setting like any
other; a real model, which takes about 7 s a request, gets its own:

```bash
uv run python -m premise_bench.task8_hybrid_ol_compare run --stage hybrid-ol-skew \
  --arrival-rate 0.4,0.8,1.6 --policies hotspot:0.9 --output results/hybrid-ol-rates
uv run python -m premise_bench.task8_hybrid_ol_compare run \
  --workers 16 --policies hotspot:1 --llm real --reasoning-seconds 0 --deadline 100 \
  --arrival-rate 2.3 --output results/hybrid-ol-real-example
```

The output directory is the one described below; the family's result
sets are named `results/hybrid-ol-*`. Keys add the rate, the
OLTP threads and the think time (`w16-h0-d5-a0.4-c12-k5`; `c` closed
loop, `t` open loop, `-t0` without OLTP, `-e60` after the rate when the
requests enter 60 s after the release); a run line adds `hybrid_ol`
(rate, the first arrival, streams, think, the OLTP loop, the warm-up,
the most requests in flight, how many waited for a turn, the last
arrival), `feasibility` (completion, the backlog, pass), `exposure`,
`oltp_phases` (the OLTP transactions before the first arrival and from
the first to the last), and `oltp_closed` (the
average and P95 latency) or `oltp_open` (transactions offered,
unfinished, the average and P95 latency over every arrival, the queues);
a request line adds `arrival`; the events file holds every OLTP
transaction, with the open loop the unfinished ones too. A run that
does not keep up is still a valid run. The summary has the requests'
table (average and P95 latency over every request, completion, the
backlog's growth, pass), the OLTP table, the grid of rates by OLTP
threads (the methods that pass at each point, then each method's own)
and each method's feasible range. The server needs, on top
of the 116 connections, one per OLTP thread (closed loop) or per
requested row (open loop). On SQL Server's memory-optimized tables only
`long-ssi` runs with the OLTP transactions beside it (closed or open
loop): a Dory request whose booking is rejected after a price change
fails there, since Dory has no savepoint to undo the step with.

### Run on SQL Server

Task 8 also runs with SQL Server in place of PostgreSQL: `long-ssi`,
`long-cache` and the Dory methods (`plain` has not been run there). It
needs SQL Server 2022 or later, Microsoft's ODBC Driver 18 with
`pyodbc`, and a login that may create, back up, restore and drop
databases.

```bash
export TASK8_DATABASE_URL='mssql+pyodbc://<user>:<password>@<host>:<port>/master?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=yes'
export PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec
```

With `TASK8_DATABASE_URL` set, every command above works as it does on
PostgreSQL (`check-env`, `build-template`, the method modules,
`task8_compare`); unset, Task 8 is on PostgreSQL. The `TAU2_POSTGRES_*`
variables are not used then. `src/premise_bench/task8_mssql.py` holds what
differs:

- db.json's tables are created in T-SQL and loaded straight from db.json.
  The template is a backup of the built database, restored before each
  run; a copy stays as the template database for the checks.
- The request deadline is the driver's query timeout, in whole seconds.
- SQL Server's errors are reported under the codes Task 8 already counts:
  a deadlock victim (1205) as 40P01, a lock timeout (1222) as 55P03.
- A run records the server's version and the business database's options.
- `long-ssi` keeps its name, but there it is a long transaction under
  two-phase locking: SQL Server's SERIALIZABLE takes locks.
- b_oltp (`--b-oltp-ratio`, the b_oltp stages) runs the same three
  transactions in T-SQL, SERIALIZABLE, and retries a deadlock victim or a
  conflict on memory-optimized tables as it retries 40001 on PostgreSQL.
  Under locks a b_oltp transaction waits for the agents' transactions on
  its row for as long as they hold their locks (no lock timeout), so its
  throughput and latency there show how long the agents block it.
- Dory's transactions outside V give up a lock wait after 200 ms
  (`outside_v_lock_timeout_ms`; 2 s by default): they hold real locks
  there, and one that waits may be part of a deadlock the server takes
  seconds to notice. After such a timeout, and after a conflict outside V,
  Dory waits before it tries again (`outside_v_lock_backoff_seconds`,
  Dory's default: 0.2 s after a request's first such error, doubling up to
  4 s with each further one).

SQL Server's SERIALIZABLE is lock-based (two-phase locking), so conflicts
between requests are deadlocks and lock waits, also in Dory's transactions
outside V. The runs there use it as it is. The physical design has only the
index the tools need, and nothing keeps the key-range locks of unrelated
requests apart, so `long-ssi` meets false conflicts even at hotspot:0: a
booking first looks its ID up in the empty `booking_audit`, which locks the
gap every other booking inserts into.

Two settings change how SQL Server runs the transactions; each has a
business database of its own:

- `TASK8_MSSQL_UPDATE_LOCKS=1`: the seat rows are read under update locks
  (a view with `UPDLOCK`), so two requests that want one row wait for each
  other instead of deadlocking. `long-ssi` there is the report's Long-2PL.
- `TASK8_MSSQL_TABLES=memory`: memory-optimized tables, SQL Server's
  optimistic protocol. `long-ssi` there is the report's Long-OCC.

### Experiment Output

An output directory holds:

- `config.json`: the matrix, each seed's method order, the server's
  settings and the versions;
- `manifests/`, `runs/` (each method process's records with their
  traces, gzipped) and `logs/`;
- `runs.jsonl`: one line per run (outcome counts, the checks, pools, and
  whether the run is valid);
- `requests.jsonl`: one line per request (attempts, errors, reasoning
  executions, tool times, Dory's counts); `summarize` rebuilds it from
  `runs.jsonl` and `runs/` where it is left out;
- `model_calls.jsonl`: one line per reasoning call (with a model: its
  time, tokens, retries, error and the model version that served it,
  such as `gpt-4o-2024-11-20`);
- `summary.md` and `sweep.csv`: per method and configuration, over the
  seeds.

A run is valid when every request has a record, none failed or timed
out, the business check passes (each booking is valid and the seats add
up), the protected methods (all but `plain`) pass the
consistency check (each booking was made on the seats its search saw),
and pool waits stay under 1% of the requests' latency.

### Tests

The Task 8 tests use a database of their own, `tau2_task8_test`; those
that need PostgreSQL skip without `TAU2_POSTGRES_HOST`. Run each file in
a process of its own:

```bash
for t in tests/test_task8*.py; do
  uv run python -m pytest -q "$t"
done
```

`tests/test_task8_mssql.py` is the SQL Server counterpart: it runs with
`TASK8_DATABASE_URL` set to a SQL Server URL, and is skipped without.
`tests/test_task8_hybrid_ol.py` covers hybrid-ol: most of it needs no
database; the rest runs on PostgreSQL or, with `TASK8_DATABASE_URL`, on
SQL Server, in the database `tau2_task8_hybrid_ol_test`.
