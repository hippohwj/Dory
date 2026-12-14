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
| `DoryRuntime.run(workflow_id, execution_id, name, function, args, kwargs, options, cancelled=...)` | call it in place of the workflow function, every time the host runs the workflow; it returns the committed output or raises `DoryError` |
| `DoryRuntime.run_async(...)` | the same for an async workflow function |
| `DoryRuntime.cancel(workflow_id)` | mark the workflow CANCELLED, so that no execution can commit it |
| `DoryRuntime.input_digest(args, kwargs)` | the digest of a workflow input, for a host that derives workflow IDs from it |
| `in_attempt()` | whether an attempt is running in this context |
| `current_workflow_id()` | the workflow ID of the running attempt |
| `run_db_step(name, invoke, args, kwargs, database_url, parents=())` | a db step the running function called; `invoke(session, args, kwargs)` runs it on a session Dory controls |
| `run_compute_step(name, options, fn, args, kwargs, retry, parents=())` | a compute step the running function called |
| `sources_of(value)` | the steps the objects in a value came from |
| `refuse(operation)` | any other operation of the host the function started; raises `DoryError` UNSUPPORTED |
| `bind(handle_id, value)`, `bound(handle_id)` | inside a db step: keep a value under a handle ID in the step's business transaction, and read the value the transaction holds; elsewhere `DoryError` UNSUPPORTED |
| `handle_ids()` | inside a db step: the handle IDs its transaction holds, the step's own new ones included (for messages, never values) |
| `db_step_number()` | inside a db step: its number in the run, 1 for the first db step, compute steps not counted, the same in every execution |

A step call returns its result as a plain value, and Dory records which step each result object came from (`_origins.py`): the steps the objects in a later call's arguments came from, through tuples, lists and the values of dicts, are its parents (a result's object fields count too, such as a model reply's `content`, but an object the workflow code builds does not pass on the results in its fields), and a db step also has as a parent the run's latest earlier db step that changed rows or bound handles, since it may read those (Dory counts the rows a db step changed inside its savepoint when the step runs outside V: PostgreSQL's per-transaction tuple counters, SQL Server's log records and memory-optimized write set; where it cannot ask, every db step counts as one that writes). A db step that left nothing is a parent only of the steps its results reach, and a transaction outside V does not re-execute it: it re-executes only the earlier db steps that changed rows or bound handles. A value the workflow code computes from results carries no lineage; to keep it, the workflow computes the value in a step, whose result comes from that step and whose parents are the steps of its arguments. Small integers and one-character strings, which Python shares, come back as `TrackedInt` and `TrackedStr`, equal to them; step functions get plain values. `parents` adds further steps the call reads; LangGraph's adapter gives the steps that wrote the state a node gets, and the OpenAI Agents SDK's the steps that wrote the conversation items a call reads. When validate finds a deviation, the deviated step and its descendants are affected: validate skips them and goes on, and repair claims the steps that are not affected, runs the affected db steps again, and lets an affected compute step reuse its output when its input did not change.

A db step can pass a value on to later db steps without returning it: it binds the value under a handle ID (the host builds the ID, from `db_step_number()` among others) and returns the ID, and a later db step reads the value with `bound`. Each business transaction, V or one outside V, has an environment of its own, empty when it begins: Dory re-executes the earlier db steps in every transaction (outside V those that changed rows or bound handles, a step that binds one among them), so each binds the value that transaction reads, and a later step gets that value, never one from another transaction. A step's bindings take effect when it ends with a result (its savepoint released) and are dropped when it fails. Only what a step returns is recorded and compared, so V commits with its own values as long as the IDs and the other returned values match. A missing ID, or one bound twice in a transaction, raises `HandleError`, the step's error. The workflow option `export(output, env)` runs inside V, after every entry of the memo has hit and before the commit: it turns the recorded output into the one that commits and that the caller gets, with V's environment (an answer's `{{order_id_1}}` becomes V's order ID); when it raises, V is rolled back and the workflow fails with `WORKFLOW_ERROR`. Business errors and workflow errors are not exported.

The host also decides the two identities: the workflow ID, the same in every execution of the workflow (it commits at most once), and the execution ID, new for every execution (the newest one owns the workflow). When `run` raises `DoryError` with reason `UNKNOWN_OUTCOME`, Dory could not tell whether the workflow committed; the host runs it again later under the same workflow ID, and that execution returns the committed outcome or commits it once.

## Modules

| Module | Contents |
| --- | --- |
| `_runtime.py` | the interface above |
| `_lifecycle.py` | the lifecycle controller: takes the workflow, runs attempts, keeps the budgets |
| `_attempt.py` | one attempt: prepare, validate, repair |
| `_progress.py` | whether anyone committed on the database since a snapshot: contention, a step that is not deterministic, or a stall |
| `_memo.py` | the memo: every step call's input, output and parents by step_id, in memory |
| `_origins.py` | which step each value of a run came from, by the object's identity |
| `_binding.py` | the business database: V, the transactions outside V, the controlled session, the commit guard |
| `_handles.py` | handles: a transaction's environment, a db step's bindings and when they take effect |
| `_mssql.py` | SQL Server as the business database (a `mssql+pyodbc` URL; `pip install dory-core[mssql]` and Microsoft's ODBC driver): its errors, lost transactions, Change Tracking for progress, the status table in T-SQL, and memory-optimized tables, where the engine's optimistic protocol replaces locks (noticed by itself: the session keeps its level, no savepoints) |
| `_status.py` | `dory_meta.workflow_status`: execution IDs, budgets, the outcome |
| `_codec.py`, `_langchain.py` | the canonical encoding of inputs and results, and the projection rules (LangChain objects among them) |
| `_contract.py` | a compute step's contract version: declared, or a digest of its code |
| `_config.py` | `DorySettings` and their defaults |
| `_fake_llm.py` | `FakeLLMServer`, an OpenAI-compatible fake model server for examples and tests; a scripted reply is text or a `ChatReply` with tool calls |

Dory logs what each workflow and attempt does to the `dory` logger at DEBUG, one line per event, each starting with `Dory <workflow ID>`.

The tests run through a host: see `../dory-dbos/README.md`, `../dory-langgraph/README.md`, `../dory-openai-agents/README.md` and `../dory-tau2/README.md`. `tests/` here calls the core directly: `test_handles.py` (handles and the export hook, on PostgreSQL with `DORY_TEST_DATABASE_URL` and on SQL Server with `DORY_TEST_MSSQL_URL`) and `test_mssql.py` (SQL Server); run them from this directory with `PYTHONPATH=$PWD python -m pytest -q tests`.
