# Dory in DBOS

DBOS hosts Dory here. This directory is the DBOS Python SDK: the `dbos` package of [dbos-transact-py](https://github.com/dbos-inc/dbos-transact-py) at 61426cb (MIT, see `LICENSE`), with Dory's DBOS adapter added. It installs as `dbos` and replaces the upstream package. The core is the `dory` package in `../dory-core`, which imports nothing from DBOS.

```bash
pip install -e dory-core -e dory-dbos
```

`examples/README.md` runs the refund example on PostgreSQL step by step: the workflow, whose model steps call a chat model over the OpenAI API (a fake model server by default, or a real model), its log, what it leaves in the databases, and a concurrent refund that changes a request and makes repair run.

Only the package was copied; DBOS's tests, CI and docs were not.

## Writing an agent

A Dory application is an ordinary DBOS application with three changes:

| Change | Code |
| --- | --- |
| Configure Dory | `DBOS(config={..., "dory": {"database_url": DSN, "tenant_id": "shop"}})` |
| Mark the agent workflow | `@DBOS.workflow()` becomes `@DBOS.workflow(dory=True)` |
| Mark the model calls | `@DBOS.step()` becomes `@DBOS.step(dory=True)` |

A model call is a Reason call: Dory may execute it more than once, and in V it takes the recorded result without calling it, so it must have no side effects and take everything its answer depends on as arguments, the model included (its name, or a chat model object such as `ChatOpenAI`). Its version marks the prompt, model or logic behind it and is part of its request. By default it is a digest of the function's code: its bytecode, the constants in it such as the prompt text, the names it uses and its plain default arguments. A step whose behaviour depends on something the digest cannot see, such as a prompt file or a model chosen by configuration, declares one: `@DBOS.step(dory={"version": "review-v2"})`.

`dory.FakeLLMServer` is a fake model server for examples and tests. It answers the OpenAI chat completions API over HTTP, so a step calls it with a real client (the `openai` SDK, LangChain's `ChatOpenAI`) exactly as it would call a model; only the base URL differs. The answers come from a function you give it, after a latency drawn from a range (0.5 to 1.5 seconds by default); `fail_next(n, 429)` answers the next requests with a rate limit or another HTTP error, and `requests` keeps every request received:

```python
with dory.FakeLLMServer(lambda request: '{"amount_cents": 40000}') as server:
    llm = ChatOpenAI(model="m1", base_url=server.base_url, api_key="fake", max_retries=0)
```

Database access stays the same: `@ds.transaction()` functions with SQL run through `ds.sql_session()`. Inside a Dory workflow such a transaction runs in a savepoint of Dory's single SERIALIZABLE transaction, not in a database transaction of its own. Everything the workflow writes commits once, after validation, or not at all.

There `ds.sql_session()` is a controlled session. Ending or reconfiguring the transaction (`commit()`, `rollback()`, `begin()`, the step's own savepoint, an isolation level, execution options for the connection, rebinding the session, the physical or DBAPI connection) fails the workflow with `UNSUPPORTED`. `connection()`, `get_bind()` and `bind` return a controlled connection; a statement still takes execution options of its own, as in `execute(stmt, execution_options=...)`. `begin_nested()` savepoints work but must end before the function returns, and they do not hand out their connection either, `close()` only detaches the ORM objects, and pending ORM writes are flushed when the function returns. Deferred constraints are checked when the function returns, and keep their declared mode in the next transaction. Dory parses no SQL, so a `COMMIT` written in the SQL itself cannot be refused beforehand. On PostgreSQL a commit guard makes it fail instead: each business transaction holds two equal rows in a temp table whose unique constraint is checked at COMMIT, and only Dory removes them, right before it commits V (the business database role needs the TEMPORARY privilege, which PostgreSQL grants to everyone by default). The failed `COMMIT` rolls everything back, the step's further statements are refused, and the workflow fails with `UNSUPPORTED`. For the same reason `SET CONSTRAINTS ALL IMMEDIATE` is refused; name the constraints to check. SQLite has no guard: there a raw `COMMIT` is found only after the function returns, when it has already committed.

A Dory workflow may be async. Its async model steps can then run in parallel, with `asyncio.gather` or a `TaskGroup`: each call is numbered when it starts, and asyncio starts them in the order they were created, so every run numbers them alike. Data calls stay sync `@ds.transaction()` functions; they run one at a time, each seeing the writes of the ones before it. Step calls from another thread (such as `asyncio.to_thread`) and `AsyncSQLAlchemyDatasource` transactions are refused.

Dory's own failures (`UNSUPPORTED`, `SIZE_LIMIT`, `ATTEMPTS_EXHAUSTED`, `DEADLINE_EXCEEDED`, `CANCELLED`, ...) fail the workflow even when the workflow function catches the `DoryError`: every later call of that run raises it again, and the run ends with it. A model step is retried as its `@DBOS.step` options say or, when they allow no retries, as the setting `compute_retry` says, which the application sets once (`{"max_attempts": 3, "interval_seconds": 1.0}`; a step that must not be retried says `retries_allowed=True, max_attempts=1`). A result over `max_result_bytes` fails the workflow at once. A step that still fails gives the workflow function a `dory.ReasonCallError` holding only the exception's class name and first message line, as a failed transaction gives a `dory.DataCallError`. Such an error is a result like any other: V takes it for the same request. An exception that the workflow function itself raises in V rolls V back and is DBOS's error of the workflow, as it is without Dory.

Before Dory compares or records a call's input or result, it keeps only the fields that affect the result. LangChain objects have rules of their own: messages keep their type, content, name and tool calls but lose their IDs, response metadata and token usage; chat models keep their provider and configuration but lose timeouts, retries, streaming switches and credentials; tools keep the name, description and parameter schema the model sees. A message comes back to the workflow function as a message built from the kept fields. Other objects can be given a rule with `dory.register_projection(type, rule)`.

Dory has its own terms, and DBOS's map onto them:

| Dory | DBOS |
| --- | --- |
| Dory workflow, workflow ID | `@DBOS.workflow(dory=True)` workflow, its workflow ID |
| Data call: SQL on the business database | an `@ds.transaction()` call |
| Reason call: no database access, usually one model call | an `@DBOS.step(dory=True)` call |

A call of a step or transaction function returns its result as DBOS would. The trace, every call's request and result by position, is in memory. The calls that complete outside V are recorded as DBOS records its own steps, in `operation_outputs` of the system database: each is a row (so `DBOS.list_workflow_steps` lists them), whose output is Dory's record of the call, its position, a digest of its request and its result. A repair that gives a call another result adds a row, and the last row of a position holds.

**After a crash** DBOS recovers the workflow like any other, and Dory goes on from those rows: the recovery takes the recorded results and executes from the first call that had not completed. What they say may be out of date by then; V runs every transaction and compares every request, as always. A workflow that had committed returns its recorded output. An execution that DBOS has replaced can record nothing any more and ends at its next call. `DBOS.fork_workflow` copies the rows, so a fork takes the calls before it too.

## How a Dory workflow runs

1. **Speculate** runs the workflow function outside V. Each transaction function runs in a new SERIALIZABLE database transaction that first runs the workflow's earlier ones again, so it sees the workflow's own writes, and is then rolled back; model steps execute with no database transaction open.
2. **Validate** runs the function again inside V, a SERIALIZABLE transaction: the transaction functions execute in V, and a model step takes its recorded output as long as its request (its name, version and arguments) is the same, byte for byte. When the function returns, V commits its writes together with a row that says the workflow is complete. V skips the function's own code as long as every transaction function returns what it returned outside V, since the function would only make the same calls again. At the first one that returns something else V begins again and runs the function.
3. At the first model step whose request is another one, V is rolled back, before the step executes, and **repair** runs the function again outside V: the calls before that step keep their results, the ones from it on execute. Then validate runs again.

A V that PostgreSQL aborts (40001, 40P01) runs again on the same trace, after a wait that grows. After `K` failed validations (100) the workflow fails with `ATTEMPTS_EXHAUSTED`, and past `deadline_seconds` with `DEADLINE_EXCEEDED`.

The function runs again in every repair, and in V when what it read has changed, so its code outside the steps must make the same calls when the steps give the same results, and must not wait for a service.

## What Dory changes in DBOS

| File | Change |
| --- | --- |
| `_dory_adapter.py` (new) | The only place where DBOS's data meets Dory: it turns the DBOS context, datasource and step options into the arguments of Dory's interface (`dory/_runtime.py` and `dory/once.py` in `../dory-core`), records the completed calls, and hands Dory's log records to DBOS's logger |
| `_core.py` | The function of a Dory workflow, sync or async, called, started, dequeued or recovered, goes to Dory. Inside a Dory workflow, `@DBOS.step`, `DBOS.run_step` and `DBOS.run_step_async` go to Dory as Reason calls |
| `_datasource.py` | Inside a Dory workflow, `run_tx_step` goes to Dory as a Data call, and an `AsyncSQLAlchemyDatasource` transaction is refused |
| `_context.py` | Taking a function id in a Dory workflow is refused, which stops every other DBOS operation (child workflows, send, sleep, ...) before it has any effect |
| `_dbos.py`, `_dbos_config.py`, `_registrations.py` | The `dory` options on `DBOS.workflow` and `DBOS.step`, the `dory` config entry, Dory made at launch, and a cancellation that reaches Dory too |

Dory keeps one row for each completed workflow in `dory_meta.completion` on the business database, because it must commit in V together with the workflow's writes. Its key is the tenant and the workflow ID, so a workflow commits at most once: of two executions the second one's insert fails, its V is rolled back, and it returns the recorded output. `DBOS.cancel_workflow` inserts a row that says CANCELLED, after which no V can commit. A failure is recorded by DBOS only. `DBOS.launch()` creates the table unless `run_migrations` is off (`dory.migrate(database_url, engine_kwargs)` does it at deployment).

When the connection is lost while V commits, Dory ends V's session on the server from a new connection (`pg_terminate_backend`, matched by pid and start time), so that it has either committed or been rolled back, and then looks for the workflow's row. If the database stays out of reach (`resolve_timeout_seconds`), the outcome is unknown: Dory raises `UNKNOWN_OUTCOME`, but DBOS records nothing. It leaves the workflow PENDING and enqueues it again after `recovery_delay_seconds`, as a recovery would; the new execution under the same workflow ID returns the committed output, or runs the workflow. Each dispatch counts against DBOS's limit on recovery attempts.

## Configuration and deployment

Dory's settings are the `dory` entry of `DBOSConfig` (`DorySettings`, defaults in `dory/_config.py` in `../dory-core`); an unknown key fails at launch. `database_url` names the business database and `tenant_id` the tenant; the business database is PostgreSQL (tested with 16), and SQLite is for the examples and tests only. The adapter's own keys are `tenant_id`, `compute_retry` (`max_attempts`, `interval_seconds`, `backoff_rate`) and `recovery_delay_seconds`; the others are Dory's (`../dory-core/README.md`): `K`, `deadline_seconds`, the optimizations `repair_mode`, `early_validation` and `skip_read_only`, the waits, timeouts and size limits, and `engine_kwargs`.

At DEBUG (DBOSConfig `log_level`, which DBOS also sets on Dory's `dory` logger), Dory logs what each workflow does, one line per event, each starting with `Dory <workflow ID>`: each call and its result outside V, each call that runs in V, each changed result and changed request there, failed tries, conflicts, the commit, and why a workflow fails.

Dory opens its own SQLAlchemy engine on `database_url`; V and the transactions outside V use it. On PostgreSQL its defaults are those of DBOS's system database engine: a pool of 20 connections with no overflow, a 30-second pool timeout, a ping before each checkout, a 10-second connect timeout, and the application name `dory`. `engine_kwargs` holds `create_engine()` keyword arguments that override them (`connect_args` key by key), and a connection parameter in the URL (`?sslmode=require&application_name=...`) overrides its default too; with a `poolclass` of their own the pool defaults are left out. Credentials and TLS settings go in the URL or in `connect_args`. The engine of an `SQLAlchemyDatasource` is the application's and keeps its own settings; Dory uses it only to check that the datasource names the business database.

The business database role needs:

- the TEMPORARY privilege, for the commit guard (granted to everyone by default);
- at deployment, CREATE on the database for the `dory_meta` schema, unless that schema exists: run `dory.migrate(database_url, engine_kwargs)` with a role that has it, and launch with `run_migrations` off (DBOS then only verifies its system database, so migrate that at deployment too);
- nothing for ending a lost V's session: Dory ends it as the role that opened it.

## Tests

`tests/` needs pytest and pytest-timeout, and a disposable PostgreSQL 16 database; the tests that call a chat model over HTTP need langchain-openai, and those with LangChain's objects also `dory-langgraph`, which has the rules for them (they are skipped without). Set `DORY_TEST_DATABASE_URL` to its SQLAlchemy URL and run pytest; without it the PostgreSQL tests are skipped. `DORY_LOG_LEVEL=DEBUG` shows Dory's events:

```bash
DORY_TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB python -m pytest -q tests
```

| File | What it covers |
| --- | --- |
| `test_refund.py` | the refund example through DBOS, with a concurrent refund that changes a request |
| `test_examples.py` | the example script as `examples/README.md` runs it, in new processes, on SQLite and on two new PostgreSQL databases (the role must be allowed to create databases) |
| `test_recovery.py` | recovery after a crash: going on from the recorded calls, records that are out of date, a crash in repair and after the commit, async workflows, an execution that was replaced or cancelled, a fork, a process that is killed |
| `test_resolving.py` | an unknown commit outcome: a lost acknowledgement, a lost V still open on the server, and an outcome that stays unknown, after which DBOS runs the workflow again and it commits once |
| `test_failures.py` | Dory's failures caught by the workflow function, an oversized result, `compute_retry`, a step's error, cancelling, a second execution beside the first |
| `test_controlled_session.py` | the controlled session: the refused calls, a raw `COMMIT` and the commit guard, savepoints, ORM writes, deferred constraints, a lost connection |
| `test_parallel.py` | async workflows and parallel model steps |
| `test_versions.py` | `@DBOS.step(dory=True)`, a step without it, and a step's version |
| `test_settings.py` | the settings and the engine Dory opens |
| `test_projection.py`, `test_fake_llm.py` | LangChain's objects as arguments and results of steps; `dory.FakeLLMServer` with `openai` and `ChatOpenAI` |
| `test_savepoint_ssi.py` | a read that was rolled back to a savepoint still counts as V's |
| `test_mssql.py`, `test_mssql_system.py` | SQL Server as the business database and as DBOS's system database |

The protocol itself is tested in `../dory-core/tests`.
