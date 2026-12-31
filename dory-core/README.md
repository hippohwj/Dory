# Dory core

Dory runs an agent workflow like one database transaction on PostgreSQL (or SQL Server). What the workflow writes to the business database commits once, together, or not at all, and no model is called while a transaction is open. This directory is the `dory` package. It implements Section 3 of the paper "Observational Equivalence for Agent Workflows", has the interface of its Section 6.1, and imports no agent framework.

```bash
pip install -e dory-core       # imports as dory
```

## The interface

The core sees a workflow only through three operations. `run` stands for the workflow as a whole, `data_call` for one Data call, and `reason_call` for one Reason call. Each takes its input together with a callback, a closure that does the actual work: the core invokes it when and where the protocol requires, or returns a recorded result without invoking it. Whether the workflow's code fixes the order of the calls or a model chooses them (a ReAct loop) makes no difference.

```python
from dory import Dory

dory = Dory(engine)                                     # the application's engine, or its URL

def search(day):                                        # the application's own functions
    with Session(engine) as session:
        return session.scalars(text("SELECT ..."), {"d": day}).all()

def book(trip):
    with Session(engine) as session, session.begin(): ...

def workflow(day):
    trips = dory.data_call(day, lambda: search(day))
    request = {"trips": trips}
    trip = dory.reason_call(request, lambda: ask(request))   # ask calls the model
    dory.data_call(trip, lambda: book(trip))
    return trip

dory.run("2026-12-27", workflow)                        # commits once, or not at all
```

| Operation | What it does |
| --- | --- |
| `Dory(engine, K=100, **settings)` | Dory on one business database; `close()` closes its connections. The settings, all optional, are the fields of `DoryConfig` in `dory/_config.py`, with what each does |
| `run(input, call)` | run `call(input)`, the workflow function `f` with its input, as one Dory workflow, and return what it returned in the transaction that committed. Every execution gets a new copy of the input |
| `data_call(args, call, *, name=None)` | a Data call: `call()`, with the SQLAlchemy sessions it opens bound to the transaction the core chose. An error of the database or of `call` is a `DataCallError` in `f` |
| `reason_call(request, call, *, name=None)` | a Reason call: `call()`. `request` is the complete request: what is not in it is not checked. An error is a `ReasonCallError` in `f` |

`args` and `request` are what the trace keeps and compares; the callback closes over what it needs of them. A Data call's callback is invoked again in later transactions, so what it closes over must stay as it is. `run` and `reason_call` are awaited when their callback is async: an `async def`, or a lambda around an async call, as in `reason_call(request, lambda: model.get_response(request))`. An async workflow may make Reason calls in parallel. `name` (without it the callback's own; a lambda has none) says in the log which call it is, and is compared with the call.

**The callback's sessions.** The function of a Data call opens its own sessions, `Session(engine)` or a `sessionmaker`'s, and does not know Dory (`_sessions.py`). While the core runs it, those sessions get the chosen transaction, in which the function's own commit and rollback only end a savepoint: only Dory commits. A conflict reported by the database goes past the function's handlers to Dory. Refused are a commit of the whole transaction, a connection the function opens itself, and a session on another database.

An adapter also uses:

| | |
| --- | --- |
| `current()` | `None` outside a Dory workflow; `current().in_v` says whether the code runs in V, where an adapter turns off what waits for a service |
| `refuse(what)` | `f` did what it cannot do under Dory; the workflow fails with `UNSUPPORTED` |
| `run(input, call, *, finish, step, name)` | `finish(output)` is a last part for V only, before the commit, for what the adapter writes with the workflow, as a session's items; `step` a durable framework's step; `name` what the log calls the run |
| `sql_session()` | in a Data call: its transaction as a session, for a framework that hands its functions one |
| `guarded(url, mark)` | around a workflow's function: the application's sessions on the database are refused outside its Data calls |

## What a run does

The names are Algorithm 1's (`dory/_protocol.py` follows it line by line; Algorithm 1 alone is `early_validation="off"` and `skip_read_only=False`).

1. **Speculate.** `f` runs outside any lasting transaction. A Reason call calls the model. A Data call runs in a private SERIALIZABLE transaction that first runs the run's earlier Data calls again and is then rolled back, so it reads the run's own writes and leaves nothing behind. The trace keeps each call's request and result, in memory.
2. **Validate.** `f` runs again inside V, one SERIALIZABLE transaction. Data calls execute in V. A Reason call takes the recorded response at its position when its request is the same, byte for byte. When `f` returns, V commits its writes. What the Data calls returned is current, and it causes a repair only when it reaches a request.

   Between its calls `f` has only glue code: it builds the requests, reads the answers, and works out what to return. V goes through all the calls, but it skips the glue code as long as every Data call returns what the trace has: from the same results the glue code would make the same calls and return the same again. At the first Data call that returns something else the glue code has to carry the new value on, so V is rolled back, which is no failed attempt, and begins again, running `f`. V is then usually open for its SQL only, and not for the time `f` itself takes.
3. **Repair.** At the first Reason call whose request is another one, the deviation, V is rolled back before the model is called. `f` runs outside V again: the calls before the deviation keep their results, those from it on execute. Then validate runs again.

When the database aborts V (40001, 40P01), validate runs again on the same trace. After `K` failed validations, of either kind, the workflow fails with `ATTEMPTS_EXHAUSTED`; past `deadline_seconds` it fails with `DEADLINE_EXCEEDED`.

What this asks of `f`:

- Its code is deterministic given what the calls return. When V skips the glue code, a time or a random value that it chose outside V stands. When V runs it, such a value in a request is a deviation, and until `K` ends the workflow if this happens in every V; the DEBUG log shows where the two requests differ.
- It touches shared state only through `data_call`: what it reads elsewhere is not checked. It does not wait for a service outside the calls, since it may run in V too.
- What is to happen in V alone goes into `finish`, not behind `current().in_v` in `f`, which V may skip.
- The function of a Data call touches only the database. Every transaction executes it again, so what it adds to an object in memory is added more than once.
- An exception that `f` raises in V rolls V back and reaches the caller as it is. An error recorded for a Reason call is a result like any other: V takes it.

`DoryError` is Dory's own failure, with a `Reason`. It ends the run also when `f` catches it. `UNKNOWN_OUTCOME` means that V's connection was lost and Dory could not find out what became of V: whether it committed, or, before a repair, whether the server has rolled it back.

## Optimizations

None changes what commits.

| Setting | Default | What it changes |
| --- | --- | --- |
| `early_validation` | `"repair"` | Section 5.2: before each new Data call, what the replayed Data calls return is compared with the trace. At the first one whose result changed, speculation stops and repair begins there: this call and all later calls execute again. It takes one of the `K` attempts. When that changed no request, the call is not compared again before the next V, or a new ID in every execution would use up the attempts. The check is stricter than validate: a result may change without changing any request, and the later Reason calls then execute again all the same. `"observe"` only logs, `"off"` leaves it all to validate |
| `skip_read_only` | `True` | Section 3.4.1: the replay leaves out the earlier Data calls that changed no row and bound no variable. Where early validation compares after a model call, it replays them all, once: a transaction that meets a conflict after that comparison runs again without them |
| `repair_mode` | `"prefix"` | `"prefix"` executes every call from the deviation on, as Algorithm 1 does; with `"selective_reuse"` a Reason call after it whose request is the one recorded at its position keeps its response |

**Row locks on PostgreSQL.** When a Data call locks the rows it is going to write (`SELECT ... FOR UPDATE`), Dory locks them at the very beginning of the next transactions that execute the call, V and the private ones. A SERIALIZABLE transaction of PostgreSQL reads as of its first statement and cannot write a row that has changed since (40001); Dory's transactions execute the earlier calls first, so without this none would get through when others write the row all the time. The application writes nothing for Dory: it locks the row at the start of its own transaction, as it would without Dory, and Dory remembers the statement with the call. A statement that calls a function, which might write, is left where it is. When the first lock itself meets a conflict (it waited, and the transaction that had the row committed), nothing was done yet and the transaction is begun again at once. Two transactions of one process that begin with the same lock take turns before they begin, a V first.

**Few messages on PostgreSQL.** V is open from its first lock to its COMMIT, and the longer that takes on a row that others write, the likelier SSI aborts it. So Dory sends its own statements together: the savepoints with the statement after them, and at the end of a Data call its checks, the release of its savepoint and the next one, in one message. Everything is checked as before. A call that only read, by plain SELECTs that call no function and lock no rows, has nothing to check or undo and ends without a message. (Dory tells it by the statement's text: what a view does behind it is not seen, and its deferred constraints are then checked later, at COMMIT at the latest.)

The other settings are waits, timeouts and sizes. A V that the database aborted, and a private transaction that met a conflict or a lock timeout, wait before they run again, longer each time (on PostgreSQL a private transaction waits after a conflict as V does, `conflict_backoff_seconds`: the conflict is over when it is reported); at most `max_concurrent_validates` (1) workflows of a process have a V open at once, so its Vs do not conflict with each other.

## Beside the core

| | |
| --- | --- |
| `Once(dory, tenant_id).run(workflow_id, input, call, *, finish, step, name)` | commits at most once for a workflow ID: V also inserts a row with the output into `dory_meta.completion`, and a completed workflow returns that output. `cancel(workflow_id)` stops a workflow that has not committed. A failure is not recorded, so the same ID can run again. `current_workflow_id()` and `stable_id(label)` belong to it |
| `retrying(call, RetryPolicy(...))` | a Reason call's callback that is tried again when it fails |
| `bind`, `bound`, `variables`, `data_call_number` | in a Data call: the paper's opaque variable bindings. A value is kept in the transaction for its later Data calls, without being returned. Every transaction has values of its own, so in V a later call gets what V read, and a changed value behind a variable reaches no request |
| `register_projection(type, rule)` | what of an object counts when calls are compared. The rules for LangChain's messages, models and tools are in `dory-langgraph` (`dory_langgraph/langchain.py`) |
| `FakeLLMServer` | a fake server with OpenAI's chat completions API, for tests and examples |

**After a crash.** Dory persists nothing of a run. A framework that makes workflows durable passes `step`, its own way to run a durable step: every call that executes outside V goes through it, so the next execution gets the results of the calls that had completed. They may be out of date, and nothing trusts them: V runs every Data call and compares every request.

## Adapters

A new framework needs only a new adapter, and a new database only a new binding. An adapter integrates one framework in three steps, one for each operation: it packs the framework's run loop into `run`, its model calls into `reason_call`, and the calls of its database tools into `data_call`. It contains no protocol logic, and the core no framework's.

| Framework | Adapter |
| --- | --- |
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
| `_binding.py` | the database binding: V, the private transactions, the Data calls in them. What all databases share |
| `_savepoints.py`, `_turns.py` | of PostgreSQL's binding: the savepoints in few messages; the turns of transactions that begin with the same row lock |
| `_postgresql.py`, `_mssql.py`, `_sqlite.py` | the binding of each database, with everything particular to it: PostgreSQL (the commit guard, deferred constraints, a V whose connection was lost), SQL Server (its errors, lost transactions, memory-optimized tables; `pip install dory-core[mssql]` and Microsoft's ODBC driver), SQLite (for tests) |
| `_databases.py` | which binding a database URL gets |
| `_sessions.py` | the sessions of a Data call's callback |
| `_variables.py` | values kept inside a transaction |
| `_sqlstate.py` | the database's errors: a conflict, a timing error, a lost connection, or a call's result |
| `_codec.py` | the canonical form in which requests and results are kept and compared |
| `_config.py`, `_errors.py`, `_types.py` | the settings, the errors, the types |
| `once.py`, `_retry.py`, `_fake_llm.py` | what stands beside the core |

A binding for another database is a subclass of `DatabaseBinding` that begins a SERIALIZABLE transaction (`_open`), counts the rows a transaction changed, makes the completion table, and overrides what the database does differently, such as savepoints, or a transaction that an error ends. The database has to have SERIALIZABLE transactions; whether by locks, by SSI or optimistically makes no difference.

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

The database must be disposable, and one test process uses it at a time. `DORY_TEST_MSSQL_URL` adds SQL Server. `test_interface.py` has the three operations and the application's sessions; `test_protocol.py` follows Algorithm 1; `test_private.py` has the private transactions and `skip_read_only`; `test_row_locks.py` the rows a Data call locks on PostgreSQL, and the turns for them; `test_savepoints.py` PostgreSQL's savepoints and checks in few messages; `test_unchanged_run.py` a V that skips the glue code, and when it does not; `test_codec.py` the form in which requests and results are kept; `test_step.py` a durable framework's step and crashes; `test_once.py` the workflow ID and cancelling; `test_variables.py` variables; `test_waits.py` the waits and `max_concurrent_validates`; `test_lost_connection.py` a V whose connection goes, before its COMMIT or at it; `test_savepoint_ssi.py` that what a failed call read still counts for PostgreSQL; `test_fake_llm.py` the chat completions server of the tests and examples; `test_mssql.py` what only SQL Server shows. The adapters have tests of their own.
