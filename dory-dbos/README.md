# Dory in DBOS

DBOS hosts Dory here. This directory is the DBOS Python SDK: the `dbos` package of [dbos-transact-py](https://github.com/dbos-inc/dbos-transact-py) at 61426cb (MIT, see `LICENSE`), with Dory's DBOS adapter added. It installs as `dbos` and replaces the upstream package. The Dory runtime itself is the `dory` package in `../dory-core`, which imports nothing from DBOS.

```bash
pip install -e dory-core -e dory-dbos
```

`examples/README.md` runs the refund example on PostgreSQL step by step: the workflow, whose model steps call a chat model over the OpenAI API (a fake model server by default, or a real model), its log, what it leaves in the databases, and a concurrent refund that makes validate miss and repair run.

Only the package was copied; DBOS's tests, CI and docs were not.

## Writing an agent

A Dory application is an ordinary DBOS application with three changes:

| Change | Code |
| --- | --- |
| Configure Dory | `DBOS(config={..., "dory": {"database_url": DSN, "tenant_id": "shop"}})` |
| Mark the agent workflow | `@DBOS.workflow()` becomes `@DBOS.workflow(dory=True)` |
| Mark the model calls | `@DBOS.step()` becomes `@DBOS.step(dory=True)` |

A model call is a compute step: Dory may execute it more than once (in prepare and in repair), and validate takes its recorded result without calling it, so it must have no side effects and take everything its answer depends on as arguments, the model object included. Its contract version marks the prompt, model or logic behind it (design §7.1). By default it is a digest of the function's code: its bytecode, the constants in it such as the prompt text, the names it uses and its plain default arguments. A step whose behaviour depends on something the digest cannot see, such as a prompt file or a model chosen by configuration, declares one: `@DBOS.step(dory={"version": "review-v2"})`.

`dory.FakeLLMServer` is a fake model server for examples and tests. It answers the OpenAI chat completions API over HTTP, so a step calls it with a real client (the `openai` SDK, LangChain's `ChatOpenAI`) exactly as it would call a model; only the base URL differs. The answers come from a function you give it, after a latency drawn from a range (0.5 to 1.5 seconds by default); `fail_next(n, 429)` answers the next requests with a rate limit or another HTTP error, and `requests` keeps every request received:

```python
with dory.FakeLLMServer(lambda request: '{"amount_cents": 40000}') as server:
    llm = ChatOpenAI(model="m1", base_url=server.base_url, api_key="fake", max_retries=0)
```

Database access stays the same: `@ds.transaction()` functions with SQL run through `ds.sql_session()`. Inside a Dory workflow such a transaction runs in a savepoint of Dory's single SERIALIZABLE transaction, not in a database transaction of its own. Everything the workflow writes commits once, after validation, or not at all.

There `ds.sql_session()` is a controlled session (design Appendix A.3). Ending or reconfiguring the transaction (`commit()`, `rollback()`, `begin()`, the step's own savepoint, an isolation level, execution options for the connection, rebinding the session, the physical or DBAPI connection) fails the workflow with `UNSUPPORTED`. `connection()`, `get_bind()` and `bind` return a controlled connection; a statement still takes execution options of its own, as in `execute(stmt, execution_options=...)`. `begin_nested()` savepoints work but must end before the function returns, and they do not hand out their connection either, `close()` only detaches the ORM objects, and pending ORM writes are flushed when the function returns. Deferred constraints are checked when the function returns, and keep their declared mode in the next transaction. Dory parses no SQL, so a `COMMIT` written in the SQL itself cannot be refused beforehand. On PostgreSQL a commit guard makes it fail instead: each business transaction holds two equal rows in a temp table whose unique constraint is checked at COMMIT, and only Dory removes them, right before it commits V (the business database role needs the TEMPORARY privilege, which PostgreSQL grants to everyone by default). The failed `COMMIT` rolls everything back, the step's further statements are refused, and the workflow fails with `UNSUPPORTED`. For the same reason `SET CONSTRAINTS ALL IMMEDIATE` is refused; name the constraints to check. SQLite has no guard: there a raw `COMMIT` is found only after the function returns, when it has already committed.

A Dory workflow may be async. Its async compute steps can then run in parallel, with `asyncio.gather` or a `TaskGroup` (design §3.3): each step is numbered when it starts, and asyncio starts them in the order they were created, so every run numbers them alike. db steps stay sync `@ds.transaction()` functions; they run one at a time, each seeing the writes of the ones before it. Step calls from another thread (such as `asyncio.to_thread`) and `AsyncSQLAlchemyDatasource` transactions are refused.

Dory's own failures (`UNSUPPORTED`, `SIZE_LIMIT`, `BUDGET_EXHAUSTED`, `CANCELLED`, ...) fail the workflow even when the workflow function catches the `DoryError`: every later step call of that run raises it again, and the run ends with it. A compute step is retried as its `@DBOS.step` options say or, when they allow no retries, as the setting `compute_retry` says, which the application sets once (`{"max_attempts": 3, "interval_seconds": 1.0}`; a step that must not be retried says `retries_allowed=True, max_attempts=1`). Every try takes a unit of the `max_step_executions` budget. Its result over `max_result_bytes` fails the workflow at once, without retries. When it still fails, the workflow function gets a `dory.ComputeStepError` holding only the exception's class name and first message line, as a failed db step gives a `dory.StepError`; validate never takes such an error, so repair executes the step again.

Before Dory compares or records a step's input or result, it keeps only the fields that affect the result (design §7.2). LangChain objects have rules of their own: messages keep their type, content, name and tool calls but lose their IDs, response metadata and token usage; chat models keep their provider and configuration but lose timeouts, retries, streaming switches and credentials; tools keep the name, description and parameter schema the model sees. A message comes back to the workflow function as a message built from the kept fields. Other objects can be given a rule with `dory.register_projection(type, rule)`.

Dory has its own terms, and DBOS's map onto them:

| Dory | DBOS |
| --- | --- |
| Dory workflow, workflow ID | `@DBOS.workflow(dory=True)` workflow, its workflow ID |
| execution ID: one per execution of the workflow | the execution's `owner_xid` |
| db step: SQL on the business database | an `@ds.transaction()` call |
| compute step: no database access, usually one model call | an `@DBOS.step(dory=True)` call |

Instead of DBOS checkpoints, Dory keeps a memo: every step call's input, output and parents by step_id, in the attempt's memory. Each run of the function writes it anew; a call is compared only with the entry at its own position. The memo is not persisted.

A call of a step or transaction function returns its result as DBOS would, and Dory records which step it came from. The results a call gets in its arguments, through tuples, lists, dicts and sets, or values taken out of them (such as a reply's `content`), make the steps they came from its parents, as an RDD's parent is the RDD it was made from. A db step also has the db step before it as a parent, since it may read that step's rows. A value the workflow code computes from results carries no lineage, unless a Dory operation computed it: `@dory.op` on a pure function, or a ready-made one such as `dory.min`, `dory.sub` or `dory.format`. Without operations the workflow runs the same, with less lineage. Small integers and one-character strings come back as `TrackedInt` and `TrackedStr`, equal to them, so that they can be told apart; step functions get plain values.

## How a Dory workflow runs

1. **prepare** runs the workflow function outside V and writes every call into an empty memo. Each db step runs in a new SERIALIZABLE database transaction that first re-executes the run's earlier db steps, so it sees the run's own writes, and is then rolled back; compute steps execute with no database transaction open.
2. **validate** opens V, a short SERIALIZABLE transaction, and checks the memo: each db step is replayed with its recorded input and hits when it gives the recorded result. A step that misses makes its descendants, through the parents, affected (every later db step among them), and validate skips them and goes on with the rest. If every entry hits, it commits V with the workflow's outcome.
3. Otherwise V is rolled back and **repair** runs the function again outside V: steps that are not affected claim their recorded results, affected db steps run again, and an affected compute step reuses its recorded output when its input did not change and runs again otherwise. A call whose input changed counts as affected. Then validate runs again.

After `max_validations` failed validations the attempt ends and a new one starts with prepare, up to `max_attempts`.

## What Dory changes in DBOS

| File | Change |
| --- | --- |
| `_dory_adapter.py` (new) | The only place where DBOS's data meets Dory: it turns the DBOS context, datasource and step options into the arguments of the Dory Runtime interface (`dory/_runtime.py` in `../dory-core`), and hands Dory's log records to DBOS's logger |
| `_core.py` | The function of a Dory workflow, sync or async, goes to the Dory runtime. Inside a Dory attempt, `@DBOS.step`, `DBOS.run_step` and `DBOS.run_step_async` go to Dory as compute steps |
| `_datasource.py` | Inside a Dory attempt, `run_tx_step` goes to Dory as a db step, and an `AsyncSQLAlchemyDatasource` transaction is refused |
| `_context.py` | Taking a function id during a Dory attempt is refused, which stops every other DBOS operation (child workflows, send, sleep, ...) before it has any effect |
| `_dbos.py`, `_dbos_config.py`, `_registrations.py` | The `dory` options on `DBOS.workflow` and `DBOS.step`, the `dory` config entry, the runtime started at launch, and cancellation that also marks the Dory workflow CANCELLED. DBOS marks its own status first; an execution that took the workflow just before then asks DBOS, so no cancel is lost |

Dory keeps its own status row per workflow in `dory_meta.workflow_status` on the business database, because the outcome must commit in V together with the workflow's writes. The row holds the running execution's ID (DBOS passes its `owner_xid`); V checks it before committing, so an execution that a newer one has replaced cannot commit. A new execution of a workflow whose attempt is still running in the same process, such as a recovery, waits for that attempt and then takes the workflow over or returns its recorded outcome.

When the connection is lost while V commits, or while it rolls back after a miss, Dory ends V's session on the server from a new connection (`pg_terminate_backend`, matched by pid and start time): a session that ran COMMIT has committed, any other is rolled back. Then it reads the workflow's row and goes on. If the database stays out of reach (`resolve_timeout_seconds`), the outcome is unknown: the workflow fails with `UNKNOWN_OUTCOME` inside Dory, but DBOS records nothing. It leaves the workflow PENDING and re-enqueues it after `recovery_delay_seconds`, as a recovery would; the new execution under the same workflow ID returns the committed outcome, or takes the workflow over and commits it once. Each dispatch counts against DBOS's limit on recovery attempts.

On PostgreSQL the workflow status lives in `dory_meta.workflow_status` on the business database, which `DBOS.launch()` creates unless `run_migrations` is off (`dory.migrate(database_url, engine_kwargs)` does it at deployment). Every metadata write is a short transaction that checks the execution ID; the outcome is written in V. On SQLite, for trying the examples only, the status is in memory and nothing survives the process.

## Configuration and deployment

Dory's settings are the `dory` entry of `DBOSConfig` (`DorySettings`, defaults in `dory/_config.py` in `../dory-core`); an unknown key fails at launch. `database_url` names the business database and `tenant_id` the tenant; the business database is PostgreSQL (tested with 16), and SQLite is for the examples and tests only. The other keys are budgets (`max_attempts`, `max_validations`, `max_step_executions`, `deadline_seconds`, `max_step_deviations`), timeouts (`resolve_timeout_seconds`, `recovery_delay_seconds`, `outside_v_lock_timeout_ms`, `outside_v_statement_timeout_ms`, `conflict_backoff_seconds`), size limits (`max_input_bytes`, `max_result_bytes`), `compute_retry` (the retry of a compute step without retries of its own: `max_attempts`, `interval_seconds`, `backoff_rate`), `code_version`, `policy_version`, and `engine_kwargs`.

At DEBUG (DBOSConfig `log_level`, which DBOS also sets on Dory's `dory` logger), Dory logs what each workflow and attempt does, one line per event, each starting with `Dory <workflow ID>`: the execution that took the workflow, each step and its result in prepare and repair, each replay and miss in validate, failed tries, conflicts, the commit, and why a workflow fails.

Dory opens its own SQLAlchemy engine on `database_url`; V, the transactions outside V and the workflow status all use it. On PostgreSQL its defaults are those of DBOS's system database engine: a pool of 20 connections with no overflow, a 30-second pool timeout, a ping before each checkout, a 10-second connect timeout, and the application name `dory`. `engine_kwargs` holds `create_engine()` keyword arguments that override them (`connect_args` key by key), and a connection parameter in the URL (`?sslmode=require&application_name=...`) overrides its default too; with a `poolclass` of their own the pool defaults are left out. Credentials and TLS settings go in the URL or in `connect_args`. The engine of an `SQLAlchemyDatasource` is the application's and keeps its own settings; Dory uses it only to check that the datasource names the business database.

The business database role needs:

- the TEMPORARY privilege, for the commit guard (granted to everyone by default);
- at deployment, CREATE on the database for the `dory_meta` schema, unless that schema exists: run `dory.migrate(database_url, engine_kwargs)` with a role that has it, and launch with `run_migrations` off (DBOS then only verifies its system database, so migrate that at deployment too);
- nothing for ending a lost V's session: Dory ends it as the role that opened it.

## Tests

`tests/` needs pytest and pytest-timeout, and a disposable PostgreSQL 16 database; the tests that call a chat model over HTTP need langchain-openai (they are skipped without it). Set `DORY_TEST_DATABASE_URL` to its SQLAlchemy URL and run pytest; without it the PostgreSQL tests are skipped. `DORY_LOG_LEVEL=DEBUG` shows Dory's events:

```bash
DORY_TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB python -m pytest -q tests
```

`tests/test_workflow_status.py` covers `dory_meta.workflow_status`: takeover by a new execution, input binding, budgets and deadline, the outcome committing and rolling back with V, and cancellation. `tests/test_refund.py` runs the refund example through DBOS, with a concurrent refund that makes the first validate miss, and checks the DEBUG events that tell it; it runs on SQLite without any setup, and on PostgreSQL also checks the workflow status row. `tests/test_lineage.py` covers step lineage: repair claiming the steps a deviation does not affect, an affected compute step whose input did not change reusing its output, a db step following the one before it, an operation keeping the lineage that plain code loses, a changed input counting as affected, operations recording the steps of their arguments (also through generators, maps, sets and dict views), operations in async workflows and as plain calls in step functions, results staying plain values (tracked small ints and strs included, plain values in step functions, also inside dataclasses and dict subclasses), and steps outside a Dory workflow. `tests/test_examples.py` runs the example script as `examples/README.md` does, in new processes, against the fake model server, on SQLite and on two new PostgreSQL databases (the role must be allowed to create databases, otherwise those cases are skipped), and checks what it prints, the events it logs and the refunds it commits. `tests/test_fake_llm.py` covers `dory.FakeLLMServer` (the chat completions format, read by the `openai` client and `ChatOpenAI`, its latency, `fail_next` and a failing answer function) and runs `ChatOpenAI` in compute steps: through a repair, where the server's request log shows that validate never asks the model and repair asks again only from the deviation on, and through a rate-limited try that the step's retry options try again. `tests/test_versions.py` covers `@DBOS.step(dory=True)`, a step without `dory` being refused, and the contract version: a declared one, or the code digest, which follows a changed prompt or default argument but not a renamed variable, and is the same in every process. `tests/test_resolving.py` covers what happens when Dory cannot tell whether V committed (design §8.5): RESOLVING waits for the lost V and reads its outcome, or gives up with UNKNOWN_OUTCOME; ending a lost V's session (only that one), taking over a row that is still held, and, end to end, a lost acknowledgement, a lost V still open on the server, an unconfirmed rollback after a miss, and an unknown outcome, after which DBOS runs the workflow again and it commits once. `tests/test_controlled_session.py` covers the controlled session of a db step: the refused calls (including `get_bind()`, `bind`, savepoints' connections and connection-level execution options), a raw `COMMIT` and the commit guard (in prepare, in a re-executed step, in validate, and after a failed constraint check), a `begin_nested()` left open, savepoints inside the step and `close()`, ORM writes and entities, deferred constraints, and a lost connection, which is tried again instead of becoming the step's result. `tests/test_projection.py` covers the projection of LangChain messages, chat models, tools, bound runnables and pydantic schemas, and runs a LangChain chat model in compute steps through a repair, where a message the workflow builds gets no parents from the constants it shares with step results (it needs `langchain-core`). `tests/test_parallel.py` covers async workflows and parallel groups: the refund example with async steps, three reviews that run at once and finish out of order and are then claimed by repair, a failing `TaskGroup` member, and the refused calls from another thread and async datasource transactions. `tests/test_failures.py` covers Dory's own failures caught by the workflow function (a refused call, a refused DBOS operation, a budget), later step calls after such a failure, an oversized compute step result, the budget taken by every try, `compute_retry` for steps without retries of their own, the canonical `ComputeStepError`, a cancel that lands just before Dory takes the workflow, and a second execution that waits for the first. `tests/test_settings.py` covers unknown settings and the engine Dory opens: its PostgreSQL defaults, `engine_kwargs` and URL parameters that override them, and a pool class of its own on SQLite and PostgreSQL. `tests/test_savepoint_ssi.py` checks the second premise of design §4.8: reads that a db step made before V rolled back to its savepoint still count as V's SIREAD dependencies, so a concurrent write skew still fails with 40001.
