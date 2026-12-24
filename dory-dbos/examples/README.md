# Running the refund example on PostgreSQL

`refund_agent.py` is the refund agent of design §5, the case of DBOS's reliable-refunds-langchain demo, written as a Dory workflow. This page runs it on PostgreSQL and shows what to look at. `../../dory-langgraph/examples/` has the same agent written for LangGraph, which hosts Dory beside DBOS.

## The workflow

`refund_agent(customer_id, order_id)` refunds an order and keeps each customer's refunds within 50000 cents:

| Call | Kind | Function | What it does |
| --- | --- | --- | --- |
| 0 | Data call | `read_order` | reads the order: customer `c-17`, 40000 cents |
| 1 | Reason call | `propose_refund` | asks the model for a refund amount |
| 2 | Data call | `create_refund` | inserts the refund under the workflow ID |
| 3 | Data call | `read_refund_total` | sums the customer's refunds, this one included |
| 4 | Reason call | `review_refund` | asks the model to review the amount against the 50000 cap |
| 5 | Reason call | `apply_cap` | enforces the cap in code, whatever the model answered |
| 6 | Data call | `adjust_refund` | writes the lower amount, only when it changed |

A Data call is a call of a `@ds.transaction()` function, a Reason call one of an `@DBOS.step(dory=True)` function. Dory runs the workflow function again in the transaction that commits. There the Data calls read and write in that transaction, and a Reason call takes its recorded answer as long as its arguments are the same. The code between the calls simply runs again, so it must do the same when the calls give the same results.

The two model steps, `propose_refund` and `review_refund`, call a chat model through the OpenAI Python client (`openai`), over the chat completions API. Each is an `@DBOS.step(dory=True)` function that takes the model's name and its data as arguments, sends a prompt and parses a JSON reply; a reply in another format, or an API error such as a rate limit, fails that try and the step tries again as `compute_retry` in `DBOSConfig["dory"]` says, set once for the application (up to 3 tries). The cap is a business rule, so `apply_cap`, a Reason call without a model, also enforces it in code, whatever the model answers.

By default the script starts a fake model server in its own process, `dory.FakeLLMServer`. It answers the same HTTP requests a model would, after 0.5 to 1.5 seconds, with the answers of `refund_model.py`: the order's amount as the proposal, and a review that keeps the customer's refunds within the cap. "Use a real model" below switches to a model of your own.

The steps declare no version: Dory gives each one a digest of its code, so a changed prompt changes it. A step whose behaviour depends on something outside its code, such as a prompt file or a model chosen by configuration, can declare `dory={"version": "..."}`.

## What you need

- Python 3.10 or later, and `psql`.
- PostgreSQL (tested with 16), and a role that may create databases, because DBOS creates its system database at launch. If the role may not, create both databases beforehand.

Run the commands below from the AoDAgents repository root, with these connection settings. `psql` and the example both read them (the password may also be in `~/.pgpass`), so the example needs no URL:

```bash
export PGHOST=db.example.com PGPORT=5432 PGUSER=dory PGPASSWORD='...'
```

## 1. Install

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e dory-core -e dory-dbos  # the Dory runtime, and DBOS with its Dory adapter (installs as dbos)
pip install openai                # the model client
```

## 2. Create the business database

```bash
psql -d postgres -c "CREATE DATABASE refund_demo"
```

The example uses two databases by default, on the server and as the user of the variables above. `refund_demo` (`postgresql+psycopg:///refund_demo`) is the business database. It holds the example's tables (`orders`, `refunds`), Dory's row for each committed workflow (`dory_meta.completion`) and the datasource's tables in schema `dbos`. `refund_demo_dbos_sys` (`postgresql+psycopg:///refund_demo_dbos_sys`) is DBOS's system database, which DBOS creates at the first launch. To use other databases, set `DORY_DATABASE_URL` and `DORY_SYSTEM_DATABASE_URL` to their SQLAlchemy URLs, for example `postgresql+psycopg://dory@db.example.com:5432/other_db`. SQLite files (`sqlite:///refund_business.sqlite`, `sqlite:///refund_sys.sqlite`) work too, but only for tests.

## 3. Run the workflow

```bash
cd dory-dbos/examples
DORY_LOG_LEVEL=DEBUG python refund_agent.py
```

The last line is the workflow's result, `{'amount_cents': 40000}`. The script:

- starts the fake model server;
- creates the tables and order `o-42` if they are missing;
- launches DBOS, which migrates its system database and creates `dory_meta.completion`;
- runs the workflow under the workflow ID `refund-0001`.

`DORY_LOG_LEVEL` sets DBOS's log level (INFO by default). At DEBUG, the lines that start with `Dory refund-0001` show what Dory did; they appear among DBOS's own DEBUG lines. Below, DBOS's prefix of time, level and source is left out:

```text
Dory refund-0001 SPECULATE run the function
Dory refund-0001 SPECULATE run outside V 0:read_order: {"amount_cents":40000,"customer_id":"c-17"}
Dory refund-0001 SPECULATE execute 1:propose_refund
Dory refund-0001 SPECULATE result 1:propose_refund: {"amount_cents":40000}
Dory refund-0001 SPECULATE run outside V 2:create_refund: null
Dory refund-0001 SPECULATE run outside V 3:read_refund_total: 40000
Dory refund-0001 SPECULATE execute 4:review_refund
Dory refund-0001 SPECULATE result 4:review_refund: {"amount_cents":40000}
Dory refund-0001 SPECULATE execute 5:apply_cap
Dory refund-0001 SPECULATE result 5:apply_cap: 40000
Dory refund-0001 SPECULATE trace complete
Dory refund-0001 VALIDATE begin V
Dory refund-0001 VALIDATE run in V 0:read_order
Dory refund-0001 VALIDATE take recorded output 1:propose_refund
Dory refund-0001 VALIDATE run in V 2:create_refund
Dory refund-0001 VALIDATE run in V 3:read_refund_total
Dory refund-0001 VALIDATE take recorded output 4:review_refund
Dory refund-0001 VALIDATE take recorded output 5:apply_cap
Dory refund-0001 VALIDATE run in V 6:dory.complete
Dory refund-0001 VALIDATE commit
Dory refund-0001 committed in attempt 1
```

The number before a name is the call's position. The two phases are:

- **Speculate** (`SPECULATE`) runs the workflow function outside V and logs each result. Each Data call runs in a SERIALIZABLE transaction that first runs the earlier Data calls again, so call 3 sees the refund of call 2; the transaction is then rolled back. Each model step asks the model once, about a second each with the fake server.
- **Validate** (`VALIDATE`) runs the function again in V, a single SERIALIZABLE transaction. The Data calls run in V, and the Reason calls take their recorded answers without asking the model. Every request is the same, so V commits the refund. The last call, `dory.complete`, is Dory's own: it records the workflow's output in the same transaction.

## 4. Look at the outcome

```bash
psql -d refund_demo -c "SELECT * FROM refunds"
psql -d refund_demo -c "SELECT tenant_id, workflow_id, status, convert_from(output, 'UTF8') AS output
                        FROM dory_meta.completion"
psql -d refund_demo_dbos_sys -c "SELECT workflow_uuid, name, status FROM dbos.workflow_status"
psql -d refund_demo_dbos_sys -c "SELECT count(*) AS steps FROM dbos.operation_outputs"
```

```
 workflow_id | customer_id | amount_cents
-------------+-------------+--------------
 refund-0001 | c-17        |        40000

 tenant_id | workflow_id | status  |         output
-----------+-------------+---------+------------------------
 shop      | refund-0001 | SUCCESS | {"amount_cents":40000}

 workflow_uuid |     name     | status
---------------+--------------+---------
 refund-0001   | refund_agent | SUCCESS

 steps
-------
     6
```

The row in `dory_meta.completion` was written in V, so it is there exactly when the refund is. DBOS records the workflow's status and a row for each call that completed outside V, six here: after a crash, DBOS recovers the workflow and Dory takes those results instead of executing the calls again.

If you run the script again, it prints the same result and runs nothing. DBOS finds `refund-0001` already SUCCESS (at DEBUG: `Workflow refund-0001 already run with status SUCCESS`), and `refunds` still holds one row. Even without DBOS's record (after dropping the system database), Dory finds its own row in `dory_meta.completion` and returns the recorded output.

## 5. A concurrent refund: a changed request, repair

The script runs one workflow at a time, so nothing it read ever changes. `tests/test_refund.py` runs the same workflow while another workflow commits a refund of 30000 for the same customer while the review is asked. It needs pytest and a disposable database; each test creates and drops a schema of its own there:

```bash
pip install pytest pytest-timeout
psql -d postgres -c "CREATE DATABASE dory_test"
cd dory-dbos
DORY_LOG_LEVEL=DEBUG DORY_TEST_DATABASE_URL=postgresql+psycopg://dory@db.example.com:5432/dory_test \
  python -m pytest -q tests/test_refund.py -k postgresql
```

The Dory lines, with the test's function names shortened:

```text
Dory refund-b9ad3596 SPECULATE run the function
Dory refund-b9ad3596 SPECULATE run outside V 0:read_order: {"amount_cents":40000,"customer_id":"c-17"}
Dory refund-b9ad3596 SPECULATE execute 1:propose_refund
Dory refund-b9ad3596 SPECULATE result 1:propose_refund: {"amount_cents":40000}
Dory refund-b9ad3596 SPECULATE run outside V 2:create_refund: null
Dory refund-b9ad3596 SPECULATE run outside V 3:read_refund_total: 40000
Dory refund-b9ad3596 SPECULATE execute 4:review_refund
Dory refund-b9ad3596 SPECULATE result 4:review_refund: {"amount_cents":40000}
Dory refund-b9ad3596 SPECULATE execute 5:apply_cap
Dory refund-b9ad3596 SPECULATE result 5:apply_cap: 40000
Dory refund-b9ad3596 SPECULATE trace complete
Dory refund-b9ad3596 VALIDATE begin V
Dory refund-b9ad3596 VALIDATE run in V 0:read_order
Dory refund-b9ad3596 VALIDATE take recorded output 1:propose_refund
Dory refund-b9ad3596 VALIDATE run in V 2:create_refund
Dory refund-b9ad3596 VALIDATE run in V 3:read_refund_total
Dory refund-b9ad3596 VALIDATE changed 3:read_refund_total: recorded 40000, now 70000
Dory refund-b9ad3596 VALIDATE request changed 4:review_refund: recorded ...mount_cents":40000},40000],"kwargs":{},"version":"review-v1"..., now ...mount_cents":40000},70000],"kwargs":{},"version":"review-v1"...
Dory refund-b9ad3596 VALIDATE deviation at call 4: roll back V
Dory refund-b9ad3596 REPAIR run the function from call 4
Dory refund-b9ad3596 REPAIR claim 0:read_order
Dory refund-b9ad3596 REPAIR claim 1:propose_refund
Dory refund-b9ad3596 REPAIR claim 2:create_refund
Dory refund-b9ad3596 REPAIR claim 3:read_refund_total
Dory refund-b9ad3596 REPAIR execute 4:review_refund
Dory refund-b9ad3596 REPAIR result 4:review_refund: {"amount_cents":20000}
Dory refund-b9ad3596 REPAIR execute 5:apply_cap
Dory refund-b9ad3596 REPAIR result 5:apply_cap: 20000
Dory refund-b9ad3596 REPAIR run outside V 6:adjust_refund: null
Dory refund-b9ad3596 REPAIR trace complete
Dory refund-b9ad3596 VALIDATE begin V
Dory refund-b9ad3596 VALIDATE run in V 0:read_order
Dory refund-b9ad3596 VALIDATE take recorded output 1:propose_refund
Dory refund-b9ad3596 VALIDATE run in V 2:create_refund
Dory refund-b9ad3596 VALIDATE run in V 3:read_refund_total
Dory refund-b9ad3596 VALIDATE take recorded output 4:review_refund
Dory refund-b9ad3596 VALIDATE take recorded output 5:apply_cap
Dory refund-b9ad3596 VALIDATE run in V 6:adjust_refund
Dory refund-b9ad3596 VALIDATE run in V 7:dory.complete
Dory refund-b9ad3596 VALIDATE commit
Dory refund-b9ad3596 committed in attempt 2
```

Step by step:

1. In V, `read_refund_total` reads 70000 instead of 40000. That alone decides nothing: V has the current value.
2. `review_refund` gets the new total as an argument, so its request is another one. The recorded answer does not count, and V is rolled back before the model is asked.
3. Repair runs the function again outside V. Calls 0 to 3 keep the results they had in V. The review is asked with the new total and lowers the refund to 20000, `apply_cap` keeps it, and `adjust_refund` writes it.
4. In the second V every request is the recorded one, and it commits.

The customer's refunds are now 20000 and 30000, 50000 in all. The proposal step ran once, the review step and `apply_cap` twice.

## Other events

At DEBUG, Dory also logs:

- a V that hit a serialization failure and runs again (`VALIDATE 40001: validate again in 41 ms`);
- a transaction outside V that met a conflict or a lock timeout (`SPECULATE 40001 outside V, wait 150 ms 2:create_refund`);
- every failed try of a model step (`Dory LLM call: try 1 failed: TimeoutError: ...`);
- a lost commit acknowledgement, which Dory resolves (`VALIDATE commit acknowledgement lost: resolving`);
- the reason a workflow fails (`fails: DoryError: ATTEMPTS_EXHAUSTED: ...`).

## Start over

```bash
psql -d postgres -c "DROP DATABASE refund_demo" -c "DROP DATABASE refund_demo_dbos_sys"
```

Then repeat step 2. Drop both databases: `dory_meta.completion` in the business database also remembers `refund-0001`.

## Use a real model

Point the script at any OpenAI-compatible chat completions API with these variables; the fake server is then not started:

| Variable | Meaning | Default |
| --- | --- | --- |
| `DORY_LLM_BASE_URL` | the API's base URL, for example `https://api.openai.com/v1` or a local vLLM server | OpenAI's |
| `DORY_LLM_API_KEY` | the API key (`OPENAI_API_KEY` works too) | none |
| `DORY_LLM_MODEL` | the model name | `gpt-5.4-mini` |
| `DORY_FAKE_LLM_LATENCY` | the fake server's latency range in seconds, `low,high` | `0.5,1.5` |

```bash
export DORY_LLM_API_KEY='...' DORY_LLM_MODEL=gpt-5.4-mini
DORY_LOG_LEVEL=DEBUG python refund_agent.py
```

Use a new workflow ID or start over first: `refund-0001` returns its recorded outcome without asking the model. A real model words its answers its own way; as long as they follow the requested JSON, the workflow commits the same refunds, and the steps' results in the DEBUG lines are the parsed amounts.

## Checked by the tests

`tests/test_examples.py` runs the script as steps 3 and 4 do, in new processes, against the fake model server with a short latency, with `DORY_DATABASE_URL` and `DORY_SYSTEM_DATABASE_URL` set to SQLite files and, with `DORY_TEST_DATABASE_URL`, to two new PostgreSQL databases that it drops afterwards. It checks what they print, the Dory events and the refunds, and on PostgreSQL also `dory_meta.completion`, DBOS's records of the calls and the run without DBOS's record. `tests/test_fake_llm.py` checks the fake server with the `openai` client and `ChatOpenAI`, and shows in its request log that validate never asks the model and repair asks again only from the deviation on.
