# Running the refund example on PostgreSQL

`refund_agent.py` is the refund agent of design §5, the case of DBOS's reliable-refunds-langchain demo, written as a program of the OpenAI Agents SDK that Dory runs. `../../dory-dbos/examples/` and `../../dory-langgraph/examples/` have the same case written for DBOS and for LangGraph, where the code fixes the order of the steps; here the model chooses the tools it calls. This page runs it on PostgreSQL and shows what to look at.

## The agent

Each run refunds an order and keeps each customer's refunds within 50000 cents. The agent has three tools, and with the scripted model a run has six calls:

| Call | Kind | Name | What it does |
| --- | --- | --- | --- |
| 0 | Reason call | the model | asks for the order and the customer's refunds, two tool calls in one turn |
| 1 | Data call | `read_order` | reads the order: customer `c-17`, 40000 cents |
| 2 | Data call | `read_refund_total` | sums the customer's refunds so far |
| 3 | Reason call | the model | decides the amount and asks for the refund |
| 4 | Data call | `create_refund` | inserts the refund under the request's ID, lowered in code if it would pass the cap |
| 5 | Reason call | the model | answers with the amount refunded (the agent's `output_type`) |

The program is the SDK's: `build` makes the agent and its three `@function_tool` tools, each of which runs its SQL in a transaction of its own. The request's ID, which the refund is recorded under, is in the run's context. Two things make a run a Dory workflow. The three tools use the business database, so each is marked `@db_step`, under `@function_tool` (a tool that does not use the database gets no mark, and runs as the SDK runs it). And the script runs the agent with a `DoryRunner`, which `dory_runner` makes once for the business database, in place of the SDK's `Runner`: `runner.run_sync(...)`, with the request's ID as the workflow's. The whole run is one workflow, from its input to the model's answer. Nothing else in the program knows Dory, and it makes no `Dory` of its own: the tools' sessions come from SQLAlchemy's own `sessionmaker(engine)`, and in such a run the transaction of a tool is a savepoint in Dory's. Run with the SDK's own `Runner.run_sync`, the same program runs on the SDK alone, each tool committing by itself. Nothing is said about the model calls: each is a Reason call, named after the model, whose input is the whole request. The two tool calls of the first turn run one at a time, in the order the model gave them. When something the run read has changed before it commits, Dory asks the model again only from the first request that changed with it. The cap is a business rule, so `create_refund` enforces it in code, whatever amount the model asked for. The model calls are retried as Dory's setting `compute_retry` says, which `dory_runner` gives the runner (3 tries): an API error such as a rate limit fails that try. `ModelSettings.retry` on the agent would take its place.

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
pip install -e dory-core -e toolspec -e dory-openai-agents   # the Dory runtime and its adapter for the OpenAI Agents SDK
```

## 2. Create the business database

```bash
psql -d postgres -c "CREATE DATABASE refund_demo"
```

The example uses `refund_demo` by default (`postgresql+psycopg:///refund_demo`: the server and user come from the variables above). It holds the example's tables (`orders`, `refunds`) and Dory's row for each committed workflow (`dory_meta.completion`). To use another database, set `DORY_DATABASE_URL` to its SQLAlchemy URL, for example `postgresql+psycopg://dory@db.example.com:5432/other_db`. A SQLite file (`sqlite:///refund_business.sqlite`) works too, but only for tests.

## 3. Run the agent

```bash
cd dory-openai-agents/examples
DORY_LOG_LEVEL=DEBUG python refund_agent.py
```

The last line is the result, `{'amount_cents': 40000}`. The script creates the tables and order `o-42` if they are missing, and runs the agent for the request `refund-0001`. `DORY_LOG_LEVEL` is the level of the `dory` logger; at DEBUG it logs what Dory did:

```text
Dory refund-0001 SPECULATE run the function
Dory refund-0001 SPECULATE execute 0:model:gpt-5.4-mini
Dory refund-0001 SPECULATE result 0:model:gpt-5.4-mini: {"output":[{"arguments":"{\"order_id\": \"o-42\"}","call_id":"call_64962fb5ef3a4140b7cc467b","id":"__fake_id__","name...
Dory refund-0001 SPECULATE run outside V 1:read_order: {"amount_cents":40000,"customer_id":"c-17"}
Dory refund-0001 SPECULATE run outside V 2:read_refund_total: 0
Dory refund-0001 SPECULATE execute 3:model:gpt-5.4-mini
Dory refund-0001 SPECULATE result 3:model:gpt-5.4-mini: {"output":[{"arguments":"{\"customer_id\": \"c-17\", \"amount_cents\": 40000}","call_id":"call_dadc0fb6f9c14ac885e4c1...
Dory refund-0001 SPECULATE early check 4:create_refund: 2 calls match
Dory refund-0001 SPECULATE run outside V 4:create_refund: {"amount_cents":40000}
Dory refund-0001 SPECULATE execute 5:model:gpt-5.4-mini
Dory refund-0001 SPECULATE result 5:model:gpt-5.4-mini: {"output":[{"content":[{"annotations":[],"logprobs":[],"text":"{\"amount_cents\": 40000}","type":"output_text"}],"id"...
Dory refund-0001 SPECULATE trace complete
Dory refund-0001 VALIDATE begin V
Dory refund-0001 VALIDATE take recorded output 0:model:gpt-5.4-mini
Dory refund-0001 VALIDATE run in V 1:read_order
Dory refund-0001 VALIDATE run in V 2:read_refund_total
Dory refund-0001 VALIDATE take recorded output 3:model:gpt-5.4-mini
Dory refund-0001 VALIDATE run in V 4:create_refund
Dory refund-0001 VALIDATE take recorded output 5:model:gpt-5.4-mini
Dory refund-0001 VALIDATE run in V 6:dory.complete
Dory refund-0001 VALIDATE commit
Dory refund-0001 committed in attempt 1
```

The workflow ID is the request's ID, which the script passes as `run_sync`'s `workflow_id`. The number before a name is the call's position. A model call's result is the model's response: its tool calls, or its message. The two phases are:

- **Speculate** (`SPECULATE`) runs the SDK's run loop outside V. Each db tool runs in a SERIALIZABLE transaction that first runs the earlier db tools again; the transaction is then rolled back. After a model call Dory also compares what the earlier ones return with the first time (`early check`). Each turn asks the model once.
- **Validate** (`VALIDATE`) runs the run loop again in V, a single SERIALIZABLE transaction. The db tools run in V, and a model call whose request is the recorded one takes the recorded response without asking the model. Every request is the same, so V commits the refund. The last call, `dory.complete`, is Dory's own: it records the run's outcome in the same transaction.

## 4. Look at the outcome

```bash
psql -d refund_demo -c "SELECT * FROM refunds"
psql -d refund_demo -c "SELECT tenant_id, workflow_id, name, status FROM dory_meta.completion"
```

```
 request_id  | customer_id | amount_cents
-------------+-------------+--------------
 refund-0001 | c-17        |        40000

 tenant_id | workflow_id |     name     | status
-----------+-------------+--------------+---------
 shop      | refund-0001 | refund_agent | SUCCESS
```

The row in `dory_meta.completion` was written in V, so it is there exactly when the refund is. Its column `output` holds the run's outcome.

If you run the script again, it prints the same result and writes nothing, and it asks no model. The same request has the same workflow ID: Dory finds its row in `dory_meta.completion` and returns the recorded outcome. On the SDK alone a second run would try to insert the refund again.

## 5. A concurrent refund: a changed read, repair

The script runs one agent at a time, so nothing it read ever changes. `tests/test_example.py` runs the same agent while another workflow commits a refund of 30000 for the same customer, during the model call that decides the amount. It needs pytest and a disposable database; each test creates and drops a schema of its own there:

```bash
pip install pytest pytest-timeout
psql -d postgres -c "CREATE DATABASE dory_test"
cd dory-openai-agents
DORY_TEST_DATABASE_URL=postgresql+psycopg://dory@db.example.com:5432/dory_test \
  python -m pytest -q tests/test_example.py -k "concurrent and postgresql" \
  -o log_cli=true -o log_cli_level=DEBUG -o "log_cli_format=%(message)s"
```

The Dory lines, from the second read on (the test's model is named `m1`):

```text
Dory refund-0001 SPECULATE run outside V 2:read_refund_total: 0
Dory refund-0001 SPECULATE execute 3:model:m1
Dory refund-0001 SPECULATE result 3:model:m1: {"output":[{"arguments":"{\"customer_id\": \"c-17\", \"amount_cents\": 40000}","call_id":"call_24de7bc2b2934da9949394...
Dory refund-0001 SPECULATE early check 4:create_refund: 1 calls match
Dory refund-0001 SPECULATE early miss 2:read_refund_total: recorded 0, now 30000
Dory refund-0001 SPECULATE early repair: deviation at call 2
Dory refund-0001 REPAIR run the function from call 2
Dory refund-0001 REPAIR claim 0:model:m1
Dory refund-0001 REPAIR claim 1:read_order
Dory refund-0001 REPAIR run outside V 2:read_refund_total: 30000
Dory refund-0001 REPAIR execute 3:model:m1
Dory refund-0001 REPAIR result 3:model:m1: {"output":[{"arguments":"{\"customer_id\": \"c-17\", \"amount_cents\": 20000}","call_id":"call_469c33f2ddb54cb8b93582...
Dory refund-0001 REPAIR early check 4:create_refund: 2 calls match
Dory refund-0001 REPAIR run outside V 4:create_refund: {"amount_cents":20000}
Dory refund-0001 REPAIR execute 5:model:m1
Dory refund-0001 REPAIR result 5:model:m1: {"output":[{"content":[{"annotations":[],"logprobs":[],"text":"{\"amount_cents\": 20000}","type":"output_text"}],"id"...
Dory refund-0001 REPAIR trace complete
Dory refund-0001 VALIDATE begin V
Dory refund-0001 VALIDATE take recorded output 0:model:m1
Dory refund-0001 VALIDATE run in V 1:read_order
Dory refund-0001 VALIDATE run in V 2:read_refund_total
Dory refund-0001 VALIDATE take recorded output 3:model:m1
Dory refund-0001 VALIDATE run in V 4:create_refund
Dory refund-0001 VALIDATE take recorded output 5:model:m1
Dory refund-0001 VALIDATE run in V 6:dory.complete
Dory refund-0001 VALIDATE commit
Dory refund-0001 committed in attempt 2
```

Outside V the model read a total of 0 and asked for 40000. The other refund committed while it decided. Before `create_refund` runs, Dory runs the two earlier db tools again in its transaction and compares what they return with the first time (`early check`): `read_order` returns the same, `read_refund_total` now 30000. So this run stops there, and repair starts at call 2 at once, before `create_refund` and before any further model call. Calls 0 and 1 keep their results, the total is read again, the model is asked with the new total and now asks for 20000, and `create_refund` writes it. In V every request is the recorded one, and it commits. The customer's refunds are now 20000 and 30000, 50000 in all; the first model call and the last were made once, the one that decides the amount twice.

A refund that commits later, after `create_refund` has run, is found by V instead: the request with the total is then another one, V is rolled back there, and repair starts at that request.

## Start over

```bash
psql -d postgres -c "DROP DATABASE refund_demo"
```

Then repeat step 2. `dory_meta.completion` in the business database remembers the workflow, so dropping the tables alone is not enough.

## Use a real model

Point the script at any OpenAI-compatible chat completions API with these variables; the fake server is then not started:

| Variable | Meaning | Default |
| --- | --- | --- |
| `DORY_LLM_BASE_URL` | the API's base URL, for example `https://api.openai.com/v1` or a local vLLM server | OpenAI's |
| `DORY_LLM_API_KEY` | the API key (`OPENAI_API_KEY` works too) | none |
| `DORY_LLM_MODEL` | the model name | `gpt-5.4-mini` |
| `DORY_FAKE_LLM_LATENCY` | the fake server's latency range in seconds, `low,high` | `0.5,1.5` |

Start over first: the same request returns the recorded outcome without asking the model. A real model chooses its own tool calls, so a run may have other calls than the table above; whatever it calls, the run commits once.

## Checked by the tests

`tests/test_example.py` runs the script as steps 3 and 4 do, in new processes, against the fake model server with a short latency, with `DORY_DATABASE_URL` set to a SQLite file and, with `DORY_TEST_DATABASE_URL`, to a new PostgreSQL database that it drops afterwards (the role must be allowed to create databases). It checks what the script prints, the Dory events and the refunds, and on PostgreSQL also `dory_meta.completion` and the second run. It also runs the concurrent refund of step 5.
