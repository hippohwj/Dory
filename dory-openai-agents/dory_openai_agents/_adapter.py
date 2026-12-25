"""The OpenAI Agents SDK's adapter to Dory: the one place where the SDK's
data structures meet the core. The SDK hosts Dory beside DBOS and LangGraph,
not through them: the SDK is not changed, and nothing of DBOS or LangGraph
is used.

The adapter is built the way DBOS's own dbos-openai-agents is: a runner in
place of the SDK's Runner, a mark on the tools that use the database, and the
models and tools wrapped on a copy of the agent, which only that run uses.
Nothing is changed for the process: the SDK's default runner stays, and a
run through the SDK's own Runner is the SDK's.

    runner = DoryRunner(engine)              # once, for the business database

    @function_tool
    @db_step                                 # a tool that uses that database
    def read_order(order_id: str) -> dict: ...

    result = await runner.run(agent, input)  # in place of Runner.run

The rest of the application is the SDK's: Agent, @function_tool, the SDK's
RunConfig and RunResult, and SQLAlchemy's own sessions in the tools. One run
is one Dory workflow, from its start to its final output: it commits once,
like one database transaction, or not at all.

    runner.run(agent, input, ...)               → Once.run_async
        the SDK's run loop: Runner.run on the   → the workflow function; Dory
        copy of the agent, from the session's     runs it to speculate, in V,
        items with the input                      and in every repair
        workflow_id=, or session + start +      → the workflow ID
        input
        the final output, the new items and     → what the function returns
        the last agent's name
    a model call (Model.get_response)           → a Reason call; its request is
                                                  the whole request
    a function tool marked @db_step             → a Data call; the SQL of its
                                                  SQLAlchemy sessions runs in
                                                  Dory's transaction
    any other function tool (the                → a Reason call around the SDK's
        application's, an MCP server's, an        own invoker: the tool runs as
        agent run as a tool)                      in the SDK, and is not run
                                                  again for the same call
    a tool the model's side runs (web search,   → part of the model call
        file search, code interpreter, ...)
    a guardrail (of an agent, the RunConfig     → a Reason call around the whole
        or a tool)                                guardrail: its request is what
                                                  it checks
    the tools an MCP server lists               → a Reason call, fetched once
    ModelSettings.retry                         → the model call is tried again
                                                  (dory.retrying); the SDK does
                                                  not retry it
    {{...}} in the final output                 → in V, one more Data call that
                                                  reads V's handles
                                                  (_observed.py)
    a tool that needs approval, a tool the SDK  → refused when the run starts
        runs here that is not a function (a
        computer, a shell)
    previous_response_id, conversation_id,      → refused when they are used
        a streamed model response, a database
        session outside a db tool, a
        connection a db tool opens itself
    the run's result                            → the SDK's RunResult of the run
                                                  of the loop that committed;
                                                  the session's new items,
                                                  written once
    an exception the run loop raises in V       → raised to the caller, as from
        (MaxTurnsExceeded, a guardrail's          Runner.run; nothing committed
        tripwire)
    a DoryError UNKNOWN_OUTCOME                 → raised to the caller, who runs
                                                  again later with the same
                                                  workflow ID, or session and
                                                  input

The turn loop, handoffs, hooks and dynamic instructions are workflow code.

Dory runs the run loop from the top, to speculate, and again in V, the
transaction that commits. In V the db tools run in V itself, and every model
call, tool call and guardrail gets the answer recorded for it as long as its
request is the same, byte for byte; at the first one whose request changed V
is rolled back, and repair runs the loop outside V, asking the model from
there on. The result the caller gets is that of the run in V. The tool calls
of one turn run one at a time, in the order the model gave them, so every
run numbers the calls alike.

While V is open nothing waits for a service: no model, guardrail, tool
outside the database or MCP server is called, tracing is off, and the models'
clean-up after a run is left out. What the adapter cannot see is the
application's workflow code: hooks and dynamic instructions run in V too
(every one runs at least twice in a run), on an event loop of V's own, so
they must not call a model or another service, and may not use the database.

A tool that is not a db tool is not part of the transaction: it has acted
before the commit, and acts again when the model asks it again after a
deviation. A run that the run loop starts itself is not a workflow of its own
and its calls are not Dory's: an agent run as a tool (agent.as_tool) and an
agent that a guardrail runs are part of one Reason call as a whole. Neither
may use a db tool.

A Data call is one synchronous call, from the thread that runs the run loop:
the caller's event loop in speculate and repair, a thread of Dory's in V. So
the adapter calls a db tool's function itself instead of leaving it to the
SDK, which would move a sync tool to another thread. An async db tool is run
the same way, and may not wait for anything.
"""

from __future__ import annotations

import asyncio
import atexit
import contextlib
import contextvars
import copy
import dataclasses
import functools
import inspect
import json
import threading
import uuid
import warnings
import weakref
from typing import TYPE_CHECKING, Any, Callable, Optional, TypeVar, Union

import dory
import pydantic
import sqlalchemy as sa
import sqlalchemy.orm
from agents import (
    Agent,
    CodeInterpreterTool,
    FileSearchTool,
    FunctionTool,
    Handoff,
    HostedMCPTool,
    ImageGenerationTool,
    Model,
    ModelProvider,
    ModelResponse,
    ModelSettings,
    RunConfig,
    RunContextWrapper,
    Runner,
    Usage,
    WebSearchTool,
    trace,
)
from agents import run_config as sdk_run_config
from agents.agent_output import AgentOutputSchemaBase
from agents.exceptions import ModelBehaviorError
from agents.function_schema import FuncSchema, function_schema
from agents.items import (
    HandoffCallItem,
    HandoffOutputItem,
    ItemHelpers,
    MessageOutputItem,
    ReasoningItem,
    ToolCallItem,
    ToolCallOutputItem,
    TResponseOutputItem,
)
from agents.memory import SessionABC
from agents.result import RunResult
from agents.retry import ModelRetryAdvice, ModelRetryNormalizedError
from agents.run_config import ToolExecutionConfig
from agents.tool import default_tool_error_function
from agents.tool_context import ToolContext
from dory import DataCallError, Dory, DoryError, Once, Reason, ReasonCallError, RetryPolicy
from dory._binding import ControlledSession, is_retryable_sqlstate, sqlstate_of
from pydantic_core import to_jsonable_python

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


DB = "db"  # inside a Data call: a db tool
REASON = "reason"  # inside a Reason call: a model, a guardrail, any other tool
# The tools the model's side runs: they are part of a model call.
_HOSTED = (WebSearchTool, FileSearchTool, CodeInterpreterTool, ImageGenerationTool, HostedMCPTool)

# The kind of the call whose function is running in this context, if any.
_inside: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "dory_openai_agents_inside", default=None
)


# --- the application's own sessions ----------------------------------------------
#
# The application's database code is SQLAlchemy's own (Session(engine), a
# sessionmaker) and says nothing of Dory. While a db tool of a Dory run runs,
# a session it uses gets the step's connection, which Dory controls (V, or a
# transaction outside V that is rolled back), in place of a connection of its
# engine: Session.get_bind, which SQLAlchemy has for choosing a session's
# connection, is wrapped for that once this package is in use (_install).
# SQLAlchemy joins such a connection with a savepoint, so the application's
# transaction is a savepoint in the step: begin sets it, commit releases it
# and rollback returns to it, and a tool that catches a business error and
# returns it as its result works as it does on a transaction of its own.
# Only Dory commits.
#
# Three things keep the step's transaction Dory's while the tool runs, all
# through SQLAlchemy's events: a conflict or timing error of the database
# goes past the application's handlers to Dory (_Conflict), which tries the
# call or the validation again as for any Data call, so a retry loop of the
# application has nothing to do there; a commit or rollback of the whole
# transaction is refused; and so is a connection the tool opens itself, whose
# SQL would be outside the transaction and done again each time Dory runs
# the tool. The isolation level is Dory's: one the tool asks for on its
# session's connection is left out.
#
# The engine must be on the runner's database. A
# database without savepoints (SQL Server's memory-optimized tables) leaves
# a commit of the application nothing to do and cannot take its rollback:
# that is refused, so a business error inside a transaction of a tool fails
# the run. The rollback that follows a conflict is not refused: the conflict
# goes to Dory there as on any database.


@dataclasses.dataclass(eq=False)
class _DbStep:
    """The db tool running in this context."""

    connection: sa.engine.Connection  # the step's: in V, or in a transaction outside V
    database_url: str
    sessions: list[Session] = dataclasses.field(default_factory=list)  # the application's, on that connection
    conflict: Optional[BaseException] = None  # the database's first conflict or timing error in the tool


_step: contextvars.ContextVar[Optional[_DbStep]] = contextvars.ContextVar("dory_openai_agents_step", default=None)


def _bind_of(session: Session, bind: Any) -> Any:
    """What Session.get_bind gives while this package is in use: in a db
    tool of a Dory run the step's connection for the application's engine,
    anywhere else what SQLAlchemy chose."""
    if isinstance(session, ControlledSession):  # Dory's own
        return bind
    step = _step.get()
    if step is None:
        run = _run.get()
        if run is not None and isinstance(bind, sa.engine.Engine):
            if _same_database(bind, run.database_url):
                _refuse("a database session outside a db tool (a tool that uses the database is marked @db_step)")
        return bind
    if bind is step.connection:
        return bind
    if not isinstance(bind, sa.engine.Engine):
        dory.refuse("a session on a connection of its own in a db tool")
    if not _same_database(bind, step.database_url):
        dory.refuse("a session on another database than the one Dory runs (database_url)")
    if not any(known is session for known in step.sessions):
        step.sessions.append(session)
    return step.connection


def _route_sessions() -> None:
    """Wrap Session.get_bind, around what it is now."""
    current = sa.orm.Session.get_bind
    if getattr(current, "_dory_openai_agents", False):
        return

    @functools.wraps(current)
    def get_bind(self: Session, *args: Any, **kwargs: Any) -> Any:
        return _bind_of(self, current(self, *args, **kwargs))

    get_bind._dory_openai_agents = True  # type: ignore[attr-defined]
    sa.orm.Session.get_bind = get_bind  # type: ignore[method-assign]


def _leave(step: _DbStep) -> None:
    """The db tool returned: what its sessions did not commit is undone."""
    for session in reversed(step.sessions):
        try:
            session.close()
        except Exception:
            pass  # the transaction is lost: the step's own error says so


_make_url = functools.lru_cache(maxsize=64)(sa.make_url)
_LOCAL = frozenset({None, "", "localhost", "127.0.0.1", "::1"})


def _same_database(bind: Any, database_url: str) -> bool:
    url = getattr(bind, "url", None)
    if url is None:  # no engine to compare
        return True
    want = _make_url(database_url)
    if url.get_backend_name() != want.get_backend_name() or url.database != want.database:
        return False
    if url.host != want.host and not (url.host in _LOCAL and want.host in _LOCAL):
        return False
    return url.port == want.port or url.port is None or want.port is None


class _Conflict(BaseException):
    """A conflict or timing error of the database in a db tool, on its way
    to Dory. Not an Exception, so that the application's code, which would
    try its own transaction again, does not catch it; the Data call's function
    raises the database's error again."""


def _on_error(context: Any) -> Optional[BaseException]:
    """handle_error on Dory's engine. After a conflict the step is over:
    what the application's code runs on its way out (the rollback of its
    transaction, which the database may have ended already) fails as the
    conflict did."""
    step = _step.get()
    if step is None:
        return None
    if step.conflict is None:
        error = context.sqlalchemy_exception or context.original_exception
        code = sqlstate_of(error)
        if code is None or not is_retryable_sqlstate(code):
            return None
        step.conflict = error
    return _Conflict(str(step.conflict))


_WHOLE_TRANSACTION = (
    "a commit or rollback of the whole transaction in a db tool (on the session's connection,"
    " or a rollback on a database without savepoints)"
)


def _on_commit(connection: Any) -> None:
    """commit on Dory's engine: of the whole transaction, not of a savepoint."""
    if _step.get() is not None:
        dory.refuse(_WHOLE_TRANSACTION)


def _on_rollback(connection: Any) -> None:
    """rollback on Dory's engine: of the whole transaction, not of a
    savepoint. After a conflict it is not refused: on a database without
    savepoints the application's transaction is the step's own, and its
    code rolls it back on its way out. The database has ended that
    transaction already, or Dory ends it, and Dory tries the step or the
    validation again."""
    step = _step.get()
    if step is not None and step.conflict is None:
        dory.refuse(_WHOLE_TRANSACTION)


def _on_options(connection: Any, options: dict[str, Any]) -> None:
    """set_connection_execution_options on Dory's engine."""
    if _step.get() is not None:
        options.pop("isolation_level", None)


def _on_connect(connection: Any) -> None:
    """engine_connect, on every engine: a new connection."""
    if _step.get() is not None:
        connection.close()
        dory.refuse("a database connection of the tool's own in a db tool (its SQL goes through a Session)")


def _guard(engine: sa.engine.Engine) -> None:
    """Listen on Dory's engine for what a db tool does on the step's connection."""
    sa.event.listen(engine, "handle_error", _on_error)
    sa.event.listen(engine, "commit", _on_commit)
    sa.event.listen(engine, "rollback", _on_rollback)
    sa.event.listen(engine, "set_connection_execution_options", _on_options)


# --- the tools' marks ---------------------------------------------------------------

_MARK = "__dory_step__"
_F = TypeVar("_F")


def db_step(function: _F) -> _F:
    """Mark a tool that uses the business database. It goes under
    @function_tool, on the tool's own function:

        @function_tool
        @db_step
        def read_order(order_id: str) -> dict: ...

    In a run of a DoryRunner each call of such a tool is a Data call, and the
    SQLAlchemy sessions its function opens run in Dory's transaction. The
    mark changes nothing in the function: run by the SDK's own Runner, the
    tool is what it is without the mark."""
    target = _wrapped(function) if isinstance(function, FunctionTool) else function
    if not callable(target):
        raise TypeError("@db_step marks a tool's Python function: put it under @function_tool")
    try:
        setattr(target, _MARK, DB)
    except (AttributeError, TypeError):
        raise TypeError(
            f"@db_step cannot mark {target!r}: put it on the tool's own function, under @function_tool"
        ) from None
    return function


@dataclasses.dataclass(frozen=True)
class _Mark:
    """What the adapter needs to call a db tool's function itself."""

    function: Callable[..., Any]  # the tool's Python function
    schema: FuncSchema  # how the model's arguments become the function's
    failure: Optional[Callable[..., Any]]  # turns a step's error into the model's message; None: raise


# The schemas of the marked functions, made once for each.
_schemas: weakref.WeakKeyDictionary[Any, dict[bool, FuncSchema]] = weakref.WeakKeyDictionary()


def _mark(tool: FunctionTool) -> Optional[_Mark]:
    """The db tool a tool of @function_tool is, when its function is marked
    @db_step; None for any other tool. The tool itself stays as it is."""
    function = _wrapped(tool)
    if function is None or getattr(function, _MARK, None) != DB:
        return None
    if getattr(tool, "_use_default_failure_error_function", True):
        failure: Any = default_tool_error_function
    else:
        failure = getattr(tool, "_failure_error_function", None)
    strict = bool(tool.strict_json_schema)
    try:
        known = _schemas.setdefault(function, {})
    except TypeError:  # a callable that cannot be referred to weakly
        known = {}
    schema = known.get(strict)
    if schema is None:
        schema = known[strict] = function_schema(function, strict_json_schema=strict)
    return _Mark(function, schema, failure)


def _wrapped(tool: FunctionTool) -> Optional[Callable[..., Any]]:
    """The Python function @function_tool was given, if the tool has one."""
    try:
        function = tool.__wrapped__  # type: ignore[attr-defined]
    except AttributeError:
        return None
    return function if callable(function) else None


# --- the result of a run ---------------------------------------------------------


# Where a run item or a guardrail result holds an agent, and the weak
# reference the SDK keeps beside it.
_AGENT_FIELDS = (
    ("agent", "_agent_ref"),
    ("source_agent", "_source_agent_ref"),
    ("target_agent", "_target_agent_ref"),
)


def _restored(result: RunResult, originals: dict[int, Agent[Any]]) -> RunResult:
    """The result of the run of the run loop that committed, as the SDK made
    it, with the application's agents and guardrails where the SDK ran the
    adapter's copies of them. Its context is that run's copy of the caller's."""

    def own(agent: Any) -> Any:
        return originals.get(id(agent), agent)

    for item in [*result.new_items, *result.output_guardrail_results]:
        fields = getattr(item, "__dict__", {})
        for name, ref in _AGENT_FIELDS:
            agent = fields.get(name)
            if agent is not None and id(agent) in originals:
                fields[name] = own(agent)
                if ref in fields:
                    fields[ref] = weakref.ref(fields[name])
    for checked in (
        *result.input_guardrail_results,
        *result.output_guardrail_results,
        *result.tool_input_guardrail_results,
        *result.tool_output_guardrail_results,
    ):
        checked.guardrail = getattr(checked.guardrail, "_dory_original", checked.guardrail)
    last = own(result.last_agent)
    result.__dict__["_last_agent"] = last
    result.__dict__["_last_agent_ref"] = weakref.ref(last)
    return result


class _Outcome(dict[str, Any]):
    """What one run of the run loop returns: its outcome (_outcome), and the
    SDK's result."""

    def __init__(self, result: RunResult, outcome: dict[str, Any]) -> None:
        super().__init__(outcome)
        self.result = result


def _outcome(result: RunResult, added: list[Any], start: int) -> dict[str, Any]:
    """What a run of the run loop ended with, as the workflow's outcome
    (JSON values): the final output, the new items, the last agent's name,
    and what the run added to its session, from where in the session."""
    return {
        "final_output": _jsonable(result.final_output),
        "last_agent": result.last_agent.name,
        "new_items": [_item_data(item) for item in result.new_items],
        "session_items": _jsonable(added),
        "start": start,
    }


def _item_data(item: Any) -> dict[str, Any]:
    """A run item of the outcome: its kind, its agent's name and its raw item."""
    raw = item.raw_item
    if isinstance(raw, pydantic.BaseModel):
        raw = raw.model_dump(exclude_unset=True, mode="json")
    data = {"type": item.type, "agent": item.agent.name, "item": _jsonable(raw)}
    if isinstance(item, ToolCallOutputItem):
        data["output"] = _jsonable(item.output)
    if isinstance(item, HandoffOutputItem):
        data["source"], data["target"] = item.source_agent.name, item.target_agent.name
    return data


def _rebuilt(call: _Call, starting_agent: Agent[Any], input: Any, outcome: dict[str, Any], context: Any) -> RunResult:
    """The result of a run that committed before this call (the same
    workflow ID again), made from the outcome Dory recorded: the final
    output, the new items and the last agent, with the caller's agents. It
    has no raw responses, guardrail results or usage."""

    def agent_of(name: Any) -> Agent[Any]:
        return call.named(name) or starting_agent

    last = agent_of(outcome["last_agent"])
    return RunResult(
        input=copy.deepcopy(input),
        new_items=[_run_item(agent_of, data) for data in outcome["new_items"]],
        raw_responses=[],
        final_output=_final_output(last, outcome["final_output"]),
        input_guardrail_results=[],
        output_guardrail_results=[],
        tool_input_guardrail_results=[],
        tool_output_guardrail_results=[],
        context_wrapper=RunContextWrapper(context=_fresh(context)),
        _last_agent=last,
    )


def _run_item(agent_of: Callable[[Any], Agent[Any]], data: dict[str, Any]) -> Any:
    """A run item again, from the outcome."""
    agent, kind, raw = agent_of(data["agent"]), data["type"], data["item"]
    if kind == "tool_call_output_item":
        return ToolCallOutputItem(agent=agent, raw_item=raw, output=data.get("output"))
    if kind == "handoff_output_item":
        return HandoffOutputItem(
            agent=agent,
            raw_item=raw,
            source_agent=agent_of(data.get("source")),
            target_agent=agent_of(data.get("target")),
        )
    try:
        typed = _output_items().validate_python(raw)
    except pydantic.ValidationError:
        typed = raw
    if kind == "message_output_item":
        return MessageOutputItem(agent=agent, raw_item=typed)
    if kind == "handoff_call_item":
        return HandoffCallItem(agent=agent, raw_item=typed)
    if kind == "reasoning_item":
        return ReasoningItem(agent=agent, raw_item=typed)
    return ToolCallItem(agent=agent, raw_item=typed)


def _final_output(agent: Agent[Any], value: Any) -> Any:
    """The final output as the agent's output type, from its JSON value."""
    kind = agent.output_type
    if kind is None or kind is str:
        return value
    try:
        if isinstance(kind, AgentOutputSchemaBase):
            return kind.validate_json(json.dumps(value))
        return pydantic.TypeAdapter(kind).validate_python(value)
    except Exception:
        return value


# --- the runner: one run, one Dory workflow -----------------------------------------

# The SDK's own name for a run, when the application gave none.
_WORKFLOW_NAME = str(RunConfig.__dataclass_fields__["workflow_name"].default)


class DoryRunner:
    """Runs agents of the OpenAI Agents SDK so that each run commits once,
    as one Dory workflow, or not at all. An application makes one for its
    business database and calls its run, or run_sync, in place of the SDK's
    Runner.run:

        runner = DoryRunner(engine)
        result = await runner.run(agent, input)

        engine          the application's engine, or the URL, of the database
                        the db tools use: Dory runs its transaction there, on
                        connections of its own, and keeps the workflows that
                        have completed there (dory_meta.completion, made at
                        the first run)
        tenant_id       which workflow IDs these are; "default" without it
        compute_retry   how a model call without ModelSettings.retry is
                        tried again: max_attempts, interval_seconds,
                        backoff_rate (dory.RetryPolicy); not at all without it
        **settings      Dory's settings (K, deadline_seconds, repair_mode,
                        engine_kwargs, ...)

    The tools that use that database are marked @db_step, and everything
    else stays the SDK's. A run through the SDK's own Runner.run is not
    Dory's: there the marks do nothing, and each tool commits by itself."""

    def __init__(
        self,
        engine: Any,
        *,
        tenant_id: str = "default",
        compute_retry: Optional[dict[str, Any]] = None,
        **settings: Any,
    ) -> None:
        self.database_url = _database_url(engine)
        if "database_url" in settings:
            raise ValueError("DoryRunner(database_url=...): the database is the engine's")
        self.dory = Dory(self.database_url, **settings)
        self._once = Once(self.dory, tenant_id)
        self._retry = RetryPolicy.of(compute_retry)
        _guard(self.dory.engine)
        _install()
        _runners.add(self)

    async def run(
        self,
        starting_agent: Agent[Any],
        input: Union[str, list[Any]],
        *,
        workflow_id: Optional[str] = None,
        **kwargs: Any,
    ) -> RunResult:
        """Run the agent as one Dory workflow, and return the SDK's
        RunResult. It takes what the SDK's Runner.run takes (context,
        max_turns, hooks, run_config, session, error_handlers), but for a
        conversation kept on the server and a paused run, and workflow_id:
        the workflow's ID (the application's own request ID, say). Once a
        run with an ID has committed, a run with the same ID writes nothing
        again and returns what was committed. Without one the ID comes from
        the session, its length and the input, or is new for every run.

        Raises what the SDK's run loop raises, and DoryError when Dory ends
        the run; either way nothing committed. With UNKNOWN_OUTCOME, run again
        later with the same workflow ID, or the same session and input, to
        learn the outcome."""
        if not isinstance(starting_agent, Agent):
            raise TypeError("a Dory run starts from an Agent")
        if not isinstance(input, (str, list)):
            raise DoryError(Reason.UNSUPPORTED, "a Dory run from a paused run (RunState)")
        if _run.get() is not None:
            _refuse("a run of a DoryRunner inside a Dory run")
        runs = _root_arguments(kwargs)
        session = runs.pop("session", None)
        call = _Call(self.database_url, runs.pop("run_config", None), self._retry)
        call.prepare(starting_agent)  # what such a run refuses, before anything runs
        base: list[Any] = []
        if session is not None:
            base = list(await session.get_items())
        if workflow_id:
            wid = str(workflow_id)
        elif session is not None:
            # The same for a run tried again (after a crash, a lost reply or
            # UNKNOWN_OUTCOME) as long as the session has not moved on:
            # until the committed outcome is written to it.
            wid = f"{session.session_id}/{len(base)}/{self._once.digest((input,), {})[:16]}"
        else:
            wid = uuid.uuid4().hex

        async def one_run(run_input: Any) -> dict[str, Any]:
            # The workflow function: the SDK's run loop from its start to
            # the final output.
            return await call.run(run_input, session, base, runs)

        name = call.name or starting_agent.name
        outcome = await self._once.run_async(wid, one_run, (input,), finish=call.finish, name=name)
        if session is not None:
            # From where the workflow's run started in the session: a run
            # made again after its items were written does not write them again.
            await _write(session, outcome["start"], outcome["session_items"])
        return call.result(starting_agent, input, outcome, runs.get("context"))

    def run_sync(
        self,
        starting_agent: Agent[Any],
        input: Union[str, list[Any]],
        *,
        workflow_id: Optional[str] = None,
        **kwargs: Any,
    ) -> RunResult:
        """run for a caller without an event loop. Like the SDK's
        Runner.run_sync it uses the thread's default event loop and leaves
        it open, so that clients and sessions made between runs keep working."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            raise RuntimeError("DoryRunner.run_sync() cannot be called when an event loop is already running")
        policy = asyncio.get_event_loop_policy()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            try:
                loop = policy.get_event_loop()
            except RuntimeError:
                loop = None
        if loop is None or loop.is_closed():
            loop = policy.new_event_loop()
            policy.set_event_loop(loop)
        return loop.run_until_complete(self.run(starting_agent, input, workflow_id=workflow_id, **kwargs))

    def cancel(self, workflow_id: str) -> str:
        """Cancel the workflow, so that no run of it can commit any more.
        Returns "CANCELLED", or "SUCCESS" when it had committed: that stays."""
        return self._once.cancel(workflow_id)

    def close(self) -> None:
        """Close the connections Dory keeps to the database. A later run
        opens them again; the process's end closes them too."""
        self.dory.close()


# The runners made, closed at the process's end.
_runners: weakref.WeakSet[DoryRunner] = weakref.WeakSet()


def _close_all() -> None:
    for runner in list(_runners):
        runner.close()


atexit.register(_close_all)


async def _write(session: Any, start: int, items: list[Any]) -> None:
    """Write the committed run's items to the session, once: a run tried
    again after they were written finds them there."""
    if not items:
        return
    present = list(await session.get_items())[start : start + len(items)]
    if _jsonable(present) == items:
        return
    await session.add_items(copy.deepcopy(items))


class _Call:
    """One run of a DoryRunner: the agents as the SDK runs them, copies with
    their models and tools wrapped, made once for all runs of the run loop."""

    def __init__(self, database_url: str, config: Any, retry: Optional[RetryPolicy]) -> None:
        self.database_url = database_url
        self.retry = retry
        given = _sdk_config(config)
        named = given.workflow_name != _WORKFLOW_NAME
        self.name: Optional[str] = given.workflow_name if named else None
        existing = given.tool_execution or ToolExecutionConfig()
        # What the Reason calls answered whose answers are not JSON values (a
        # guardrail's, an MCP server's tools), or the errors they raised: the
        # trace has an answer's index here.
        self._kept: list[Any] = []
        # The SDK's own RunConfig, with what a Dory run needs set.
        self.config = dataclasses.replace(
            given,
            # The SDK chooses each agent's model and settings as it does
            # without Dory; whichever model it takes is wrapped.
            model=DoryModel(given.model) if isinstance(given.model, Model) else given.model,
            model_provider=_Provider(given.model_provider),
            # One tool call at a time, in the model's order: every run
            # numbers the calls alike.
            tool_execution=dataclasses.replace(existing, max_function_tool_concurrency=1),
        )
        self.config.input_guardrails = self._guardrails(given.input_guardrails)
        self.config.output_guardrails = self._guardrails(given.output_guardrails)
        self.clone: Optional[Agent[Any]] = None  # the starting agent as the SDK runs it
        self._names: dict[str, Agent[Any]] = {}
        self._originals: dict[int, Agent[Any]] = {}  # a copy the SDK runs → the application's agent
        # What the last V ended with (finish): the SDK's result, and it as an outcome.
        self._last: Optional[RunResult] = None
        self._last_outcome: Optional[dict[str, Any]] = None

    async def run(self, run_input: Any, session: Any, base: list[Any], runs: dict[str, Any]) -> dict[str, Any]:
        """One run of the SDK's run loop, from the session's items with the
        input to the final output, on a copy of the session and of the
        context that nothing else sees. Returns the workflow's outcome, for
        finish. In V it is traced nowhere: the runs before it were."""
        assert self.clone is not None
        in_v = _in_v()
        private = _SessionCopy(session, base) if session is not None else None
        context = _fresh(runs.get("context"))
        config = dataclasses.replace(self.config, tracing_disabled=True) if in_v else self.config
        kwargs = {**runs, "context": context, "run_config": config, "session": private}
        token = _run.set(_Run(self.database_url, self.retry))
        try:
            if self.clone.mcp_servers:
                # Before the first turn, whose guardrails may run beside its
                # model call: the two then start in the same order in every run.
                await self.clone.get_mcp_tools(RunContextWrapper(context=context))
            with trace(config.workflow_name, disabled=True) if in_v else contextlib.nullcontext():
                result = await Runner.run(self.clone, run_input, **kwargs)
        finally:
            _run.reset(token)
        return _Outcome(result, _outcome(result, private.added() if private is not None else [], len(base)))

    def finish(self, outcome: _Outcome) -> dict[str, Any]:
        """The end of the workflow in V: the final output with its {{...}}
        filled in from V's handles. The outcome is V's own run's, or, when
        nothing changed, that of the run before V (skip_unchanged_run), and
        the next V may get it again: it stays as it is."""
        from ._observed import rendered

        result = outcome.result
        finished = dict(outcome)
        if isinstance(result.final_output, str):
            result = copy.copy(result)
            finished["final_output"] = result.final_output = rendered(result.final_output)
        self._last, self._last_outcome = result, finished
        return finished

    def result(self, starting_agent: Agent[Any], input: Any, outcome: dict[str, Any], context: Any) -> RunResult:
        """The result of the run that committed, in V. When that was this call's
        last run of the loop: the SDK's own result of it, with the
        application's agents where the SDK ran the adapter's copies; its
        context is that run's copy of the caller's. When the workflow had
        committed before (the same workflow ID again): a result made from
        the outcome Dory recorded."""
        if self._last is not None and self._last_outcome == outcome:
            return _restored(self._last, self._originals)
        return _rebuilt(self, starting_agent, input, outcome, context)

    def named(self, name: Any) -> Optional[Agent[Any]]:
        """The caller's agent of this name, among those the run could reach."""
        return self._names.get(name)

    # --- agents as the SDK runs them ----------------------------------------------

    def prepare(self, agent: Agent[Any]) -> None:
        """Make the copy the SDK runs in place of the starting agent: every
        model call and every tool call of it, and of the agents it hands off
        to, goes to Dory."""
        self.clone = self._agent(agent, {})

    def _agent(self, agent: Agent[Any], done: dict[int, Agent[Any]]) -> Agent[Any]:
        known = done.get(id(agent))
        if known is not None:
            return known
        if not isinstance(agent, Agent):
            _refuse(f"{type(agent).__name__}: not an Agent")
        clone = copy.copy(agent)
        done[id(agent)] = clone  # before the handoffs: agents may hand off to each other
        self._names.setdefault(agent.name, agent)
        self._originals[id(clone)] = agent
        if isinstance(agent.model, Model):
            clone.model = DoryModel(agent.model)
        clone.tools = [self._tool(agent, tool) for tool in agent.tools]
        clone.handoffs = [self._handoff(item, done) for item in agent.handoffs]
        clone.input_guardrails = self._guardrails(agent.input_guardrails) or []
        clone.output_guardrails = self._guardrails(agent.output_guardrails) or []
        if agent.mcp_servers:
            clone.get_mcp_tools = self._listed_once(agent, clone.get_mcp_tools)  # type: ignore[method-assign]
        tools = {id(tool) for tool in clone.tools}
        all_tools = clone.get_all_tools

        async def get_all_tools(run_context: Any) -> list[Any]:
            # The tools of an MCP server, and any other the agent gets at run time.
            found = await all_tools(run_context)
            return [tool if id(tool) in tools else self._tool(agent, tool) for tool in found]

        clone.get_all_tools = get_all_tools  # type: ignore[method-assign]
        return clone

    def _handoff(self, item: Any, done: dict[int, Agent[Any]]) -> Any:
        if isinstance(item, Agent):
            return self._agent(item, done)
        if not isinstance(item, Handoff):
            _refuse(f"{type(item).__name__}: not a handoff")
        handoff = copy.copy(item)
        invoke = item.on_invoke_handoff

        async def on_invoke_handoff(context: Any, arguments: str) -> Agent[Any]:
            return self._agent(await invoke(context, arguments), done)

        handoff.on_invoke_handoff = on_invoke_handoff
        return handoff

    def _tool(self, agent: Agent[Any], tool: Any) -> Any:
        """The tool the SDK runs in place of this one: a tool marked
        @db_step is a Data call, and any other function tool a Reason call
        around the SDK's own invoker."""
        name = f"{agent.name}: {_tool_name(tool)}"
        if isinstance(tool, _HOSTED):
            return tool  # runs on the model's side: part of the model call
        if not isinstance(tool, FunctionTool):
            # A tool the SDK runs here that is not a function (a computer, a
            # shell): the SDK would run it again each time Dory runs the loop.
            _refuse(f"{name}: a {type(tool).__name__}")
        if tool.needs_approval is not False:
            _refuse(f"{name}: a tool that needs approval")
        mark = _mark(tool)
        clone = copy.copy(tool)
        clone.on_invoke_tool = self._db_tool(tool, mark) if mark is not None else _other_tool(tool)
        clone.tool_input_guardrails = self._guardrails(tool.tool_input_guardrails)
        clone.tool_output_guardrails = self._guardrails(tool.tool_output_guardrails)
        return clone

    def _guardrails(self, guardrails: Optional[list[Any]]) -> Optional[list[Any]]:
        return None if guardrails is None else [self._guardrail(item) for item in guardrails]

    def _guardrail(self, guardrail: Any) -> Any:
        """The guardrail the SDK runs in place of this one, of an agent, the
        RunConfig or a tool: the application's, run as one Reason call. So
        it is not run in V, and an agent it runs asks its model once."""
        clone = copy.copy(guardrail)
        clone._dory_original = guardrail  # for the result (_restored)
        function, name = guardrail.guardrail_function, guardrail.get_name()

        async def guardrail_function(*args: Any) -> Any:
            if _run.get() is None or _inside.get() is not None:
                return await _awaited(function(*args))
            return await self._kept_answer(
                f"guardrail:{name}", {"guardrail": name, **_checks(args)}, lambda: function(*args)
            )

        clone.guardrail_function = guardrail_function
        clone.name = name
        return clone

    def _listed_once(self, agent: Agent[Any], fetch: Callable[..., Any]) -> Callable[..., Any]:
        """An agent's get_mcp_tools for one run of the DoryRunner: what its
        servers list is a Reason call, made once in each run of the run loop.
        The servers are asked once: a repair gets the same tools, or the same
        error."""
        request = {"agent": agent.name, "servers": [server.name for server in agent.mcp_servers]}
        name = f"tools:{agent.name}"
        first: list[Any] = []  # what the servers answered

        async def get_mcp_tools(run_context: Any) -> list[Any]:
            run = _run.get()
            if run is None:
                return await fetch(run_context)  # type: ignore[no-any-return]

            async def ask() -> Any:
                if not first:
                    try:
                        first.append(await fetch(run_context))
                    except Exception as exc:
                        first.append(exc)
                if isinstance(first[0], Exception):
                    raise first[0]
                return first[0]

            if name not in run.listed:
                run.listed[name] = await self._kept_answer(name, request, ask)
            return list(run.listed[name])

        return get_mcp_tools

    async def _kept_answer(self, name: str, request: Any, ask: Callable[[], Any]) -> Any:
        """A Reason call whose answer is not JSON values: the answer itself, or
        the exception ask raised, which the SDK is to handle, is kept here,
        and the call's response says which one it is."""

        async def llm(_: Any) -> dict[str, Any]:
            token = _inside.set(REASON)
            try:
                answer = await _awaited(ask())
            except DoryError:
                raise
            except Exception as exc:
                answer = exc
            finally:
                _inside.reset(token)
            self._kept.append(answer)
            return {"answer": len(self._kept) - 1}

        response = await dory.reason_call(name, llm, request)
        answer = self._kept[response["answer"]]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def _db_tool(self, tool: FunctionTool, mark: _Mark) -> Callable[..., Any]:
        """The invoker of a tool marked @db_step: each call is one Data call,
        whose SQL function (invoke) runs the tool's."""
        name, original = tool.name, tool.on_invoke_tool
        database_url = self.database_url

        async def on_invoke_tool(context: ToolContext[Any], arguments_json: str) -> Any:
            if _run.get() is None or _inside.get() is not None:
                return await original(context, arguments_json)
            try:
                arguments = json.loads(arguments_json) if arguments_json else {}
                if not isinstance(arguments, dict):
                    raise ValueError("the arguments are not a JSON object")
                _call_arguments(mark.schema, arguments)
            except (ValueError, pydantic.ValidationError) as exc:
                invalid = ModelBehaviorError(f"Invalid JSON input for tool {name}: {exc}")
                return await _failed(mark, context, invalid)

            def invoke(session: Session, arguments: dict[str, Any]) -> Any:
                # The call's own connection, which the application's sessions join.
                connection = sa.orm.Session.connection(session)
                step = _DbStep(connection, database_url)
                tokens = _step.set(step), _inside.set(DB)
                try:
                    value = _call_function(mark, context, arguments)
                    if inspect.iscoroutine(value):
                        value = _finish(name, value)
                except (Exception, _Conflict):
                    if step.conflict is None:
                        raise
                    value = None
                finally:
                    _step.reset(tokens[0])
                    _inside.reset(tokens[1])
                    _leave(step)
                if step.conflict is not None:
                    # Whatever the application's code made of it, Dory gets
                    # the database's error as from any Data call.
                    raise step.conflict from None
                return value

            try:
                return dory.data_call(name, invoke, arguments)
            except DataCallError as exc:
                return await _failed(mark, context, exc)

        return on_invoke_tool


async def _awaited(value: Any) -> Any:
    return await value if inspect.isawaitable(value) else value


def _checks(args: tuple[Any, ...]) -> dict[str, Any]:
    """What a guardrail checks, as its call's request: an agent's input or
    output (context, agent, what), or a tool's call (one object that says
    which, with the tool's output when it checks that)."""
    if len(args) == 1:
        data = args[0]
        checked = {"tool": data.context.tool_name, "arguments": data.context.tool_arguments}
        if hasattr(data, "output"):
            checked["output"] = data.output
        return _jsonable({"agent": data.agent.name, **checked})
    _, agent, what = args
    return _jsonable({"agent": agent.name, "checks": what})


def _other_tool(tool: FunctionTool) -> Callable[..., Any]:
    """The invoker of a function tool that is not marked @db_step (a tool of
    the application, of an MCP server, an agent run as a tool): the SDK's
    own, which runs the tool as it always does, as a Reason call. So the tool
    is not called in V, nor again for a call it has answered before the
    deviation."""
    name, original = tool.name, tool.on_invoke_tool

    async def on_invoke_tool(context: ToolContext[Any], arguments_json: str) -> Any:
        if _run.get() is None or _inside.get() is not None:
            return await original(context, arguments_json)

        async def llm(_: str) -> Any:
            token = _inside.set(REASON)
            try:
                return await original(context, arguments_json)
            finally:
                _inside.reset(token)

        return await dory.reason_call(name, llm, arguments_json)

    return on_invoke_tool


def _call_arguments(schema: FuncSchema, arguments: dict[str, Any]) -> tuple[list[Any], dict[str, Any]]:
    """The model's arguments as the function's, as the SDK makes them."""
    parsed = schema.params_pydantic_model(**arguments) if arguments else schema.params_pydantic_model()
    return schema.to_call_args(parsed)


def _finish(name: str, coroutine: Any) -> Any:
    """An async db tool's result. A Data call is one synchronous call on the
    thread that runs it, so the coroutine must end without waiting for
    anything: a tool written async whose SQL is synchronous does. One that
    waits (a real await) is refused."""
    try:
        coroutine.send(None)
    except StopIteration as done:
        return done.value
    coroutine.close()
    raise DoryError(Reason.UNSUPPORTED, f"{name}: an async db tool that waits for something (await) in a Dory run")


def _call_function(mark: _Mark, context: ToolContext[Any], arguments: dict[str, Any]) -> Any:
    """Call the tool's function, on this thread; for an async function this
    returns its coroutine."""
    args, kwargs = _call_arguments(mark.schema, arguments)
    if mark.schema.takes_context:
        return mark.function(context, *args, **kwargs)
    return mark.function(*args, **kwargs)


async def _failed(mark: _Mark, context: ToolContext[Any], exc: Exception) -> Any:
    """A tool call that ended with an error: the model gets what the tool's
    failure_error_function makes of it, as in the SDK; without one the run
    fails. Under Dory the function gets the call's error, built from
    canonical fields only (DataCallError, ReasonCallError)."""
    if mark.failure is None:
        raise exc
    message = mark.failure(context, exc)
    if inspect.isawaitable(message):
        message = await message
    return message


def _tool_name(tool: Any) -> str:
    return str(getattr(tool, "name", type(tool).__name__))


def _refuse(what: str) -> None:
    """Refuse what a Dory run cannot do. Once the run has started, through
    Dory: the run then fails with it whatever the SDK makes of the error."""
    if dory.current() is not None:
        dory.refuse(what)
    raise DoryError(Reason.UNSUPPORTED, f"{what} in a Dory run")


def _in_v() -> bool:
    now = dory.current()
    return now is not None and now.in_v


def _fresh(context: Any) -> Any:
    """The run's context for one run of the run loop: a copy, so that what
    a run wrote into it does not reach the next. A context that cannot be
    copied whole (it holds an engine, a client) is copied part by part: of
    a dataclass, a pydantic model, a dict or a list the parts that can be
    copied are, and the others are shared by all runs, as is any other
    object that cannot be copied."""
    try:
        return copy.deepcopy(context)
    except Exception:
        return _copied_in_parts(context)


def _copied_in_parts(value: Any) -> Any:
    def part(item: Any) -> Any:
        try:
            return copy.deepcopy(item)
        except Exception:
            return item

    if isinstance(value, dict):
        return type(value)((key, part(item)) for key, item in value.items())
    if isinstance(value, (list, tuple)) and type(value) in (list, tuple):
        return type(value)(part(item) for item in value)
    if isinstance(value, pydantic.BaseModel):
        return value.model_copy(update={name: part(item) for name, item in dict(value).items()})
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        clone = copy.copy(value)
        for field in dataclasses.fields(value):
            object.__setattr__(clone, field.name, part(getattr(value, field.name)))
        return clone
    return value


def _jsonable(value: Any) -> Any:
    """value as JSON values: pydantic models and dataclasses by their fields."""
    return to_jsonable_python(value, fallback=str)


# --- models ------------------------------------------------------------------------


def _retry(settings: Any) -> Optional[RetryPolicy]:
    """ModelSettings.retry as Dory's RetryPolicy; None when it asks for no
    retries. Its policy callback, max_delay and jitter have no counterpart:
    every error is tried again."""
    retries = getattr(settings, "max_retries", None)
    if not retries or retries <= 0:
        return None
    backoff = getattr(settings, "backoff", None)
    interval = getattr(backoff, "initial_delay", None)
    rate = getattr(backoff, "multiplier", None)
    return RetryPolicy(
        max_attempts=retries + 1,
        interval_seconds=1.0 if interval is None else interval,
        backoff_rate=2.0 if rate is None else rate,
    )


class _Provider(ModelProvider):
    """A run's model provider: the models it finds by name are wrapped. One
    found outside V serves the whole run; in V no model is called."""

    def __init__(self, inner: ModelProvider) -> None:
        self.inner = inner.inner if isinstance(inner, _Provider) else inner
        self._found: dict[Optional[str], Model] = {}

    def get_model(self, model_name: Optional[str]) -> Model:
        model = self._found.get(model_name)
        if model is None:
            model = DoryModel(self.inner.get_model(model_name))
            if not _in_v():  # a client may belong to the event loop it was made on
                self._found[model_name] = model
        return model

    async def aclose(self) -> None:
        if _in_v():
            return
        close = getattr(self.inner, "aclose", None)
        if close is not None:
            await close()


class DoryModel(Model):
    """A model in a run of a DoryRunner: each response is a Reason call,
    named after the model, whose request is the whole request. Anywhere else
    (in a tool's own call, outside a run) it is the model it wraps."""

    def __init__(self, inner: Model) -> None:
        self.inner = inner.inner if isinstance(inner, DoryModel) else inner
        self.model = getattr(self.inner, "model", None)  # the name, where the SDK looks for it
        name = self.model if isinstance(self.model, str) else type(self.inner).__name__
        self.call_name = f"model:{name}"

    async def get_response(
        self,
        system_instructions: Optional[str],
        input: Any,
        model_settings: ModelSettings,
        tools: list[Any],
        output_schema: Any,
        handoffs: list[Any],
        tracing: Any,
        **kwargs: Any,
    ) -> ModelResponse:
        run = _run.get()
        if run is None or _inside.get() is not None:
            return await self.inner.get_response(
                system_instructions, input, model_settings, tools, output_schema, handoffs, tracing, **kwargs
            )
        if kwargs.get("previous_response_id") is not None or kwargs.get("conversation_id") is not None:
            # The model would read what the server kept: not in the request.
            _refuse("a conversation kept on the server (previous_response_id, conversation_id)")

        async def ask(items: Any) -> dict[str, Any]:
            """One model call on these input items, as a Reason call."""
            request = _request(
                self.inner, system_instructions, items, model_settings, tools, output_schema, handoffs,
                kwargs.get("prompt"),
            )

            async def llm(_: dict[str, Any]) -> dict[str, Any]:
                token = _inside.set(REASON)
                try:
                    response = await self.inner.get_response(
                        system_instructions, items, model_settings, tools, output_schema, handoffs, tracing,
                        **kwargs,
                    )
                finally:
                    _inside.reset(token)
                return _response_data(response)

            policy = _retry(model_settings.retry) or run.retry
            return await dory.reason_call(self.call_name, dory.retrying(llm, policy), request)  # type: ignore[no-any-return]

        data = await ask(input)
        if output_schema is None or output_schema.is_plain_text():
            # A final reply whose {{...}} cannot be filled in goes back to
            # the model, with what is wrong; only the reply it ends with
            # joins the conversation.
            from ._observed import REPLY_RETRIES, correction

            items = input
            for _ in range(REPLY_RETRIES):
                note = correction(_jsonable(items), data["output"])
                if note is None:
                    break
                items = [*ItemHelpers.input_to_new_input_list(items), *data["output"], note]
                data = await ask(items)
        return _response(data)

    def stream_response(self, *args: Any, **kwargs: Any) -> Any:
        if _run.get() is not None and _inside.get() is None:
            _refuse("a streamed model response")
        return self.inner.stream_response(*args, **kwargs)

    def get_retry_advice(self, request: Any) -> Any:
        """Dory has tried the call again already: the SDK must not call again
        for a response Dory gave up on. Other errors are the model's."""
        if isinstance(getattr(request, "error", None), (ReasonCallError, DoryError)):
            return ModelRetryAdvice(
                suggested=False,
                normalized=ModelRetryNormalizedError(is_abort=True),
                reason="Dory retries a model call itself",
            )
        hook = getattr(self.inner, "get_retry_advice", None)
        return hook(request) if hook is not None else None

    def get_default_model_settings(self) -> Any:
        hook = getattr(self.inner, "get_default_model_settings", None)
        return hook() if hook is not None else None

    def _get_request_settings(self, settings: ModelSettings, **kwargs: Any) -> ModelSettings:
        hook = getattr(self.inner, "_get_request_settings", None)
        return hook(settings, **kwargs) if hook is not None else settings

    async def _cleanup_on_run_end(self, owner: object) -> None:
        if _in_v():
            return  # no model was called in V
        hook = getattr(self.inner, "_cleanup_on_run_end", None)
        if hook is not None:
            await hook(owner)

    async def close(self) -> None:
        if _in_v():
            return
        hook = getattr(self.inner, "close", None)
        if hook is not None:
            await hook()


def _request(
    model: Model,
    instructions: Optional[str],
    input: Any,
    settings: ModelSettings,
    tools: list[Any],
    output_schema: Any,
    handoffs: list[Any],
    prompt: Any,
) -> dict[str, Any]:
    """A model call's request: everything the model's response
    depends on, and nothing that differs between two runs of the same call."""
    name = getattr(model, "model", None)
    output = None
    if output_schema is not None:
        output = {"name": output_schema.name(), "plain_text": output_schema.is_plain_text()}
        if not output_schema.is_plain_text():
            output["schema"] = output_schema.json_schema()
            output["strict"] = output_schema.is_strict_json_schema()
    return _jsonable(
        {
            "model": name if isinstance(name, str) else type(model).__qualname__,
            "instructions": instructions,
            "input": input,
            "settings": _settings(settings),
            "tools": [_definition(tool) for tool in tools],
            "output": output,
            "handoffs": [
                {
                    "name": handoff.tool_name,
                    "description": handoff.tool_description,
                    "parameters": handoff.input_json_schema,
                    "strict": handoff.strict_json_schema,
                }
                for handoff in handoffs
            ],
            "prompt": prompt,
        }
    )


def _definition(tool: Any) -> dict[str, Any]:
    """What the model is told of a tool."""
    if isinstance(tool, FunctionTool):
        return {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.params_json_schema,
            "strict": tool.strict_json_schema,
        }
    # A tool the model's side runs (web search, file search, ...).
    return {"type": type(tool).__name__, "name": getattr(tool, "name", None), "definition": _jsonable(tool)}


def _settings(settings: ModelSettings) -> dict[str, Any]:
    """The model settings that are set, without what the SDK makes up per
    run (a prompt cache key)."""
    data = {k: v for k, v in settings.to_json_dict().items() if v is not None and k != "retry"}
    for key in ("extra_args", "extra_body"):
        extra = data.get(key)
        if isinstance(extra, dict) and "prompt_cache_key" in extra:
            data[key] = {k: v for k, v in extra.items() if k != "prompt_cache_key"}
    return data


def _response_data(response: ModelResponse) -> dict[str, Any]:
    """A model's response as the Reason call's."""
    return {
        "output": [item.model_dump(exclude_unset=True, mode="json") for item in response.output],
        "usage": _jsonable(response.usage),
        "response_id": response.response_id,
    }


_output_item: Optional[pydantic.TypeAdapter[Any]] = None
_usage: Optional[pydantic.TypeAdapter[Any]] = None


def _output_items() -> pydantic.TypeAdapter[Any]:
    """What makes a model's output item of its JSON value again."""
    global _output_item
    if _output_item is None:
        _output_item = pydantic.TypeAdapter(TResponseOutputItem)
    return _output_item


def _response(data: dict[str, Any]) -> ModelResponse:
    """The model's response again, from the Reason call's."""
    global _usage
    if _usage is None:
        _usage = pydantic.TypeAdapter(Usage)
    items = _output_items()
    return ModelResponse(
        output=[items.validate_python(item) for item in data["output"]],
        usage=_usage.validate_python(data["usage"]),
        response_id=data["response_id"],
    )


# --- the run of the run loop in progress ----------------------------------------------


@dataclasses.dataclass(frozen=True)
class _Run:
    """One run of the run loop under Dory."""

    database_url: str
    retry: Optional[RetryPolicy]  # the runner's compute_retry
    listed: dict[str, Any] = dataclasses.field(default_factory=dict)  # the MCP servers' tools, by call


# The run of the run loop in progress, set by _Call.run.
_run: contextvars.ContextVar[Optional[_Run]] = contextvars.ContextVar("dory_openai_agents_run", default=None)


# --- the session ---------------------------------------------------------------------


class _SessionCopy(SessionABC):
    """The session one run of the run loop reads and writes: the session's
    items as they were when the workflow started, and what the run adds."""

    def __init__(self, session: Any, base: list[Any]) -> None:
        self.session_id = session.session_id
        self.session_settings = getattr(session, "session_settings", None)
        self._items = copy.deepcopy(base)
        self._base = len(base)

    async def get_items(self, limit: Optional[int] = None) -> list[Any]:
        items = self._items if limit is None else self._items[-limit:] if limit > 0 else []
        return copy.deepcopy(items)

    async def add_items(self, items: list[Any]) -> None:
        self._items.extend(copy.deepcopy(items))

    async def pop_item(self) -> Any:
        if len(self._items) <= self._base:
            _refuse("a run that removes earlier items of its session")
        return self._items.pop()

    async def clear_session(self) -> None:
        _refuse("a run that clears its session")

    def added(self) -> list[Any]:
        return self._items[self._base :]


# --- what a run is given ----------------------------------------------------------------


def _database_url(engine: Any) -> str:
    """The URL of the application's database, password and all: Dory makes
    its own connections to it."""
    url = getattr(engine, "url", engine)
    if not isinstance(url, (str, sa.engine.URL)):
        raise TypeError("DoryRunner(engine) takes the engine, or the URL, of the database the tools use")
    return sa.make_url(url).render_as_string(hide_password=False)


def _sdk_config(config: Any) -> RunConfig:
    """The run's RunConfig as the SDK takes it: its RunConfig, a dict of
    its fields, or none."""
    if config is None:
        return RunConfig()
    if isinstance(config, RunConfig):
        return config
    coerce = getattr(sdk_run_config, "_coerce_run_config", None)
    return coerce(config) if coerce is not None else RunConfig(**config)  # type: ignore[no-any-return]


_RUN_ARGUMENTS = frozenset({"context", "max_turns", "hooks", "run_config", "session", "error_handlers"})


def _root_arguments(kwargs: dict[str, Any]) -> dict[str, Any]:
    """Runner.run's arguments for a Dory run; what a Dory run cannot take
    is refused, not left out."""
    if kwargs.get("previous_response_id") is not None or kwargs.get("conversation_id") is not None:
        _refuse("a conversation kept on the server (previous_response_id, conversation_id)")
    if kwargs.get("auto_previous_response_id"):
        _refuse("a conversation kept on the server (auto_previous_response_id)")
    known = _RUN_ARGUMENTS | {"previous_response_id", "conversation_id", "auto_previous_response_id"}
    other = sorted(key for key, value in kwargs.items() if key not in known and value is not None)
    if other:
        _refuse(f"run({', '.join(other)}=...)")
    return {key: value for key, value in kwargs.items() if key in _RUN_ARGUMENTS}


_install_lock = threading.Lock()


def _install() -> None:
    """Put the sessions of db tools on their steps' connections: the one
    thing this package sets for the process, once a DoryRunner is made.
    Outside a db tool of a Dory run a session is what it was."""
    with _install_lock:
        _route_sessions()
        if not sa.event.contains(sa.engine.Engine, "engine_connect", _on_connect):
            sa.event.listen(sa.engine.Engine, "engine_connect", _on_connect)
