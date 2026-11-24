# Dory in the OpenAI Agents SDK

The OpenAI Agents SDK hosts Dory here, beside DBOS and LangGraph and not through them. An application written for the SDK stays as it is: its agents, its `@function_tool` tools with their SQLAlchemy sessions, `Runner.run`. A run whose database work is to be Dory's says so with its `run_config`, the argument the SDK's `Runner.run` has. Dory takes over that run's database operations, not the agent's control flow: what the run does next (which model to call, which tool, a handoff, when to end) is always the SDK's run loop's to decide, and when the database work is done the run goes on in the SDK. Only a database call enters Dory: from its first call of a database tool until the model no longer asks for one, the run is a Dory workflow, which commits once, like one database transaction, or not at all. Before that, and after the commit, the SDK runs it by itself. A run that calls no database tool never becomes a workflow. The application makes no Dory runtime. The SDK is not changed, and nothing of DBOS or LangGraph is used. The adapter, `dory_openai_agents/_adapter.py`, is the only place where the SDK's data meets Dory; it calls the Dory Runtime interface of the `dory` package in `../dory-core`.

```bash
pip install -e dory-core -e dory-openai-agents    # openai-agents 0.24 or 0.25
```

`examples/README.md` runs the refund example on PostgreSQL step by step: the agent, whose model is called over the OpenAI API (a fake model server by default, or a real model), its log, what it leaves in the database, a second run, and a concurrent refund that makes validate miss and repair run.

## An application and its runs

The application is the SDK's. What makes a run's database work Dory's is its `run_config`: `dory_openai_agents.RunConfig`, the SDK's `RunConfig` with the database's engine and the tools that use it. Without that argument the same run is the SDK's own:

```python
# The application: written for the SDK.
SessionLocal = sessionmaker(engine)                         # SQLAlchemy's own

@function_tool
def read_order(order_id: str) -> dict:
    """The order's customer and its amount in cents."""
    with SessionLocal.begin() as session:
        row = session.execute(
            text("SELECT customer_id, amount_cents FROM orders WHERE id = :id"), {"id": order_id}
        ).one()
        return row._asdict()

agent = Agent(name="refund_agent", instructions="...", model="gpt-5.4-mini", tools=[read_order, ...])

# A run whose database work is Dory's: the run_config is the only thing about Dory.
result = await Runner.run(
    agent,
    "Refund order o-42 of customer c-17.",
    run_config=dory_openai_agents.RunConfig(engine=engine, db_tools=[read_order, ...]),
)
result.final_output
```

| Piece | What it does |
| --- | --- |
| `RunConfig(engine=..., db_tools=...)` | As the `run_config` of a root `Runner.run` or `Runner.run_sync`, it makes that run's database work a Dory workflow (the cuts, below); a run without it is the SDK's own. `engine` is the application's engine, or the URL, of the database the db tools use: Dory runs its transaction there, on connections of its own made from that URL, and keeps its tables (`dory_meta`) there, made when the first run calls a db tool. `db_tools` are the tools that use that database, the `FunctionTool` objects `@function_tool` made, which stay as they are: those of the starting agent and of the agents it can hand off to or run as tools. No other tool is named |
| `RunConfig(..., workflow_id=...)` | The workflow's ID: the application's own request ID, say. Once a workflow has committed, a run with the same ID gets what it committed at its first db tool call: it asks the model until then, and writes nothing again. Without it, see the table below |
| `RunConfig(..., business_errors=..., dory_settings=...)` | The exceptions a workflow may end with as its committed outcome, and Dory's settings other than the database (`tenant_id`, which is `default` without one, `max_attempts`, `compute_retry`, `deadline_seconds`, ...). Every other field is the SDK's own (`model`, `model_settings`, the guardrails, ...); `workflow_name`, when given, is the Dory workflow's name too, which is otherwise the starting agent's |
| `RunConfig(...).cancel(workflow_id)`, `close()` | Cancels a running workflow of that database. `dory_openai_agents.close()` closes the connections Dory keeps (a later run opens them again; the process's end closes them too) |
| the sessions of a db tool | SQLAlchemy's own (`Session(engine)`, a `sessionmaker`), with nothing changed. While a db tool runs in a Dory run they are on the step's connection, and the application's transaction is a savepoint in the step: `begin` sets it, `commit` releases it, `rollback` returns to it, and what a tool leaves uncommitted is undone when the tool returns. Only Dory commits |

`Runner.run` and `Runner.run_sync` take what they always take, but for a conversation kept on the server and a paused run, and return the SDK's `RunResult`: the result of the SDK's own run of the run loop that ended the run, with the application's agents in it. That holds for a workflow ID that has committed before, too: the SDK's loop runs with what that workflow recorded.

## The cuts: where Dory comes in, and where it goes out

Dory takes over a run's database operations, not its control flow. Only a database call enters Dory, and Dory hands the run back when its database work is done; after that the control flow is in the SDK's run loop as before. A run with the `RunConfig` starts as the SDK's own: its run loop runs by itself, and the adapter does no more than keep, in memory, what the models and the tools returned. The first call of a tool named in `db_tools` is where Dory comes in. Where the model, having what the db tools returned, asks for no other db tool, Dory commits and goes out, and the SDK runs the rest.

| | Before the first db tool call | From there until the model asks for no db tool | After the commit |
| --- | --- | --- | --- |
| the control flow: what the run does next (a model call or a tool, which one, when it ends) | the SDK's run loop | the SDK's run loop | the SDK's run loop |
| the database operations | none yet: no Dory runtime, no workflow, nothing of Dory's in the database | Dory's: one workflow, one transaction (prepare, validate, repair, and one commit) | committed; Dory takes no further part |
| a model call | the SDK's own; the response is kept | a compute step | the SDK's own |
| a call of a db tool | Dory comes in | a db step, its SQL in Dory's transaction | |
| a call of any other function tool (the application's, an MCP server's) | the SDK's own; the result is kept | the SDK's own invoker, as a compute step: the tool is not run again for a call it has answered | the SDK's own, after the commit |
| a tool the model's side runs (web search, file search, code interpreter, image generation, hosted MCP) | part of the model call | part of the model call | part of the model call |

Where Dory comes in, the SDK's own run of the loop ends, and Dory runs the run loop again from the start, as it does in every repair. What was kept is taken for the calls made already, so no model and no tool is called a second time, and the run goes on from the db tool. When validate finds a conflict, Dory likewise only has the SDK's loop run the database part again: each step is still the loop's decision, and Dory decides only whether that part runs again and whether to commit. A call still in flight there (an agent that a guardrail runs beside the first model call) is waited for first. Where Dory goes out, the workflow's run of the loop ends with the model's response that asks for no db tool, before the SDK does what that response asks for. Dory validates and commits, and the SDK's loop runs once more from the start, taking what the committed run returned, and goes on by itself from that response: its tool calls, later turns, the final output. The session gets the run's items once, when the run ends. A run that calls no db tool is never Dory's: it ends as the SDK ends it.

A tool that is not a db tool is not part of the transaction. One the model asks for beside a db tool, in the same turn, runs inside the workflow: it has acted before the commit, also when the workflow then fails, and it acts again when, after a conflict, the model asks it for something else. One the model asks for after its database work runs after the commit, once: that is the place for what acts outside the database (a message, a call to another service).

Dory's terms map onto the SDK's:

| Dory | OpenAI Agents SDK |
| --- | --- |
| Dory workflow | the database work of one root `Runner.run` with that `run_config`: the run from its input up to the model's response that asks for no db tool, with every turn and handoff between |
| workflow ID | the `RunConfig`'s `workflow_id`, if it gives one; otherwise, with a session, the session, the number of items it had when the run started and a digest of the input (`<session_id>/<items>/<digest>`); without either, a new ID for every run |
| execution ID | a new one for every run |
| compute step | one model call (`Model.get_response`), named `model:<model name>`; one call of a function tool that is not a db tool |
| db step | one call of a db tool |
| workflow code, run again in prepare and repair | the turn loop, handoffs, guardrails, hooks, dynamic instructions |

In a Dory workflow every model call is a compute step, with nothing said about it. Its input is the whole request: the model's name, the instructions, the conversation items, the tool and handoff definitions, the output type and the model settings; so a changed prompt changes what Dory compares. A db tool runs in a savepoint of Dory's single SERIALIZABLE transaction V, or outside V in a transaction that is rolled back; while it runs, the sessions of its code get that transaction's connection in place of a connection of their engine (the adapter wraps `Session.get_bind` for this, the method SQLAlchemy has for choosing a session's connection, when the first `RunConfig` is made), and SQLAlchemy joins it with a savepoint. Only a db tool's sessions do. Every other function tool runs through the SDK's own invoker: on the SDK's thread for a sync function, with the SDK's handling of its errors and of its `failure_error_function`. The adapter keeps its result as a compute step's, whose input is the arguments the model sent; so its result must be a value Dory can encode (JSON values, `Decimal`, dates, dataclasses, pydantic models). Such a tool may not use the database the `RunConfig` names: a tool that does is named in `db_tools`, since Dory runs a tool more than once (prepare, repair, the replay in validate) and only a db tool's SQL is undone.

So a tool that catches a business error and returns it as its result behaves as it does on a transaction of its own. A conflict or timing error of the database (a serialization failure, a deadlock, a lock or statement timeout) is not the application's to handle there: it passes the application's `except Exception` and Dory tries the step or the validation again, so a retry loop the application keeps for running without Dory has no effect with it.

A db step is one synchronous call. The run loop runs on the event loop of the caller of `run`, and Dory takes step calls only from there, so the adapter calls a db tool's function itself: on the event loop's thread in prepare and repair, where it holds up the other coroutines of that loop while it runs, and on the attempt's thread when validate replays it. A db tool may be written `async def` as long as it waits for nothing (its SQL is synchronous); one that really awaits is refused. Model calls and every other tool run where the SDK runs them.

The tool calls of one turn run one at a time, in the order the model gave them (the adapter sets `RunConfig.tool_execution.max_function_tool_concurrency` to 1), so every run numbers the steps the same way. An input guardrail that runs beside the first model call (the SDK's default) forms a parallel group with it.

Dory finds a step's parents itself (design §3.1). The SDK passes data through the conversation, so the adapter records which step wrote each item: a model's messages and tool calls come from that model call, a tool's output from that tool call. A tool call's parent is the model call that asked for it; a db tool also has the db tool before it, since it may read its rows. A model call's parents are the steps that wrote the items of its input. A model reads the whole conversation so far, so when validate finds a deviation at a tool, the model calls after it are affected and run again, and the steps before it are claimed.

A run that the run loop starts itself, `agent.as_tool(...)` or an agent run by a guardrail or a hook with `Runner.run`, is part of the same run: its model calls and tools are treated alike, and are the workflow's steps while Dory has the run. The adapter gets them, and the root runs with its `RunConfig`, through the SDK's default runner, which it replaces when the first `RunConfig` is made (`set_default_agent_runner`); for every other run that runner does what the one before it did. A tool made by `agent.as_tool` is not a db tool. Its agent reads only the tool call's arguments, so its model calls are not affected by a deviation elsewhere in the conversation. Inside a tool that is not a db tool, `Runner.run` is part of that tool's call.

In a Dory workflow a model call is retried by Dory, not by the SDK (outside one the SDK retries as it does): `ModelSettings.retry` (`max_retries`, and the backoff's `initial_delay` and `multiplier`) becomes the step's retry policy, and a step without one is retried as the setting `compute_retry` says, if the Dory settings have it. Every try counts against the step budget. The retry policy callback, `max_delay` and `jitter` have no counterpart: every error is tried again. Give the client `max_retries=0`. A db tool whose function raises ends with an error as its result; the model gets what the tool's `failure_error_function` makes of it, as in the SDK, where the function gets the step's error (`StepError`), built from canonical fields only. Any other tool fails as it fails in the SDK, and Dory does not retry it.

The run's `context` is copied for every run of the run loop, so what one run wrote into it does not reach the next. A context that cannot be copied whole, because it holds an engine or a client, is copied part by part: of a dataclass, a pydantic model, a dict or a list the parts that can be copied are, and the others are shared by all runs. Tools may read it; data that tools pass to each other belongs in their results, since a step that repair claims does not run again. The caller's own context object is not written to: the result's `context_wrapper` holds the copy of the SDK's run of the loop that ended the run, in which the tools whose results were kept were not called again.

## What stays the application's part

- The tools' SQL goes through SQLAlchemy sessions, on an engine of the database the `RunConfig` names. A session of another database is refused, and so is a connection a db tool opens itself (`engine.connect()`, `engine.begin()`): its SQL would be outside Dory's transaction, and done again each time Dory runs the tool.
- A tool that uses the database is named in `db_tools`, and its effects are all in that database. A tool that acts elsewhere (a message sent, a file written, another service called) runs as in the SDK and is not part of the transaction: see the cuts, above.
- The transaction is Dory's: SERIALIZABLE, whatever isolation level a tool asks for on its session's connection, and ended by Dory alone. A commit or rollback of the whole transaction (on the session's connection, not the session) is refused.
- Every run whose database work should commit as one passes the `RunConfig`: a run without it is the SDK's own, each tool committing by itself, and nothing says so. With it, what a Dory run cannot do (a streamed run, a conversation kept on the server) is refused anywhere in the run, not run by the SDK alone.
- Dory makes its own connections from the engine's URL. What the engine was given beside the URL (`connect_args`, a `creator`) goes to Dory in `dory_settings` (`engine_kwargs`).

On a database without savepoints (SQL Server's memory-optimized tables) a commit of such a session does nothing and its rollback is refused, so an error inside a tool's transaction fails the run.

## The session

While a run with the `RunConfig` goes on, the SDK reads and writes a copy of the session that nothing else sees: every run of the run loop, the SDK's own and Dory's, starts from the items the session had, with the input. The session itself gets the run's items once, when the run ends. So the next run with that session starts from the committed conversation, and is a new workflow.

A run tried again before the items were written (after a crash, a lost reply, or `UNKNOWN_OUTCOME`) has the same session, start and input, so it gets the same workflow ID: at its first db tool call Dory returns the committed outcome, or takes the workflow over and commits it once, and the items are written then. Once they are written, the same input is the session's next turn. An application that needs one workflow across turns, such as one refund per request ID, names it with the `RunConfig`'s `workflow_id`; the items are then not written a second time.

## What a Dory run refuses

When the run starts: a tool that needs approval, and a tool the SDK runs here that is not a function (`ComputerTool`, the shell and patch tools: the SDK would run it again each time Dory runs the loop), on the starting agent or one it can hand off to. While it runs, in a workflow or outside one: a session on the `RunConfig`'s database outside a db tool (a tool that uses the database is named in `db_tools`), `previous_response_id` and `conversation_id` (the model would read what the server kept), a streamed run or model response, a session of a run inside the run, and a session whose earlier items the run removes. In a db tool: a session of another database, a connection the tool opens itself, a commit or rollback of the whole transaction, an `async def` function that waits for something, and an agent run. Each fails with `DoryError` `UNSUPPORTED`, also when the SDK would have handed the error to the model.

`Runner.run_streamed` with the `RunConfig` is refused, and such a run cannot start from a `RunState`. The `RunConfig`'s `cancel(workflow_id)` cancels a running workflow; the SDK keeps no status of its own, so a workflow that has not started is not affected. A session that compacts itself is not compacted by a Dory run.

## Tests

`tests/` needs pytest and pytest-timeout. The applications in it are written for the SDK alone, and a run that Dory runs passes the `RunConfig`; their agents call a chat model over HTTP (`dory.FakeLLMServer`). Every case of `tests/test_runner.py` and `tests/test_run_config.py` runs on PostgreSQL, on SQL Server and on SQLite. Set `DORY_TEST_DATABASE_URL` to the SQLAlchemy URL of a disposable PostgreSQL 16 database and `DORY_TEST_MSSQL_URL` to that of a disposable SQL Server database (it needs pyodbc and Microsoft's ODBC driver; the tests turn Change Tracking on there); the cases of a database without a URL are skipped. SQLite needs no setup:

```bash
DORY_TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB \
DORY_TEST_MSSQL_URL='mssql+pyodbc://USER:PASSWORD@HOST:PORT/DB?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=yes' \
  python -m pytest -q tests                  # -k "not sqlite" leaves SQLite out
```

`tests/test_example.py` runs the example script as `examples/README.md` does, in new processes, on SQLite and on a new PostgreSQL database (the role must be allowed to create databases, otherwise that case is skipped), and the concurrent refund of its step 5. `tests/test_run_config.py` covers what the `RunConfig` says and what follows: the same agent run by the SDK's `Runner` without and with it, the result being the SDK's `RunResult` as of a run without Dory, with the application's agent and tools left as they were; no Dory runtime in the application (the engine or the URL, on a running event loop); the cuts (a run that calls no db tool, which stays the SDK's own with no runtime and no workflow; a run whose first db tool call comes after a model call and another tool, neither of which is called again; a tool after the database work, which runs once and after the commit); tools that are not db tools before the first db tool call and inside the workflow (a function tool, a tool of an MCP server, a tool that fails), through a repair; the workflow ID, the same ID again (the recorded outcome as a `RunResult` too) and another input under it; a concurrent write repaired under the application's own sessions, in async tools; the application's transaction as a savepoint (a commit, a business error that ends one, one left open); sessions of every shape (a session on the engine, a session's connection with an isolation level, mapped objects); a serialization failure that passes the application's retry loop (PostgreSQL); a context with an engine in it; and what such a run may not do (a streamed run, a conversation kept on the server, a session of another database, a tool that uses the database without being a db tool, an async db tool that waits, a connection a db tool opens, a commit of the whole transaction, a tool that runs an agent named as a db tool). `tests/test_runner.py` covers a run as a workflow: a commit and its steps; a concurrent write that makes validate miss and repair run, where the fake server's request log shows that repair asks again only from the deviation on; the tool calls of a turn, run one at a time in the model's order; a run tried again after the commit but before the session was written, the session's next turn, and the same turns on the SDK alone; what a Dory run refuses at its start, and inside it; a model call tried again as `ModelSettings.retry` says, and `compute_retry` for model calls without; a tool's error as the model gets it; a handoff, as an agent and as a `Handoff`, with the application's agents in the result, and a model from the `run_config`; an agent run as a tool, whose model call repair claims when the deviation is elsewhere; an agent run by a guardrail beside the first model call; the final output as the agent's `output_type`; a workflow cancelled while it runs; a run on the caller's event loop with an async tool; the copy of the context; a run that ends early after two conflicts outside V; tools of every shape `function_tool` makes; and a session under a workflow ID of the application's. `tests/test_mssql.py` has what only SQL Server shows: a tool whose result changes while nobody commits, which Change Tracking tells from contention, and four runs that update one row at once, where its lock-based SERIALIZABLE answers with deadlocks and no increment is lost. The example makes its tables as PostgreSQL does, so `tests/test_example.py` does not run on SQL Server.
