"""The OpenAI Agents SDK's adapter to the Dory Runtime (Dory design §6): the
one place where the SDK's data structures meet Dory. The SDK hosts Dory
beside DBOS and LangGraph, not through them: the SDK is not changed, and
nothing of DBOS or LangGraph is used.

    one DoryRunner.run                          → DoryRuntime.run_async
        the SDK's run loop, run from the        → the workflow function; prepare
        session's items with the input,           and repair run it again
        writing nothing to the session
        workflow_id given to run, or            → workflow_id
        session + start + input
        a new UUID for every run                → execution_id
    a model call (Model.get_response)           → run_compute_step; its input is
                                                  the whole request
    a function tool made with db_tool, or       → run_db_step; its SQL goes
        named to install() as a db tool           through sql_session() or a
                                                  session of sessionmaker()
    a function tool made with compute_tool, or  → run_compute_step
        named to install() as a compute tool
    a root Runner.run of an agent named to      → DoryRunner.run
        install()
    ModelSettings.retry                         → the model call's RetryPolicy;
                                                  the SDK does not retry it
    the steps that wrote the conversation       → parents
        items a call reads
    Runner.run inside the run (agent.as_tool,   → the same workflow: its model
        an agent run by a guardrail)              calls and tools are steps too
    a function tool that is not marked, a       → refused when the run starts
        hosted tool, an MCP server, a tool
        that needs approval
    previous_response_id, conversation_id,      → refused when they are used
        a streamed run, a session of a nested
        run, sql_session() outside a db tool
    the committed outcome                       → the session's new items,
                                                  written once
    a DoryError UNKNOWN_OUTCOME                 → raised to the caller, who runs
                                                  again later with the same
                                                  session and input

So a model call is a compute step of the Dory workflow, a db tool a db step
and a compute tool a compute step. The turn loop, handoffs, guardrails,
hooks and dynamic instructions are workflow code: prepare and repair run
them again, and they may not use the database. The tool calls of one turn
run one at a time, in the order the model gave them, so every run numbers
the steps alike.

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
import contextvars
import copy
import dataclasses
import hashlib
import inspect
import json
import threading
import uuid
import warnings
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Callable, Optional, Union

import pydantic
import sqlalchemy as sa
import sqlalchemy.orm
from agents import (
    Agent,
    FunctionTool,
    Handoff,
    ItemHelpers,
    Model,
    ModelProvider,
    ModelResponse,
    ModelSettings,
    RunConfig,
    Usage,
    function_tool,
)
from agents.exceptions import ModelBehaviorError
from agents.function_schema import FuncSchema, function_schema
from agents.items import TResponseOutputItem
from agents.memory import SessionABC
from agents.retry import ModelRetryAdvice, ModelRetryNormalizedError
from agents.run import DEFAULT_MAX_TURNS, AgentRunner, get_default_agent_runner, set_default_agent_runner
from agents.run_config import ToolExecutionConfig
from agents.run_state import RunState
from agents.tool import default_tool_error_function
from agents.tool_context import ToolContext
from dory import _runtime as dory
from dory._binding import is_retryable_sqlstate, sqlstate_of
from dory._errors import ComputeStepError, DoryError, Reason, StepError
from dory._origins import plain
from dory._types import DoryStepOptions, DoryWorkflowOptions, RetryPolicy, StepKey, WorkflowStatus
from pydantic_core import to_jsonable_python

if TYPE_CHECKING:
    from dory import DoryRuntime
    from sqlalchemy.orm import Session

DB = "db"
COMPUTE = "compute"

# What a model call's contract version says (Dory §7.1): the shape of the
# request the adapter records. The model's name, the instructions, the
# conversation and the tool definitions are all in the step's input.
MODEL_CALL_VERSION = "dory-openai-agents/model-call/1"

# The session of the db tool running in this context.
_session: contextvars.ContextVar[Optional[Session]] = contextvars.ContextVar(
    "dory_openai_agents_session", default=None
)
# The kind of the step whose function is running in this context, if any.
_inside: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "dory_openai_agents_inside", default=None
)
# The sessions sessionmaker() gave the db tool running in this context.
_opened: contextvars.ContextVar[Optional[list[Any]]] = contextvars.ContextVar(
    "dory_openai_agents_opened", default=None
)


def sql_session() -> Session:
    """The SQLAlchemy session of the running db tool, which Dory controls: V,
    or a transaction outside V that is rolled back (Dory Appendix A.3)."""
    session = _session.get()
    if session is None:
        operation = "sql_session() outside a db tool of a Dory run"
        if dory.in_attempt():
            dory.refuse(operation)
        raise DoryError(Reason.UNSUPPORTED, operation)
    return session


def workflow_id() -> str:
    """The workflow ID of the Dory run in this context, the same in every
    run of the run loop."""
    return dory.current_workflow_id()


# --- the application's own sessions ----------------------------------------------


class sessionmaker:  # noqa: N801 (named as SQLAlchemy's)
    """sqlalchemy.orm.sessionmaker for an application that runs with and
    without Dory: make it once, in place of SQLAlchemy's, and write the
    tools' database code as for SQLAlchemy.

        SessionLocal = dory_openai_agents.sessionmaker(engine)

        with SessionLocal.begin() as session:      # or: with SessionLocal() as session, session.begin():
            session.execute(...)

    Outside a Dory run it is SQLAlchemy's sessionmaker. In a db tool of a
    Dory run its sessions are the step's session (sql_session()), and the
    application's transaction is a savepoint in the step: begin sets it,
    commit releases it and rollback returns to it, so a tool that catches a
    business error and returns it as its result works as it does on its
    own transaction. Only Dory commits. A conflict or timing error of the
    database goes past the application's handlers to Dory (_Conflict), which
    tries the step or the validation again as for any db step; a retry loop
    of the application has nothing to do there.

    The engine must be on the database the runtime runs (its database_url):
    in a db tool the SQL runs on Dory's connection, not the engine's. Where
    the database has no savepoints (SQL Server's memory-optimized tables),
    begin, commit and rollback do nothing, and an error in a tool fails the
    run."""

    def __init__(self, bind: Any = None, **options: Any) -> None:
        self._bind = bind
        self._plain = sa.orm.sessionmaker(bind, **options)

    def __call__(self, **options: Any) -> Any:
        own = self._in_step()
        return own if own is not None else self._plain(**options)

    def begin(self) -> Any:
        own = self._in_step()
        return _Begun(own) if own is not None else self._plain.begin()

    def _in_step(self) -> Optional[_StepSession]:
        session = _session.get()
        if session is None:
            if dory.in_attempt():
                dory.refuse("a database session outside a db tool")
            return None
        run = _run.get()
        if run is not None and not _same_database(self._bind, run.call.runtime.config.database_url):
            dory.refuse("a session on another database than the one Dory runs (database_url)")
        own = _StepSession(session)
        opened = _opened.get()
        if opened is not None:
            opened.append(own)
        return own


_LOCAL = frozenset({None, "", "localhost", "127.0.0.1", "::1"})


def _same_database(bind: Any, database_url: str) -> bool:
    url = getattr(bind, "url", None)
    if url is None:  # no engine to compare
        return True
    want = sa.make_url(database_url)
    if url.get_backend_name() != want.get_backend_name() or url.database != want.database:
        return False
    if url.host != want.host and not (url.host in _LOCAL and want.host in _LOCAL):
        return False
    return url.port == want.port or url.port is None or want.port is None


class _Conflict(BaseException):
    """A conflict or timing error of the database in a session of
    sessionmaker(), on its way to Dory. Not an Exception, so that the
    application's code, which would try its own transaction again, does not
    catch it; the db step's function raises the database's error again."""

    def __init__(self, error: BaseException) -> None:
        super().__init__(str(error))
        self.error = error


def _pass_conflict(error: Optional[BaseException]) -> None:
    if error is None or isinstance(error, _Conflict) or not isinstance(error, Exception):
        return
    code = sqlstate_of(error)
    if code is not None and is_retryable_sqlstate(code):
        raise _Conflict(error) from error


class _StepSession:
    """A session of sessionmaker() in a db tool of a Dory run: the step's
    session, with the application's transaction as a savepoint in it."""

    def __init__(self, session: Session) -> None:
        self._dory_session = session
        self._dory_savepoints = session.join_transaction_mode == "create_savepoint"
        self._dory_savepoint: Any = None

    def _dory_start(self) -> None:
        if self._dory_savepoints and self._dory_savepoint is None:
            self._dory_savepoint = self._dory_session.begin_nested()

    def _dory_end(self) -> None:
        """Undo what the application's transaction has not committed."""
        savepoint, self._dory_savepoint = self._dory_savepoint, None
        try:
            if savepoint is not None and savepoint.is_active:
                savepoint.rollback()
        except Exception:
            pass  # the transaction is lost: the step's own error says so

    def begin(self, nested: bool = False) -> Any:
        if nested:
            self._dory_start()
            return self._dory_session.begin_nested()
        self._dory_start()
        return _Transaction(self)

    def begin_nested(self) -> Any:
        return self.begin(nested=True)

    def commit(self) -> None:
        savepoint, self._dory_savepoint = self._dory_savepoint, None
        try:
            if savepoint is not None:
                savepoint.commit()
            else:
                self._dory_session.flush()
        except Exception as error:
            _pass_conflict(error)
            raise

    def rollback(self) -> None:
        self._dory_end()

    def close(self) -> None:
        self._dory_end()
        self._dory_session.close()

    def in_transaction(self) -> bool:
        return True

    def __enter__(self) -> _StepSession:
        return self

    def __exit__(self, kind: Any, error: Optional[BaseException], traceback: Any) -> None:
        self.close()
        _pass_conflict(error)

    def __getattr__(self, name: str) -> Any:
        value = getattr(self._dory_session, name)
        if not callable(value):
            return value

        def call(*args: Any, **kwargs: Any) -> Any:
            self._dory_start()
            try:
                return value(*args, **kwargs)
            except Exception as error:
                _pass_conflict(error)
                raise

        return call


class _Transaction:
    """What a session of sessionmaker() gives for begin() in a db tool."""

    def __init__(self, own: _StepSession) -> None:
        self._own = own

    def commit(self) -> None:
        self._own.commit()

    def rollback(self) -> None:
        self._own.rollback()

    def __enter__(self) -> _Transaction:
        return self

    def __exit__(self, kind: Any, error: Optional[BaseException], traceback: Any) -> None:
        if error is None:
            self._own.commit()
        else:
            self._own.rollback()
            _pass_conflict(error)


class _Begun:
    """sessionmaker().begin() in a db tool: the session, in a transaction
    that ends with the block."""

    def __init__(self, own: _StepSession) -> None:
        self._own = own

    def __enter__(self) -> _StepSession:
        self._own._dory_start()
        return self._own

    def __exit__(self, kind: Any, error: Optional[BaseException], traceback: Any) -> None:
        if error is None:
            self._own.commit()
        self._own.close()
        _pass_conflict(error)


# --- marking tools ---------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class _Mark:
    """What makes a function tool a step: its kind, and what the adapter
    needs to call its function itself."""

    kind: str
    function: Optional[Callable[..., Any]]  # the tool's Python function, when the tool has one
    schema: Optional[FuncSchema]  # how the model's arguments become the function's
    options: DoryStepOptions  # a compute tool's declared contract version
    failure: Optional[Callable[..., Any]]  # turns a step's error into the model's message; None: raise


def db_tool(func: Any = None, **options: Any) -> Any:
    """A function tool that is a db step of the Dory workflow. Use it in
    place of @function_tool, with the same arguments, on a function whose
    SQL goes through sql_session() or a session of sessionmaker(); or give
    it a FunctionTool that @function_tool made. The function may be async
    as long as it waits for nothing (see _finish)."""
    if func is None:
        return lambda f: _marked(DB, f, None, options)
    return _marked(DB, func, None, options)


def compute_tool(func: Any = None, *, version: Optional[str] = None, **options: Any) -> Any:
    """A function tool that is a compute step of the Dory workflow: it does
    not use the database, and its result depends only on its arguments. Use
    it in place of @function_tool, with the same arguments, or give it a
    FunctionTool. version declares the step's contract version (Dory §7.1);
    without one it is a digest of the function's code."""
    if func is None:
        return lambda f: _marked(COMPUTE, f, version, options)
    return _marked(COMPUTE, func, version, options)


def _marked(kind: str, target: Any, version: Optional[str], options: dict[str, Any]) -> FunctionTool:
    if isinstance(target, FunctionTool):
        if options:
            raise TypeError("function_tool arguments together with a FunctionTool")
        if getattr(target, "_is_agent_tool", False):
            raise DoryError(
                Reason.UNSUPPORTED,
                f"{target.name}: an agent tool is not marked; its agent's model calls and tools are steps",
            )
        tool = copy.copy(target)  # the caller's tool stays unmarked
        function = _wrapped(target)
        if getattr(target, "_use_default_failure_error_function", True):
            failure: Any = default_tool_error_function
        else:
            failure = getattr(target, "_failure_error_function", None)
    elif callable(target):
        tool = function_tool(target, **options)
        function = target
        failure = options.get("failure_error_function", default_tool_error_function)
    else:
        raise TypeError(f"{kind}_tool takes a function or a FunctionTool, not {type(target).__name__}")
    if kind == DB:
        if function is None:
            raise DoryError(
                Reason.UNSUPPORTED, f"{tool.name}: a db tool is made from a Python function"
            )
    schema = None
    if function is not None:
        schema = function_schema(function, strict_json_schema=tool.strict_json_schema)
    step_options: DoryStepOptions = {}
    if version is not None:
        step_options["version"] = str(version)
    tool._dory = _Mark(kind, function, schema, step_options, failure)  # type: ignore[attr-defined]
    return tool


def _wrapped(tool: FunctionTool) -> Optional[Callable[..., Any]]:
    """The Python function @function_tool was given, if the tool has one."""
    try:
        function = tool.__wrapped__  # type: ignore[attr-defined]
    except AttributeError:
        return None
    return function if callable(function) else None


# --- the result of a run ---------------------------------------------------------


_ITEM_TYPES = {
    "message": "message_output_item",
    "function_call": "tool_call_item",
    "function_call_output": "tool_call_output_item",
    "reasoning": "reasoning_item",
}


class RunItemData(dict):  # type: ignore[type-arg]
    """An item a run added to the conversation: the input item (a dict),
    which also answers what code written for the SDK's run items asks:
    to_input_item(), raw_item and type."""

    def to_input_item(self) -> dict[str, Any]:
        return copy.deepcopy(dict(self))

    @property
    def raw_item(self) -> dict[str, Any]:
        return self

    @property
    def type(self) -> str:
        kind = self.get("type") or ("message" if "role" in self else "")
        return _ITEM_TYPES.get(kind, kind)


@dataclasses.dataclass
class DoryRunResult:
    """The committed outcome of one run, read like the SDK's RunResult
    (final_output, new_items, last_agent, to_input_list). A run tried again
    under the same workflow ID returns the same."""

    input: Union[str, list[Any]]
    final_output: Any  # as the last agent's output_type, where the adapter can rebuild it
    new_items: list[Any]  # the items the run added to the conversation, as input items (RunItemData)
    last_agent: Optional[Agent[Any]]  # None when a handoff made it at run time
    last_agent_name: str
    workflow_id: str

    def to_input_list(self) -> list[Any]:
        """The input and the new items: the input of a next turn."""
        return [
            *ItemHelpers.input_to_new_input_list(self.input),
            *(copy.deepcopy(dict(item)) for item in self.new_items),
        ]

    def final_output_as(self, cls: type[Any], raise_if_incorrect_type: bool = False) -> Any:
        """final_output, as the SDK's RunResult gives it."""
        if raise_if_incorrect_type and not isinstance(self.final_output, cls):
            raise TypeError(f"Final output is not of type {cls.__name__}")
        return self.final_output


# --- one run: one Dory workflow ----------------------------------------------------


class DoryRunner:
    """Runs an agent so that each run commits once, as one Dory workflow, or
    not at all. run and run_sync take what the SDK's Runner.run takes, but
    for a conversation kept on the server and a paused run."""

    def __init__(
        self,
        runtime: DoryRuntime,
        *,
        name: Optional[str] = None,
        business_errors: Sequence[type[BaseException]] = (),
    ) -> None:
        self.runtime = runtime
        self.name = name
        self.options: DoryWorkflowOptions = {}
        if business_errors:
            self.options["business_errors"] = tuple(business_errors)
        self._config = RunConfig()  # for runs without a run_config: one model provider for all
        _install()

    async def run(
        self,
        starting_agent: Agent[Any],
        input: Union[str, list[Any]],
        *,
        context: Any = None,
        max_turns: Optional[int] = DEFAULT_MAX_TURNS,
        hooks: Any = None,
        run_config: Optional[RunConfig] = None,
        session: Any = None,
        error_handlers: Any = None,
        workflow_id: Optional[str] = None,
    ) -> DoryRunResult:
        """Run the agent as one Dory workflow and return its committed
        outcome. Raises DoryError when the workflow fails; with
        UNKNOWN_OUTCOME, run again later with the same session and input to
        learn the outcome."""
        if not isinstance(starting_agent, Agent):
            raise TypeError("a Dory run starts from an Agent")
        if not isinstance(input, (str, list)):
            raise DoryError(Reason.UNSUPPORTED, "a Dory run from a paused run (RunState)")
        call = _Call(self, run_config if run_config is not None else self._config)
        call.prepare(starting_agent, call.config)  # what a Dory run refuses, before anything runs
        base: list[Any] = []
        if session is not None:
            base = list(await session.get_items())
        wid = self._workflow_id(workflow_id, session, base, input)
        runs = {"context": context, "max_turns": max_turns, "hooks": hooks}
        if error_handlers is not None:
            runs["error_handlers"] = error_handlers

        async def run(run_input: Any) -> dict[str, Any]:
            return await call.run(starting_agent, run_input, session, base, runs)

        name = self.name or starting_agent.name
        outcome = await self.runtime.run_async(
            wid, uuid.uuid4().hex, name, run, (input,), {}, self.options
        )
        outcome = plain(outcome)
        if session is not None:
            await _write(session, outcome["start"], outcome["session_items"])
        last = call.named(outcome["agent"])
        return DoryRunResult(
            input=input,
            final_output=_output(last, outcome["output"]),
            new_items=[RunItemData(item) for item in outcome["new_items"]],
            last_agent=last,
            last_agent_name=outcome["agent"],
            workflow_id=wid,
        )

    def run_sync(self, starting_agent: Agent[Any], input: Union[str, list[Any]], **kwargs: Any) -> DoryRunResult:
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
        return loop.run_until_complete(self.run(starting_agent, input, **kwargs))

    def cancel(self, workflow_id: str) -> WorkflowStatus:
        """Mark a running (PENDING) Dory workflow CANCELLED, so that no run
        can commit it, and return its status. A finished workflow stays as it
        is. The SDK keeps no status of its own, so a workflow that has not
        started yet is not affected."""
        return self.runtime.cancel(workflow_id)

    def _workflow_id(self, given: Optional[str], session: Any, base: list[Any], input: Any) -> str:
        """The same for a run tried again (after a crash, a lost reply or
        UNKNOWN_OUTCOME) as long as the session has not moved on: until the
        committed outcome is written to it."""
        if given:
            return str(given)
        if session is not None:
            digest = self.runtime.input_digest((input,), {})[:16]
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


def _output(agent: Optional[Agent[Any]], data: Any) -> Any:
    """The committed final output as the agent's output_type, if it has one
    the adapter can rebuild; else the JSON value that was recorded."""
    output_type = getattr(agent, "output_type", None)
    if data is None or output_type is None or output_type is str or not isinstance(output_type, type):
        return data
    try:
        return pydantic.TypeAdapter(output_type).validate_python(data)
    except pydantic.ValidationError:
        return data


class _Call:
    """One DoryRunner.run: the agents as they are run, with their models and
    tools wrapped, made once for all runs of the run loop."""

    def __init__(self, runner: DoryRunner, config: RunConfig) -> None:
        self.runtime = runner.runtime
        self.default_config = runner._config
        self.config = config
        # (the agent, its run_config) → what the SDK runs in their place. The
        # originals are kept, so that their ids stay theirs.
        self._prepared: dict[tuple[int, int], tuple[Agent[Any], RunConfig, Agent[Any], RunConfig]] = {}
        self._names: dict[str, Agent[Any]] = {}

    async def run(
        self,
        agent: Agent[Any],
        run_input: Any,
        session: Any,
        base: list[Any],
        runs: dict[str, Any],
    ) -> dict[str, Any]:
        """One run of the workflow function: the SDK's run loop from the
        session's items, on a copy of the session that nothing else sees."""
        private = _SessionCopy(session, base) if session is not None else None
        clone, config = self.prepare(agent, self.config)
        kwargs = {**runs, "context": _fresh(runs["context"]), "run_config": config, "session": private}
        token = _run.set(_Run(self))
        try:
            result = await AgentRunner.run(_hook(), clone, run_input, **kwargs)
        finally:
            _run.reset(token)
        return {
            "output": _jsonable(result.final_output),
            "agent": result.last_agent.name,
            "new_items": _jsonable([item.to_input_item() for item in result.new_items]),
            "session_items": _jsonable(private.added()) if private is not None else [],
            "start": len(base),
        }

    def named(self, name: str) -> Optional[Agent[Any]]:
        """The caller's agent of this name, among those the run could reach."""
        return self._names.get(name)

    # --- agents as the SDK runs them ----------------------------------------------

    def prepare(self, agent: Agent[Any], run_config: Optional[RunConfig]) -> tuple[Agent[Any], RunConfig]:
        """The agent and run_config the SDK runs in place of these: every
        model call and marked tool of the agent, and of the agents it hands
        off to, goes to Dory."""
        given = run_config if run_config is not None else self.default_config
        key = (id(agent), id(given))
        known = self._prepared.get(key)
        if known is not None:
            return known[2], known[3]
        existing = given.tool_execution or ToolExecutionConfig()
        config = dataclasses.replace(
            given,
            # The SDK chooses each agent's model and settings as it does
            # without Dory; whichever model it takes is wrapped.
            model=DoryModel(given.model) if isinstance(given.model, Model) else given.model,
            model_provider=_Provider(given.model_provider),
            # One tool call at a time, in the model's order: every run
            # numbers the steps alike.
            tool_execution=dataclasses.replace(existing, max_function_tool_concurrency=1),
        )
        clone = self._agent(agent, given, {})
        self._prepared[key] = (agent, given, clone, config)
        return clone, config

    def _agent(self, agent: Agent[Any], given: RunConfig, done: dict[int, Agent[Any]]) -> Agent[Any]:
        known = done.get(id(agent))
        if known is not None:
            return known
        if not isinstance(agent, Agent):
            _refuse(f"{type(agent).__name__}: not an Agent")
        if agent.mcp_servers:
            _refuse(f"{agent.name}: an MCP server (its tools act outside the database)")
        clone = copy.copy(agent)
        done[id(agent)] = clone  # before the handoffs: agents may hand off to each other
        self._names.setdefault(agent.name, agent)
        if isinstance(agent.model, Model):
            clone.model = DoryModel(agent.model)
        clone.tools = [self._tool(agent, tool) for tool in agent.tools]
        clone.handoffs = [self._handoff(item, given, done) for item in agent.handoffs]
        tools = {id(tool) for tool in clone.tools}
        all_tools = clone.get_all_tools

        async def get_all_tools(run_context: Any) -> list[Any]:
            found = await all_tools(run_context)
            for tool in found:
                if id(tool) not in tools:
                    dory.refuse(f"{agent.name}: a tool the agent got at run time ({_tool_name(tool)})")
            return found

        clone.get_all_tools = get_all_tools  # type: ignore[method-assign]
        return clone

    def _handoff(self, item: Any, given: RunConfig, done: dict[int, Agent[Any]]) -> Any:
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
        name = f"{agent.name}: {_tool_name(tool)}"
        if not isinstance(tool, FunctionTool):
            _refuse(f"{name}: a {type(tool).__name__} (only function tools are steps)")
        if tool.needs_approval is not False:
            _refuse(f"{name}: a tool that needs approval")
        mark: Optional[_Mark] = getattr(tool, "_dory", None)
        if mark is None:
            mark = _registered(tool)
        clone = copy.copy(tool)
        if mark is not None:
            clone.on_invoke_tool = self._step_tool(tool, mark)
        elif getattr(tool, "_is_agent_tool", False):
            clone.on_invoke_tool = _agent_tool(tool)
        else:
            # Dory cannot tell a tool whose effects are all in the database
            # from one that acts elsewhere, and it runs a tool more than once.
            _refuse(
                f"{name}: a function tool that is not made with db_tool or compute_tool"
                " and not named to install() as a db tool or a compute tool"
            )
        return clone

    def _step_tool(self, tool: FunctionTool, mark: _Mark) -> Callable[..., Any]:
        """The tool's invoker: one db step or compute step per call."""
        name, original = tool.name, tool.on_invoke_tool
        database_url = self.runtime.config.database_url

        async def on_invoke_tool(context: ToolContext[Any], arguments_json: str) -> Any:
            run = _run.get()
            if run is None or not dory.in_attempt():
                return await original(context, arguments_json)
            try:
                arguments = json.loads(arguments_json) if arguments_json else {}
                if not isinstance(arguments, dict):
                    raise ValueError("the arguments are not a JSON object")
                if mark.schema is not None:
                    _call_arguments(mark.schema, arguments)
            except (ValueError, pydantic.ValidationError) as exc:
                invalid = ModelBehaviorError(f"Invalid JSON input for tool {name}: {exc}")
                return await _failed(mark, context, invalid)
            parents = run.writers_of_call(context.tool_call_id)
            try:
                if mark.kind == DB:

                    def invoke(session: Session, a: tuple[Any, ...], kw: dict[str, Any]) -> Any:
                        opened: list[_StepSession] = []
                        tokens = _session.set(session), _inside.set(DB), _opened.set(opened)
                        try:
                            value = _call_function(mark, context, a[0])
                            if inspect.iscoroutine(value):
                                value = _finish(name, value)
                            return value
                        except _Conflict as conflict:
                            # The application's code could not catch it; Dory gets
                            # the database's error as from any db step.
                            raise conflict.error from None
                        finally:
                            for own in opened:  # what the tool did not commit is undone
                                own._dory_end()
                            _session.reset(tokens[0])
                            _inside.reset(tokens[1])
                            _opened.reset(tokens[2])

                    result = dory.run_db_step(name, invoke, (arguments,), {}, database_url, parents)
                else:

                    async def step(a: dict[str, Any]) -> Any:
                        token = _inside.set(COMPUTE)
                        try:
                            if mark.function is None:
                                return await original(context, arguments_json)
                            if inspect.iscoroutinefunction(mark.function):
                                return await _call_function(mark, context, a)
                            return await asyncio.to_thread(_call_function, mark, context, a)
                        finally:
                            _inside.reset(token)

                    # The contract version digests the tool's own code.
                    step.__wrapped__ = mark.function or original  # type: ignore[attr-defined]
                    result = await dory.run_compute_step(
                        name, mark.options, step, (arguments,), {}, RetryPolicy(), parents
                    )
            except (StepError, ComputeStepError) as exc:
                return await _failed(mark, context, exc)
            run.wrote_output(context.tool_call_id, dory.sources_of(result))
            return plain(result)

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
    """A model inside a Dory run: each response is a compute step, named
    after the model. Outside a Dory run it is the model it wraps."""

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
        if run is None or not dory.in_attempt() or _inside.get() is not None:
            return await self.inner.get_response(
                system_instructions, input, model_settings, tools, output_schema, handoffs, tracing, **kwargs
            )
        if kwargs.get("previous_response_id") is not None or kwargs.get("conversation_id") is not None:
            # The model would read what the server kept: not in the step's input.
            dory.refuse("a conversation kept on the server (previous_response_id, conversation_id)")
        request = _request(
            self.inner, system_instructions, input, model_settings, tools, output_schema, handoffs,
            kwargs.get("prompt"),
        )

        async def call(_: dict[str, Any]) -> dict[str, Any]:
            token = _inside.set(COMPUTE)
            try:
                response = await self.inner.get_response(
                    system_instructions, input, model_settings, tools, output_schema, handoffs, tracing,
                    **kwargs,
                )
            finally:
                _inside.reset(token)
            return _response_data(response)

        data = await dory.run_compute_step(
            self.step_name, {"version": MODEL_CALL_VERSION}, call, (request,), {},
            _retry(model_settings.retry), run.readers(input),
        )
        steps = dory.sources_of(data)
        data = plain(data)
        run.wrote_response(data["output"], steps)
        return _response(data)

    def stream_response(self, *args: Any, **kwargs: Any) -> Any:
        if _run.get() is not None and dory.in_attempt() and _inside.get() is None:
            dory.refuse("a streamed model response")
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
            "tools": [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.params_json_schema,
                    "strict": tool.strict_json_schema,
                }
                for tool in tools
            ],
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


def _response(data: dict[str, Any]) -> ModelResponse:
    """The model's response again, from a compute step's result."""
    global _output_item, _usage
    if _output_item is None:
        _output_item = pydantic.TypeAdapter(TResponseOutputItem)
        _usage = pydantic.TypeAdapter(Usage)
    assert _usage is not None
    return ModelResponse(
        output=[_output_item.validate_python(item) for item in data["output"]],
        usage=_usage.validate_python(data["usage"]),
        response_id=data["response_id"],
    )


# --- lineage: which step wrote each item of the conversation -------------------------


class _Run:
    """One run of the run loop: the steps that wrote each conversation item."""

    def __init__(self, call: _Call) -> None:
        self.call = call
        self._writers: dict[str, set[StepKey]] = {}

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
            dory.refuse("a run that removes earlier items of its session")
        return self._items.pop()

    async def clear_session(self) -> None:
        dory.refuse("a run that clears its session")

    def added(self) -> list[Any]:
        return self._items[self._base :]


# --- Dory for the agents of an application, set once ------------------------------------


_registry_lock = threading.Lock()
# What install() named: the agents whose runs are Dory workflows, by
# identity or by name, each with its runner; and the tools' kinds.
_agents: list[tuple[Any, DoryRunner]] = []
_tools: dict[int, tuple[FunctionTool, _Mark]] = {}


def install(
    runtime: DoryRuntime,
    *,
    agents: Sequence[Any],
    db_tools: Sequence[FunctionTool] = (),
    compute_tools: Sequence[FunctionTool] = (),
    name: Optional[str] = None,
    business_errors: Sequence[type[BaseException]] = (),
) -> DoryRunner:
    """Run these agents as Dory workflows, wherever the application runs
    them with the SDK's Runner: call it once at startup, and the
    application's code is the SDK's (Agent, @function_tool, Runner.run and
    Runner.run_sync).

        agents          Agent objects, or names for agents made later; a
                        root Runner.run of one of them is a DoryRunner.run
                        and returns a DoryRunResult. Other agents run as
                        the SDK runs them.
        db_tools        the function tools whose effects are all in the
                        database, through sql_session() or a session of
                        sessionmaker(): db steps
        compute_tools   the function tools that use no database and whose
                        result depends only on their arguments: compute
                        steps

    A tool of such an agent that is neither named here nor made with
    db_tool or compute_tool is refused when the run starts, as is what a
    Dory run cannot do (a streamed run, a conversation kept on the server):
    an agent named here is never run without Dory. Returns the runner of
    these agents (its cancel)."""
    runner = DoryRunner(runtime, name=name, business_errors=business_errors)
    named = list(agents)
    for agent in named:
        if not isinstance(agent, (Agent, str)):
            raise TypeError(f"install(agents=...) takes Agent objects and names, not {type(agent).__name__}")
    marks: list[tuple[FunctionTool, _Mark]] = []
    for kind, tools in ((DB, db_tools), (COMPUTE, compute_tools)):
        for tool in tools:
            if not isinstance(tool, FunctionTool):
                raise TypeError(
                    f"install({kind}_tools=...) takes the tools @function_tool made, not {type(tool).__name__}"
                )
            marks.append((tool, _marked(kind, tool, None, {})._dory))  # type: ignore[attr-defined]
    with _registry_lock:
        _agents.extend((agent, runner) for agent in named)
        for tool, mark in marks:
            _tools[id(tool)] = (tool, mark)
    return runner


def uninstall() -> None:
    """Forget what install() named: every agent runs as the SDK runs it."""
    with _registry_lock:
        _agents.clear()
        _tools.clear()


def _registered(tool: Any) -> Optional[_Mark]:
    found = _tools.get(id(tool))
    return found[1] if found is not None and found[0] is tool else None


def _runner_of(agent: Any) -> Optional[DoryRunner]:
    """The runner of an agent install() named, by identity or by name."""
    for named, runner in _agents:
        if named is agent or (isinstance(named, str) and named == getattr(agent, "name", None)):
            return runner
    return None


_RUN_ARGUMENTS = frozenset({"context", "max_turns", "hooks", "run_config", "session", "error_handlers"})


def _root_arguments(kwargs: dict[str, Any]) -> dict[str, Any]:
    """Runner.run's arguments for DoryRunner.run; what a Dory run cannot
    take is refused, not left out."""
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
    """The SDK's default runner while this package is in use. Inside a Dory
    run, a run the run loop starts (agent.as_tool, an agent run by a
    guardrail or a hook) is part of the same workflow: its model calls and
    tools are steps too. Outside one, a run of an agent install() named is
    a Dory run. Anywhere else it is the runner it replaced."""

    def __init__(self, outer: AgentRunner) -> None:
        self.outer = outer

    async def run(self, starting_agent: Any, input: Any, **kwargs: Any) -> Any:
        run = _run.get()
        if run is None or not dory.in_attempt():
            runner = _runner_of(starting_agent)
            if runner is not None:
                return await runner.run(starting_agent, input, **_root_arguments(kwargs))
            return await self.outer.run(starting_agent, input, **kwargs)
        inside = _inside.get()
        if inside == COMPUTE:  # part of that compute step, like the rest of its function
            return await self.outer.run(starting_agent, input, **kwargs)
        if inside == DB:
            dory.refuse("an agent run inside a db tool")
        if isinstance(input, RunState):
            dory.refuse("a paused run (RunState)")
        if kwargs.get("previous_response_id") is not None or kwargs.get("conversation_id") is not None:
            dory.refuse("a conversation kept on the server (previous_response_id, conversation_id)")
        if kwargs.get("auto_previous_response_id"):
            dory.refuse("a conversation kept on the server (auto_previous_response_id)")
        if kwargs.get("session") is not None:
            dory.refuse("a session of a run inside the run (its writes would not commit with the workflow)")
        try:
            agent, config = run.call.prepare(starting_agent, kwargs.get("run_config"))
        except DoryError as exc:
            dory.refuse(exc.message)
        scope = _scope.get()
        if scope is not None:
            run.wrote_input(input, scope.readers)
        return await AgentRunner.run(self, agent, input, **{**kwargs, "run_config": config})

    def run_sync(self, starting_agent: Any, input: Any, **kwargs: Any) -> Any:
        if _run.get() is not None and dory.in_attempt():
            dory.refuse("Runner.run_sync")
        runner = _runner_of(starting_agent)
        if runner is not None:
            return runner.run_sync(starting_agent, input, **_root_arguments(kwargs))
        return self.outer.run_sync(starting_agent, input, **kwargs)

    def run_streamed(self, starting_agent: Any, input: Any, **kwargs: Any) -> Any:
        if _run.get() is not None and dory.in_attempt() and _inside.get() != COMPUTE:
            dory.refuse("a streamed run (Runner.run_streamed)")
        if _run.get() is None and _runner_of(starting_agent) is not None:
            _refuse("a streamed run (Runner.run_streamed)")
        return self.outer.run_streamed(starting_agent, input, **kwargs)


_install_lock = threading.Lock()


def _install() -> None:
    """Make the hook runner the SDK's default runner, around the one it was."""
    with _install_lock:
        current = get_default_agent_runner()
        if not isinstance(current, _HookRunner):
            set_default_agent_runner(_HookRunner(current))


def _hook() -> _HookRunner:
    current = get_default_agent_runner()
    if not isinstance(current, _HookRunner):  # something replaced it since
        _install()
        current = get_default_agent_runner()
    assert isinstance(current, _HookRunner)
    return current
