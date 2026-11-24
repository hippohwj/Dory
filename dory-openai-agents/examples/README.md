# Running the refund example on PostgreSQL

`refund_agent.py` is the refund agent of design §5, the case of DBOS's reliable-refunds-langchain demo, written as a program of the OpenAI Agents SDK that Dory runs. `../../dory-dbos/examples/` and `../../dory-langgraph/examples/` have the same case written for DBOS and for LangGraph, where the code fixes the order of the steps; here the model chooses the tools it calls. This page runs it on PostgreSQL and shows what to look at.

## The agent

Each run refunds an order and keeps each customer's refunds within 50000 cents. The agent has three tools, and with the scripted model a run has six steps:

| Step | Kind | Call | What it does |
| --- | --- | --- | --- |
| 0 | compute step | the model | asks for the order and the customer's refunds, two tool calls in one turn |
| 1 | db step | `read_order` | reads the order: customer `c-17`, 40000 cents |
| 2 | db step | `read_refund_total` | sums the customer's refunds so far |
| 3 | compute step | the model | decides the amount and asks for the refund |
| 4 | db step | `create_refund` | inserts the refund under the request's ID, lowered in code if it would pass the cap |
| 5 | compute step | the model | answers with the amount refunded (the agent's `output_type`) |

The program is written for the SDK alone: `build` makes the agent and its three `@function_tool` tools, each of which runs its SQL in a transaction of its own, and the script runs it with `Runner.run_sync`. The request's ID, which the refund is recorded under, is in the run's context. What makes a run a Dory workflow is its `run_config`, which `dory_run` makes: `dory_openai_agents.RunConfig`, the SDK's `RunConfig` with the business database's engine, the three tools named as db tools (a tool that does not use the database is not named, and runs as the SDK runs it) and the request's ID as the workflow's. The run starts as the SDK's own; Dory comes in at its first db tool call, which here is `read_order` in the first turn, and goes out where the model no longer asks for a db tool, which here is its answer. Nothing else in the program knows Dory, and it makes no Dory runtime: the tools' sessions come from SQLAlchemy's own `sessionmaker(engine)`, and in such a run the transaction of a tool is a savepoint in the step. Without that argument the same program runs on the SDK alone, each tool committing by itself. Nothing is said about the model calls: each is a compute step, named after the model, whose input is the whole request. The two tool calls of step 0's turn run one at a time, in the order the model gave them. No tool names parents: a tool call's parent is the model call that asked for it, a db tool also has the db tool before it, and a model call's parents are the steps that wrote the conversation items it reads. When validate finds a deviation, repair runs again only what it affects: the deviated step and its descendants. The cap is a business rule, so `create_refund` enforces it in code, whatever amount the model asked for. The model calls are retried as Dory's setting `compute_retry` says, in the `RunConfig`'s `dory_settings` (3 tries): an API error such as a rate limit fails that try, and every try counts in Dory's step budget. `ModelSettings.retry` on the agent would take its place.

By default the script starts a fake model server in its own process, `dory.FakeLLMServer`, which answers after 0.5 to 1.5 seconds with the answers of `refund_model.py`: the two reads, a refund of the order's amount within the cap, and the amount refunded. "Use a real model" below switches to a model of your own.

## What you need

- Python 3.10 or later, and `psql`.
- PostgreSQL (tested with 16).

Run the commands below from the AoDAgents repository root, with these connection settings. `psql` and the example both read them (the password may also be in `~/.pgpass`), so the example needs no URL:

```bash
export PGHOST=db.example.com PGPORT=5432 PGUSER=dory PGPASSWORD='...'
```

## 1. Install

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e dory-core -e dory-openai-agents   # the Dory runtime and its adapter for the OpenAI Agents SDK
```

## 2. Create the business database

```bash
psql -d postgres -c "CREATE DATABASE refund_demo"
```

The example uses `refund_demo` by default (`postgresql+psycopg:///refund_demo`: the server and user come from the variables above). It holds the example's tables (`orders`, `refunds`) and Dory's workflow status (`dory_meta.workflow_status`). To use another database, set `DORY_DATABASE_URL` to its SQLAlchemy URL, for example `postgresql+psycopg://dory@db.example.com:5432/other_db`. A SQLite file (`sqlite:///refund_business.sqlite`) works too, but only for tests: there Dory keeps the workflow status in memory.

## 3. Run the agent

```bash
cd dory-openai-agents/examples
DORY_LOG_LEVEL=DEBUG python refund_agent.py
```

The last line is the result, `{'amount_cents': 40000}`. The script creates `dory_meta`, the tables and order `o-42` if they are missing, and runs the agent for the request `refund-0001`. `DORY_LOG_LEVEL` is the level of the `dory` logger; at DEBUG it logs what Dory did:

```
Dory refund-0001 taken by execution 3e341d33175c47c79be3d7c30d5b6cf3
Dory refund-0001 a1 PREPARE run the function
Dory refund-0001 a1 PREPARE execute 0:model:gpt-5.4-mini
Dory refund-0001 a1 PREPARE result 0:model:gpt-5.4-mini: {"output":[{"arguments":"{\"order_id\": \"o-42\"}","call_id":"call_c5d3504bf5fc4d37a94ac59b","id":"__fake_id__","name...
Dory refund-0001 a1 PREPARE run outside V 1:read_order: {"amount_cents":40000,"customer_id":"c-17"}
Dory refund-0001 a1 PREPARE run outside V 2:read_refund_total: 0
Dory refund-0001 a1 PREPARE execute 3:model:gpt-5.4-mini
Dory refund-0001 a1 PREPARE result 3:model:gpt-5.4-mini: {"output":[{"arguments":"{\"customer_id\": \"c-17\", \"amount_cents\": 40000}","call_id":"call_8ee2273b55f04d6ba8ece7...
Dory refund-0001 a1 PREPARE run outside V 4:create_refund: {"amount_cents":40000}
Dory refund-0001 a1 PREPARE execute 5:model:gpt-5.4-mini
Dory refund-0001 a1 PREPARE result 5:model:gpt-5.4-mini: {"output":[{"content":[{"annotations":[],"logprobs":[],"text":"{\"amount_cents\": 40000}","type":"output_text"}],"id"...
Dory refund-0001 a1 PREPARE memo complete
Dory refund-0001 a1 VALIDATE begin V
Dory refund-0001 a1 VALIDATE take recorded output 0:model:gpt-5.4-mini
Dory refund-0001 a1 VALIDATE replay 1:read_order
Dory refund-0001 a1 VALIDATE replay 2:read_refund_total
Dory refund-0001 a1 VALIDATE take recorded output 3:model:gpt-5.4-mini
Dory refund-0001 a1 VALIDATE replay 4:create_refund
Dory refund-0001 a1 VALIDATE take recorded output 5:model:gpt-5.4-mini
Dory refund-0001 a1 VALIDATE commit
Dory refund-0001 committed SUCCESS in attempt 1
```

The workflow ID is the request's ID, as `dory_run` put it in the run's `RunConfig`. A model step's result is the model's response: its tool calls, or its message. The two phases are:

- **prepare** (`PREPARE`) runs the SDK's run loop outside V. Each db tool runs in a SERIALIZABLE transaction that first re-executes the earlier db tools; the transaction is then rolled back. Each turn asks the model once.
- **validate** (`VALIDATE`) opens V, a single SERIALIZABLE transaction. It replays the db tools with their recorded inputs and takes the model's recorded responses without asking the model. Every result matches, so V commits the refund and the outcome together.

## 4. Look at the outcome

```bash
psql -d refund_demo -c "SELECT * FROM refunds"
psql -d refund_demo -c "SELECT tenant_id, workflow_id, status, attempts_used, step_executions_used FROM dory_meta.workflow_status"
```

```
 request_id  | customer_id | amount_cents
-------------+-------------+--------------
 refund-0001 | c-17        |        40000

 tenant_id | workflow_id | status  | attempts_used | step_executions_used
-----------+-------------+---------+---------------+----------------------
 shop      | refund-0001 | SUCCESS |             1 |                    3
```

`step_executions_used` counts the compute step executions: the three model calls.

If you run the script again, it prints the same result and writes nothing. The run starts as the SDK's own: it asks the model once, and at its first db tool call, `read_order`, Dory takes it. The same request has the same workflow ID: Dory finds its row in `dory_meta` and returns the recorded outcome (`Dory refund-0001 is SUCCESS already: return the recorded outcome`). On the SDK alone a second run would try to insert the refund again.

## 5. A concurrent refund: validate misses, repair

The script runs one agent at a time, so validate always matches. `tests/test_example.py` runs the same agent while another workflow commits a refund of 30000 for the same customer, during the model call that decides the amount. It needs pytest and a disposable database; each test creates and drops a schema of its own there:

```bash
pip install pytest pytest-timeout
psql -d postgres -c "CREATE DATABASE dory_test"
cd dory-openai-agents
DORY_TEST_DATABASE_URL=postgresql+psycopg://dory@db.example.com:5432/dory_test \
  python -m pytest -q tests/test_example.py -k "concurrent and postgresql" \
  -o log_cli=true -o log_cli_level=DEBUG -o "log_cli_format=%(message)s"
```

The Dory lines, from the second read on (the test's model is named `m1`):

```
Dory refund-0001 a1 PREPARE run outside V 2:read_refund_total: 0
Dory refund-0001 a1 PREPARE execute 3:model:m1
Dory refund-0001 a1 PREPARE result 3:model:m1: {"output":[{"arguments":"{\"customer_id\": \"c-17\", \"amount_cents\": 40000}","call_id":"call_f6716dd27ad94c658e6b8a...
Dory refund-0001 a1 PREPARE run outside V 4:create_refund: {"amount_cents":20000}
Dory refund-0001 a1 PREPARE execute 5:model:m1
Dory refund-0001 a1 PREPARE result 5:model:m1: {"output":[{"content":[{"annotations":[],"logprobs":[],"text":"{\"amount_cents\": 20000}","type":"output_text"}],"id"...
Dory refund-0001 a1 PREPARE memo complete
Dory refund-0001 a1 VALIDATE begin V
Dory refund-0001 a1 VALIDATE take recorded output 0:model:m1
Dory refund-0001 a1 VALIDATE replay 1:read_order
Dory refund-0001 a1 VALIDATE replay 2:read_refund_total
Dory refund-0001 a1 VALIDATE miss 2:read_refund_total: recorded 0, now 30000
Dory refund-0001 a1 VALIDATE others committed since it read 2:read_refund_total
Dory refund-0001 a1 VALIDATE skip 3:model:m1: a parent is affected
Dory refund-0001 a1 VALIDATE skip 4:create_refund: a parent is affected
Dory refund-0001 a1 VALIDATE skip 5:model:m1: a parent is affected
Dory refund-0001 a1 VALIDATE deviation at step 2: roll back V
Dory refund-0001 a1 REPAIR run the function, deviations at steps 2
Dory refund-0001 a1 REPAIR claim 0:model:m1
Dory refund-0001 a1 REPAIR claim 1:read_order
Dory refund-0001 a1 REPAIR affected 2:read_refund_total: it deviated
Dory refund-0001 a1 REPAIR run outside V 2:read_refund_total: 30000
Dory refund-0001 a1 REPAIR affected 3:model:m1: a parent is affected
Dory refund-0001 a1 REPAIR execute 3:model:m1
Dory refund-0001 a1 REPAIR result 3:model:m1: {"output":[{"arguments":"{\"customer_id\": \"c-17\", \"amount_cents\": 20000}","call_id":"call_dc5490eb52a649e3b2ed9d...
Dory refund-0001 a1 REPAIR affected 4:create_refund: a parent is affected
Dory refund-0001 a1 REPAIR run outside V 4:create_refund: {"amount_cents":20000}
Dory refund-0001 a1 REPAIR affected 5:model:m1: a parent is affected
Dory refund-0001 a1 REPAIR execute 5:model:m1
Dory refund-0001 a1 REPAIR result 5:model:m1: {"output":[{"content":[{"annotations":[],"logprobs":[],"text":"{\"amount_cents\": 20000}","type":"output_text"}],"id"...
Dory refund-0001 a1 REPAIR memo complete
Dory refund-0001 a1 VALIDATE begin V
...
Dory refund-0001 a1 VALIDATE replay 4:create_refund
Dory refund-0001 a1 VALIDATE take recorded output 5:model:m1
Dory refund-0001 a1 VALIDATE commit
Dory refund-0001 committed SUCCESS in attempt 1
```

In prepare the model read a total of 0 and asked for 40000. The other refund committed while it decided, so `create_refund` already lowered the amount to 20000: the cap holds in code. But the model decided on a total that is no longer true, and validate finds that: it replays `read_refund_total` and gets 30000 instead of the recorded 0. It skips the steps that depend on it and rolls V back before any model call. repair runs the run loop again outside V on a new memo: it claims steps 0 and 1 from the old memo; step 2 deviated and runs again, and steps 3 to 5 read its result, so they run too. The model now asks for 20000, and `create_refund` writes it. The second validate matches every step and commits. The customer's refunds are now 20000 and 30000, 50000 in all; the first model call was asked once, the two others twice.

## Start over

```bash
psql -d postgres -c "DROP DATABASE refund_demo"
```

Then repeat step 2. `dory_meta.workflow_status` in the business database remembers the workflow, so dropping the tables alone is not enough.

## Use a real model

Point the script at any OpenAI-compatible chat completions API with these variables; the fake server is then not started:

| Variable | Meaning | Default |
| --- | --- | --- |
| `DORY_LLM_BASE_URL` | the API's base URL, for example `https://api.openai.com/v1` or a local vLLM server | OpenAI's |
| `DORY_LLM_API_KEY` | the API key (`OPENAI_API_KEY` works too) | none |
| `DORY_LLM_MODEL` | the model name | `gpt-5.4-mini` |
| `DORY_FAKE_LLM_LATENCY` | the fake server's latency range in seconds, `low,high` | `0.5,1.5` |

Start over first: the same request returns the recorded outcome once the model has asked for its first db tool. A real model chooses its own tool calls, so a run may have other steps than the table above; whatever it calls, the run commits once.

## Checked by the tests

`tests/test_example.py` runs the script as steps 3 and 4 do, in new processes, against the fake model server with a short latency, with `DORY_DATABASE_URL` set to a SQLite file and, with `DORY_TEST_DATABASE_URL`, to a new PostgreSQL database that it drops afterwards (the role must be allowed to create databases). It checks what the script prints, the Dory events and the refunds, and on PostgreSQL also `dory_meta` and the second run. It also runs the concurrent refund of step 5.
