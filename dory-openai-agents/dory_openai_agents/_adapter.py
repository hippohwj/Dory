"""The OpenAI Agents SDK's adapter to the Dory Runtime (Dory design §6): the
one place where the SDK's data structures meet Dory. The SDK hosts Dory
beside DBOS and LangGraph, not through them: the SDK is not changed, and
nothing of DBOS or LangGraph is used.

The application is written for the SDK alone (Agent, @function_tool,
Runner.run, its own SQLAlchemy sessions) and stays as it is. A run whose
database work is to be Dory's says so with the SDK's own run_config
argument:

    Runner.run(agent, input,
        run_config=RunConfig(engine=..., db_tools=...))

RunConfig is the SDK's with those fields added. The application makes no
Dory runtime: the adapter keeps one for each database and settings, made
when a run first needs it.

The two cuts. Such a run is the SDK's own but for its database work: Dory
takes over its database operations, not its control flow. What the run does
next (which model to call, which tool, a handoff, when to end) is the SDK's
run loop's to decide throughout, and when the database work is done the run
goes on in the SDK. It starts as the SDK's: the run loop runs by itself,
and the adapter only keeps, in memory, what the models and the tools
returned. The first call of
a db tool is where Dory comes in: the SDK's own run of the loop ends there
(_EnterDory), and the run's database work from there on is one Dory
workflow. Dory runs the run loop again from the start, as it does in every
repair; what was kept is taken for the calls made already, so no model and
no tool is called a second time. Where the model, having what the db tools
returned, asks for no other db tool, Dory goes out again: the workflow's
run of the loop ends there (_LeaveDory), before the SDK does what that
response asks for, and Dory validates and commits. The run is then the
SDK's own again: its loop runs once more from the start, taking what the
committed run of the loop returned, and goes on by itself from that
response. A run that calls no db tool is never Dory's: it ends as the SDK
ends it, with no Dory runtime, no workflow and nothing of Dory's in the
database. A db tool called after a workflow has committed starts another
workflow, with an ID of its own (the first one's with #2, #3, ...).

    the SDK's own (before the first db tool
    call, and after the commit)
    the SDK's run loop, on a copy of the        → the SDK's own; the session is
        session                                   written when the run ends
    a model call, a tool that is not a db tool  → the SDK's own; the result is
                                                  kept in memory
    a call of a function tool in db_tools       → what a committed workflow
                                                  returned for it, or Dory
                                                  comes in: _EnterDory

    Dory's (from a db tool call until the
    model asks for no db tool)
    the run's database work                     → DoryRuntime.run_async
        the SDK's run loop, run from the        → the workflow function; prepare
        session's items with the input, up        and repair run it again
        to the response that asks for no db
        tool
        the RunConfig's workflow_id, or         → workflow_id
        session + start + input
        a new UUID for every run                → execution_id
        what the run's calls returned           → the outcome, kept for the
                                                  SDK's own run that follows
    a model call (Model.get_response)           → run_compute_step; its input is
                                                  the whole request
    a function tool in db_tools                 → run_db_step; the SQL of its
                                                  SQLAlchemy sessions runs in
                                                  the step
    any other function tool (the                → run_compute_step around the
        application's, an MCP server's)           SDK's own invoker: the tool
                                                  runs as in the SDK, and is not
                                                  run again for the same call
    a tool the model's side runs (web search,   → part of the model call
        file search, code interpreter, ...)
    ModelSettings.retry                         → the model call's RetryPolicy;
                                                  the SDK does not retry it
    the steps that wrote the conversation       → parents
        items a call reads
    Runner.run inside the run (agent.as_tool,   → the same workflow: its model
        an agent run by a guardrail)              calls and tools are steps too

    anywhere in the run
    a tool that needs approval, a tool the SDK  → refused when the run starts
        runs here that is not a function (a
        computer, a shell)
    previous_response_id, conversation_id,      → refused when they are used
        a streamed run, a session of a nested
        run, a database session outside a db
        tool, a connection a db tool opens
        itself
    the run's result                            → the SDK's RunResult, of its
                                                  own run of the loop that
                                                  ended the run; the session's
                                                  new items, written once
    a DoryError UNKNOWN_OUTCOME                 → raised to the caller, who runs
                                                  again later with the same
                                                  workflow ID, or session and
                                                  input

So in a Dory workflow a model call is a compute step, a db tool a db step
and any other function tool a compute step that the SDK runs. The turn
loop, handoffs, guardrails, hooks and dynamic instructions are workflow
code: they run again each time the run loop is run again (when Dory comes
in, in every repair, and when Dory goes out), and they may not use the
database. The tool calls of one turn run one at a time, in the order the
model gave them, so every run numbers the steps alike. A tool that is not a
db tool is not part of the transaction: one the model asks for beside a db
tool has acted before the commit, and acts again when, after a conflict,
the model asks it for something else; one the model asks for after its
database work runs after the commit, once.

A db step is one synchronous call. The run loop runs on the event loop of
the caller of run, where a step call must come from, so the adapter calls
the function itself instead of leaving it to the SDK, which would move a
sync tool to another thread: on the event loop's thread in prepare and
repair, and on the attempt's thread when validate replays it in V. An async
db tool is run the same way, and may not wait for anything.

The SDK passes data through the conversation, not through return values, so
a step's parents (Dory design §3.1) are the steps that wrote the items it
reads: a tool call's parent is the model call that asked for it, and a model
call's parents are the model calls and tool calls that wrote the items of
its input.
"""

from __future__ import annotations

import asyncio
import atexit
import contextlib
import contextvars
import copy
import dataclasses
import functools
import hashlib
import inspect
import json
import threading
import uuid
import warnings
import weakref
from collections.abc import AsyncIterator, Mapping, Sequence
from typing import TYPE_CHECKING, Any, Callable, Optional, Union

import pydantic
import sqlalchemy as sa
import sqlalchemy.orm
from agents import RunConfig as SdkRunConfig
from agents import (
    Agent,
    CodeInterpreterTool,
    FileSearchTool,
    FunctionTool,
    Handoff,
    HostedMCPTool,
    ImageGenerationTool,
    ItemHelpers,
    Model,
    ModelProvider,
    ModelResponse,
    ModelSettings,
    Usage,
    WebSearchTool,
)
from agents.exceptions import ModelBehaviorError
from agents.function_schema import FuncSchema, function_schema
from agents.items import TResponseOutputItem
from agents.memory import SessionABC
from agents.result import RunResult
from agents.retry import ModelRetryAdvice, ModelRetryNormalizedError
from agents.run import DEFAULT_MAX_TURNS, AgentRunner, get_default_agent_runner, set_default_agent_runner
from agents.run_config import ToolExecutionConfig
from agents.run_state import RunState
from agents.tool import default_tool_error_function
from agents.tool_context import ToolContext
from dory import _runtime as dory
from dory._binding import ControlledSession, is_retryable_sqlstate, sqlstate_of
from dory._errors import ComputeStepError, DoryError, Reason, StepError
from dory._origins import plain
from dory._types import DoryWorkflowOptions, RetryPolicy, StepKey
from pydantic_core import to_jsonable_python

if TYPE_CHECKING:
    from dory import DoryRuntime
    from sqlalchemy.orm import Session

DB = "db"
COMPUTE = "compute"
# The tools the model's side runs: they are part of a model call.
_HOSTED = (WebSearchTool, FileSearchTool, CodeInterpreterTool, ImageGenerationTool, HostedMCPTool)

# What a model call's contract version says (Dory §7.1): the shape of the
# request the adapter records. The model's name, the instructions, the
# conversation and the tool definitions are all in the step's input.
MODEL_CALL_VERSION = "dory-openai-agents/model-call/1"
# And of a tool the SDK runs: the tool's name and the arguments it was sent.
TOOL_CALL_VERSION = "dory-openai-agents/tool-call/1"

# The kind of the step whose function is running in this context, if any.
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
# step or the validation again as for any db step, so a retry loop of the
# application has nothing to do there; a commit or rollback of the whole
# transaction is refused; and so is a connection the tool opens itself, whose
# SQL would be outside the transaction and done again each time Dory runs
# the tool. The isolation level is Dory's: one the tool asks for on its
# session's connection is left out.
#
# The engine must be on the database the runtime runs (its database_url). A
# database without savepoints (SQL Server's memory-optimized tables) leaves
# a commit of the application nothing to do and cannot take its rollback:
# that is refused, so an error inside a transaction of a tool fails the run.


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
            if _same_database(bind, run.call.database_url):
                _refuse_here(
                    "a database session outside a db tool (a tool that uses the database is named in db_tools)"
                )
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
    try its own transaction again, does not catch it; the db step's function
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


def _on_end(connection: Any) -> None:
    """commit and rollback on Dory's engine: of the whole transaction, not
    of a savepoint."""
    if _step.get() is not None:
        dory.refuse(
            "a commit or rollback of the whole transaction in a db tool (on the session's connection,"
            " or a rollback on a database without savepoints)"
        )


def _on_options(connection: Any, options: dict[str, Any]) -> None:
    """set_connection_execution_options on Dory's engine."""
    if _step.get() is not None:
        options.pop("isolation_level", None)


def _on_connect(connection: Any) -> None:
    """engine_connect, on every engine: a new connection."""
    if _step.get() is not None:
        connection.close()
        dory.refuse("a database connection of the tool's own in a db tool (its SQL goes through a Session)")


_guarded: weakref.WeakSet[sa.engine.Engine] = weakref.WeakSet()
_guard_lock = threading.Lock()


def _guard(engine: sa.engine.Engine) -> None:
    """Listen on Dory's engine for what a db tool does on the step's connection."""
    if engine in _guarded:
        return
    with _guard_lock:
        if engine not in _guarded:
            sa.event.listen(engine, "handle_error", _on_error)
            sa.event.listen(engine, "commit", _on_end)
            sa.event.listen(engine, "rollback", _on_end)
            sa.event.listen(engine, "set_connection_execution_options", _on_options)
            _guarded.add(engine)


# --- the tools' kinds ---------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class _Mark:
    """What makes a function tool a step: its kind, and what the adapter
    needs to call its function itself."""

    kind: str
    function: Optional[Callable[..., Any]]  # the tool's Python function, when the tool has one
    schema: Optional[FuncSchema]  # how the model's arguments become the function's
    failure: Optional[Callable[..., Any]]  # turns a step's error into the model's message; None: raise


def _mark(tool: FunctionTool) -> _Mark:
    """The db step a tool of @function_tool is, when the run's RunConfig
    names it in db_tools. The tool itself stays as it is."""
    if getattr(tool, "_is_agent_tool", False):
        raise DoryError(
            Reason.UNSUPPORTED,
            f"{tool.name}: a tool that runs an agent is not a db tool; its agent's model calls and tools are the steps",
        )
    function = _wrapped(tool)
    if function is None:
        raise DoryError(Reason.UNSUPPORTED, f"{tool.name}: a db tool is made from a Python function")
    if getattr(tool, "_use_default_failure_error_function", True):
        failure: Any = default_tool_error_function
    else:
        failure = getattr(tool, "_failure_error_function", None)
    schema = None
    if function is not None:
        schema = function_schema(function, strict_json_schema=tool.strict_json_schema)
    return _Mark(DB, function, schema, failure)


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
    it, with the application's agents where the SDK ran the adapter's
    copies of them. Its context is that run's copy of the caller's."""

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
    last = own(result.last_agent)
    result.__dict__["_last_agent"] = last
    result.__dict__["_last_agent_ref"] = weakref.ref(last)
    return result


# --- one run: one Dory workflow ----------------------------------------------------


class _Runner:
    """What a run's RunConfig says: it runs the agent so that the run
    commits once, as one Dory workflow, or not at all. run and run_sync take
    what the SDK's Runner.run takes, but for a conversation kept on the
    server and a paused run, and return the SDK's RunResult."""

    def __init__(self, config: RunConfig) -> None:
        self.config = config
        self.database_url = _database_url(config.engine)
        named = config.workflow_name != _WORKFLOW_NAME
        self.name: Optional[str] = config.workflow_name if named else None
        self.workflow_id = config.workflow_id
        self.options: DoryWorkflowOptions = {}
        if config.business_errors:
            self.options["business_errors"] = tuple(config.business_errors)
        self.marks = _marks(config)

    async def run(
        self,
        starting_agent: Agent[Any],
        input: Union[str, list[Any]],
        *,
        context: Any = None,
        max_turns: Optional[int] = DEFAULT_MAX_TURNS,
        hooks: Any = None,
        run_config: SdkRunConfig,
        session: Any = None,
        error_handlers: Any = None,
    ) -> RunResult:
        """Run the agent. The run is the SDK's own but for its database
        work: from a call of a db tool until the model no longer asks for
        one it is a Dory workflow, which commits once; then it is the SDK's
        again. A run that never calls a db tool ends as the SDK ends it, and
        Dory has done nothing. Raises DoryError when a workflow fails; with
        UNKNOWN_OUTCOME, run again later with the same workflow ID, or the
        same session and input, to learn the outcome."""
        if not isinstance(starting_agent, Agent):
            raise TypeError("a Dory run starts from an Agent")
        if not isinstance(input, (str, list)):
            raise DoryError(Reason.UNSUPPORTED, "a Dory run from a paused run (RunState)")
        call = _Call(self, run_config)
        call.prepare(starting_agent, call.config)  # what such a run refuses, before anything runs
        base: list[Any] = []
        if session is not None:
            base = list(await session.get_items())
        runs = {"context": context, "max_turns": max_turns, "hooks": hooks}
        if error_handlers is not None:
            runs["error_handlers"] = error_handlers

        async def run(run_input: Any) -> dict[str, Any]:
            return await call.run(starting_agent, run_input, session, base, runs)

        wid: Optional[str] = None
        workflows = 0
        start = len(base)
        while True:
            # The SDK's run loop by itself. What the models and the tools
            # return is kept in memory; what was kept before is taken for
            # the calls made already, so nothing is called a second time.
            try:
                outcome = await run(input)
            except _EnterDory:
                pass
            except BaseException:
                if call.failure is not None:
                    raise call.failure from None
                raise
            else:
                break
            if call.failure is not None:
                raise call.failure
            # A db tool was called that no workflow has done: the run's
            # database work from here on is one Dory workflow. Dory runs the
            # run loop again from the start, as it does in every repair, and
            # the loop ends where the model no longer asks for a db tool
            # (_LeaveDory). Dory commits, and what the committed run of the
            # loop returned is kept for the SDK's own run that follows.
            runtime = call.runtime = _runtime_of(self.config)
            if wid is None:
                wid = self._workflow_id(runtime, input, session, base)
            workflows += 1
            passes = call.passes
            committed = plain(
                await runtime.run_async(
                    wid if workflows == 1 else f"{wid}#{workflows}",  # a later one is a workflow of its own
                    uuid.uuid4().hex,
                    self.name or starting_agent.name,
                    run,
                    (input,),
                    {},
                    self.options,
                )
            )
            call.base = [(key, value) for key, value in committed["kept"]]
            # No run of the loop was made: the workflow had committed before
            # this call, and Dory returned what it recorded.
            call.recorded = call.passes == passes
            if call.recorded:
                start = min(start, committed["start"])
        if call.failure is not None:
            raise call.failure
        if session is not None:
            # From where the workflow's run started in the session: a run
            # made again after its items were written does not write them again.
            await _write(session, start, outcome["session_items"])
        return call.result()

    def run_sync(self, starting_agent: Agent[Any], input: Union[str, list[Any]], **kwargs: Any) -> RunResult:
        """run for a caller without an event loop. Like the SDK's
        Runner.run_sync it uses the thread's default event loop and leaves
        it open, so that clients and sessions made between runs keep working."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            raise RuntimeError("Runner.run_sync() cannot be called when an event loop is already running")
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
        return loop.run_until_complete(self.run(starting_agent, input, **kwargs))

    def _workflow_id(self, runtime: DoryRuntime, input: Any, session: Any, base: list[Any]) -> str:
        """The workflow ID the run's RunConfig gives; else, with a session,
        an ID that is the same for a run tried again (after a crash, a lost
        reply or UNKNOWN_OUTCOME) as long as the session has not moved on:
        until the committed outcome is written to it; else a new one."""
        if self.workflow_id:
            return str(self.workflow_id)
        if session is not None:
            digest = runtime.input_digest((input,), {})[:16]
            return f"{session.session_id}/{len(base)}/{digest}"
        return uuid.uuid4().hex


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
    """One root Runner.run with the adapter's RunConfig: the agents as they
    are run, with their models and tools wrapped, made once for all runs of
    the run loop."""

    def __init__(self, runner: _Runner, config: SdkRunConfig) -> None:
        self.runtime: Any = None  # Dory's, from the first db tool call on
        self.database_url = runner.database_url
        self.marks = runner.marks
        # What the models and the tools returned in the run of the run loop
        # before this one (the SDK's own, or the one a workflow committed),
        # call by call: the next run of the loop takes it for the same calls.
        self.base: list[tuple[str, Any]] = []
        # Whether base is the outcome of a workflow that had committed
        # before this call: the same workflow ID again. Its conversation is
        # then taken as it was recorded, also where this call's differs
        # (the session has moved on since).
        self.recorded = False
        self.passes = 0  # the runs of the run loop made
        self._flying: set[asyncio.Future[None]] = set()  # the calls being kept that have not returned
        # What the run did, before Dory took it, that no Dory run may do.
        self.failure: Optional[DoryError] = None
        self.default_config = SdkRunConfig()  # for runs inside the run without a run_config
        self.config = config
        # (the agent, its run_config) → what the SDK runs in their place. The
        # originals are kept, so that their ids stay theirs.
        self._prepared: dict[tuple[int, int], tuple[Agent[Any], SdkRunConfig, Agent[Any], SdkRunConfig]] = {}
        self._names: dict[str, Agent[Any]] = {}
        self._originals: dict[int, Agent[Any]] = {}  # a copy the SDK runs → the application's agent
        self._last: Optional[RunResult] = None  # the SDK's result of the run of the loop that ended the run

    async def run(
        self,
        agent: Agent[Any],
        run_input: Any,
        session: Any,
        base: list[Any],
        runs: dict[str, Any],
    ) -> dict[str, Any]:
        """One run of the SDK's run loop from the session's items, on a copy
        of the session that nothing else sees. By itself it runs until the
        run ends, or until a db tool is called that no workflow has done
        (_EnterDory). As Dory's workflow function, in prepare and in every
        repair, it runs until the model no longer asks for a db tool
        (_LeaveDory), and returns what its calls returned."""
        self.passes += 1
        private = _SessionCopy(session, base) if session is not None else None
        clone, config = self.prepare(agent, self.config)
        kwargs = {**runs, "context": _fresh(runs["context"]), "run_config": config, "session": private}
        run = _Run(self)
        token = _run.set(run)
        try:
            result = await AgentRunner.run(_hook(), clone, run_input, **kwargs)
        except _LeaveDory:
            return {"kept": run.record, "start": len(base)}
        except _EnterDory:
            self.base = [(key, value) for key, value in run.record]
            raise
        finally:
            _run.reset(token)
        if dory.in_attempt():  # the loop ended inside the workflow (a tool's output was the final output)
            return {"kept": run.record, "start": len(base)}
        self._last = result
        return {"session_items": _jsonable(private.added()) if private is not None else []}

    def result(self) -> RunResult:
        """The result of the SDK's own run of the loop that ended the run,
        with the application's agents where the SDK ran the adapter's copies
        of them. Its context is that run's copy of the caller's."""
        assert self._last is not None
        return _restored(self._last, self._originals)

    def named(self, name: str) -> Optional[Agent[Any]]:
        """The caller's agent of this name, among those the run could reach."""
        return self._names.get(name)

    def asks_for_db_tool(self, output: list[Any]) -> bool:
        """Whether a model's response asks for a db tool."""
        names = {tool.name for tool, _ in self.marks.values()}
        return any(
            isinstance(item, dict) and item.get("type") == "function_call" and item.get("name") in names
            for item in output
        )

    @contextlib.asynccontextmanager
    async def flying(self) -> AsyncIterator[None]:
        """Around a call whose result is kept, before Dory has the run."""
        landed: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._flying.add(landed)
        try:
            yield
        finally:
            self._flying.discard(landed)
            landed.set_result(None)

    async def landed(self) -> None:
        """Wait for the calls that are being kept beside this one (an agent
        that a guardrail runs beside the first model call): at the cut the
        SDK cancels what is still running, and a call cancelled there would
        be made again in the Dory run."""
        while self._flying:
            await asyncio.wait(list(self._flying))

    # --- agents as the SDK runs them ----------------------------------------------

    def prepare(self, agent: Agent[Any], run_config: Optional[SdkRunConfig]) -> tuple[Agent[Any], SdkRunConfig]:
        """The agent and run_config the SDK runs in place of these: every
        model call and marked tool of the agent, and of the agents it hands
        off to, goes to Dory."""
        given = run_config if run_config is not None else self.default_config
        key = (id(agent), id(given))
        known = self._prepared.get(key)
        if known is not None:
            return known[2], known[3]
        given_sdk = _sdk_config(given)  # the SDK gets its own RunConfig, without what is Dory's
        existing = given_sdk.tool_execution or ToolExecutionConfig()
        config = dataclasses.replace(
            given_sdk,
            # The SDK chooses each agent's model and settings as it does
            # without Dory; whichever model it takes is wrapped.
            model=DoryModel(given_sdk.model) if isinstance(given_sdk.model, Model) else given_sdk.model,
            model_provider=_Provider(given_sdk.model_provider),
            # One tool call at a time, in the model's order: every run
            # numbers the steps alike.
            tool_execution=dataclasses.replace(existing, max_function_tool_concurrency=1),
        )
        clone = self._agent(agent, given, {})
        self._prepared[key] = (agent, given, clone, config)
        return clone, config

    def _agent(self, agent: Agent[Any], given: SdkRunConfig, done: dict[int, Agent[Any]]) -> Agent[Any]:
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
        clone.handoffs = [self._handoff(item, given, done) for item in agent.handoffs]
        tools = {id(tool) for tool in clone.tools}
        all_tools = clone.get_all_tools

        async def get_all_tools(run_context: Any) -> list[Any]:
            # The tools of an MCP server, and any other the agent gets at run time.
            found = await all_tools(run_context)
            try:
                return [tool if id(tool) in tools else self._tool(agent, tool) for tool in found]
            except DoryError as exc:
                _fail(exc)

        clone.get_all_tools = get_all_tools  # type: ignore[method-assign]
        return clone

    def _handoff(self, item: Any, given: SdkRunConfig, done: dict[int, Agent[Any]]) -> Any:
        if isinstance(item, Agent):
            return self._agent(item, given, done)
        if not isinstance(item, Handoff):
            _refuse(f"{type(item).__name__}: not a handoff")
        handoff = copy.copy(item)
        invoke = item.on_invoke_handoff

        async def on_invoke_handoff(context: Any, arguments: str) -> Agent[Any]:
            return self._agent(await invoke(context, arguments), given, done)

        handoff.on_invoke_handoff = on_invoke_handoff
        return handoff

    def _tool(self, agent: Agent[Any], tool: Any) -> Any:
        """The tool the SDK runs in place of this one. Only a db tool is
        Dory's; every other tool runs as the SDK runs it."""
        name = f"{agent.name}: {_tool_name(tool)}"
        if isinstance(tool, _HOSTED):
            return tool  # runs on the model's side: part of the model call
        if not isinstance(tool, FunctionTool):
            # A tool the SDK runs here that is not a function (a computer, a
            # shell): the SDK would run it again each time Dory runs the loop.
            _refuse(f"{name}: a {type(tool).__name__}")
        if tool.needs_approval is not False:
            _refuse(f"{name}: a tool that needs approval")
        found = self.marks.get(id(tool))
        clone = copy.copy(tool)
        if found is not None and found[0] is tool:
            clone.on_invoke_tool = self._step_tool(tool, found[1])
        elif getattr(tool, "_is_agent_tool", False):
            clone.on_invoke_tool = _agent_tool(tool)
        else:
            clone.on_invoke_tool = _other_tool(tool)
        return clone

    def _step_tool(self, tool: FunctionTool, mark: _Mark) -> Callable[..., Any]:
        """A db tool's invoker: the cut. In the SDK's own run of the loop,
        a call that no workflow has done ends that run, and Dory takes the
        run's database work (_EnterDory); in a Dory workflow it is one db
        step. A call that a committed workflow did returns what it returned
        then."""
        name, original = tool.name, tool.on_invoke_tool
        database_url = self.database_url

        async def on_invoke_tool(context: ToolContext[Any], arguments_json: str) -> Any:
            run = _run.get()
            if run is None or _inside.get() is not None:
                return await original(context, arguments_json)
            key = f"db:{name}:{context.tool_call_id}:{_digest(arguments_json)}"
            kept = run.take(key)
            if kept is not _NOTHING:  # done by a workflow that has committed
                return run.keep(key, kept)
            if not dory.in_attempt():
                await run.call.landed()
                raise _EnterDory(name)
            run.db_calls += 1
            try:
                arguments = json.loads(arguments_json) if arguments_json else {}
                if not isinstance(arguments, dict):
                    raise ValueError("the arguments are not a JSON object")
                if mark.schema is not None:
                    _call_arguments(mark.schema, arguments)
            except (ValueError, pydantic.ValidationError) as exc:
                invalid = ModelBehaviorError(f"Invalid JSON input for tool {name}: {exc}")
                return run.keep(key, await _failed(mark, context, invalid))
            parents = run.writers_of_call(context.tool_call_id)

            def invoke(session: Session, a: tuple[Any, ...], kw: dict[str, Any]) -> Any:
                # The step's own connection, which the application's sessions join.
                connection = sa.orm.Session.connection(session)
                _guard(connection.engine)
                step = _DbStep(connection, database_url)
                tokens = _step.set(step), _inside.set(DB)
                try:
                    value = _call_function(mark, context, a[0])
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
                    # the database's error as from any db step.
                    raise step.conflict from None
                return value

            try:
                result = dory.run_db_step(name, invoke, (arguments,), {}, database_url, parents)
            except StepError as exc:
                return run.keep(key, await _failed(mark, context, exc))
            run.wrote_output(context.tool_call_id, dory.sources_of(result))
            return run.keep(key, plain(result))

        return on_invoke_tool


def _other_tool(tool: FunctionTool) -> Callable[..., Any]:
    """The invoker of a function tool that is not a db tool (a tool of the
    application, of an MCP server): the SDK's own, which runs the tool as
    it always does. Its result is kept, and in a Dory workflow it is a
    compute step's. So the tool is not called again for a call it has
    answered, however often the run loop is run again; it is called again
    when the model asks for something else."""
    name, original = tool.name, tool.on_invoke_tool

    async def on_invoke_tool(context: ToolContext[Any], arguments_json: str) -> Any:
        run = _run.get()
        if run is None or _inside.get() is not None:
            return await original(context, arguments_json)
        key = f"tool:{name}:{context.tool_call_id}:{_digest(arguments_json)}"

        async def invoke() -> Any:
            token = _inside.set(COMPUTE)
            try:
                return await original(context, arguments_json)
            finally:
                _inside.reset(token)
                if run.call.failure is not None:
                    raise run.call.failure

        kept = run.take(key)
        if not dory.in_attempt():
            if kept is not _NOTHING:
                return run.keep(key, kept)
            async with run.call.flying():
                return run.keep(key, await invoke())

        async def step(_: str) -> Any:
            return await invoke() if kept is _NOTHING else kept

        parents = run.writers_of_call(context.tool_call_id)
        result = await dory.run_compute_step(
            name, {"version": TOOL_CALL_VERSION}, step, (arguments_json,), {}, _ONCE, parents
        )
        run.wrote_output(context.tool_call_id, dory.sources_of(result))
        return run.keep(key, plain(result))

    return on_invoke_tool


def _agent_tool(tool: FunctionTool) -> Callable[..., Any]:
    """The invoker of a tool that runs an agent (agent.as_tool): workflow
    code. The agent's run is part of the same workflow; what it reads came
    from the model call that asked for it, and its output from its steps."""
    original = tool.on_invoke_tool

    async def on_invoke_tool(context: ToolContext[Any], arguments_json: str) -> Any:
        run = _run.get()
        if run is None or not dory.in_attempt():
            return await original(context, arguments_json)
        scope = _Scope(run.writers_of_call(context.tool_call_id))
        token = _scope.set(scope)
        try:
            output = await original(context, arguments_json)
        finally:
            _scope.reset(token)
        run.wrote_output(context.tool_call_id, scope.readers | scope.steps)
        return output

    return on_invoke_tool


def _call_arguments(schema: FuncSchema, arguments: dict[str, Any]) -> tuple[list[Any], dict[str, Any]]:
    """The model's arguments as the function's, as the SDK makes them."""
    parsed = schema.params_pydantic_model(**arguments) if arguments else schema.params_pydantic_model()
    return schema.to_call_args(parsed)


def _finish(name: str, coroutine: Any) -> Any:
    """An async db tool's result. A db step is one synchronous call on the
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
    assert mark.function is not None and mark.schema is not None
    args, kwargs = _call_arguments(mark.schema, arguments)
    if mark.schema.takes_context:
        return mark.function(context, *args, **kwargs)
    return mark.function(*args, **kwargs)


async def _failed(mark: _Mark, context: ToolContext[Any], exc: Exception) -> Any:
    """A tool call that ended with an error: the model gets what the tool's
    failure_error_function makes of it, as in the SDK; without one the run
    fails. Under Dory the function gets the step's error, built from
    canonical fields only (StepError, ComputeStepError)."""
    if mark.failure is None:
        raise exc
    message = mark.failure(context, exc)
    if inspect.isawaitable(message):
        message = await message
    return message


def _tool_name(tool: Any) -> str:
    return str(getattr(tool, "name", type(tool).__name__))


def _refuse(what: str) -> None:
    raise DoryError(Reason.UNSUPPORTED, f"{what} in a Dory run")


def _refuse_here(what: str) -> None:
    """Refuse what the run loop is doing: in a Dory run through Dory, and
    before Dory has the run so that the run fails all the same."""
    if dory.in_attempt():
        dory.refuse(what)
    _fail(DoryError(Reason.UNSUPPORTED, f"{what} in a Dory run"))


def _fail(error: DoryError) -> None:
    """Raise the error; before Dory has the run it is kept too, so that the
    run fails with it even when the SDK hands it to the model as a tool's
    result."""
    run = _run.get()
    if run is not None and not dory.in_attempt() and run.call.failure is None:
        run.call.failure = error
    raise error


class _EnterDory(BaseException):
    """A db tool was called in the SDK's own run of the run loop: that run
    ends here, and Dory takes the run's database work. Not an Exception, so
    that it passes the SDK's handling of a tool's errors."""


class _LeaveDory(BaseException):
    """In a Dory workflow the model, having what the db tools returned, asks
    for no other db tool: the workflow's run of the run loop ends here, and
    after the commit the run is the SDK's own again."""


_NOTHING: Any = object()
# No retries by Dory: a tool the SDK runs fails as it fails in the SDK.
_ONCE = RetryPolicy(retries_allowed=True, max_attempts=1)


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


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


def _retry(settings: Any) -> RetryPolicy:
    """ModelSettings.retry as Dory's RetryPolicy (Dory §7.3): Dory retries
    the step, and every try counts against the step budget. Its policy
    callback, max_delay and jitter have no counterpart: every error is
    tried again."""
    retries = getattr(settings, "max_retries", None)
    if not retries or retries <= 0:
        return RetryPolicy()
    backoff = getattr(settings, "backoff", None)
    interval = getattr(backoff, "initial_delay", None)
    rate = getattr(backoff, "multiplier", None)
    return RetryPolicy(
        retries_allowed=True,
        max_attempts=retries + 1,
        interval_seconds=1.0 if interval is None else interval,
        backoff_rate=2.0 if rate is None else rate,
    )


class _Provider(ModelProvider):
    """A run's model provider: the models it finds by name are wrapped."""

    def __init__(self, inner: ModelProvider) -> None:
        self.inner = inner.inner if isinstance(inner, _Provider) else inner

    def get_model(self, model_name: Optional[str]) -> Model:
        return DoryModel(self.inner.get_model(model_name))

    async def aclose(self) -> None:
        close = getattr(self.inner, "aclose", None)
        if close is not None:
            await close()


class DoryModel(Model):
    """A model in a run with the adapter's RunConfig. Before Dory has the
    run it is the model it wraps, and its responses are kept; in a Dory run
    each response is a compute step, named after the model. Anywhere else it
    is the model it wraps."""

    def __init__(self, inner: Model) -> None:
        self.inner = inner.inner if isinstance(inner, DoryModel) else inner
        self.model = getattr(self.inner, "model", None)  # the name, where the SDK looks for it
        name = self.model if isinstance(self.model, str) else type(self.inner).__name__
        self.step_name = f"model:{name}"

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
            # The model would read what the server kept: not in the step's input.
            _refuse_here("a conversation kept on the server (previous_response_id, conversation_id)")
        request = _request(
            self.inner, system_instructions, input, model_settings, tools, output_schema, handoffs,
            kwargs.get("prompt"),
        )
        key = f"{self.step_name}:{_digest(request)}"

        async def ask() -> ModelResponse:
            token = _inside.set(COMPUTE)
            try:
                return await self.inner.get_response(
                    system_instructions, input, model_settings, tools, output_schema, handoffs, tracing,
                    **kwargs,
                )
            finally:
                _inside.reset(token)

        kept = run.take(key)
        if not dory.in_attempt():
            # The SDK's own run of the loop: the model's response as the SDK
            # gets it, kept; or the response kept for this call before.
            if kept is not _NOTHING:
                return _response(run.keep(key, kept))
            async with run.call.flying():
                response = await ask()
                run.keep(key, _response_data(response))
            return response

        async def call(_: dict[str, Any]) -> dict[str, Any]:
            return _response_data(await ask()) if kept is _NOTHING else kept

        data = await dory.run_compute_step(
            self.step_name, {"version": MODEL_CALL_VERSION}, call, (request,), {},
            _retry(model_settings.retry), run.readers(input),
        )
        steps = dory.sources_of(data)
        data = run.keep(key, plain(data))
        run.wrote_response(data["output"], steps)
        if run.db_calls and not _nested.get() and not run.call.asks_for_db_tool(data["output"]):
            # The workflow's database work is done: the model, having what
            # the db tools returned, asks for no other. The run of the loop
            # ends here, before the SDK does what this response asks for;
            # Dory commits, and the SDK's own run goes on from this response.
            raise _LeaveDory(self.step_name)
        return _response(data)

    def stream_response(self, *args: Any, **kwargs: Any) -> Any:
        if _run.get() is not None and _inside.get() is None:
            _refuse_here("a streamed model response")
        return self.inner.stream_response(*args, **kwargs)

    def get_retry_advice(self, request: Any) -> Any:
        """Dory has retried the step already: the SDK must not call again
        for a response Dory gave up on. Other errors are the model's."""
        if isinstance(getattr(request, "error", None), (ComputeStepError, DoryError)):
            return ModelRetryAdvice(
                suggested=False,
                normalized=ModelRetryNormalizedError(is_abort=True),
                reason="Dory retries a model call as a compute step",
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
        hook = getattr(self.inner, "_cleanup_on_run_end", None)
        if hook is not None:
            await hook(owner)

    async def close(self) -> None:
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
    """A model call's input (Dory §7.2): everything the model's response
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
    """A model's response as the compute step's result."""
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
    """The model's response again, from a compute step's result."""
    global _usage
    if _usage is None:
        _usage = pydantic.TypeAdapter(Usage)
    items = _output_items()
    return ModelResponse(
        output=[items.validate_python(item) for item in data["output"]],
        usage=_usage.validate_python(data["usage"]),
        response_id=data["response_id"],
    )


# --- lineage: which step wrote each item of the conversation -------------------------


class _Run:
    """One run of the run loop: the steps that wrote each conversation item."""

    def __init__(self, call: _Call) -> None:
        self.call = call
        self._writers: dict[str, set[StepKey]] = {}
        # What the run of the loop before this one kept, by call, still to
        # be taken; what this run's calls returned, in order; and the db
        # tool calls it has made as steps.
        self._kept: list[list[Any]] = [[key, value] for key, value in call.base]
        self.record: list[list[Any]] = []
        self.db_calls = 0

    def take(self, key: str) -> Any:
        """What was kept for this call, once; _NOTHING when nothing was. Of
        a workflow that committed before this call, a model's responses are
        taken in their order also when this call's request differs."""
        for at, (kept_key, value) in enumerate(self._kept):
            if kept_key == key:
                del self._kept[at]
                return value
        if self.call.recorded and key.startswith("model:"):
            model = key.rsplit(":", 1)[0]
            for at, (kept_key, value) in enumerate(self._kept):
                if kept_key.rsplit(":", 1)[0] == model:
                    del self._kept[at]
                    return value
        return _NOTHING

    def keep(self, key: str, value: Any) -> Any:
        """Keep what this call returned, and return it."""
        self.record.append([key, value])
        return value

    def readers(self, input: Any) -> set[StepKey]:
        """The writers of the items a model call reads: its parents."""
        found: set[StepKey] = set()
        if isinstance(input, list):
            for item in input:
                for key in _keys(item):
                    found |= self._writers.get(key, set())
        return found

    def writers_of_call(self, call_id: str) -> set[StepKey]:
        """The model call that asked for this tool call: its parent."""
        return set(self._writers.get(f"call:{call_id}", ()))

    def wrote_response(self, output: list[Any], steps: set[StepKey]) -> None:
        """A model call returned these items."""
        for item in output:
            self._add(_keys(item), steps)
        self._in_scope(steps)

    def wrote_output(self, call_id: str, steps: set[StepKey]) -> None:
        """A tool call returned: its output item comes from these steps."""
        self._add([f"output:{call_id}"], steps)
        self._in_scope(steps)

    def wrote_input(self, input: Any, steps: set[StepKey]) -> None:
        """A run inside a tool call starts from this input."""
        for item in ItemHelpers.input_to_new_input_list(input):
            self._add(_keys(item), steps)

    def _add(self, keys: list[str], steps: set[StepKey]) -> None:
        if steps:
            for key in keys:
                self._writers.setdefault(key, set()).update(steps)

    def _in_scope(self, steps: set[StepKey]) -> None:
        scope = _scope.get()
        if scope is not None:
            scope.steps |= steps


def _keys(item: Any) -> list[str]:
    """What a conversation item is known by: a tool call and its output by
    the call ID, any item by its content."""
    item = _jsonable(item)
    keys = ["item:" + hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()]
    if isinstance(item, dict) and isinstance(item.get("call_id"), str):
        if item.get("type") == "function_call":
            keys.append(f"call:{item['call_id']}")
        elif item.get("type") == "function_call_output":
            keys.append(f"output:{item['call_id']}")
    return keys


@dataclasses.dataclass
class _Scope:
    """A tool call that runs an agent: the steps the call reads, and the
    steps run inside it."""

    readers: set[StepKey]
    steps: set[StepKey] = dataclasses.field(default_factory=set)


# The run of the run loop in progress, set by _Call.run.
_run: contextvars.ContextVar[Optional[_Run]] = contextvars.ContextVar("dory_openai_agents_run", default=None)
# Whether this context is inside a run that the run loop started itself
# (agent.as_tool, an agent run by a guardrail or a hook).
_nested: contextvars.ContextVar[bool] = contextvars.ContextVar("dory_openai_agents_nested", default=False)
# The agent tool call in progress in this context.
_scope: contextvars.ContextVar[Optional[_Scope]] = contextvars.ContextVar(
    "dory_openai_agents_scope", default=None
)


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
            _refuse_here("a run that removes earlier items of its session")
        return self._items.pop()

    async def clear_session(self) -> None:
        _refuse_here("a run that clears its session")

    def added(self) -> list[Any]:
        return self._items[self._base :]


# --- a run's RunConfig: what makes it a Dory workflow ----------------------------------

# The SDK's own name for a run, when the application gave none.
_WORKFLOW_NAME = str(SdkRunConfig.__dataclass_fields__["workflow_name"].default)
TENANT_ID = "default"


@dataclasses.dataclass
class RunConfig(SdkRunConfig):
    """The SDK's RunConfig for a run whose database work is Dory's: pass it
    as Runner.run's or Runner.run_sync's run_config. The run is the SDK's
    own but for that work: from its first call of a db tool until the model
    no longer asks for one it is a Dory workflow, which commits once, like
    one database transaction, or not at all; before that, and after the
    commit, the SDK runs it by itself. A run that calls no db tool never
    becomes a workflow, and Dory does nothing in it. Either way the result
    is the SDK's RunResult, and the rest of the application stays the SDK's
    (Agent, @function_tool, the tools' own SQLAlchemy sessions).

        Runner.run(agent, input, run_config=RunConfig(engine=engine, db_tools=[...]))

        engine          the application's engine, or the URL, of the
                        database the db tools use: Dory runs its transaction
                        there, on connections of its own, and keeps its
                        tables (dory_meta) there, made when the first run
                        calls a db tool
        db_tools        the function tools that use that database, through
                        SQLAlchemy sessions (Session(engine), a
                        sessionmaker): db steps, those of the starting agent
                        and of the agents it can hand off to or run as
                        tools. Their sessions run in Dory's transaction,
                        with nothing changed in the tools
        workflow_id     the workflow's ID (the application's own request ID,
                        say): once a workflow has committed, a run with the
                        same ID gets what it committed at its first db tool
                        call, and writes nothing again. Without one the ID
                        comes from the session, its length and the input,
                        or is new for every run.
        business_errors the exceptions a workflow may end with as its
                        committed outcome (Dory design §8.2)
        dory_settings   Dory's settings other than the database
                        (tenant_id, max_attempts, compute_retry,
                        deadline_seconds, ...)

    Every other field is the SDK's and means what it means there;
    workflow_name, when given, is the workflow's name too (else the starting
    agent's). Every tool that is not a db tool runs as the SDK runs it: a
    function tool, the tools of an MCP server, the tools the model's side
    runs (web search, file search, ...). Dory only keeps what such a tool
    returned, as it keeps the models' responses, so that it is not called
    again for the same call when the run loop is run again. A tool that the
    model asks for after its database work runs after the commit. A tool
    that uses the database and is not named
    in db_tools is refused, as is what such a run cannot do (a streamed run,
    a conversation kept on the server, a tool that needs approval).
    cancel(workflow_id) cancels a running workflow of this database."""

    engine: Any = None
    db_tools: Sequence[FunctionTool] = ()
    workflow_id: Optional[str] = None
    business_errors: Sequence[type[BaseException]] = ()
    dory_settings: Mapping[str, Any] = dataclasses.field(default_factory=dict)

    def __post_init__(self) -> None:
        inherited = getattr(super(), "__post_init__", None)
        if inherited is not None:
            inherited()
        _database_url(self.engine)
        if "database_url" in self.dory_settings:
            raise ValueError("RunConfig(dory_settings=...): the database is the engine's")
        for tool in self.db_tools:
            if not isinstance(tool, FunctionTool):
                raise TypeError(
                    f"RunConfig(db_tools=...) takes the tools @function_tool made, not {type(tool).__name__}"
                )
        _install()

    def cancel(self, workflow_id: str) -> Any:
        """Mark the workflow cancelled, so that no run of it can commit any
        more; a finished workflow stays as it is."""
        return _runtime_of(self).cancel(workflow_id)


def _sdk_config(config: SdkRunConfig) -> SdkRunConfig:
    """The SDK's own part of a RunConfig."""
    if not isinstance(config, RunConfig):
        return config
    return SdkRunConfig(**{f.name: getattr(config, f.name) for f in dataclasses.fields(SdkRunConfig) if f.init})


def _marks(config: RunConfig) -> dict[int, tuple[FunctionTool, _Mark]]:
    """The db tools the config names, by identity, each with the step it is."""
    return {id(tool): (tool, _mark(tool)) for tool in config.db_tools}


def _database_url(engine: Any) -> str:
    """The URL of the application's database, password and all: Dory makes
    its own connections to it."""
    url = getattr(engine, "url", engine)
    if not isinstance(url, (str, sa.engine.URL)):
        raise TypeError("RunConfig(engine=...) takes the engine, or the URL, of the database the tools use")
    return sa.make_url(url).render_as_string(hide_password=False)


# The Dory runtimes the runs' configs asked for, by database and settings:
# each is made, with its dory_meta tables, at the first run that needs it,
# and kept until close().
_runtimes: dict[tuple[str, str], Any] = {}
_runtimes_lock = threading.Lock()


def _runtime_of(config: RunConfig) -> DoryRuntime:
    url = _database_url(config.engine)
    settings = {"tenant_id": TENANT_ID, **config.dory_settings, "database_url": url}
    key = (url, repr(sorted(settings.items(), key=lambda item: item[0])))
    with _runtimes_lock:
        runtime = _runtimes.get(key)
        if runtime is None:
            runtime = dory.DoryRuntime(settings)  # type: ignore[arg-type]
            try:
                runtime.migrate()
            except BaseException:
                runtime.destroy()
                raise
            _runtimes[key] = runtime
    return runtime  # type: ignore[no-any-return]


def close() -> None:
    """Close the connections Dory keeps to the applications' databases (the
    runtimes this package made). A later run opens them again; the process's
    end closes them too."""
    with _runtimes_lock:
        runtimes = list(_runtimes.values())
        _runtimes.clear()
    for runtime in runtimes:
        runtime.destroy()


atexit.register(close)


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
        _refuse(f"Runner.run({', '.join(other)}=...)")
    return {key: value for key, value in kwargs.items() if key in _RUN_ARGUMENTS}


# --- Runner.run inside a Dory run ------------------------------------------------------


class _HookRunner(AgentRunner):
    """The SDK's default runner while this package is in use. A root run
    whose run_config is the adapter's RunConfig is the adapter's. A run its
    run loop starts (agent.as_tool, an agent run by a guardrail or a hook)
    is part of it: its model calls and tools are treated alike, and are the
    workflow's steps once Dory has the run. Anywhere else it is the runner
    it replaced."""

    def __init__(self, outer: AgentRunner) -> None:
        self.outer = outer

    async def run(self, starting_agent: Any, input: Any, **kwargs: Any) -> Any:
        run = _run.get()
        if run is None:
            config = kwargs.get("run_config")
            if isinstance(config, RunConfig):
                return await _Runner(config).run(starting_agent, input, **_root_arguments(kwargs))
            return await self.outer.run(starting_agent, input, **kwargs)
        inside = _inside.get()
        if inside == COMPUTE:  # part of that tool's call, like the rest of its function
            return await self.outer.run(starting_agent, input, **kwargs)
        if inside == DB:
            _refuse_here("an agent run inside a db tool")
        if isinstance(input, RunState):
            _refuse_here("a paused run (RunState)")
        if kwargs.get("previous_response_id") is not None or kwargs.get("conversation_id") is not None:
            _refuse_here("a conversation kept on the server (previous_response_id, conversation_id)")
        if kwargs.get("auto_previous_response_id"):
            _refuse_here("a conversation kept on the server (auto_previous_response_id)")
        if kwargs.get("session") is not None:
            _refuse_here("a session of a run inside the run (its writes would not commit with the workflow)")
        try:
            agent, config = run.call.prepare(starting_agent, kwargs.get("run_config"))
        except DoryError as exc:
            if dory.in_attempt():
                dory.refuse(exc.message)
            _fail(exc)
        scope = _scope.get()
        if scope is not None:
            run.wrote_input(input, scope.readers)
        token = _nested.set(True)
        try:
            return await AgentRunner.run(self, agent, input, **{**kwargs, "run_config": config})
        finally:
            _nested.reset(token)

    def run_sync(self, starting_agent: Any, input: Any, **kwargs: Any) -> Any:
        if _run.get() is not None and _inside.get() != COMPUTE:
            _refuse_here("Runner.run_sync")
        config = kwargs.get("run_config")
        if _run.get() is None and isinstance(config, RunConfig):
            return _Runner(config).run_sync(starting_agent, input, **_root_arguments(kwargs))
        return self.outer.run_sync(starting_agent, input, **kwargs)

    def run_streamed(self, starting_agent: Any, input: Any, **kwargs: Any) -> Any:
        if _run.get() is not None and _inside.get() != COMPUTE:
            _refuse_here("a streamed run (Runner.run_streamed)")
        if _run.get() is None and isinstance(kwargs.get("run_config"), RunConfig):
            _refuse("a streamed run (Runner.run_streamed)")
        return self.outer.run_streamed(starting_agent, input, **kwargs)


_install_lock = threading.Lock()


def _install() -> None:
    """Make the hook runner the SDK's default runner, around the one it was,
    and put the sessions of db tools on their steps' connections."""
    with _install_lock:
        current = get_default_agent_runner()
        if not isinstance(current, _HookRunner):
            set_default_agent_runner(_HookRunner(current))
        _route_sessions()
        if not sa.event.contains(sa.engine.Engine, "engine_connect", _on_connect):
            sa.event.listen(sa.engine.Engine, "engine_connect", _on_connect)


def _hook() -> _HookRunner:
    current = get_default_agent_runner()
    if not isinstance(current, _HookRunner):  # something replaced it since
        _install()
        current = get_default_agent_runner()
    assert isinstance(current, _HookRunner)
    return current
