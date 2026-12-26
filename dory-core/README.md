# Dory core

Dory runs an agent workflow like one database transaction on PostgreSQL (or SQL Server). What the workflow writes to the business database commits once, together, or not at all, and no model is called while a transaction is open. This directory is the `dory` package. It implements Section 3 of the paper "Observational Equivalence for Agent Workflows" and imports no agent framework.

```bash
pip install -e dory-core       # imports as dory
```

## The interface

A workflow is a Python function `f` that reaches the business database and the model through two calls. Dory needs nothing else from it, whether its code fixes the order of the calls or a model chooses them (a ReAct loop).

```python
import dory

core = dory.Dory("postgresql+psycopg://...", K=100)

def book(request):
    trips = dory.data_call("search", search, request)           # search(session, request) runs SQL
    choice = dory.reason_call("choose", ask, {"trips": trips})  # ask(request) calls the model
    dory.data_call("book", insert_booking, choice)
    return choice

core.run(book, args=(request,))
```

| Call | What it does |
| --- | --- |
| `Dory(database_url, K=100, **settings)` | Dory on one business database; `close()` closes its connections. The settings, all optional, are the fields of `DoryConfig` in `dory/_config.py`, with what each does |
| `run(f, args, kwargs, *, finish=None, step=None, name=None)` | run `f` as one Dory workflow and return what it returned in the transaction that committed. `finish(output)` is `f`'s last part, for that transaction only: it gets what `f` returned, may make Data calls, and returns the workflow's output. `run_async` is the same for an async `f`, which may make async Reason calls in parallel |
| `data_call(name, sql, input)` | a Data call: `sql(session, input)` on the business database, on a session that Dory controls. An error of the database or of `sql` is a `DataCallError` in `f` |
| `reason_call(name, llm, request)` | a Reason call: `llm(request)`. `request` is the complete request: what is not in it is not checked. An error is a `ReasonCallError` in `f` |
| `current()` | `None` outside a Dory workflow; `current().in_v` says whether `f` runs in V, where an adapter turns off what waits for a service |
| `refuse(what)` | `f` did what it cannot do under Dory; the workflow fails with `UNSUPPORTED` |

## What a run does

The names are Algorithm 1's (`dory/_protocol.py` follows it line by line).

1. **Speculate.** `f` runs outside any lasting transaction. A Reason call calls the model. A Data call runs in a private SERIALIZABLE transaction that first runs the run's earlier Data calls again and is then rolled back, so it reads the run's own writes and leaves nothing behind. The trace keeps each call's request and result, in memory.
2. **Validate.** `f` runs again inside V, one SERIALIZABLE transaction. Data calls execute in V. A Reason call takes the recorded response at its position when its request is the same, byte for byte. When `f` returns, V commits its writes. What the Data calls returned is not compared: it is current, and it matters only when it reaches a request.
3. **Repair.** At the first Reason call whose request is another one, the deviation, V is rolled back before the model is called. `f` runs outside V again: the calls before the deviation keep their results, those from it on execute. Then validate runs again.

When the database aborts V (40001, 40P01), validate runs again on the same trace. After `K` failed validations, of either kind, the workflow fails with `ATTEMPTS_EXHAUSTED`; past `deadline_seconds` it fails with `DEADLINE_EXCEEDED`.

What this asks of `f`:

- Its code is deterministic given what the calls return. A time, a random value or a global that reaches a request makes every validation find a deviation, until `K` ends the workflow; the DEBUG log shows where the two requests differ.
- It touches shared state only through `data_call`, and it does not wait for a service outside the calls, since it runs in V too.
- An exception that `f` raises in V rolls V back and reaches the caller as it is. An error recorded for a Reason call is a result like any other: V takes it.

`DoryError` is Dory's own failure, with a `Reason`. It ends the run also when `f` catches it. `UNKNOWN_OUTCOME` means that the connection was lost at V's commit and Dory could not find out whether it committed.

## Optimizations

All are off by default, and none changes what commits. The first three are the paper's and have its names: prefix repair and selective reuse, early validation, and skipping read-only Data calls.

| Setting | What it changes |
| --- | --- |
| `repair_mode = "selective_reuse"` | after the deviation, a Reason call whose request is the one recorded at its position keeps its response; `"prefix"` calls the model for all of them, as Algorithm 1 does |
| `early_validation = "repair"` | between two model calls, before the next call executes, Dory runs the Data calls so far again in a private transaction of their own and compares what they return with the trace; at the first difference repair begins there, without waiting for V. It takes one of the `K` attempts. `"observe"` only logs |
| `skip_read_only = True` | a private execution leaves out the earlier Data calls that changed no row and bound no handle. Early validation's check still runs all of them |
| `skip_unchanged_run = True` | validate first executes the trace's Data calls in V, in their order, without running `f`. When each returns what the trace has, V commits with what `f` returned outside V. Otherwise that V is rolled back and `f` runs in a new one, as above. It relies on `f` being deterministic: a run in V would make the same requests. What `f` does only when `current().in_v` belongs in `finish` |

The other settings are waits, timeouts and sizes. A V that the database aborted, and a private transaction that met a conflict or a lock timeout, wait before they run again, longer each time; at most `max_concurrent_validates` (1) workflows of a process have a V open at once, so its Vs do not conflict with each other.

## Beside the core

| | |
| --- | --- |
| `Once(dory, tenant_id).run(workflow_id, f, args, kwargs, *, finish, step, name)` | commits at most once for a workflow ID: V also inserts a row with the output into `dory_meta.completion`, and a completed workflow returns that output. `cancel(workflow_id)` stops a workflow that has not committed. A failure is not recorded, so the same ID can run again. `current_workflow_id()` and `stable_id(label)` belong to it |
| `retrying(llm, RetryPolicy(...))` | tries a model call again when it fails |
| `bind`, `bound`, `handle_ids`, `data_call_number` | in a Data call: keep a value in the transaction for its later Data calls, without returning it. Every transaction has values of its own, so in V a later call gets what V read, and a changed value behind a handle reaches no request |
| `register_projection(type, rule)` | what of an object counts when calls are compared. `dory.langchain.register()` registers the rules for LangChain's messages |
| `FakeLLMServer` | a fake server with OpenAI's chat completions API, for tests and examples |

**After a crash.** Dory persists nothing of a run. A framework that makes workflows durable passes `step`, its own way to run a durable step: every call that executes outside V goes through it, so the next execution gets the results of the calls that had completed. They may be out of date, and nothing trusts them: V runs every Data call and compares every request.

## Adapters

An adapter turns a framework's steps, nodes or tool calls into the two calls, and is the only place that knows both sides.

| Framework | Adapter |
| --- | --- |
| DBOS | `../dory-dbos`, `dbos/_dory_adapter.py` |
| LangGraph | `../dory-langgraph`, `dory_langgraph/_adapter.py` |
| OpenAI Agents SDK | `../dory-openai-agents`, `dory_openai_agents/_adapter.py` |
| τ²-bench | `../dory-tau2`, `dory_tau2/_adapter.py` |

## Modules

| Module | Contents |
| --- | --- |
| `_runtime.py` | the interface |
| `_protocol.py` | Algorithm 1: speculate, validate, repair |
| `_function.py` | one run of `f`, sync or async, and the calls it makes |
| `_trace.py` | the trace |
| `_binding.py` | the business database: V, the private transactions, the session a Data call gets |
| `_handles.py` | values kept inside a transaction |
| `_mssql.py` | SQL Server (`pip install dory-core[mssql]` and Microsoft's ODBC driver): its errors, lost transactions, memory-optimized tables |
| `_codec.py` | the canonical form in which requests and results are kept and compared |
| `_config.py`, `_errors.py`, `_types.py` | the settings, the errors, the types |
| `once.py`, `_retry.py`, `langchain.py`, `_fake_llm.py` | what stands beside the core |

## Log

The logger `dory` writes one line per event at DEBUG, each starting with `Dory <name>` (the workflow ID under `Once`):

```text
Dory order-7 SPECULATE run the function
Dory order-7 SPECULATE run outside V 0:search: ...
Dory order-7 SPECULATE execute 1:choose
Dory order-7 SPECULATE run outside V 2:book: ...
Dory order-7 SPECULATE trace complete
Dory order-7 VALIDATE begin V
Dory order-7 VALIDATE request changed 1:choose: recorded ..., now ...
Dory order-7 VALIDATE deviation at call 1: roll back V
Dory order-7 REPAIR run the function from call 1
...
Dory order-7 committed in attempt 2
```

## Tests

```bash
DORY_TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB PYTHONPATH=$PWD python -m pytest -q tests
```

The database must be disposable. `DORY_TEST_MSSQL_URL` adds SQL Server. `test_protocol.py` follows Algorithm 1; `test_private.py` has the private transactions, early validation and `skip_read_only`; `test_unchanged_run.py` `skip_unchanged_run` and `finish`; `test_step.py` a durable framework's step and crashes; `test_once.py` the workflow ID and cancelling; `test_handles.py` handles; `test_waits.py` the waits and `max_concurrent_validates`; `test_mssql.py` what only SQL Server shows. The adapters have tests of their own.
