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

## Experiment Instructions and Reproduction

For details, see [Experiment Reproduction](EXPERIMENT_REPRODUCTION.md).

## Code Structure
```
├── README.md                      # Project README file
├── EXPERIMENT_REPRODUCTION.md     # How to run the experiments and draw their figures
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
│   │   ├── task8_*_compare.py             # The runners, one an experiment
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
