# toolspec

Tools as data, and observation reduction declared on them. A tool returns only what the agent's decision needs; the write that acts on the decision checks the exact value itself. A runtime that validates what each step returned, such as Dory (`../dory-core`), then sees no deviation when only the part the tool leaves out changes: no rollback, no repair, no model call.

The reduction happens inside the tool, not in the prompt. A view or middleware that trims the prompt still leaves the raw result in what the runtime records and validates, so a changed count still costs a repair round; only the model call is saved.

The package imports no runtime, no agent framework and no application (working name: `toolspec`).

```bash
pip install -e toolspec       # imports as toolspec
```

## The pieces

| Piece | What it is |
| --- | --- |
| `ToolSpec` | a tool: name, description, input and output JSON Schema, a read-only flag, and `fn(session, **args)`, which runs its SQL on the session it is given. Call it as `spec(session, **args)` |
| `derive(raw, project, output_schema=...)` or `derive(raw, each_item=..., output_schema=...)` | a tool that runs the raw one and then a pure projection of its result, in the same call; it keeps the raw tool's name and input, so the agent calls it as before |
| procedure tool | a `ToolSpec` whose function calls other tools on the session it was given: one step for whoever runs it |
| `Variant(name, tools)` | the tools a run uses, one per name, such as raw or reduced; `table(wrap)` gives a host's table of tools |
| `add_listener(fn)` | hooks: after each call, its name, arguments and a digest of the raw and of the returned result (`ToolCall`) |
| `check_observation(projection, raw, observed)` | for a consistency check: is the observation the projection of the raw value the committing transaction read? |

`ToolSpec`'s fields follow the shape MCP and the OpenAI Agents SDK use for tool definitions. Only the shape is borrowed: the tool runs in the caller's process, on the caller's session.

## Rules

A procedure tool:

1. every inner call uses the session the procedure was given;
2. it opens no transaction, never commits, and calls tools, never the host's steps (Dory fails a workflow that calls a step inside a step);
3. each execution, a replay in V included, starts with fresh local values and computes them again;
4. only its return value reaches the agent and the runtime.

These bindings live inside one procedure. A value bound in one step and used in a later one without being shown to the agent is not part of this package.

A run:

- its tools, projections and schemas stay fixed for the whole run, validation and repair included;
- a projection is deterministic: the tests apply each one twice and compare;
- the run records which variant it used.

The hooks show, across the executions of one call, when the raw result changed and the returned one did not. They count no conflicts and no model calls: those come from comparing runs with and without the reduction.

A consistency check compares an observation with the projection of the value as the committing transaction read it (task 8: the booking's `seats_before`), not with the value at commit: a booking that takes the last two seats leaves none, and a search that said "seats for 2" was right.

## Hosts

A host needs a small adapter that turns a `ToolSpec` into its own kind of tool:

| Host | The adapter |
| --- | --- |
| task 8 (`../tau-bench`) | builds its tool table from a variant, each tool a db step on Dory's session |
| OpenAI Agents SDK | a `FunctionTool` per `ToolSpec`: `params_json_schema`, `output_json_schema`, a handler that runs `spec` as one db step |
| LangGraph | a db node per `ToolSpec`, marked `{"dory": "db"}`, that runs `spec` on `dory_langgraph.sql_session()` |

The adapter is all a tool needs; running an agent loop on Dory (recording model steps, rebuilding history in repair) is the host's own work.

## Tests

```bash
cd toolspec
PYTHONPATH=$PWD python -m pytest -q tests/test_toolspec.py           # no database
DORY_TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB \
    PYTHONPATH=$PWD:../dory-dbos:../dory-core python -m pytest -q tests
```

`tests/test_toolspec.py` covers, without a database: a derived tool keeping the raw tool's name and every field its projection keeps, and composing; real outputs validating against the declared schemas; a projection applied twice giving equal results; the hooks' raw and returned digests; a procedure running its tools on its session and returning only its result; variants; `check_observation`. `tests/test_pushdown.py` runs an order through Dory (dory-dbos, PostgreSQL) while another order takes the next ID between prepare and V: with the ID returned to a model call, V finds a deviation and repair calls the model again; with one procedure tool that allocates the ID and inserts the order and returns no ID, V runs it again, allocates the next ID and matches, and the model is called once. Each test uses schemas of its own in the database, DBOS's system tables included, and drops them.
