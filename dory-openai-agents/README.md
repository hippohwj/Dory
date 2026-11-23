# Dory in the OpenAI Agents SDK

The OpenAI Agents SDK hosts Dory here, beside DBOS and LangGraph and not through them. An agent run by `DoryRunner` is a Dory run: each run is one Dory workflow and commits once, like one database transaction, or not at all. The SDK is not changed, and nothing of DBOS or LangGraph is used. The adapter, `dory_openai_agents/_adapter.py`, is the only place where the SDK's data meets Dory; it calls the Dory Runtime interface of the `dory` package in `../dory-core`.

```bash
pip install -e dory-core -e dory-openai-agents    # openai-agents 0.24 or 0.25
```

`examples/README.md` runs the refund example on PostgreSQL step by step: the agent, whose model is called over the OpenAI API (a fake model server by default, or a real model), its log, what it leaves in the database, a second run, and a concurrent refund that makes validate miss and repair run.

## Writing an agent

A Dory run is an ordinary SDK program with three changes:

| Change | Code |
| --- | --- |
| Make the function tools that use the database with `db_tool` | `@db_tool` in place of `@function_tool`; their SQL goes through `dory_openai_agents.sql_session()` |
| Make the function tools that only compute with `compute_tool` | `@compute_tool` in place of `@function_tool` |
| Run the agent with `DoryRunner` | `DoryRunner(DoryRuntime(settings)).run(agent, input)` in place of `Runner.run(agent, input)` |

```python
runtime = dory.DoryRuntime({"database_url": DSN, "tenant_id": "shop"})
runtime.migrate()                                  # the dory_meta tables, once

@db_tool                                           # a db tool: each call is one db step
def read_order(order_id: str) -> dict:
    """The order's customer and its amount in cents."""
    row = sql_session().execute(
        text("SELECT customer_id, amount_cents FROM orders WHERE id = :id"), {"id": order_id}
    ).one()
    return row._asdict()

agent = Agent(name="refund_agent", instructions="...", model="gpt-5.4-mini", tools=[read_order, ...])
result = await DoryRunner(runtime).run(agent, "Refund order o-42 of customer c-17.")
result.final_output
```

`db_tool` and `compute_tool` take what `function_tool` takes, and return an ordinary `FunctionTool`; given a `FunctionTool` that `function_tool` made, they return a marked copy. `run` and `run_sync` take what `Runner.run` takes (`context`, `max_turns`, `hooks`, `run_config`, `session`, `error_handlers`) and `workflow_id`. They return a `DoryRunResult`, which reads like the SDK's `RunResult`: `final_output` (as the last agent's `output_type`) and `final_output_as`, `new_items` (the items the run added to the conversation, as input items; each is a dict that also has `to_input_item()`, `raw_item` and `type`), `to_input_list()`, `last_agent`, `last_agent_name` and `workflow_id`, all from the committed outcome.

Dory's terms map onto the SDK's:

| Dory | OpenAI Agents SDK |
| --- | --- |
| Dory workflow | one `DoryRunner.run`: from the input to the final output, with every turn and handoff between |
| workflow ID | `workflow_id` given to `run`, if any; otherwise, with a session, the session, the number of items it had when the run started and a digest of the input (`<session_id>/<items>/<digest>`); without either, a new ID for every run |
| execution ID | a new one for every run |
| compute step | one model call (`Model.get_response`), named `model:<model name>`; one call of a compute tool |
| db step | one call of a db tool |
| workflow code, run again in prepare and repair | the turn loop, handoffs, guardrails, hooks, dynamic instructions |

Every model call is a compute step without any marking. Its input is the whole request: the model's name, the instructions, the conversation items, the tool and handoff definitions, the output type and the model settings; so a changed prompt changes what Dory compares. A db tool runs in a savepoint of Dory's single SERIALIZABLE transaction V, or outside V in a transaction that is rolled back; `sql_session()` is Dory's controlled session (design Appendix A.3), and only a db tool has one. A compute tool may not use the database. A tool's input is the arguments the model gave it, and its result must be a value Dory can encode (JSON values, `Decimal`, dates, dataclasses, pydantic models). A compute tool's contract version is a digest of its function's code (design §7.1); one whose result depends on something else declares a version: `@compute_tool(version="review-v2")`. A function tool that is not marked is refused: Dory cannot tell a tool with side effects from one whose result depends only on its arguments.

A db step is one synchronous call. The run loop runs on the event loop of the caller of `run`, and Dory takes step calls only from there, so the adapter calls a db tool's function itself: on the event loop's thread in prepare and repair, where it holds up the other coroutines of that loop while it runs, and on the attempt's thread when validate replays it. A db tool may be written `async def` as long as it waits for nothing (its SQL is synchronous); one that really awaits is refused. Model calls and compute tools may be async; a sync compute tool runs in a worker thread, as in the SDK. `run_sync` runs `run` on the thread's default event loop, like `Runner.run_sync`.

The tool calls of one turn run one at a time, in the order the model gave them (the adapter sets `RunConfig.tool_execution.max_function_tool_concurrency` to 1), so every run numbers the steps the same way. An input guardrail that runs beside the first model call (the SDK's default) forms a parallel group with it.

Dory finds a step's parents itself (design §3.1). The SDK passes data through the conversation, so the adapter records which step wrote each item: a model's messages and tool calls come from that model call, a tool's output from that tool call. A tool call's parent is the model call that asked for it; a db tool also has the db tool before it, since it may read its rows. A model call's parents are the steps that wrote the items of its input. A model reads the whole conversation so far, so when validate finds a deviation at a tool, the model calls after it are affected and run again, and the steps before it are claimed.

A run that the run loop starts itself, `agent.as_tool(...)` or an agent run by a guardrail or a hook with `Runner.run`, is part of the same workflow: its model calls and marked tools are steps too. The adapter gets them through the SDK's default runner, which it replaces when the first `DoryRunner` is made (`set_default_agent_runner`); outside a Dory run that runner does what the one before it did. A tool made by `agent.as_tool` needs no marking. Its agent reads only the tool call's arguments, so its model calls are not affected by a deviation elsewhere in the conversation. Inside a compute tool, `Runner.run` is part of that step.

A model call is retried by Dory, not by the SDK: `ModelSettings.retry` (`max_retries`, and the backoff's `initial_delay` and `multiplier`) becomes the step's retry policy, and a step without one is retried as the setting `compute_retry` says, if the Dory settings have it. Every try counts against the step budget. The retry policy callback, `max_delay` and `jitter` have no counterpart: every error is tried again. Give the client `max_retries=0`. A tool whose function raises ends with an error as its result; the model gets what the tool's `failure_error_function` makes of it, as in the SDK, where the function gets the step's error (`StepError`, `ComputeStepError`), built from canonical fields only.

The run's `context` is copied for every run of the run loop, so what one run wrote into it does not reach the next. A context that cannot be copied whole, because it holds an engine or a client, is copied part by part: of a dataclass, a pydantic model, a dict or a list the parts that can be copied are, and the others are shared by all runs. Tools may read it; data that tools pass to each other belongs in their results, since a step that repair claims does not run again.

## An application written for the SDK alone

The three changes above can stay out of the application's code. `install` names, once at startup, the agents that run with Dory and what kind each of their tools is; `sessionmaker` makes the sessions of the tools' own database code. The agent, its `@function_tool` tools and `Runner.run` are the SDK's, and without the `install` call the same program runs on the SDK alone:

```python
# Startup: the only lines about Dory.
runtime = dory.DoryRuntime({"database_url": DSN, "tenant_id": "shop"})
runtime.migrate()
dory_openai_agents.install(runtime, agents=[agent], db_tools=[read_order, create_refund])
SessionLocal = dory_openai_agents.sessionmaker(engine)      # in place of sqlalchemy.orm.sessionmaker(engine)

# The application.
@function_tool
def read_order(order_id: str) -> dict:
    with SessionLocal.begin() as session:
        ...

result = await Runner.run(agent, "Refund order o-42 of customer c-17.")
```

| Piece | What it does |
| --- | --- |
| `install(runtime, agents=..., db_tools=..., compute_tools=...)` | A root `Runner.run` or `Runner.run_sync` of one of the agents is a `DoryRunner.run` and returns a `DoryRunResult`; other agents run as the SDK runs them. `agents` takes `Agent` objects, or names for agents that are made later (one per request, say). The tools are the `FunctionTool` objects `@function_tool` made: `db_tools` are db steps, `compute_tools` compute steps. It returns the agents' `DoryRunner`; `uninstall()` forgets everything named |
| `sessionmaker(engine)` | Outside a Dory run, SQLAlchemy's `sessionmaker`. In a db tool its sessions are the step's session, and the application's transaction is a savepoint in the step: `begin` sets it, `commit` releases it, `rollback` returns to it, and what a tool leaves uncommitted is undone when the tool returns. Only Dory commits |

So a tool that catches a business error and returns it as its result behaves as it does on a transaction of its own. A conflict or timing error of the database (a serialization failure, a deadlock, a lock or statement timeout) is not the application's to handle there: it passes the application's `except Exception` and Dory tries the step or the validation again, so a retry loop the application keeps for running without Dory has no effect with it.

What stays the application's part:

- The tools' SQL goes through `sessionmaker` (or `sql_session()`), on an engine of the database the runtime runs. A session of another database is refused; SQL on a connection Dory does not know is not protected, and a tool that commits there commits every time Dory runs it.
- A tool's effects are all in that database, or it only computes. A tool of an installed agent that is neither named to `install` nor made with `db_tool` or `compute_tool` is refused: Dory runs a tool more than once (prepare, repair, the replay in validate) and cannot tell which kind it is.
- What Dory's session refuses stays refused in a db tool: the DBAPI connection, execution options on the connection, another isolation level.
- An agent named to `install` never runs without Dory: a streamed run, or a conversation kept on the server, is refused, not run by the SDK alone.

On a database without savepoints (SQL Server's memory-optimized tables) `begin`, `commit` and `rollback` of such a session do nothing, and an error inside a tool fails the run.

## The session

While a run goes on, the SDK reads and writes a copy of the session that nothing else sees: prepare and every repair start from the items the session had, with the input. The session itself gets the run's items once, after the commit. So the next run with that session starts from the committed conversation, and is a new workflow.

A run tried again before the items were written (after a crash, a lost reply, or `UNKNOWN_OUTCOME`) has the same session, start and input, so it gets the same workflow ID: Dory returns the committed outcome without running anything, or takes the workflow over and commits it once, and the items are written then. Once they are written, the same input is the session's next turn. A caller that needs one workflow across turns, such as one refund per request ID, gives `workflow_id` itself; the items are then not written a second time.

## What a Dory run refuses

When the run starts: a function tool that is neither made with `db_tool` or `compute_tool` nor named to `install`, any other kind of tool (`WebSearchTool`, `FileSearchTool`, `CodeInterpreterTool`, `HostedMCPTool`, `ComputerTool`, the shell and patch tools), an MCP server, and a tool that needs approval, on the starting agent or one it can hand off to. While it runs: `sql_session()` or a session of `sessionmaker` outside a db tool, a session of another database, an async db tool that waits for something, a tool the agent got at run time, `previous_response_id` and `conversation_id` (the model would read what the server kept), a streamed run or model response, a session of a run inside the run, an agent run inside a db tool, and a session whose earlier items the run removes. Each fails with `DoryError` `UNSUPPORTED`, also when the SDK would have handed the error to the model.

There is no `run_streamed` (for an installed agent `Runner.run_streamed` is refused), and a run cannot start from a `RunState`. `DoryRunner.cancel(workflow_id)` cancels a running workflow; the SDK keeps no status of its own, so a workflow that has not started is not affected. A session that compacts itself is not compacted by a Dory run.

## Tests

`tests/` needs pytest and pytest-timeout. Its agents call a chat model over HTTP (`dory.FakeLLMServer`). Every case of `tests/test_runner.py` and `tests/test_install.py` runs on PostgreSQL, on SQL Server and on SQLite. Set `DORY_TEST_DATABASE_URL` to the SQLAlchemy URL of a disposable PostgreSQL 16 database and `DORY_TEST_MSSQL_URL` to that of a disposable SQL Server database (it needs pyodbc and Microsoft's ODBC driver; the tests turn Change Tracking on there); the cases of a database without a URL are skipped. SQLite needs no setup:

```bash
DORY_TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB \
DORY_TEST_MSSQL_URL='mssql+pyodbc://USER:PASSWORD@HOST:PORT/DB?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=yes' \
  python -m pytest -q tests                  # -k "not sqlite" leaves SQLite out
```

`tests/test_example.py` runs the example script as `examples/README.md` does, in new processes, on SQLite and on a new PostgreSQL database (the role must be allowed to create databases, otherwise that case is skipped), and the concurrent refund of its step 5. `tests/test_runner.py` covers a commit and its steps; a concurrent write that makes validate miss and repair run, where the fake server's request log shows that repair asks again only from the deviation on; the tool calls of a turn, run one at a time in the model's order; a run tried again after the commit but before the session was written, and the session's next turn; what a Dory run refuses, at its start and inside it; a model call tried again as `ModelSettings.retry` says, and `compute_retry` for steps without; a tool's error as the model gets it; a handoff, as an agent and as a `Handoff`, and a model from the `run_config`; an agent run as a tool, whose model call repair claims when the deviation is elsewhere; an agent run by a guardrail beside the first model call; the final output as the agent's `output_type`; an explicit workflow ID, with a session too; a workflow cancelled while it runs; a run on the caller's event loop with an async tool; the copy of the context; a run that ends early after two conflicts outside V; marking a `FunctionTool` that exists; and the SDK's `Runner` outside a Dory run. `tests/test_install.py` covers an application written for the SDK alone: the same agent run by the SDK's `Runner` without and with `install`, by object and by name, on `run_sync` and on a running event loop; the result read like the SDK's; a concurrent write repaired under the application's own sessions, in async tools; the application's transaction as a savepoint (a commit, a business error that ends one, one left open); a serialization failure that passes the application's retry loop (PostgreSQL); a context with an engine in it; what an installed agent may not do (a tool nobody named, a streamed run, a conversation kept on the server, a session of another database or in a compute tool, an async db tool that waits); and tools named and tools marked under one `DoryRunner`. `tests/test_mssql.py` has what only SQL Server shows: a tool whose result changes while nobody commits, which Change Tracking tells from contention, and four runs that update one row at once, where its lock-based SERIALIZABLE answers with deadlocks and no increment is lost. The example makes its tables as PostgreSQL does, so `tests/test_example.py` does not run on SQL Server.
