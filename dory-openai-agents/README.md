# Dory in the OpenAI Agents SDK

An agent of the OpenAI Agents SDK runs here as one database transaction: it commits once, at its end, or not at all. The application runs its agents with a runner of Dory's in place of the SDK's `Runner`, and marks the tools that use its business database. Everything else stays the SDK's: `Agent`, `@function_tool`, the SDK's `RunConfig` and `RunResult`, and SQLAlchemy's own sessions in the tools. The SDK is not changed, and nothing of another framework is used.

The adapter, `dory_openai_agents/_adapter.py`, is the only place where the SDK's data meets the core (`../dory-core`), and contains no protocol logic. It has the three steps of Section 6.2 of the paper "Observational Equivalence for Agent Workflows", one for each operation of the core:

| Step | In the SDK | In the core |
| --- | --- | --- |
| the run loop, `DoryRunner.run` | `Runner.run` on a copy of the agent and a `RunConfig` | `run` |
| model calls, `DoryModel` | `Model.get_response`, with everything the SDK passes to the model | `reason_call` |
| database tools, `wrap_db_tool` | `on_invoke_tool` of a tool marked `@db_step` | `data_call` |

The SDK reaches every tool of a run through the agent and every model through the `RunConfig`, whose model provider returns it. So the wrappers go into these two objects: the copy of the agent has the wrapped tools, and the provider is a `DoryProvider`.

```bash
pip install -e dory-core -e toolspec -e dory-openai-agents    # openai-agents 0.24 or 0.25
```

`examples/README.md` runs the refund example on PostgreSQL step by step: the agent, whose model is called over the OpenAI API (a fake model server by default, or a real model), its log, what it leaves in the database, a second run, and a concurrent refund that changes a request and makes repair run.

## An application and its runs

The package has two names, `DoryRunner` and `db_step`:

```python
from agents import Agent, function_tool
from dory_openai_agents import DoryRunner, db_step

SessionLocal = sessionmaker(engine)                         # SQLAlchemy's own

@function_tool
@db_step                                                    # this tool uses the business database
def read_order(order_id: str) -> dict:
    """The order's customer and its amount in cents."""
    with SessionLocal.begin() as session:
        row = session.execute(
            text("SELECT customer_id, amount_cents FROM orders WHERE id = :id"), {"id": order_id}
        ).one()
        return row._asdict()

agent = Agent(name="refund_agent", instructions="...", model="gpt-5.4-mini", tools=[read_order, ...])

runner = DoryRunner(engine)                                 # once, for the business database
result = await runner.run(agent, "Refund order o-42 of customer c-17.")   # in place of Runner.run
result.final_output
```

| Piece | What it does |
| --- | --- |
| `DoryRunner(engine, ...)` | The runner of the application's Dory runs, made once. `engine` is the application's engine, or the URL, of the database the db tools use: Dory runs its transaction there, on connections of its own made from that URL, and keeps its table (`dory_meta.completion`) there, made at the first run that has a workflow ID |
| `DoryRunner(..., tenant_id=..., compute_retry=..., **settings)` | `tenant_id` (`default` without one): a workflow ID is unique in its tenant. `compute_retry`: how model calls are tried again (`{"max_attempts": 3, "interval_seconds": 1.0}`). The other keywords are Dory's settings (`K`, `deadline_seconds`, `repair_mode`, `early_validation`, ...: `../dory-core/README.md`) |
| `runner.run(agent, input, ...)`, `runner.run_sync(...)` | Runs the agent as one Dory workflow and returns the SDK's `RunResult`. They take what `Runner.run` and `Runner.run_sync` take (`context`, `max_turns`, `hooks`, `run_config`, `session`, `error_handlers`), but for a conversation kept on the server and a paused run. `run_config` is the SDK's own `RunConfig`; its `workflow_name`, when given, is the Dory workflow's name too, which is otherwise the starting agent's |
| `run(..., workflow_id=...)` | The workflow's ID: the application's own request ID, say. Once a run with an ID has committed, a run with the same ID runs nothing and writes nothing: it returns what was committed. Without it, see the table below |
| `run(..., step=...)` | A durable framework's step, for a run that goes on after a crash (After a crash, below) |
| `runner.cancel(workflow_id)`, `runner.close()` | Cancels a running workflow of that database. `close()` closes the connections Dory keeps (a later run opens them again; the process's end closes them too) |
| `@db_step` | Under `@function_tool`, on the tool's own function: marks a tool that uses the business database. Each call of it in a Dory run is a Data call. The mark is an attribute on the function and nothing else |
| `@db_step(predicate=..., bind=...)` | The same, and what every call of the tool returns to the model is reduced (Observation reduction, below) |
| the sessions of a db tool | SQLAlchemy's own (`Session(engine)`, a `sessionmaker`), with nothing changed. While a db tool runs in a Dory run they are on Dory's connection, and the application's transaction is a savepoint in Dory's: `begin` sets it, `commit` releases it, `rollback` returns to it, and what a tool leaves uncommitted is undone when the tool returns. Only Dory commits |

The same program run through the SDK's own `Runner.run` is the SDK's: the marks do nothing there, and each tool commits by itself. The result of a Dory run is the SDK's `RunResult` of the run of the run loop that committed, with the application's agents in it. For a workflow ID that committed before, it is made from the outcome Dory recorded: the final output (as the agent's output type), the new items and the last agent; it has no raw responses, guardrail results or usage.

Dory's terms map onto the SDK's:

| Dory | OpenAI Agents SDK |
| --- | --- |
| Dory workflow | one `runner.run`: the SDK's run loop from the input to the final output, with every turn and handoff between |
| workflow ID | `run`'s `workflow_id`, if it gives one; otherwise, with a session, the session, the number of items it had when the run started and a digest of the input (`<session_id>/<items>/<digest>`); without either, none: Dory writes no record for the run, which cannot be cancelled or asked for again |
| Reason call | one model call (`Model.get_response`), named `model:<model name>`; one call of a function tool that is not marked `@db_step` (the application's, an MCP server's, an agent run as a tool); one run of a guardrail (of an agent, the `RunConfig` or a tool), named `guardrail:<name>` |
| Data call | one call of a tool marked `@db_step` |
| workflow code, run to speculate, in every repair, and in V when a db tool returned something else there | the turn loop, handoffs, hooks, dynamic instructions |
| the outcome | the final output, the new items and the last agent's name |

## Observation reduction

A model often needs to know only whether a value meets a condition, or only has to pass a value on. A tool that declares it keeps the value itself out of the prompt, so a change of it changes no request and causes no repair (the paper's Section 5.1, `toolspec.reduction`):

```python
@function_tool
@db_step(predicate={"seats_for_2": "seats >= 2"})
def search_direct_flight(flight: str) -> dict: ...      # {"price": 174, "seats": 10} -> {"price": 174, "seats_for_2": true}

@function_tool
@db_step(bind=["order_id"])
def place_new_order(items: list[str]) -> dict: ...      # {"order_id": 3001, "status": "PLACED"} -> {"order_id": "$order_id", "status": "PLACED"}
```

- Both are applied inside the Data call, to every call of the tool, so the trace has the reduced result only. The result is an object or a list of objects, each reduced; a tool that returns JSON text returns JSON text. An object without the declared field, such as an error, stays as it is.
- **`predicate`**: a name and a condition over the result's fields, in `toolspec`'s expression language (`prices.economy * 2 <= 500 && seats >= 2`). The outcome takes the place of the fields it tests.
- **`bind`**: fields whose value stays in the transaction. The model gets a variable, `$order_id`; the next one in the same transaction is `$order_id_2`. Where the model writes the variable, its value is put in: in a later db tool's arguments, inside that Data call, and, before the commit, in the final output, the run's new items and the session's. In V that is the value V read.
- A run in which a tool binds tells the model so: the tool's description gets a sentence, and the db tools' parameters accept a variable where they take a number. A tool that is not a db tool cannot get the value; the model is told, and the tool is not called.
- Run by the SDK's own `Runner`, the tools return what they return without the mark.

**Declared by the model, with each call.** `dory_openai_agents.observed` has the other form, in which the model itself says with a call what it needs (`toolspec`'s views and handles, `../toolspec`). The benchmarks use it.

```python
from dory_openai_agents.observed import inspect, observed

@function_tool
@db_step
@observed(returns=FLIGHTS, read_only=True)   # JSON Schema of the result; "key" names a row's key; "volatile": true hides a field from a call without observe
def search_direct_flight(origin: str, destination: str, date: str, flight_number: str | None = None) -> str: ...
```

The tool then has two more arguments: `observe`, named expressions over a row, and `bind`, fields kept unread, which the result shows as `{"$ref": "fare_3_HAT271"}` (name, the Data call's number, the row's key). Any parameter of any tool so declared takes `{"$ref": ...}` or `{"$expr": "fare_3_HAT271 * 2"}` in place of a value; `inspect` is a tool that evaluates expressions over the kept values; and `{{...}}` in the final reply is filled in from V's values before the commit. A final reply whose `{{...}}` does not parse or names something no tool returned goes back to the model, with what is wrong, up to twice; one still wrong then fails the run with a `dory.VariableError`, nothing committed. `toolspec.OBSERVATION_RULES` is the text an agent's instructions can add. Without Dory the values live in `toolspec.request_environment()`, and `toolspec.render` fills in the reply.

## How a run goes

`runner.run` copies the agent (and the agents it can hand off to), wraps the copy's models and tools, and starts the workflow with the core's `run`, for a run with a workflow ID through `Once.run`, which adds its completion record to the transaction; the workflow function is the SDK's own `Runner.run` on that copy. The application's agents and tools are not changed. So the adapter calls Dory in three places: `run` for the run, `data_call` for a call of a marked tool, and `reason_call` for a model call, a call of any other function tool and a guardrail.

What decides whether a model is called again, and whether the run commits, is the model's request (the prompt), not what the db tools returned. Dory first runs the loop outside V (speculate): every model call and tool call executes and goes into the trace. Then it runs the loop again inside one SERIALIZABLE transaction V (validate): the db tools run in V itself, and a model call, a tool that is not a db tool and a guardrail take the recorded answer as long as their request is the same, byte for byte. When the loop reaches its final output, V commits. V skips the loop's own code as long as every db tool returns what it returned outside V: the loop would then only ask the same and answer the same again. V still executes every db tool and takes every recorded answer, and it begins again, running the loop, at the first db tool that returns something else. When the data a db tool read has changed so that a later request changed with it, V is rolled back at that request, before any model is called, and Dory repairs: it runs the loop outside V, where the calls before that request take what they had in V, and the db tools and the model calls from there on execute again. (With the setting `repair_mode="selective_reuse"` a later request that is the same as the recorded one at its place keeps its recorded answer.) Then it validates again. The result the caller gets is what V committed.

Outside V, Dory also looks for such a change early (`early_validation`, the paper's Section 5.2): before a new db tool runs, the earlier ones run again in its transaction, and when one of them returns something else than before, repair starts there at once, at that db tool. This check looks at what the tool returned to the model, not at the next request, so a change in it always repairs. An application that sends the model facts instead of raw rows (enough seats, not the seat count; Observation reduction, above) pays no model call and no repair when the rows change under it.

No model, guardrail, MCP server or tool that is not a db tool is called while V is open, tracing is off in that run, and the models' clean-up at a run's end is left to the runs outside V.

Every model call is a Reason call, with nothing said about it. Its request is all of it: the model's name, the instructions, the conversation items, the tool and handoff definitions, the output type and the model settings; so a changed prompt changes what Dory compares. A tool marked `@db_step` runs in a savepoint of V, or outside V in a transaction that is rolled back; while it runs, the sessions of its code get that transaction's connection in place of a connection of their engine (the core does this, `dory/_sessions.py`: it wraps `Session.get_bind`, the method SQLAlchemy has for choosing a session's connection, when the first `DoryRunner` is made, the one thing set for the process), and SQLAlchemy joins it with a savepoint. Only a db tool's sessions do. Every other function tool runs through the SDK's own invoker: on the SDK's thread for a sync function, with the SDK's handling of its errors and of its `failure_error_function`. The adapter makes it a Reason call, whose request is the arguments the model sent; so its result must be a value Dory can encode (JSON values, `Decimal`, dates, dataclasses, pydantic models), and the tool is not called again for a call it has answered. Such a tool may not use the business database: a tool that does is marked `@db_step`, since Dory runs a db tool more than once and only a db tool's SQL is undone. A tool the model's side runs (web search, file search, code interpreter, image generation, hosted MCP) is part of the model call.

A tool that is not a db tool is not part of the transaction: it has acted before the commit, also when the run then fails, and it acts again when, after a conflict, the model asks it for something else. What must happen once, with what was committed (a message, a call to another service), is done after `run` returns.

A tool that catches a business error and returns it as its result behaves as it does on a transaction of its own. A conflict or timing error of the database (a serialization failure, a deadlock, a lock or statement timeout) is not the application's to handle there: it passes the application's `except Exception` and Dory tries the call or the validation again, so a retry loop the application keeps for running without Dory has no effect with it.

A Data call is one synchronous call. The run loop runs on the event loop of the caller of `run`, and Dory takes Data calls only from there, so the adapter calls a db tool's function itself: outside V on the event loop's thread, where it holds up the other coroutines of that loop while it runs, and in V on a thread of Dory's, where the run loop has an event loop of its own. A db tool may be written `async def` as long as it waits for nothing (its SQL is synchronous); one that really awaits is refused. Model calls and every other tool run where the SDK runs them.

The tool calls of one turn run one at a time, in the order the model gave them (the adapter sets `RunConfig.tool_execution.max_function_tool_concurrency` to 1 for the run), so every run numbers the calls the same way. The tools of an agent's MCP servers are listed once per run, before its first turn for the starting agent.

A run that the run loop starts itself is not a workflow of its own, and its calls are not Dory's. A tool made by `agent.as_tool(...)` is one Reason call as a whole: its agent's model calls are inside it, and are not made again for a call the tool has answered. An agent that a guardrail runs with `Runner.run` is part of the guardrail's Reason call in the same way. Neither may use a db tool. An agent that a hook runs is workflow code: its model would be called again each time Dory runs the loop, in V too, so a hook should not run one.

A model call is retried by Dory, not by the SDK: `ModelSettings.retry` (`max_retries`, and the backoff's `initial_delay` and `multiplier`) becomes the call's retry policy, and a call without one is retried as `compute_retry` says, if the runner was given it. The retry policy callback, `max_delay` and `jitter` have no counterpart: every error is tried again. Give the client `max_retries=0`. A db tool whose function raises ends with an error as its result; the model gets what the tool's `failure_error_function` makes of it, as in the SDK, where the function gets a `dory.DataCallError`, built from canonical fields only. Any other tool fails as it fails in the SDK, and Dory does not retry it.

The run's `context` is copied for every run of the run loop, so what one run wrote into it does not reach the next. A context that cannot be copied whole, because it holds an engine or a client, is copied part by part: of a dataclass, a pydantic model, a dict or a list the parts that can be copied are, and the others are shared by all runs. Tools may read it; data that tools pass to each other belongs in their results, since a call whose recorded result is taken, in V or in a repair, does not run again. When instructions are made from what such a tool wrote into the context, a run of the loop in V or in a repair makes another request, and the model is asked again. The caller's own context object is not written to: the result's `context_wrapper` holds the copy of the run of the loop that committed. When V skipped the loop, that is the run before V, and the db tools ran again in V on its copy. A db tool may therefore set something in the context, and it is V's in the end, but it must not add to something there: each transaction that executes the tool adds once more.

## What stays the application's part

- Hooks and dynamic instructions are workflow code: each runs outside V, again in every repair, and in V, while a transaction is open, when a db tool returned something else there. They must not call a model or another service and may not use the database, and instructions must come out the same in every run (no time or random value in them). A log line a hook writes appears once for every run of the loop.
- The tools' SQL goes through SQLAlchemy sessions, on an engine of the runner's database. A session of another database is refused, and so is a connection a db tool opens itself (`engine.connect()`, `engine.begin()`): its SQL would be outside Dory's transaction, and done again each time Dory runs the tool.
- A tool that uses the database is marked `@db_step`, and its effects are all in that database. A tool that acts elsewhere (a message sent, a file written, another service called) runs as in the SDK, before the commit, and is not part of the transaction.
- The transaction is Dory's: SERIALIZABLE, whatever isolation level a tool asks for on its session's connection, and ended by Dory alone. A commit or rollback of the whole transaction (on the session's connection, not the session) is refused.
- A run that should commit as one goes through the runner: the same agent run with the SDK's `Runner.run` is the SDK's own, each tool committing by itself.
- Dory makes its own connections from the engine's URL. What the engine was given beside the URL (`connect_args`, a `creator`) goes to the runner as the setting `engine_kwargs`.

On a database without savepoints (SQL Server's memory-optimized tables) the tool's own transaction is Dory's: a commit of such a session does nothing and its rollback is refused, so a business error inside a tool's transaction fails the run. The rollback that follows a conflict of the database is not refused: the conflict goes to Dory there as on any database, and Dory tries the call or the validation again.

## The session

While a run goes on, the SDK reads and writes a copy of the session that nothing else sees: every run of the run loop starts from the items the session had, with the input. The session itself gets the committed run's items once, after the commit. So the next run with that session starts from the committed conversation, and is a new workflow.

A run tried again before the items were written (after a crash, a lost reply, or `UNKNOWN_OUTCOME`) has the same session, start and input, so it gets the same workflow ID: Dory returns the committed outcome, or runs the workflow, and the items are written then. Once they are written, the same input is the session's next turn. An application that needs one workflow across turns, such as one refund per request ID, names it with `run`'s `workflow_id`; the items are then not written a second time.

## After a crash

Dory keeps nothing of a run that has not committed, so after a crash the same `workflow_id` runs from the start. A framework that makes workflows durable gives `run` its own step, and the run then goes on where it stopped (the paper's Section 3.5):

```python
def step(call, execute):              # call.position, call.name, call.digest
    found = load(call.position)       # what an earlier execution of this workflow recorded
    if found is not None and found["digest"] == call.digest:
        return found["result"]        # for a Reason call: an awaitable of it
    ...                               # execute(), record what it returns (JSON values), return it

await runner.run(agent, input, workflow_id="refund-0001", step=step)
```

- Every model call, db tool and other tool that runs outside V, to speculate or in a repair, goes through the step. The next execution gets the recorded results of the calls that had completed and runs the others.
- A model call and a tool that is not a db tool are async: `execute` is then a coroutine function, and what the step returns is awaited. `tests/test_recovery.py` has a whole step.
- A recorded result may be out of date. V runs every db tool and compares every request as always, so nothing relies on it.
- A run with a step needs a workflow ID or a session: a run that had committed before the crash returns what it committed.
- Guardrails, and the list of an MCP server's tools, are no steps: what they return is no JSON value, so they run again after a crash.

## What a Dory run refuses

When the run starts: a tool that needs approval, and a tool the SDK runs here that is not a function (`ComputerTool`, the shell and patch tools: the SDK would run it again each time Dory runs the loop), on the starting agent or one it can hand off to; `previous_response_id`, `conversation_id` and `auto_previous_response_id` (the model would read what the server kept); a run from a `RunState`; a run of a `DoryRunner` inside a Dory run. While it runs: a session on the runner's database outside a db tool (a tool that uses the database is marked `@db_step`), a streamed model response, and a session whose earlier items the run removes. In a db tool: a session of another database, a connection the tool opens itself, a commit or rollback of the whole transaction, and an `async def` function that waits for something. Each fails with `DoryError` `UNSUPPORTED`, also when the SDK would have handed the error to the model.

The runner has no `run_streamed`. `runner.cancel(workflow_id)` cancels a running workflow; the SDK keeps no status of its own, so a workflow that has not started is not affected. A session that compacts itself is not compacted by a Dory run.

## Tests

`tests/` needs pytest and pytest-timeout. The applications in it are the SDK's, with their database tools marked `@db_step`, and a run that Dory runs is made with a `DoryRunner`; their agents call a chat model over HTTP (`dory.FakeLLMServer`). Every case of `tests/test_runner.py` and `tests/test_application.py` runs on PostgreSQL, on SQL Server and on SQLite. Set `DORY_TEST_DATABASE_URL` to the SQLAlchemy URL of a disposable PostgreSQL 16 database and `DORY_TEST_MSSQL_URL` to that of a disposable SQL Server database (it needs pyodbc and Microsoft's ODBC driver); the cases of a database without a URL are skipped. SQLite needs no setup:

```bash
DORY_TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB \
DORY_TEST_MSSQL_URL='mssql+pyodbc://USER:PASSWORD@HOST:PORT/DB?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=yes' \
  python -m pytest -q tests                  # -k "not sqlite" leaves SQLite out
```

| File | What it covers |
| --- | --- |
| `test_application.py` | what the application writes and what follows: the same agent run by the SDK's `Runner` and by a `DoryRunner`; what `@db_step` takes; a run without a db tool; tools without the mark, through a repair; the workflow ID, and the same ID again; the application's sessions and its transaction as a savepoint; a database conflict that passes the application's retry loop; a context with an engine in it; what such a run may not do |
| `test_runner.py` | a run as a workflow: a commit and its calls; a concurrent write that changes a request, where the fake server's request log shows that repair asks again only from the change on; the tool calls of a turn; the session and its next turn; what a run refuses at its start; retries; a tool's error as the model gets it; handoffs; an agent run as a tool or by a guardrail; the final output as the agent's `output_type`; cancelling; the copy of the context |
| `test_run_in_v.py` | the run in V: nothing waits for a service and nothing is traced there; guardrails of every kind; instructions made from what a tool left in the context; SQL in a hook, which is refused |
| `test_reduction.py` | `@db_step(predicate=, bind=)` in runs: the paper's flight booking and order programs, each with a change committed while the model thinks; variables in later calls, the reply, the session and a typed reply; what the model is told; early validation compares the reduced result (what can be declared is tested in `../toolspec`) |
| `test_observed.py` | `@observed` and `inspect`, with the SDK's own `Runner` and in Dory runs, each with one change committed between speculate and V |
| `test_example.py` | the example script as `examples/README.md` runs it, in new processes, on SQLite and on a new PostgreSQL database (the role must be allowed to create databases), and the concurrent refund of its step 5; not on SQL Server |
| `test_recovery.py` | a run without a workflow ID or a session, which leaves no record; a run that goes on after a crash with a framework's `step`; a recorded read that is out of date; guardrails after a crash |
| `test_unchanged_run.py` | V skips the run loop when nothing it read changed; the reply, the session, the context and the same ID again |
| `test_mssql.py` | what only SQL Server shows: four runs that update one row at once, under its lock-based SERIALIZABLE and on a memory-optimized table |
