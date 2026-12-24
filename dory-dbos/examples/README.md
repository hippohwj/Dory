# Running the refund example on PostgreSQL

`refund_agent.py` is the refund agent of design §5, the case of DBOS's reliable-refunds-langchain demo, written as a Dory workflow. This page runs it on PostgreSQL and shows what to look at. `../../dory-langgraph/examples/` has the same agent written for LangGraph, which hosts Dory beside DBOS.

## The workflow

`refund_agent(customer_id, order_id)` refunds an order and keeps each customer's refunds within 50000 cents:

| Step | Kind | Function | What it does | Parents |
| --- | --- | --- | --- | --- |
| 0 | db step | `read_order` | reads the order: customer `c-17`, 40000 cents | none |
| 1 | compute step | `propose_refund` | asks the model for a refund amount | 0 |
| 2 | db step | `create_refund` | inserts the refund under the workflow ID | 1, and 0 before it |
| 3 | db step | `read_refund_total` | sums the customer's refunds, this one included | 2 before it (reads its row) |
| 4 | compute step | `review_refund` | asks the model to review the amount against the 50000 cap | 1, 3 |
| 5 | compute step | `apply_cap` | enforces the cap in code, whatever the model answered | 1, 3, 4 |
| 6 | db step | `adjust_refund` | writes the lower amount, only when it changed | 5, and 3 before it |

No call names its parents: Dory finds them. A step call returns its result as DBOS would, and Dory records which step it came from; the results a call gets, or values taken out of them such as `proposal["amount_cents"]`, make the steps they came from its parents. A db step also has the db step before it as a parent, since it may read that step's rows: `read_refund_total` reads the refund `create_refund` wrote. When validate finds a deviation, repair runs again only the steps it affects, that is the deviated step and its descendants; it claims the others without executing them. A value the workflow code computes from results is a new value, which carries no lineage, as with Spark's RDDs, so the amount is computed by a step, `apply_cap`: it comes from that step, whose parents are steps 1, 3 and 4. Computed in plain code instead, the amount would carry no lineage, and the workflow would run the same: `adjust_refund`, as a db step, still follows `read_refund_total`.

The two model steps, `propose_refund` and `review_refund`, call a chat model through the OpenAI Python client (`openai`), over the chat completions API. Each is an `@DBOS.step(dory=True)` function that takes the model's name and its data as arguments, sends a prompt and parses a JSON reply; a reply in another format, or an API error such as a rate limit, fails that try and the step tries again as `compute_retry` in `DBOSConfig["dory"]` says, set once for the application (up to 3 tries, each counted in Dory's step budget). The cap is a business rule, so `apply_cap`, a compute step without a model, also enforces it in code, whatever the model answers.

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

The example uses two databases by default, on the server and as the user of the variables above. `refund_demo` (`postgresql+psycopg:///refund_demo`) is the business database. It holds the example's tables (`orders`, `refunds`), Dory's workflow status (`dory_meta.workflow_status`) and the datasource's tables in schema `dbos`. `refund_demo_dbos_sys` (`postgresql+psycopg:///refund_demo_dbos_sys`) is DBOS's system database, which DBOS creates at the first launch. To use other databases, set `DORY_DATABASE_URL` and `DORY_SYSTEM_DATABASE_URL` to their SQLAlchemy URLs, for example `postgresql+psycopg://dory@db.example.com:5432/other_db`. SQLite files (`sqlite:///refund_business.sqlite`, `sqlite:///refund_sys.sqlite`) work too, but only for tests.

## 3. Run the workflow

```bash
cd dory-dbos/examples
DORY_LOG_LEVEL=DEBUG python refund_agent.py
```

The last line is the workflow's result, `{'amount_cents': 40000}`. The script:

- starts the fake model server;
- creates the tables and order `o-42` if they are missing;
- launches DBOS, which migrates its system database and creates `dory_meta`;
- runs the workflow under the workflow ID `refund-0001`.

`DORY_LOG_LEVEL` sets DBOS's log level (INFO by default). At DEBUG, the lines that start with `Dory refund-0001` show what Dory did; they appear among DBOS's own DEBUG lines. Below, DBOS's prefix of time, level and source is left out:

```
Dory refund-0001 taken by execution 0e52356c-0bb5-488d-9f64-bc3e4f6efbaf
Dory refund-0001 a1 PREPARE run the function
Dory refund-0001 a1 PREPARE run outside V 0:read_order: {"amount_cents":40000,"customer_id":"c-17"}
Dory refund-0001 a1 PREPARE execute 1:propose_refund
Dory refund-0001 a1 PREPARE result 1:propose_refund: {"amount_cents":40000}
Dory refund-0001 a1 PREPARE run outside V 2:create_refund: null
Dory refund-0001 a1 PREPARE run outside V 3:read_refund_total: 40000
Dory refund-0001 a1 PREPARE execute 4:review_refund
Dory refund-0001 a1 PREPARE result 4:review_refund: {"amount_cents":40000}
Dory refund-0001 a1 PREPARE execute 5:apply_cap
Dory refund-0001 a1 PREPARE result 5:apply_cap: 40000
Dory refund-0001 a1 PREPARE memo complete
Dory refund-0001 a1 VALIDATE begin V
Dory refund-0001 a1 VALIDATE replay 0:read_order
Dory refund-0001 a1 VALIDATE take recorded output 1:propose_refund
Dory refund-0001 a1 VALIDATE replay 2:create_refund
Dory refund-0001 a1 VALIDATE replay 3:read_refund_total
Dory refund-0001 a1 VALIDATE take recorded output 4:review_refund
Dory refund-0001 a1 VALIDATE take recorded output 5:apply_cap
Dory refund-0001 a1 VALIDATE commit
Dory refund-0001 committed SUCCESS in attempt 1
```

In these lines, `a1` is attempt 1 and the number before a step's name is its step ID. The two phases are:

- **prepare** (`PREPARE`) runs the workflow function outside V and logs each result. Each db step runs in a SERIALIZABLE transaction that first re-executes the earlier db steps, so step 3 sees the refund of step 2; the transaction is then rolled back. Each model step asks the model once, about a second each with the fake server, and `apply_cap` computes the capped amount.
- **validate** (`VALIDATE`) opens V, a single SERIALIZABLE transaction. It replays the db steps with their recorded inputs and takes the compute steps' recorded outputs without asking the model. Every result matches, so V commits the refund and the outcome together.

## 4. Look at the outcome

```bash
psql -d refund_demo -c "SELECT * FROM refunds"
psql -d refund_demo -c "SELECT tenant_id, workflow_id, status, attempts_used, step_executions_used,
                               convert_from(output_bytes, 'UTF8') AS output FROM dory_meta.workflow_status"
psql -d refund_demo_dbos_sys -c "SELECT workflow_uuid, name, status FROM dbos.workflow_status"
psql -d refund_demo_dbos_sys -c "SELECT count(*) AS steps FROM dbos.operation_outputs"
```

```
 workflow_id | customer_id | amount_cents
-------------+-------------+--------------
 refund-0001 | c-17        |        40000

 tenant_id | workflow_id | status  | attempts_used | step_executions_used |         output
-----------+-------------+---------+---------------+----------------------+------------------------
 shop      | refund-0001 | SUCCESS |             1 |                    3 | {"amount_cents":40000}

 workflow_uuid |     name     | status
---------------+--------------+---------
 refund-0001   | refund_agent | SUCCESS

 steps
-------
     6
```

`step_executions_used` counts the compute step executions; there are three. DBOS records the workflow's status and a row for each step Dory completed outside V: after a crash, DBOS recovers the workflow and Dory takes those results instead of executing the steps again.

If you run the script again, it prints the same result and runs nothing. DBOS finds `refund-0001` already SUCCESS (at DEBUG: `Workflow refund-0001 already run with status SUCCESS`), and `refunds` still holds one row. Even without DBOS's record (after dropping the system database), Dory finds its own row in `dory_meta` and returns the recorded outcome (`Dory refund-0001 is SUCCESS already: return the recorded outcome`).

## 5. A concurrent refund: validate misses, repair

The script runs one workflow at a time, so validate always matches. `tests/test_refund.py` runs the same workflow while another workflow commits a refund of 30000 for the same customer during prepare. It needs pytest and a disposable database; each test creates and drops a schema of its own there:

```bash
pip install pytest pytest-timeout
psql -d postgres -c "CREATE DATABASE dory_test"
cd dory-dbos
DORY_LOG_LEVEL=DEBUG DORY_TEST_DATABASE_URL=postgresql+psycopg://dory@db.example.com:5432/dory_test \
  python -m pytest -q tests/test_refund.py -k postgresql
```

The Dory lines, with the test's function names shortened:

```
Dory refund-cf3cb5ae taken by execution 4c7be176-f3ff-461e-bdb5-2460356f4a19
Dory refund-cf3cb5ae a1 PREPARE run the function
Dory refund-cf3cb5ae a1 PREPARE run outside V 0:read_order: {"amount_cents":40000,"customer_id":"c-17"}
Dory refund-cf3cb5ae a1 PREPARE execute 1:propose_refund
Dory refund-cf3cb5ae a1 PREPARE result 1:propose_refund: {"amount_cents":40000}
Dory refund-cf3cb5ae a1 PREPARE run outside V 2:create_refund: null
Dory refund-cf3cb5ae a1 PREPARE run outside V 3:read_refund_total: 40000
Dory refund-cf3cb5ae a1 PREPARE execute 4:review_refund
Dory refund-cf3cb5ae a1 PREPARE result 4:review_refund: {"amount_cents":40000}
Dory refund-cf3cb5ae a1 PREPARE execute 5:apply_cap
Dory refund-cf3cb5ae a1 PREPARE result 5:apply_cap: 40000
Dory refund-cf3cb5ae a1 PREPARE memo complete
Dory refund-cf3cb5ae a1 VALIDATE begin V
Dory refund-cf3cb5ae a1 VALIDATE replay 0:read_order
Dory refund-cf3cb5ae a1 VALIDATE take recorded output 1:propose_refund
Dory refund-cf3cb5ae a1 VALIDATE replay 2:create_refund
Dory refund-cf3cb5ae a1 VALIDATE replay 3:read_refund_total
Dory refund-cf3cb5ae a1 VALIDATE miss 3:read_refund_total: recorded 40000, now 70000
Dory refund-cf3cb5ae a1 VALIDATE skip 4:review_refund: a parent is affected
Dory refund-cf3cb5ae a1 VALIDATE skip 5:apply_cap: a parent is affected
Dory refund-cf3cb5ae a1 VALIDATE deviation at step 3: roll back V
Dory refund-cf3cb5ae a1 REPAIR run the function, deviations at steps 3
Dory refund-cf3cb5ae a1 REPAIR claim 0:read_order
Dory refund-cf3cb5ae a1 REPAIR claim 1:propose_refund
Dory refund-cf3cb5ae a1 REPAIR claim 2:create_refund
Dory refund-cf3cb5ae a1 REPAIR affected 3:read_refund_total: it deviated
Dory refund-cf3cb5ae a1 REPAIR run outside V 3:read_refund_total: 70000
Dory refund-cf3cb5ae a1 REPAIR affected 4:review_refund: a parent is affected
Dory refund-cf3cb5ae a1 REPAIR execute 4:review_refund
Dory refund-cf3cb5ae a1 REPAIR result 4:review_refund: {"amount_cents":20000}
Dory refund-cf3cb5ae a1 REPAIR affected 5:apply_cap: a parent is affected
Dory refund-cf3cb5ae a1 REPAIR execute 5:apply_cap
Dory refund-cf3cb5ae a1 REPAIR result 5:apply_cap: 20000
Dory refund-cf3cb5ae a1 REPAIR affected 6:adjust_refund: a parent is affected
Dory refund-cf3cb5ae a1 REPAIR run outside V 6:adjust_refund: null
Dory refund-cf3cb5ae a1 REPAIR memo complete
Dory refund-cf3cb5ae a1 VALIDATE begin V
Dory refund-cf3cb5ae a1 VALIDATE replay 0:read_order
Dory refund-cf3cb5ae a1 VALIDATE take recorded output 1:propose_refund
Dory refund-cf3cb5ae a1 VALIDATE replay 2:create_refund
Dory refund-cf3cb5ae a1 VALIDATE replay 3:read_refund_total
Dory refund-cf3cb5ae a1 VALIDATE take recorded output 4:review_refund
Dory refund-cf3cb5ae a1 VALIDATE take recorded output 5:apply_cap
Dory refund-cf3cb5ae a1 VALIDATE replay 6:adjust_refund
Dory refund-cf3cb5ae a1 VALIDATE commit
Dory refund-cf3cb5ae committed SUCCESS in attempt 1
```

Step by step:

1. validate replays `read_refund_total` and gets 70000 instead of the recorded 40000. It skips `review_refund` and `apply_cap`, which depend on it, and goes on with the steps that do not; here there are none left.
2. V is rolled back before any model call.
3. repair runs the function again outside V on a new memo. It claims steps 0–2 from the old memo. Step 3 deviated and runs again; steps 4 to 6 depend on it, so they are affected and execute too: the review now lowers the refund to 20000, `apply_cap` keeps it, and step 6 writes it. A step after the deviation that does not depend on it would be claimed as well, and an affected compute step whose input did not change would reuse its old output.
4. The second validate matches every step and commits.

The customer's refunds are now 20000 and 30000, 50000 in all. The proposal step ran once, the review step and `apply_cap` twice.

## Other events

At DEBUG, Dory also logs:

- a validate that hit a serialization failure and runs again (`VALIDATE 40001: validate again in 0.05s`);
- an attempt that ran out of validations (`validate failed 5 times: the attempt ends`);
- every failed try of a compute step (`try 1 failed 4:review_refund: TimeoutError: ...`);
- a second execution waiting for the one running in the same process;
- a lost commit acknowledgement and how it was resolved;
- the reason a workflow fails (`fails: BUDGET_EXHAUSTED: ...`).

## Start over

```bash
psql -d postgres -c "DROP DATABASE refund_demo" -c "DROP DATABASE refund_demo_dbos_sys"
```

Then repeat step 2. Drop both databases: `dory_meta.workflow_status` in the business database also remembers `refund-0001`.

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

`tests/test_examples.py` runs the script as steps 3 and 4 do, in new processes, against the fake model server with a short latency, with `DORY_DATABASE_URL` and `DORY_SYSTEM_DATABASE_URL` set to SQLite files and, with `DORY_TEST_DATABASE_URL`, to two new PostgreSQL databases that it drops afterwards. It checks what they print, the Dory events and the refunds, and on PostgreSQL also `dory_meta`, the missing step checkpoints and the run without DBOS's record. `tests/test_fake_llm.py` checks the fake server with the `openai` client and `ChatOpenAI`, and shows in its request log that validate never asks the model and repair asks again only from the deviation on.
