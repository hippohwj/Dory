# Dory in the OpenAI Agents SDK

The OpenAI Agents SDK hosts Dory here, beside DBOS and LangGraph and not through them. The adapter is built the way DBOS's own `dbos-openai-agents` hosts DBOS: an application runs its agents with a runner of Dory's in place of the SDK's `Runner`, and marks the tools that use its business database. Everything else stays the SDK's: `Agent`, `@function_tool`, the SDK's `RunConfig` and `RunResult`, and SQLAlchemy's own sessions in the tools. One run is one Dory workflow, from its start to its final output: it commits once, like one database transaction, or not at all. The application makes no Dory runtime. The SDK is not changed, nothing is replaced in the process's SDK (its default runner stays), and nothing of DBOS or LangGraph is used. The adapter, `dory_openai_agents/_adapter.py`, is the only place where the SDK's data meets Dory; it calls the Dory Runtime interface of the `dory` package in `../dory-core`.

```bash
pip install -e dory-core -e dory-openai-agents    # openai-agents 0.24 or 0.25
```

`examples/README.md` runs the refund example on PostgreSQL step by step: the agent, whose model is called over the OpenAI API (a fake model server by default, or a real model), its log, what it leaves in the database, a second run, and a concurrent refund that makes validate miss and repair run.

## An application and its runs

The package has four names: `DoryRunner` and `db_step`, and `observed` and `inspect` for tools that declare their results (Views and handles, below):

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
| `DoryRunner(engine, ...)` | The runner of the application's Dory runs, made once. `engine` is the application's engine, or the URL, of the database the db tools use: Dory runs its transaction there, on connections of its own made from that URL, and keeps its tables (`dory_meta`) there, made at the first run |
| `DoryRunner(..., business_errors=..., **settings)` | The exceptions a run may end with as its committed outcome, and Dory's other settings as keywords (`tenant_id`, which is `default` without one, `max_attempts`, `compute_retry`, `deadline_seconds`, ...) |
| `runner.run(agent, input, ...)`, `runner.run_sync(...)` | Runs the agent as one Dory workflow and returns the SDK's `RunResult`. They take what `Runner.run` and `Runner.run_sync` take (`context`, `max_turns`, `hooks`, `run_config`, `session`, `error_handlers`), but for a conversation kept on the server and a paused run. `run_config` is the SDK's own `RunConfig`; its `workflow_name`, when given, is the Dory workflow's name too, which is otherwise the starting agent's |
| `run(..., workflow_id=...)` | The workflow's ID: the application's own request ID, say. Once a run with an ID has committed, a run with the same ID runs nothing and writes nothing: it returns what was committed. Without it, see the table below |
| `runner.cancel(workflow_id)`, `runner.close()` | Cancels a running workflow of that database. `close()` closes the connections Dory keeps (a later run opens them again; the process's end closes them too) |
| `@db_step` | Under `@function_tool`, on the tool's own function: marks a tool that uses the business database. Each call of it in a Dory run is a db step. The mark is an attribute on the function and nothing else |
| `@observed(returns, read_only=False)`, `inspect` | Under `@db_step`: the tool's result is declared, so the model can read only part of it and pass values on unread. `inspect` is a tool for expressions over those values (Views and handles, below) |
| the sessions of a db tool | SQLAlchemy's own (`Session(engine)`, a `sessionmaker`), with nothing changed. While a db tool runs in a Dory run they are on the step's connection, and the application's transaction is a savepoint in the step: `begin` sets it, `commit` releases it, `rollback` returns to it, and what a tool leaves uncommitted is undone when the tool returns. Only Dory commits |

The same program run through the SDK's own `Runner.run` is the SDK's: the marks do nothing there, and each tool commits by itself. The result of a Dory run is the SDK's `RunResult` of the run of the run loop that committed, with the application's agents in it. For a workflow ID that committed before, it is made from the outcome Dory recorded: the final output (as the agent's output type), the new items and the last agent; it has no raw responses, guardrail results or usage.

Dory's terms map onto the SDK's:

| Dory | OpenAI Agents SDK |
| --- | --- |
| Dory workflow | one `runner.run`: the SDK's run loop from the input to the final output, with every turn and handoff between |
| workflow ID | `run`'s `workflow_id`, if it gives one; otherwise, with a session, the session, the number of items it had when the run started and a digest of the input (`<session_id>/<items>/<digest>`); without either, a new ID for every run |
| execution ID | a new one for every run |
| compute step | one model call (`Model.get_response`), named `model:<model name>`; one call of a function tool that is not marked `@db_step` (the application's, an MCP server's, an agent run as a tool); one run of a guardrail (of an agent, the `RunConfig` or a tool), named `guardrail:<name>` |
| db step | one call of a tool marked `@db_step` |
| workflow code, run to prepare, in V and in every repair | the turn loop, handoffs, hooks, dynamic instructions |
| the outcome | the final output, the new items and the last agent's name |

## Views and handles

A db tool may declare its result with toolspec's views and handles (`../toolspec`), so that the model reads only what its decision needs: a value that changes behind an answer that stays the same then changes no request.

```python
@function_tool
@db_step
@observed(returns=FLIGHTS, read_only=True)   # JSON Schema of the result; "key" names a row's key; "volatile": true hides a field from a call without observe
def search_direct_flight(origin: str, destination: str, date: str, flight_number: str | None = None) -> str: ...
```

The model then calls it with two more arguments: `observe`, named expressions over a row (`prices.economy * 2 <= 500`); `bind`, fields kept unread as handles, which the result shows as `{"$ref": "fare_3_HAT271"}` (name, the db step's number, the row's key). Any parameter of any tool so declared takes `{"$ref": ...}` or `{"$expr": "fare_3_HAT271 * 2"}` in place of a value; `inspect` evaluates expressions over handles; and `{{...}}` in the final reply is filled in from V's handles before the commit (an export hook the runner gives Dory). A final reply whose `{{...}}` does not parse or names a handle no tool returned to the model goes back to the model before the commit, with what is wrong, up to twice; only the reply it ends with joins the conversation, and one still wrong then fails the run (WORKFLOW_ERROR, nothing committed). `@observed` widens the function's signature for the SDK's schema and adds the result's shape to its description; `toolspec.OBSERVATION_RULES` is the text an agent's instructions can add. A handle's value is the one the transaction read: in V, V's own. Without Dory (the SDK's `Runner`, a long transaction) the handles live in `toolspec.request_environment()`, and `toolspec.render` fills in the reply; outside any, `observe` works and handles are refused. Which rows a list holds is the tool's: there is no filter in the call, and a model that wants one row asks the tool for it through the tool's own parameters (here `flight_number`), so that the query reads only that row and V's reads are only that row's.

## How a run goes

`runner.run` copies the agent (and the agents it can hand off to), wraps the copy's models and tools, and starts the workflow with `DoryRuntime.run_async`; the workflow function is the SDK's own `Runner.run` on that copy. The application's agents and tools are not changed. So the adapter calls the Dory core in four places: `run_async` for the run, `run_compute_step` for a model call, `run_db_step` for a call of a marked tool, and `run_compute_step` for a call of any other function tool or a guardrail.

What decides whether a model is called again, and whether the run commits, is the model's request (the prompt), not what the db steps returned. Prepare runs the loop once: every model call and tool call executes and goes into the memo. Validate runs the loop again inside one SERIALIZABLE transaction V: the db tools run in V itself, and a model call, a tool that is not a db tool and a guardrail take the recorded answer as long as their request is the same, byte for byte. When the loop reaches its final output, V commits. When the data a db tool read has changed so that a later request changed with it, V is rolled back at that request, before any model is called, and Dory repairs: it runs the loop outside V, where the calls before that request take what they had in V, the db tools from there on execute again, and each later request that is the same as the recorded one at its place takes the recorded answer; only a changed one calls the model. So an application that sends the model facts instead of raw rows (enough seats, not the seat count) pays no model call, and no repair either, when the rows change under it. The result the caller gets is the one of the run in V.

No model, guardrail, MCP server or tool that is not a db tool is called while V is open, tracing is off in that run, and the models' clean-up at a run's end is left to the runs outside V.

Every model call is a compute step, with nothing said about it. Its input is the whole request: the model's name, the instructions, the conversation items, the tool and handoff definitions, the output type and the model settings; so a changed prompt changes what Dory compares. A tool marked `@db_step` runs in a savepoint of V, or outside V in a transaction that is rolled back; while it runs, the sessions of its code get that transaction's connection in place of a connection of their engine (the adapter wraps `Session.get_bind` for this, the method SQLAlchemy has for choosing a session's connection, when the first `DoryRunner` is made: the one thing it sets for the process), and SQLAlchemy joins it with a savepoint. Only a db tool's sessions do. Every other function tool runs through the SDK's own invoker: on the SDK's thread for a sync function, with the SDK's handling of its errors and of its `failure_error_function`. The adapter keeps its result as a compute step's, whose input is the arguments the model sent; so its result must be a value Dory can encode (JSON values, `Decimal`, dates, dataclasses, pydantic models), and the tool is not called again for a call it has answered. Such a tool may not use the business database: a tool that does is marked `@db_step`, since Dory runs a db tool more than once (prepare, V, repair) and only a db tool's SQL is undone. A tool the model's side runs (web search, file search, code interpreter, image generation, hosted MCP) is part of the model call.

A tool that is not a db tool is not part of the transaction: it has acted before the commit, also when the run then fails, and it acts again when, after a conflict, the model asks it for something else. What must happen once, with what was committed (a message, a call to another service), is done after `run` returns.

A tool that catches a business error and returns it as its result behaves as it does on a transaction of its own. A conflict or timing error of the database (a serialization failure, a deadlock, a lock or statement timeout) is not the application's to handle there: it passes the application's `except Exception` and Dory tries the step or the validation again, so a retry loop the application keeps for running without Dory has no effect with it.

A db step is one synchronous call. The run loop runs on the event loop of the caller of `run`, and Dory takes step calls only from there, so the adapter calls a db tool's function itself: on the event loop's thread in prepare and repair, where it holds up the other coroutines of that loop while it runs, and on the attempt's thread in V, where the run loop has an event loop of its own. A db tool may be written `async def` as long as it waits for nothing (its SQL is synchronous); one that really awaits is refused. Model calls and every other tool run where the SDK runs them.

The tool calls of one turn run one at a time, in the order the model gave them (the adapter sets `RunConfig.tool_execution.max_function_tool_concurrency` to 1 for the run), so every run numbers the steps the same way. The tools of an agent's MCP servers are listed once per run, before its first turn for the starting agent.

A run that the run loop starts itself is not a workflow of its own, and its calls are not steps. A tool made by `agent.as_tool(...)` is one compute step as a whole: its agent's model calls are inside that step, and are not made again for a call the tool has answered. An agent that a guardrail runs with `Runner.run` is part of the guardrail's compute step in the same way. Neither may use a db tool. An agent that a hook runs is workflow code: its model would be called again each time Dory runs the loop, in V too, so a hook should not run one.

A model call is retried by Dory, not by the SDK: `ModelSettings.retry` (`max_retries`, and the backoff's `initial_delay` and `multiplier`) becomes the step's retry policy, and a step without one is retried as the setting `compute_retry` says, if the runner was given it. Every try counts against the step budget. The retry policy callback, `max_delay` and `jitter` have no counterpart: every error is tried again. Give the client `max_retries=0`. A db tool whose function raises ends with an error as its result; the model gets what the tool's `failure_error_function` makes of it, as in the SDK, where the function gets the step's error (`StepError`), built from canonical fields only. Any other tool fails as it fails in the SDK, and Dory does not retry it.

The run's `context` is copied for every run of the run loop, so what one run wrote into it does not reach the next. A context that cannot be copied whole, because it holds an engine or a client, is copied part by part: of a dataclass, a pydantic model, a dict or a list the parts that can be copied are, and the others are shared by all runs. Tools may read it; data that tools pass to each other belongs in their results, since a step whose recorded result is taken, in V or in a repair, does not run again. When instructions are made from what such a tool wrote into the context, V's request differs from the recorded one and the run fails with `NONDETERMINISTIC_WORKFLOW`. The caller's own context object is not written to: the result's `context_wrapper` holds the copy of the run of the loop that committed.

## What stays the application's part

- Hooks and dynamic instructions are workflow code: each runs at least twice in a run, once of them in V, while a transaction is open. They must not call a model or another service and may not use the database, and instructions must come out the same in every run (no time or random value in them). A log line a hook writes appears once for every run of the loop.
- The tools' SQL goes through SQLAlchemy sessions, on an engine of the runner's database. A session of another database is refused, and so is a connection a db tool opens itself (`engine.connect()`, `engine.begin()`): its SQL would be outside Dory's transaction, and done again each time Dory runs the tool.
- A tool that uses the database is marked `@db_step`, and its effects are all in that database. A tool that acts elsewhere (a message sent, a file written, another service called) runs as in the SDK, before the commit, and is not part of the transaction.
- The transaction is Dory's: SERIALIZABLE, whatever isolation level a tool asks for on its session's connection, and ended by Dory alone. A commit or rollback of the whole transaction (on the session's connection, not the session) is refused.
- A run that should commit as one goes through the runner: the same agent run with the SDK's `Runner.run` is the SDK's own, each tool committing by itself.
- Dory makes its own connections from the engine's URL. What the engine was given beside the URL (`connect_args`, a `creator`) goes to the runner as the setting `engine_kwargs`.

On a database without savepoints (SQL Server's memory-optimized tables) the tool's own transaction is the step's: a commit of such a session does nothing and its rollback is refused, so a business error inside a tool's transaction fails the run. The rollback that follows a conflict of the database is not refused: the conflict goes to Dory there as on any database, and Dory tries the step or the validation again.

## The session

While a run goes on, the SDK reads and writes a copy of the session that nothing else sees: every run of the run loop starts from the items the session had, with the input. The session itself gets the committed run's items once, after the commit. So the next run with that session starts from the committed conversation, and is a new workflow.

A run tried again before the items were written (after a crash, a lost reply, or `UNKNOWN_OUTCOME`) has the same session, start and input, so it gets the same workflow ID: Dory returns the committed outcome, or takes the workflow over and commits it once, and the items are written then. Once they are written, the same input is the session's next turn. An application that needs one workflow across turns, such as one refund per request ID, names it with `run`'s `workflow_id`; the items are then not written a second time.

## What a Dory run refuses

When the run starts: a tool that needs approval, and a tool the SDK runs here that is not a function (`ComputerTool`, the shell and patch tools: the SDK would run it again each time Dory runs the loop), on the starting agent or one it can hand off to; `previous_response_id`, `conversation_id` and `auto_previous_response_id` (the model would read what the server kept); a run from a `RunState`; a run of a `DoryRunner` inside a Dory run. While it runs: a session on the runner's database outside a db tool (a tool that uses the database is marked `@db_step`), a streamed model response, and a session whose earlier items the run removes. In a db tool: a session of another database, a connection the tool opens itself, a commit or rollback of the whole transaction, and an `async def` function that waits for something. Each fails with `DoryError` `UNSUPPORTED`, also when the SDK would have handed the error to the model.

The runner has no `run_streamed`. `runner.cancel(workflow_id)` cancels a running workflow; the SDK keeps no status of its own, so a workflow that has not started is not affected. A session that compacts itself is not compacted by a Dory run.

## Tests

`tests/` needs pytest and pytest-timeout. The applications in it are the SDK's, with their database tools marked `@db_step`, and a run that Dory runs is made with a `DoryRunner`; their agents call a chat model over HTTP (`dory.FakeLLMServer`). Every case of `tests/test_runner.py` and `tests/test_application.py` runs on PostgreSQL, on SQL Server and on SQLite. Set `DORY_TEST_DATABASE_URL` to the SQLAlchemy URL of a disposable PostgreSQL 16 database and `DORY_TEST_MSSQL_URL` to that of a disposable SQL Server database (it needs pyodbc and Microsoft's ODBC driver; the tests turn Change Tracking on there); the cases of a database without a URL are skipped. SQLite needs no setup:

```bash
DORY_TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB \
DORY_TEST_MSSQL_URL='mssql+pyodbc://USER:PASSWORD@HOST:PORT/DB?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=yes' \
  python -m pytest -q tests                  # -k "not sqlite" leaves SQLite out
```

`tests/test_example.py` runs the example script as `examples/README.md` does, in new processes, on SQLite and on a new PostgreSQL database (the role must be allowed to create databases, otherwise that case is skipped), and the concurrent refund of its step 5. `tests/test_application.py` covers what the application writes and what follows: the same agent run by the SDK's `Runner` and by a `DoryRunner`, the result being the SDK's `RunResult` as of a run without Dory, with the application's agent and tools left as they were; no Dory runtime in the application (the engine or the URL, on a running event loop, a closed runner run again); what `@db_step` takes; a run that calls no db tool, which is a workflow too; tools without the mark (a function tool, a tool of an MCP server, a tool that fails), through a repair; a tool the model asks for after its database work, which runs before the commit and again in a repair; the workflow ID, the same ID again (the recorded outcome as a `RunResult` too) and another input under it; a concurrent write repaired under the application's own sessions, in async tools; the application's transaction as a savepoint (a commit, a business error that ends one, one left open); sessions of every shape (a session on the engine, a session's connection with an isolation level, mapped objects); a serialization failure that passes the application's retry loop (PostgreSQL); a context with an engine in it; and what such a run may not do (a conversation kept on the server, a session of another database, a tool that uses the database without the mark, an async db tool that waits, a connection a db tool opens, a commit of the whole transaction). `tests/test_runner.py` covers a run as a workflow: a commit and its steps; a concurrent write that changes a request and makes repair run, where the fake server's request log shows that repair asks again only from the change on; the tool calls of a turn, run one at a time in the model's order; a run tried again after the commit but before the session was written, the session's next turn, and the same turns on the SDK alone; what a Dory run refuses at its start; a model call tried again as `ModelSettings.retry` says, and `compute_retry` for model calls without; a tool's error as the model gets it; a handoff, as an agent and as a `Handoff`, with the application's agents in the result, and a model from the `run_config`; an agent run as a tool, one compute step whose recorded result V and repair take when the change is elsewhere, and which may not use a db tool; an agent run by a guardrail, whose model is asked once; the final output as the agent's `output_type`; a workflow cancelled while it runs; a run on the caller's event loop with an async tool; the copy of the context; a run that ends early after two conflicts outside V; tools of every shape `function_tool` makes; and a session under a workflow ID of the application's. `tests/test_run_in_v.py` covers the run in V: no model, guardrail, tool without the mark or MCP server is called while V is open, and nothing is traced there; guardrails of every kind and a tripwire; instructions made from what a tool wrote into the context, which fails the run; and SQL in a hook, which is refused. `tests/test_observed.py` covers views and handles: the widened schema, and the SDK's own `Runner` with a request environment (no database); and in Dory runs, each with one change committed between prepare and V, a seat count hidden behind a comparison (one validate), an observed fare (a repair), a handle passing V's ID on to the next tool and the reply, an argument computed from a handle, a bound ID also observed and one read through `inspect` (repairs), a failed step's handle gone, a volatile field hidden from a call without observe and read through observe, a reply naming an unknown handle, which the model writes again before the commit, and one that stays wrong (WORKFLOW_ERROR, nothing committed), and every expression giving the same value each time it runs. `tests/test_mssql.py` has what only SQL Server shows: a tool whose result changes while nobody commits, which Change Tracking tells from contention, four runs that update one row at once, where its lock-based SERIALIZABLE answers with deadlocks and no increment is lost, and the same four runs on a memory-optimized table, where a tool's own transaction is the step's and a conflict in it still goes to Dory. The example makes its tables as PostgreSQL does, so `tests/test_example.py` does not run on SQL Server.
