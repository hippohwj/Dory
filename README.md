# Dory

Dory: Think Outside the Transaction: Practical Serializable Transactional Protection for Act-on-Data Agents

Dory runs an agent's whole workflow, its LLM calls and its database work, like one serializable database transaction,
and holds no transaction open while the model thinks. It runs the agent speculatively and records the LLM's responses,
then executes the database work again in one short transaction that takes the recorded responses. If a prompt has
changed by then, it repairs the workflow from that LLM call on and validates again.

## System Requirements
- OS: Linux
- Python ≥ 3.10; 3.12 for the experiments
- Databases:
  - PostgreSQL 16
  - SQL Server 2022, for the 2PL and OCC experiments
- Agent framework: OpenAI Agents SDK (`openai-agents`) 0.24 or 0.25. There is an adapter for LangGraph 1.2 too
- For the experiments: Docker, psqlODBC, Microsoft ODBC Driver 18 for SQL Server, `psql`

## Install Dependencies

Create a virtual environment
```bash
python3 -m venv .venv && . .venv/bin/activate
```

Install Dory and its adapter for the OpenAI Agents SDK
```bash
pip install -e dory-core -e toolspec -e dory-openai-agents
```

Install what the experiments need: the packages, the ODBC drivers and go-tpc with our open-loop patches (built with
Go 1.25, or in Docker without it)
```bash
pip install -r final-report/config/requirements.txt
sudo apt-get install -y unixodbc odbc-postgresql postgresql-client     # and msodbcsql18, from Microsoft's repository
sh agent-tpcc/openai_agents/go-tpc-open/build.sh .venv/bin/go-tpc-open
```

## Use Dory in an Agent

Mark the tools that use the database with `@db_step`, and run the agent with a `DoryRunner` in place of the SDK's
`Runner`. Everything else stays the SDK's.

```python
from agents import Agent, function_tool
from dory_openai_agents import DoryRunner, db_step
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

engine = create_engine("postgresql+psycopg:///shop")
SessionLocal = sessionmaker(engine)

@function_tool
@db_step
def read_order(order_id: str) -> dict:
    """The order's customer and its amount in cents."""
    with SessionLocal.begin() as session:
        row = session.execute(
            text("SELECT customer_id, amount_cents FROM orders WHERE id = :id"), {"id": order_id}
        ).one()
        return row._asdict()

agent = Agent(name="refund_agent", instructions="...", model="gpt-4o", tools=[read_order])

result = DoryRunner(engine).run_sync(agent, "Refund order o-42.")     # commits once, at the end, or not at all
```

Run the refund example on your PostgreSQL. It starts a fake model server, so it needs no API key
```bash
export PGHOST=127.0.0.1 PGPORT=5432 PGUSER='<user>' PGPASSWORD='<password>'
psql -d postgres -c "CREATE DATABASE refund_demo"
cd dory-openai-agents/examples
DORY_LOG_LEVEL=DEBUG python refund_agent.py
```

expected output (shortened)
```
Dory refund-0001 SPECULATE run the function
Dory refund-0001 SPECULATE execute 0:model:gpt-5.4-mini
...
Dory refund-0001 VALIDATE begin V
Dory refund-0001 VALIDATE take recorded output 0:model:gpt-5.4-mini
Dory refund-0001 VALIDATE run in V 1:read_order
...
Dory refund-0001 committed in attempt 1
{'amount_cents': 40000}
```

[The example's page](dory-openai-agents/examples/README.md) goes on with a concurrent refund that makes Dory repair the
workflow, and with a real model.

## Configurations

The experiments read their settings from environment variables: the databases' addresses and passwords, the Python to
use and the path of go-tpc. Copy the example file, fill in the `<...>`, and source it from the repository's root
```bash
cp final-report/config/environment.example.sh .env.experiments     # .env.* is not committed
. ./.env.experiments
```

[`final-report/config/databases.md`](final-report/config/databases.md) has the `docker run` commands of the four
database servers (PostgreSQL and SQL Server, one of each for either benchmark) and the settings each experiment needs.

No API key is needed: the model calls are answered by the LLM replay, recorded GPT-4o calls with their answers and their
latencies, or by a scripted model (experiments 3 and 4.1). Only one point of experiment 1 has a version on the real
model. The recorded calls are in the repository; [`final-report/LLM_REPLAY.md`](final-report/LLM_REPLAY.md) says how they
work and how to record your own.

## Load Data

Build the template databases once a server. Every run starts from a fresh copy of its template.

Flight booking (τ²-bench)
```bash
cd tau-bench
$PY -m premise_bench.task8_common build-template                                  # PostgreSQL

export TASK8_DATABASE_URL='mssql+pyodbc://...'                                    # SQL Server, as in the example file
TASK8_MSSQL_UPDATE_LOCKS=1 $PY -m premise_bench.task8_common build-template       # disk-based tables (2PL)
TASK8_MSSQL_TABLES=memory $PY -m premise_bench.task8_common build-template        # memory-optimized tables (OCC)
unset TASK8_DATABASE_URL
```

Replenishment (TPC-C), a template for each number of warehouses
```bash
cd agent-tpcc
for DB in pg 2pl occ; do
  for W in 1 8; do CROSS_WAREHOUSES=$W $PY openai_agents/cross.py template --database $DB; done
done
```

## End-to-end Experiments

The run scripts (`eval-*.sh`) and the plot scripts are in `final-report/scripts/`. The programs they start are in
`tau-bench/src/premise_bench/` (`task8_*.py`) and in `agent-tpcc/openai_agents/` (`cross.py`, `go-tpc-open/`). E1 to E10
are the experiments' names in [`final-report/RUN_RECORDS.md`](final-report/RUN_RECORDS.md), which has the settings of our
runs: the machines and their limits, the databases' configuration and every parameter.

| | Experiment | Run script | Program | Plot script and what to draw |
| --- | --- | --- | --- | --- |
| E1 | 1. Concurrent Bookings | `eval-task8-run.sh` | `task8_eval_compare.py` | `plot_eval_section7.py scaling success-rate tables`; the real model: `plot_eval_real.py` |
| E3 | 2. Concurrent Replenishment | `eval-tpcc-run.sh` | `cross.py` | `plot_eval_section7.py scaling-tpcc success-rate tables` |
| E4 | 3. Correctness | none, the program itself | `task8_correctness_compare.py` | `tau-bench/plots/task8/plot_task8_correctness.py` |
| E5 | 4.1 LLM Inference Latency | `eval-task8-run.sh` | `task8_openai_agents_compare.py` | `plot_eval_section7.py sensitivity` |
| E6 | 4.2 Task Complexity | `eval-task8-run.sh` | `task8_openai_agents_history_compare.py` | `plot_eval_section7.py sensitivity` |
| E7 | 5.1 Ablation, τ²-bench | `eval-ablation-run.sh` | `task8_openai_agents_ablation_compare.py` | `plot_eval_ablation.py task8` |
| E7 | 5.2 Ablation, TPC-C | `eval-tpcc-run.sh` | `cross.py` | `plot_eval_ablation.py tpcc` |
| E8 | 6.1 Hybrid, τ²-bench | `eval-task8-run.sh` | `task8_eval_compare.py`, with `task8_hybrid_ol.py` for the OLTP load | `plot_eval_section7.py hybrid-seven hybrid hybrid-high` |
| E10 | 6.2 Hybrid, TPC-C | `eval-tpcc-run.sh` | `cross.py`, with `go-tpc-open/` for the OLTP load | `plot_eval_section7.py hybrid-seven-tpcc hybrid-tpcc hybrid-high` |
| E1, E3, E8, E10 | 7. Dory on 2PL and OCC | as above | as above | `plot_eval_section7.py backends backends-db backends-rate-tpcc backends-tpcc`; the hybrid: as above |

The first argument of `eval-task8-run.sh` (bookings) and `eval-tpcc-run.sh` (replenishment) is the database, which decides
the methods that run:

| Argument | Database | Methods |
| --- | --- | --- |
| `pg` | PostgreSQL (SSI) | Plain, Long-SSI, Dory |
| `2pl` | SQL Server, disk-based tables | Long-2PL |
| `occ` | SQL Server, memory-optimized tables | Long-OCC, Long-OCC + Cache |

Here are example commands on `pg`, from the repository's root. Run them with `2pl` and `occ` too for the other methods;
the booking scripts then need `TASK8_DATABASE_URL`, and must not have it on `pg`. `METHODS=...` runs some of the methods
only, and `OUT=results/...` names the directory of the results. A point takes about 2.5 minutes a method, more at the lowest
rates and where a long transaction falls behind. The results go to `tau-bench/results/` and `agent-tpcc/results/`, and a
point that is already there is not run again.

### 1. Concurrent Bookings

Run the booking agent (τ²-bench, airline) while varying the arrival rate, in tasks a minute
```bash
for R in 4 8 16 32 64 128; do
  DEADLINE=300 TASK8_MAX_WORKERS=256 final-report/scripts/eval-task8-run.sh pg e1-rate-$R
done
```

Run it while varying the skewness, the share of the tasks that want the same date (`e1-rate-64` above is one of the points)
```bash
DEADLINE=300 TASK8_MAX_WORKERS=256 final-report/scripts/eval-task8-run.sh pg e1-skew-64
```

Run one point on the real GPT-4o in place of the LLM replay, one method a command. This calls the model and costs money:
`TASK8_LLM_CALL_CAP` is the most calls a command may make, and `real-check` is a small check to run first
```bash
export TASK8_LLM_MODEL='<model>' TASK8_LLM_BASE_URL='<an OpenAI-compatible URL>' TASK8_LLM_API_KEY='<key>'
export TASK8_LLM_CALL_CAP='<number>'
METHODS=dory-c2 final-report/scripts/eval-task8-run.sh pg real-check
for M in plain long-ssi dory-c2; do METHODS=$M final-report/scripts/eval-task8-run.sh pg real-32; done
export TASK8_DATABASE_URL='mssql+pyodbc://...'                                    # SQL Server, as in the example file
METHODS=long-ssi final-report/scripts/eval-task8-run.sh 2pl real-32
for M in long-ssi long-cache; do METHODS=$M final-report/scripts/eval-task8-run.sh occ real-32; done
unset TASK8_DATABASE_URL TASK8_LLM_MODEL TASK8_LLM_BASE_URL TASK8_LLM_API_KEY TASK8_LLM_CALL_CAP
```

### 2. Concurrent Replenishment

Run the replenishment agent (TPC-C) while varying the arrival rate
```bash
DEADLINE=300 final-report/scripts/eval-tpcc-run.sh pg e3
```

Run it while varying the Zipf skewness of the districts and customers
```bash
for S in 0 0.5 1 1.5 2 2.5; do
  SKEWNESS=$S DEADLINE=300 OUT=results/eval-e3-w8-s$S-pg-r1 final-report/scripts/eval-tpcc-run.sh pg e3-w8
done
```

### 3. Correctness under Concurrent Updates

Run the booking agents while fares, seats and flight times change, varying the share of the agents that book the same
date. Two offline checks count the wrong bookings and the rounds that no serial order explains (PostgreSQL only)
```bash
cd tau-bench
$PY -m premise_bench.task8_correctness_compare run \
    --config main,o0,o0.25,o0.5,o0.75,disjoint,serial,agents-only,retime-only \
    --output my-results/task8-correctness-w16-d1         # the last four configurations are the controls
```

### 4. Sensitivity

#### 4.1 LLM Inference Latency

Run the booking agents while varying the time of an LLM call
```bash
final-report/scripts/eval-task8-run.sh pg e5
```

#### 4.2 Task Complexity

Run the booking agents while varying the number of LLM calls a task makes
```bash
final-report/scripts/eval-task8-run.sh pg e6
```

### 5. Ablation Study

Long-SSI, Dory's protocol alone, with early repair, with observation reduction, and with both (PostgreSQL only).

#### 5.1 τ²-bench

Run the booking agent while varying how many LLM calls come after the first read of the contended row
```bash
final-report/scripts/eval-ablation-run.sh sweep --lines ssi,base,repair,pushdown,early --arrivals-per-min 5
```

#### 5.2 TPC-C

Run the replenishment agent while varying the skewness
```bash
for S in 1 1.5 2 2.5; do
  for REP in 1 2 3; do SKEWNESS=$S REP=$REP DEADLINE=300 final-report/scripts/eval-tpcc-run.sh pg ablation; done
done
```

### 6. Hybrid Workloads

The agents run beside short OLTP transactions, both at fixed arrival rates. A point is `<tasks a minute>-<OLTP
transactions a second>`.

#### 6.1 τ²-bench

Run the booking agent beside OLTP transactions on the same flights, varying the OLTP rate, then the agents' rate.
PostgreSQL needs the `max_connections` that [`databases.md`](final-report/config/databases.md) gives for these points
```bash
for O in 1 500 1000 1500 2000 2500 3000; do final-report/scripts/eval-task8-run.sh pg e8-seven-60-$O; done
for R in 1 20 40 60 80 100 120; do final-report/scripts/eval-task8-run.sh pg e8-seven-$R-1500; done
```

Run the version with lower rates (`A`: varying the OLTP rate, `T`: the agents' rate), and each load alone
```bash
for P in A1 A2 A3 T1 T3 T4 T5 T6 T7 T8; do final-report/scripts/eval-task8-run.sh pg e8-$P; done
for R in 2 4 6 16 32 64 128; do final-report/scripts/eval-task8-run.sh pg e8-agents-$R; done
for P in e8-oltp e8-oltp-limit; do final-report/scripts/eval-task8-run.sh pg $P; done
```

#### 6.2 TPC-C

Run the replenishment agent beside the TPC-C transaction mix, varying the OLTP rate, then the agents' rate
```bash
for O in 1 100 200 300 400 500 600; do DEADLINE=300 final-report/scripts/eval-tpcc-run.sh pg e10-seven-45-$O; done
for R in 1 15 30 45 60 75 90; do DEADLINE=300 final-report/scripts/eval-tpcc-run.sh pg e10-seven-$R-300; done
```

Run the version with lower rates, and each load alone
```bash
for P in A1 A2 A3 T1 T3 T4 T5 T6 T7 T8; do final-report/scripts/eval-tpcc-run.sh pg e10-$P; done
for P in e10-agents e10-oltp e10-oltp-limit; do final-report/scripts/eval-tpcc-run.sh pg $P; done
```

Check whether the agents' own skewness matters beside the transaction mix (Long-2PL)
```bash
for S in 0 2.5; do
  SKEWNESS=$S OUT=results/eval-e10-s$S-2pl-r1 final-report/scripts/eval-tpcc-run.sh 2pl e10-A2
done
```

### 7. Dory on 2PL and OCC

Run Dory on SQL Server, on the disk-based tables (`2pl`) and on the memory-optimized ones (`occ`), with the tasks of the
experiments above. The booking scripts need `TASK8_DATABASE_URL` here.

#### 7.1 τ²-bench

The booking agent alone, varying the arrival rate, and with every task on one date
```bash
for DB in 2pl occ; do
  for R in 2 4 8 16 32 64 128; do final-report/scripts/eval-task8-run.sh $DB e1-dory-$R; done
  final-report/scripts/eval-task8-run.sh $DB e1-dory-h1
done
```

Beside the OLTP transactions of 6.1, at its points and at the lower rates
```bash
for P in 60-1 60-500 60-1000 60-1500 60-2000 60-2500 60-3000 1-1500 20-1500 40-1500 80-1500 100-1500 120-1500; do
  METHODS=dory-c2 OUT=results/eval-e8-seven-2pl-dory final-report/scripts/eval-task8-run.sh 2pl e8-seven-$P
done
for P in A1 A2 A3 T1 T3 T4 T5 T6; do
  METHODS=dory-c2 OUT=results/eval-e8-2pl-dory final-report/scripts/eval-task8-run.sh 2pl e8-$P
done
for P in T7 T8; do METHODS=dory-c2 OUT=results/eval-e8-high-2pl-dory final-report/scripts/eval-task8-run.sh 2pl e8-$P; done
for R in 2 4 6; do
  METHODS=dory-c2 OUT=results/eval-e8-agents-2pl-dory final-report/scripts/eval-task8-run.sh 2pl e8-agents-$R
done
```

#### 7.2 TPC-C

The replenishment agent alone, varying the arrival rate
```bash
for DB in 2pl occ; do
  METHODS=dory-$DB DEADLINE=300 OUT=results/eval-e3-s1.5-$DB-dory-r1 final-report/scripts/eval-tpcc-run.sh $DB e3
done
```

Beside the TPC-C transaction mix, at the lower rates of 6.2
```bash
for P in A1 A2 A3 T1 T3 T4 T5 T6; do
  METHODS=dory-2pl OUT=results/eval-e10-s1.5-2pl-dory-r1 final-report/scripts/eval-tpcc-run.sh 2pl e10-$P
done
for P in T7 T8; do
  METHODS=dory-2pl OUT=results/eval-e10-high-s1.5-2pl-dory-r1 final-report/scripts/eval-tpcc-run.sh 2pl e10-$P
done
for P in A1 A2 A3; do
  METHODS=dory-occ OUT=results/eval-e10-s1.5-occ-dory-r1 final-report/scripts/eval-tpcc-run.sh occ e10-$P
done
```

## Results and Figures

The results of our runs are in `final-report/data/`, in directories with the names that the commands above give them, and
the figures drawn from them in `final-report/figures/`.
[`final-report/README.md`](final-report/README.md) says which data made each figure, and
[`final-report/RUN_RECORDS.md`](final-report/RUN_RECORDS.md) has each experiment's settings and commands as they were run.
The correctness experiment's results are in
[`tau-bench/results/task8-correctness-w16-d1`](tau-bench/results/task8-correctness-w16-d1/README.md).

Draw the figures from our data
```bash
python final-report/scripts/plot_eval_section7.py                   # all but the three below
python final-report/scripts/plot_eval_real.py                       # the point on the real GPT-4o
python final-report/scripts/plot_eval_ablation.py                   # ablation
(cd tau-bench && python plots/task8/plot_task8_correctness.py)      # correctness
```

Draw them from your own runs: copy the result sets into one directory, and name the figure. A figure needs both of its
sweeps (arrival rate and skewness, say); methods that were not run are left out
```bash
mkdir my-results && cp -r tau-bench/results/eval-e* agent-tpcc/results/eval-e* my-results/
python final-report/scripts/plot_eval_section7.py scaling scaling-tpcc --results my-results --out-dir my-figures
```

## Tests

Each package has its own tests. They need a disposable database, whose role may create databases
```bash
pip install pytest pytest-timeout
export DORY_TEST_DATABASE_URL='postgresql+psycopg://<user>:<password>@127.0.0.1:5432/dory_test'
(cd dory-core && python -m pytest -q tests)
(cd dory-openai-agents && python -m pytest -q tests)
```

## Code Structure
```
├── README.md                      # Project README file
├── dory-core                      # Dory's runtime; it knows no agent framework
│   ├── dory
│   │   ├── _runtime.py                # The interface: Dory(engine, K).run, data_call and reason_call
│   │   ├── _protocol.py               # The protocol: speculate, validate, repair, early validation
│   │   ├── _trace.py                  # The calls of a run, with their requests and results
│   │   ├── _postgresql.py, _mssql.py  # What is particular to one database
│   │   ├── _variables.py              # Values kept in the transaction and out of the prompt
│   │   ├── once.py                    # At most one commit for a workflow ID
│   ├── tests
├── dory-openai-agents             # Adapter for the OpenAI Agents SDK: DoryRunner and @db_step
├── dory-langgraph                 # Adapter for LangGraph
├── dory-tau2                      # Adapter for τ²-bench's own simulations
├── toolspec                       # Observation reduction: what of a tool's result the model reads
├── tau-bench                      # The booking benchmark, on τ²-bench's airline domain
│   ├── src/premise_bench
│   │   ├── task8_openai_agents.py         # The booking agent and its methods
│   │   ├── task8_*_compare.py             # The runners, one an experiment (the table above)
│   │   ├── task8_hybrid_ol.py             # The OLTP load
│   │   ├── replay_model.py                # The LLM replay
│   ├── plots/task8                    # The correctness experiment's plot script, and the paper's plotting code
│   ├── external/tau2-bench            # τ²-bench
│   ├── results                        # The recorded GPT-4o calls and the correctness experiment's results
├── agent-tpcc                     # The replenishment benchmark, on TPC-C
│   ├── openai_agents                  # The agent, the methods (tpcc_agents.py) and the runner (cross.py)
│   │   ├── go-tpc-open                    # go-tpc with open-loop arrivals: the OLTP load
│   ├── results                        # The recorded GPT-4o calls
├── final-report                   # The experiments
│   ├── scripts                        # Run scripts (eval-*.sh) and plot scripts (plot_eval_*.py)
│   ├── config                         # Database servers, environment variables, packages, every run's settings
│   ├── data                           # Results of our runs
│   ├── figures                        # Figures, the numbers behind them, LaTeX tables
│   ├── RUN_RECORDS.md                 # The settings of every experiment
```
