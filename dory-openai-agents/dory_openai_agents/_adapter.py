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
    a function tool made with db_tool           → run_db_step; its SQL goes
                                                  through sql_session()
    a function tool made with compute_tool      → run_compute_step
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

A db tool is a sync function. The run loop runs on the event loop of the
caller of run, where a step call must come from, so the adapter calls the
function itself instead of leaving it to the SDK, which would move a sync
tool to another thread: on the event loop's thread in prepare and repair,
and on the attempt's thread when validate replays it in V.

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
    place of @function_tool, with the same arguments, on a sync function
    whose SQL goes through sql_session(); or give it a FunctionTool that
    @function_tool made."""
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
        if inspect.iscoroutinefunction(function):
            raise DoryError(Reason.UNSUPPORTED, f"{tool.name}: a db tool is a sync function")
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


@dataclasses.dataclass
class DoryRunResult:
    """The committed outcome of one run. A run tried again under the same
    workflow ID returns the same."""

    input: Union[str, list[Any]]
    final_output: Any  # as the last agent's output_type, where the adapter can rebuild it
    new_items: list[Any]  # the items the run added to the conversation, as input items
    last_agent: Optional[Agent[Any]]  # None when a handoff made it at run time
    last_agent_name: str
    workflow_id: str

    def to_input_list(self) -> list[Any]:
        """The input and the new items: the input of a next turn."""
        return [*ItemHelpers.input_to_new_input_list(self.input), *copy.deepcopy(self.new_items)]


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
            new_items=outcome["new_items"],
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
        clone = copy.copy(tool)
        if mark is not None:
            clone.on_invoke_tool = self._step_tool(tool, mark)
        elif getattr(tool, "_is_agent_tool", False):
            clone.on_invoke_tool = _agent_tool(tool)
        else:
            _refuse(f"{name}: a function tool that is not made with db_tool or compute_tool")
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
                        tokens = _session.set(session), _inside.set(DB)
                        try:
                            return _call_function(mark, context, a[0])
                        finally:
                            _session.reset(tokens[0])
                            _inside.reset(tokens[1])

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
    a run wrote into it does not reach the next."""
    try:
        return copy.deepcopy(context)
    except Exception as exc:
        raise DoryError(
            Reason.UNSUPPORTED, f"the context of a Dory run cannot be copied ({type(exc).__name__}: {exc})"
        ) from exc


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


# --- Runner.run inside a Dory run ------------------------------------------------------


class _HookRunner(AgentRunner):
    """The SDK's default runner while this package is in use. Inside a Dory
    run, a run the run loop starts (agent.as_tool, an agent run by a
    guardrail or a hook) is part of the same workflow: its model calls and
    tools are steps too. Anywhere else it is the runner it replaced."""

    def __init__(self, outer: AgentRunner) -> None:
        self.outer = outer

    async def run(self, starting_agent: Any, input: Any, **kwargs: Any) -> Any:
        run = _run.get()
        if run is None or not dory.in_attempt():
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
        return self.outer.run_sync(starting_agent, input, **kwargs)

    def run_streamed(self, starting_agent: Any, input: Any, **kwargs: Any) -> Any:
        if _run.get() is not None and dory.in_attempt() and _inside.get() != COMPUTE:
            dory.refuse("a streamed run (Runner.run_streamed)")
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
