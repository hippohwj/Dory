# Dory core

Dory runs an agent workflow like one database transaction on PostgreSQL. A Dory workflow is a function whose step calls commit once, together, or not at all. There are two kinds of step call: db steps (SQL on the business database) and compute steps (no database access, usually one model call). This directory is the `dory` package: the runtime that runs such a workflow in attempts (prepare, then validate ⇄ repair) and commits it once.

It imports no agent framework. A framework hosts Dory through an adapter of its own, which calls the Dory Runtime interface:

| Host | Adapter |
| --- | --- |
| DBOS | `../dory-dbos`, `dbos/_dory_adapter.py` |
| LangGraph | `../dory-langgraph`, `dory_langgraph/_adapter.py` |
| OpenAI Agents SDK | `../dory-openai-agents`, `dory_openai_agents/_adapter.py` |
| τ²-bench | `../dory-tau2`, `dory_tau2/_adapter.py` |

```bash
pip install -e dory-core       # imports as dory
```

## The Dory Runtime interface

`dory/_runtime.py` is the only way a host uses Dory. Every argument is a plain Python value or a Dory type:

| Call | What the host does with it |
| --- | --- |
| `DoryRuntime(settings)`, `migrate()`, `destroy()` | create the runtime from `DorySettings`, create the `dory_meta` tables, close it |
| `DoryRuntime.run(workflow_id, execution_id, name, function, args, kwargs, options, cancelled=..., records=...)` | call it in place of the workflow function, every time the host runs the workflow; it returns the committed output or raises `DoryError` |
| `DoryRuntime.run_async(...)` | the same for an async workflow function |
| `records`, an object with `load()` and `save(record)` (`_records.py`) | optional, for a host that makes workflows durable: keep each completed step, and give them back to the next execution (below) |
| `DoryRuntime.not_progress(conn)` | in the host's transaction that writes such a record: it is bookkeeping, not a commit of others |
| `DoryRuntime.cancel(workflow_id)` | mark the workflow CANCELLED, so that no execution can commit it |
| `DoryRuntime.input_digest(args, kwargs)` | the digest of a workflow input, for a host that derives workflow IDs from it |
| `in_attempt()` | whether an attempt is running in this context |
| `current_workflow_id()` | the workflow ID of the running attempt |
| `run_db_step(name, invoke, args, kwargs, database_url)` | a db step the running function called; `invoke(session, args, kwargs)` runs it on a session Dory controls |
| `run_compute_step(name, options, fn, args, kwargs, retry)` | a compute step the running function called |
| `validating()` | whether the function is running in V, where nothing may wait for a service: the host turns off what it does beside the steps (tracing, cleaning up clients) |
| `leave_v(why)` | in V, before something the host cannot do while a transaction is open: V is rolled back and the function runs again outside it; elsewhere nothing |
| `refuse(operation)` | any other operation of the host the function started; raises `DoryError` UNSUPPORTED |
| `bind(handle_id, value)`, `bound(handle_id)` | inside a db step: keep a value under a handle ID in the step's business transaction, and read the value the transaction holds; elsewhere `DoryError` UNSUPPORTED |
| `handle_ids()` | inside a db step: the handle IDs its transaction holds, the step's own new ones included (for messages, never values) |
| `db_step_number()` | inside a db step: its number in the run, 1 for the first db step, compute steps not counted, the same in every run that made the same calls |

An attempt begins with **prepare**: the function runs outside V, each db step in a SERIALIZABLE transaction that first re-executes the run's earlier db steps and is then rolled back, each compute step outside any transaction; every call and its result go into the memo. **validate** runs the function again inside V, one SERIALIZABLE transaction: its db steps execute in V, and a compute step takes the recorded result at its position as long as its request, the name, the contract version and the canonical input, is the same, byte for byte. When the function returns, V commits its writes and its output. What a db step returned is not compared: a changed result matters only when a later request changes with it. The first call that is not in the memo, a compute step with another request or one more than recorded, is a deviation: no model is called while V is open, so V is rolled back and **repair** runs the function outside V. The calls before the deviation take the results they had in V; from there on the db steps execute again and a compute step reuses the recorded result at its position when its request is the same. Then validate runs again.

So the function runs at least twice for every commit, and must make the same calls when its steps give the same results: the time, a random value or what a step left somewhere else than in its result must not reach a request. Dory notices when they do (`NONDETERMINISTIC_WORKFLOW`; `NONDETERMINISTIC_STEP` when a db step gives another result though nothing was committed), and the DEBUG log shows where the two requests differ. Code outside the steps also runs in V, so it must not wait for a service. An attempt validates until it commits, for as long as others commit on the database; `max_validations`, the budget of step executions and the deadline limit it, and `max_attempts` limits how many executions of a workflow (a recovery after a crash) start one.

Three settings change what a run outside V costs; none changes what commits, and each is off, or `"reuse"`, by default. `early_validation = "repair"` finds a change before V: every transaction outside V re-executes the run's earlier db steps anyway, so Dory compares what they return now with the memo, and at the first one that others changed the run ends and repair begins there at once, asking a model again only if its request changed (`"observe"` only logs the change). `replay_writers_only = True` leaves the earlier db steps that wrote nothing out of those transactions: Dory counts the rows each step changes, and a step that changed none and bound no handle is not executed again. Early validation needs the reads, so with it none is left out. `repair_mode = "prefix"` has repair execute everything from the first changed request on, for measuring what the reuse saves.

**After a crash** a host that makes workflows durable runs the workflow again, as a new execution. With `records` Dory goes on where the last one stopped. In prepare and repair each step is handed to the host when it has completed (`save`); the next execution's prepare takes the recorded results of the calls it makes (`load`) and executes from the first call that had not completed. A record is taken only for the same call: the same position, step, contract version and input (its digest is recorded). A db step's record is taken only when no earlier call was recorded after it. The results may be out of date by then, and nothing trusts them: validate runs every db step in V and compares every request, as always. Nothing is recorded while V is open, and V's own outcome commits with it. Without `records`, as under LangGraph and the OpenAI Agents SDK, a new execution prepares from nothing.

A db step can pass a value on to later db steps without returning it: it binds the value under a handle ID (the host builds the ID, from `db_step_number()` among others) and returns the ID, and a later db step reads the value with `bound`. Each business transaction, V or one outside V, has an environment of its own, empty when it begins: the run's db steps execute in every transaction, so each binds the value that transaction reads, and a later step gets that value, never one from another transaction. A step's bindings take effect when it ends with a result (its savepoint released) and are dropped when it fails. Only what a step returns is recorded, so a changed value behind a handle reaches no request, and V commits with its own values. A missing ID, or one bound twice in a transaction, raises `HandleError`, the step's error. The workflow option `export(output, env)` runs inside V, after the function has returned there and before the commit: it turns the output into the one that commits and that the caller gets, with V's environment (an answer's `{{order_id_1}}` becomes V's order ID); when it raises, V is rolled back and the workflow fails with `WORKFLOW_ERROR`. Business errors and workflow errors are not exported.

The host also decides the two identities: the workflow ID, the same in every execution of the workflow (it commits at most once), and the execution ID, new for every execution (the newest one owns the workflow). When `run` raises `DoryError` with reason `UNKNOWN_OUTCOME`, Dory could not tell whether the workflow committed; the host runs it again later under the same workflow ID, and that execution returns the committed outcome or commits it once.

## Modules

| Module | Contents |
| --- | --- |
| `_runtime.py` | the interface above |
| `_lifecycle.py` | the lifecycle controller: takes the workflow, runs attempts, keeps the budgets |
| `_attempt.py` | one attempt: prepare, validate, repair |
| `_backoff.py` | the wait before a V that met a conflict, or a transaction outside V, is tried again |
| `_progress.py` | whether anyone committed on the database since a snapshot: contention, a step that is not deterministic, or a stall |
| `_memo.py` | the memo: every step call's input and result by step_id, in memory |
| `_records.py` | the host's records of the completed steps, and what a new execution takes from them |
| `_binding.py` | the business database: V, the transactions outside V, the controlled session, the commit guard |
| `_handles.py` | handles: a transaction's environment, a db step's bindings and when they take effect |
| `_mssql.py` | SQL Server as the business database (a `mssql+pyodbc` URL; `pip install dory-core[mssql]` and Microsoft's ODBC driver): its errors, lost transactions, Change Tracking for progress, the status table in T-SQL, and memory-optimized tables, where the engine's optimistic protocol replaces locks (noticed by itself: the session keeps its level, no savepoints) |
| `_status.py` | `dory_meta.workflow_status`: execution IDs, budgets, the outcome |
| `_codec.py`, `_langchain.py` | the canonical encoding of inputs and results, and the projection rules (LangChain objects among them) |
| `_contract.py` | a compute step's contract version: declared, or a digest of its code |
| `_config.py` | `DorySettings` and their defaults |
| `_fake_llm.py` | `FakeLLMServer`, an OpenAI-compatible fake model server for examples and tests; a scripted reply is text or a `ChatReply` with tool calls |

Dory logs what each workflow and attempt does to the `dory` logger at DEBUG, one line per event, each starting with `Dory <workflow ID>`.

The tests run through a host: see `../dory-dbos/README.md`, `../dory-langgraph/README.md`, `../dory-openai-agents/README.md` and `../dory-tau2/README.md`. `tests/` here calls the core directly: `test_requests.py` (what validate and repair do with each request, on PostgreSQL and SQL Server) `test_replay.py` (`replay_writers_only`: which earlier db steps a transaction outside V executes again, and what counts as a write), `test_records.py` (going on after a crash) and `test_handles.py` (handles and the export hook, on PostgreSQL with `DORY_TEST_DATABASE_URL` and on SQL Server with `DORY_TEST_MSSQL_URL`), `test_validate_turns.py` (the wait after a conflict in V and `max_concurrent_validates`, most of it without a database) and `test_mssql.py` (SQL Server); run them from this directory with `PYTHONPATH=$PWD python -m pytest -q tests`.
