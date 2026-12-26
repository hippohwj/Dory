# toolspec

Tools as data, and observation reduction declared on them. A tool returns only what the agent's decision needs; the write that acts on the decision checks the exact value itself. A runtime that asks the model again only when its request changed, such as Dory (`../dory-core`), then asks the model nothing again when only the part the tool leaves out changes: no rollback, no repair, no model call.

The reduction happens inside the tool, not in the prompt. For Dory, which compares the requests, a view or middleware that trims the prompt has the same effect; done in the tool it holds for every reader of the result, and for a runtime that validates what each step returned.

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
| `Observed(name, returns, read_only)` | a tool's declared result, for calls in which the model says what it reads: views (`observe`) and handles (`bind`, `{"$ref"}`, `{"$expr"}`); see Views and handles below |
| `inspect_handles`, `render`, `request_environment()` | expressions over handles for an inspect tool; a reply's `{{...}}` filled in from the handles; handles for a request run without a runtime |
| `toolspec.reduction` | what is declared in a tool's annotation, for every call: `Reduction(predicate, bind)`, the part that the adapters' `@db_step(predicate=, bind=)` share |
| `reply_problem`, `handle_refs` | why a reply's `{{...}}` cannot be filled in from the handles the model was shown, checked before the values are there; the handle IDs a tool's result shows |

`ToolSpec`'s fields follow the shape MCP and the OpenAI Agents SDK use for tool definitions. Only the shape is borrowed: the tool runs in the caller's process, on the caller's session.

## Rules

A procedure tool:

1. every inner call uses the session the procedure was given;
2. it opens no transaction, never commits, and calls tools, never the host's steps (Dory fails a workflow that calls a step inside a step);
3. each execution, the one in V included, starts with fresh local values and computes them again;
4. only its return value reaches the agent and the runtime.

These bindings live inside one procedure. A value bound in one step and used in a later one without being shown to the agent is not part of this package.

A run:

- its tools, projections and schemas stay fixed for the whole run, validation and repair included;
- a projection is deterministic: the tests apply each one twice and compare;
- the run records which variant it used.

The hooks show, across the executions of one call, when the raw result changed and the returned one did not. They count no conflicts and no model calls: those come from comparing runs with and without the reduction.

A consistency check compares an observation with the projection of the value as the committing transaction read it (task 8: the booking's `seats_before`), not with the value at commit: a booking that takes the last two seats leaves none, and a search that said "seats for 2" was right.

## Views and handles

`Observed` lets the model choose what it reads of a declared result, in the call itself (hippo's design, "Observation Reduction for ReAct Agents: views and handles"). `returns` is the result's JSON Schema; for a list, `"key"` names the field that keys a row. A field may be marked `"volatile": true`, a field that changes often: a call without observe gets a note in its place (`VOLATILE_NOTE`), a safeguard for a model that forgets observe; observe, inspect and handles read it like any other field.

- **observe:** named expressions over a row (or over the whole result, `this`), such as `{"name": "seats_for_2", "expr": "available_seats.economy >= 2"}`; the row is reduced to their values (and its key). Without observe the result comes whole, volatile fields replaced by a note.
- **which rows:** a list holds the rows the tool returns. There is no filter in the call: a model that wants one row asks the tool for it through the tool's own parameters (a flight number, an ID), so that the query reads only that row.
- **bind:** fields kept unread: `{"name": "fare", "path": "prices.economy"}` stores the value in the transaction's environment under `fare_<step number>[_<row key>]`, and the row shows `{"$ref": "fare_3_HAT271"}` in its place.
- **handles in arguments:** `{"$ref": id}` or `{"$expr": "fare_3_HAT271 * 2"}` in place of any value; resolved in the call's transaction, then checked against the tool's parameter types.
- **inspect, render:** `inspect_handles` evaluates expressions over handles; `render` fills a reply's `{{...}}` in.

An expression is checked against the schema before the tool runs. The expression language is the smallest that serves (`_expression.py`, whose docstring has its grammar in EBNF): field paths (`prices.economy`, `this`; a field an object does not have is null), literals (numbers, strings in either quote mark, `true`, `false`, `null`), `== != < <= > >=`, `+ - * /` in decimal arithmetic, `&& || !` and parentheses; no indexes, lists or functions; at most 500 characters and 32 levels deep. A call written wrong (an unknown field, an unknown handle, a handle of the wrong type) is refused before the tool runs and returns `{"error": ...}` as its result; an expression that fails on the data returns an error from a read-only tool and fails a tool that may write, its handles dropped with it.

The handles live in the transaction the call runs in, given as a `StepEnvironment` (bind, bound, ids, step_number): Dory's Data call (`dory.bind`, `bound`, `variables`, `data_call_number`) through an adapter (`dory_openai_agents.observed`), or, without a runtime, `request_environment()`, whose steps are the wrapped calls of one request and publish their bindings when they succeed. `OBSERVATION_RULES` is the text an agent's instructions can add for the model.

## Hosts

A host needs a small adapter that turns a `ToolSpec` into its own kind of tool:

| Host | The adapter |
| --- | --- |
| task 8 (`../tau-bench`) | builds its tool table from a variant, each tool a db step on Dory's session |
| OpenAI Agents SDK, views and handles | `dory_openai_agents.observed` and `inspect`, on the application's own `@function_tool` `@db_step` tools (task 8's methods dory-c2a and dory-c2) |
| OpenAI Agents SDK | a `FunctionTool` per `ToolSpec`: `params_json_schema`, `output_json_schema`, a handler that runs `spec` as one db step |
| LangGraph | a function per `ToolSpec` under `@tool` and `dory_langgraph.db_step`, that runs `spec` on `dory_langgraph.sql_session()` |

The adapter is all a tool needs; running an agent loop on Dory (recording model steps, rebuilding history in repair) is the host's own work.

## Tests

```bash
cd toolspec
PYTHONPATH=$PWD python -m pytest -q tests/test_toolspec.py tests/test_observed.py tests/test_reduction.py   # no database
DORY_TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB \
    PYTHONPATH=$PWD:../dory-dbos:../dory-core python -m pytest -q tests
```

`tests/test_observed.py` covers views and handles without a database: decimal arithmetic, equality that keeps booleans and numbers apart, fields (a missing one is null) and logic; errors on the data; what the parser refuses (chained comparisons, what the grammar does not have, the length and depth limits); the static check against the schema; a whole result with volatile fields hidden (a handle bound inside one still shows), a volatile field read through observe, observe on a list's rows, calls refused before the tool runs, a failing expression in a read-only and in a writing tool, a single value as `this`, the description; handles bound, resolved, inspected and rendered in a request environment, and a failed step publishing nothing. `tests/test_toolspec.py` covers, without a database: a derived tool keeping the raw tool's name and every field its projection keeps, and composing; real outputs validating against the declared schemas; a projection applied twice giving equal results; the hooks' raw and returned digests; a procedure running its tools on its session and returning only its result; variants; `check_observation`. `tests/test_reduction.py` covers, without a database, what a tool's declaration does to its results (`toolspec.reduction`): predicates and bound fields, over objects, lists and JSON text; errors left as they are; what cannot be declared; variables put in again; what the model is told. `tests/test_pushdown.py` runs an order through Dory (dory-dbos, PostgreSQL) while another order takes the next ID between speculate and V: with the ID returned to a model call, early validation finds the change and repair calls the model again; with one procedure tool that allocates the ID and inserts the order and returns no ID, V runs it again, allocates the next ID and matches, and the model is called once. Each test uses schemas of its own in the database, DBOS's system tables included, and drops them.
