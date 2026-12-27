"""The OpenAI Agents SDK's adapter to Dory: the one place where the SDK's
data structures meet the core. It contains no protocol logic, and the SDK is
not changed.

It integrates the SDK in the three steps of the paper's Section 6.2, one for
each operation of the core:

    (1) the run loop      DoryRunner.run     Runner.run on a copy of the agent
                                             and a RunConfig  → Dory.run
    (2) model calls       DoryModel          Model.get_response with the whole
                                             request          → reason_call
    (3) database tools    wrap_db_tool       on_invoke_tool of a tool marked
                                             @db_step         → data_call

The SDK reaches every tool of a run through the agent and every model through
the RunConfig, whose model provider returns it. The adapter puts its wrappers
in these two objects: the agent's copy has the wrapped tools, and the provider
is a DoryProvider. The application's own objects stay untouched, and so does
the SDK's own Runner.

    engine = create_engine(DB_URL)

    @function_tool
    @db_step                                 # a tool that uses the database
    def read_order(order_id: str) -> dict:
        with Session(engine) as session: ...

    runner = DoryRunner(engine)              # once, for the business database
    result = await runner.run(agent, input)  # in place of Runner.run

One run is one Dory workflow, from its start to its final output: it commits
once, like one database transaction, or not at all.

    a function tool marked @db_step             → a Data call; the sessions its
                                                  function opens run in the
                                                  transaction the core chose
        predicate=, bind=                       → the call's result is reduced
                                                  inside the call
                                                  (toolspec.reduction)
    any other function tool (the                → a Reason call around the SDK's
        application's, an MCP server's, an        own invoker: validation takes
        agent run as a tool)                      its recorded result
    a tool the model's side runs (web search,   → part of the model call
        file search, code interpreter, ...)
    a guardrail (of an agent, the RunConfig     → a Reason call around the whole
        or a tool), the tools an MCP server       of it
        lists
    ModelSettings.retry                         → the model call is tried again
                                                  inside its Reason call
    workflow_id=, or session + start + input    → the workflow ID: Once writes a
                                                  completion record in the
                                                  committing transaction
                                                  (Section 3.5). A run with
                                                  neither has no ID, and Dory
                                                  writes nothing for it
    step=                                       → a durable framework's step
                                                  (Section 3.5): every Data call
                                                  and Reason call outside V goes
                                                  through it
    the run's result                            → the SDK's RunResult of the
                                                  execution that committed; the
                                                  session's new items, written
                                                  once, after the commit
    an exception the run loop raises in V       → raised to the caller, as from
        (MaxTurnsExceeded, a guardrail's          Runner.run; nothing committed
        tripwire)
    a DoryError UNKNOWN_OUTCOME                 → raised to the caller, who runs
                                                  again later with the same
                                                  workflow ID, or session and
                                                  input

Safe re-execution. The core executes the run loop again in every repair, and in
V, the committing transaction, when a db tool returned something else there: the
loop is glue code between the calls, which V skips otherwise. The adapter keeps it deterministic between
calls (A1) and free of effects outside the database: the tool calls of a turn
run one at a time, in the order the model gave them; every execution starts
from the same framework state, with a copy of its own of the session and of
the context; and in V no model, guardrail, tool outside the database or MCP
server is called, tracing is off, and the models' clean-up is left out. What
would break this is refused: a streamed model response, a conversation the
server keeps (previous_response_id, conversation_id), a tool that needs
approval, a tool the SDK runs here that is not a function (a computer, a
shell), a database session outside a db tool.

Hooks and dynamic instructions are workflow code: they run in every execution,
in V too, and may call neither a service nor the database. A tool that is not
a db tool is not part of the transaction: it has acted before the commit, and
acts again when a repair executes its call. A run that such a tool or a
guardrail starts itself is part of that one Reason call and may not use a db
tool.

A Data call is one synchronous call on the thread that runs the run loop, so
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
import inspect
import json
import uuid
import warnings
import weakref
from collections.abc import Iterable, Mapping
from typing import Any, Callable, Optional, TypeVar, Union, overload

import dory as dory_package
import pydantic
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
    WebSearchTool,
    trace,
)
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
)
from agents.result import RunResult
from agents.retry import ModelRetryAdvice, ModelRetryNormalizedError
from agents.run_config import ToolExecutionConfig
from agents.tool import default_tool_error_function
from agents.tool_context import ToolContext
from dory import (
    DataCallError,
    Dory,
    DoryError,
    Once,
    Reason,
    ReasonCallError,
    RetryPolicy,
    Step,
    bound,
    current,
    guarded,
    refuse,
    retrying,
    variables,
)

from toolspec.reduction import Reduction, accepting_variables, filled, filled_item, variables_of

from ._sdk import SessionCopy, jsonable, output_items, request_of, response_data, response_of, retry_of, sdk_config

DB = "db"  # inside a Data call: a db tool
REASON = "reason"  # inside a Reason call: a model, a guardrail, any other tool
# The tools the model's side runs: they are part of a model call.
_HOSTED = (WebSearchTool, FileSearchTool, CodeInterpreterTool, ImageGenerationTool, HostedMCPTool)

# The kind of the call whose function is running in this context, if any.
_inside: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "dory_openai_agents_inside", default=None
)


# --- the tools' marks ---------------------------------------------------------------

_MARK = "__dory_db_step__"
_F = TypeVar("_F")


@overload
def db_step(function: _F, /) -> _F: ...
@overload
def db_step(
    *, predicate: Optional[Mapping[str, str]] = None, bind: Optional[Iterable[str]] = None
) -> Callable[[_F], _F]: ...
def db_step(function: Any = None, /, *, predicate: Any = None, bind: Any = None) -> Any:
    """Mark a tool that uses the business database. It goes under
    @function_tool, on the tool's own function:

        @function_tool
        @db_step
        def read_order(order_id: str) -> dict: ...

    In a run of a DoryRunner each call of such a tool is a Data call: the
    SQLAlchemy sessions its function opens run in the transaction the core
    chose, where the function's own commit and rollback only end a savepoint.

    Two optional parameters reduce what every call of the tool returns to the
    model (toolspec.reduction):

        predicate   {"seats_for_2": "seats >= 2"}: the outcome of the
                    condition stands in place of the field it tests
        bind        ["order_id"]: a variable, $order_id, stands in place of the
                    field, and the value is put in wherever the model writes
                    the variable, in a later db tool's arguments or the reply

    The mark changes nothing in the function: run by the SDK's own Runner, the
    tool is what it is without the mark."""
    reduction = Reduction(predicate, bind)

    def mark(function: Any) -> Any:
        target = _wrapped(function) if isinstance(function, FunctionTool) else function
        if not callable(target):
            raise TypeError("@db_step marks a tool's Python function: put it under @function_tool")
        try:
            setattr(target, _MARK, reduction)
        except (AttributeError, TypeError):
            raise TypeError(
                f"@db_step cannot mark {target!r}: put it on the tool's own function, under @function_tool"
            ) from None
        return function

    return mark if function is None else mark(function)


@dataclasses.dataclass(frozen=True)
class _Mark:
    """What the adapter needs to call a db tool's function itself."""

    function: Callable[..., Any]  # the tool's Python function
    schema: FuncSchema  # how the model's arguments become the function's
    failure: Optional[Callable[..., Any]]  # turns a call's error into the model's message; None: raise
    reduction: Reduction


# The schemas of the marked functions, made once for each.
_schemas: weakref.WeakKeyDictionary[Any, dict[bool, FuncSchema]] = weakref.WeakKeyDictionary()


def _mark(tool: FunctionTool) -> Optional[_Mark]:
    """The db tool a tool of @function_tool is, when its function is marked
    @db_step; None for any other tool. The tool itself stays as it is."""
    function = _wrapped(tool)
    reduction = getattr(function, _MARK, None)
    if function is None or reduction is None:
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
    return _Mark(function, schema, failure, reduction)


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
    """What one run of the run loop returns: its outcome (_outcome), the
    SDK's result, and the variables the model was shown."""

    def __init__(self, result: RunResult, outcome: dict[str, Any], shown: set[str]) -> None:
        super().__init__(outcome)
        self.result = result
        self.shown = shown


def _outcome(result: RunResult, added: list[Any], start: int) -> dict[str, Any]:
    """What a run of the run loop ended with, as the workflow's outcome
    (JSON values): the final output, the new items, the last agent's name,
    and what the run added to its session, from where in the session."""
    return {
        "final_output": jsonable(result.final_output),
        "last_agent": result.last_agent.name,
        "new_items": [_item_data(item) for item in result.new_items],
        "session_items": jsonable(added),
        "start": start,
    }


def _item_data(item: Any) -> dict[str, Any]:
    """A run item of the outcome: its kind, its agent's name and its raw item."""
    raw = item.raw_item
    if isinstance(raw, pydantic.BaseModel):
        raw = raw.model_dump(exclude_unset=True, mode="json")
    data = {"type": item.type, "agent": item.agent.name, "item": jsonable(raw)}
    if isinstance(item, ToolCallOutputItem):
        data["output"] = jsonable(item.output)
    if isinstance(item, HandoffOutputItem):
        data["source"], data["target"] = item.source_agent.name, item.target_agent.name
    return data


def _with_values(outcome: _Outcome, values: Mapping[str, Any]) -> tuple[RunResult, dict[str, Any]]:
    """The run's result, and its outcome, with the variables in them replaced
    by V's values: in the final output, and in the new items, which a later run
    reads. Copies: the next V may get the same outcome."""
    result = copy.copy(outcome.result)
    result.new_items = [_filled_run_item(item, values) for item in result.new_items]
    if isinstance(result.final_output, str):
        result.final_output = str(filled(result.final_output, values))
    else:
        plain = jsonable(result.final_output)
        output = filled(plain, values)
        if output != plain:
            result.final_output = _final_output(result.last_agent, output)
    return result, {
        **outcome,
        "final_output": jsonable(result.final_output),
        "new_items": [_item_data(item) for item in result.new_items],
        "session_items": [filled_item(item, values) for item in outcome["session_items"]],
    }


def _filled_run_item(item: Any, values: Mapping[str, Any]) -> Any:
    raw = item.raw_item
    data = raw.model_dump(exclude_unset=True, mode="json") if isinstance(raw, pydantic.BaseModel) else raw
    new = filled_item(data, values)
    if new == data:
        return item
    clone = copy.copy(item)
    clone.raw_item = type(raw).model_validate(new) if isinstance(raw, pydantic.BaseModel) else new
    if isinstance(item, ToolCallOutputItem):
        clone.output = filled(item.output, values)
    return clone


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
        typed = output_items().validate_python(raw)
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
                        connections of its own, and records there which
                        workflow IDs have completed (dory_meta.completion,
                        made at the first run that has an ID)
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
        self.dory = Dory(engine, **settings)
        self._once = Once(self.dory, tenant_id)
        self._retry = RetryPolicy.of(compute_retry)
        _runners.add(self)

    async def run(
        self,
        starting_agent: Agent[Any],
        input: Union[str, list[Any]],
        *,
        workflow_id: Optional[str] = None,
        step: Optional[Step] = None,
        **kwargs: Any,
    ) -> RunResult:
        """Run the agent as one Dory workflow, and return the SDK's
        RunResult. It takes what the SDK's Runner.run takes (context,
        max_turns, hooks, run_config, session, error_handlers), but for a
        conversation kept on the server and a paused run, and:

        workflow_id   the workflow's ID (the application's own request ID,
                      say). Once a run with an ID has committed, a run with the
                      same ID writes nothing again and returns what was
                      committed. Without one the ID comes from the session, its
                      length and the input. A run with neither has no ID: it
                      cannot be cancelled or asked for again
        step          a durable framework's step (dory.Step), for a run that
                      goes on after a crash: step(call, execute) returns what
                      it recorded for the call, or calls execute and records
                      what that returns. It needs an ID, so that a run that
                      had committed does not commit again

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
        call = _Call(self.dory, runs.pop("run_config", None), self._retry)
        call.prepare(starting_agent)  # what such a run refuses, before anything runs
        base: list[Any] = []
        if session is not None:
            base = list(await session.get_items())
        wid = str(workflow_id) if workflow_id else None
        if wid is None and session is not None:
            # The same for a run tried again (after a crash, a lost reply or
            # UNKNOWN_OUTCOME) as long as the session has not moved on:
            # until the committed outcome is written to it.
            wid = f"{session.session_id}/{len(base)}/{self._once.digest((input,), {})[:16]}"
        if wid is None and step is not None:
            _refuse("a step without a workflow_id or a session")

        async def one_run(run_input: Any) -> dict[str, Any]:
            # The workflow function: the SDK's run loop from its start to
            # the final output.
            return await call.run(run_input, session, base, runs)

        if wid is None:
            # Nothing of the run is kept. The log needs a name for it.
            outcome = await self.dory.execute(one_run, (input,), finish=call.finish, name=uuid.uuid4().hex)
        else:
            outcome = await self._once.run(
                wid, one_run, (input,), finish=call.finish, step=call.through(step),
                name=call.name or starting_agent.name,
            )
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
        step: Optional[Step] = None,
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
        return loop.run_until_complete(self.run(starting_agent, input, workflow_id=workflow_id, step=step, **kwargs))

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
    if jsonable(present) == items:
        return
    await session.add_items(copy.deepcopy(items))


class _Call:
    """One run of a DoryRunner: the agents as the SDK runs them, copies with
    their models and tools wrapped, made once for all runs of the run loop."""

    def __init__(self, dory: Dory, config: Any, retry: Optional[RetryPolicy]) -> None:
        self.dory = dory
        self.retry = retry
        given = sdk_config(config)
        named = given.workflow_name != _WORKFLOW_NAME
        self.name: Optional[str] = given.workflow_name if named else None
        existing = given.tool_execution or ToolExecutionConfig()
        # What the Reason calls answered whose answers are not JSON values (a
        # guardrail's, an MCP server's tools), or the errors they raised: the
        # trace has an answer's index here.
        self._kept: list[Any] = []
        self._kept_calls: set[str] = set()  # the names of these calls
        # The SDK's own RunConfig, with what a Dory run needs set.
        self.config = dataclasses.replace(
            given,
            # The SDK chooses each agent's model and settings as it does
            # without Dory; whichever model it takes is wrapped.
            model=DoryModel(dory, given.model) if isinstance(given.model, Model) else given.model,
            model_provider=DoryProvider(dory, given.model_provider),
            # One tool call at a time, in the model's order: every run
            # numbers the calls alike.
            tool_execution=dataclasses.replace(existing, max_function_tool_concurrency=1),
        )
        self.config.input_guardrails = self._guardrails(given.input_guardrails)
        self.config.output_guardrails = self._guardrails(given.output_guardrails)
        self.clone: Optional[Agent[Any]] = None  # the starting agent as the SDK runs it
        self._binds = False  # a db tool of the run binds variables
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
        private = SessionCopy(session, base) if session is not None else None
        context = _fresh(runs.get("context"))
        config = dataclasses.replace(self.config, tracing_disabled=True) if in_v else self.config
        kwargs = {**runs, "context": context, "run_config": config, "session": private}
        run = _Run(self.retry)
        token = _run.set(run)
        try:
            with guarded(self.dory.config.database_url, "@db_step"):
                if self.clone.mcp_servers:
                    # Before the first turn, whose guardrails may run beside its
                    # model call: the two then start in the same order in every run.
                    await self.clone.get_mcp_tools(RunContextWrapper(context=context))
                with trace(config.workflow_name, disabled=True) if in_v else contextlib.nullcontext():
                    result = await Runner.run(self.clone, run_input, **kwargs)
        finally:
            _run.reset(token)
        outcome = _outcome(result, private.added() if private is not None else [], len(base))
        return _Outcome(result, outcome, run.shown)

    def finish(self, outcome: _Outcome) -> dict[str, Any]:
        """The end of the workflow in V, before the commit: V's values are put
        in for the variables of the reply and of the new items. The outcome is
        V's own run's, or, when V skipped the run loop since nothing changed,
        that of the run before V, and the next V may get it again: it stays as
        it is."""
        result, finished = outcome.result, dict(outcome)
        if outcome.shown:
            values = self.dory.data_call(
                (), lambda: {name: bound(name) for name in variables() if name in outcome.shown}, name="variables"
            )
            result, finished = _with_values(outcome, values)
        for form in reply_forms:
            if isinstance(result.final_output, str):
                result = copy.copy(result)
                finished["final_output"] = result.final_output = form.rendered(self.dory, result.final_output)
        self._last, self._last_outcome = result, finished
        return finished

    def through(self, step: Optional[Step]) -> Optional[Step]:
        """The framework's step for this run. The calls whose answers are kept
        here are no steps of it, since after a crash the answers are gone:
        a recovered run makes these calls again."""
        if step is None:
            return None
        return lambda call, execute: execute() if call.name in self._kept_calls else step(call, execute)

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
        self._binds = _binds(agent, set())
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
            clone.model = DoryModel(self.dory, agent.model)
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
            agent = await invoke(context, arguments)
            self._binds = self._binds or _binds(agent, set())
            return self._agent(agent, done)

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
        if mark is None:
            clone.on_invoke_tool = _wrap_other_tool(self.dory, tool)
        else:
            clone.on_invoke_tool = wrap_db_tool(self.dory, tool, mark)
            if mark.reduction.declared:
                clone.description = f"{tool.description}\n\n{mark.reduction.describe()}".strip()
            if self._binds:
                clone.params_json_schema = accepting_variables(tool.params_json_schema)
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

        self._kept_calls.add(name)
        response = await self.dory.reason_call(request, llm, name=name)
        answer = self._kept[response["answer"]]
        if isinstance(answer, Exception):
            raise answer
        return answer


def _binds(agent: Any, seen: set[int]) -> bool:
    """Whether a db tool of the agent, or of one it hands off to, binds
    variables."""
    if not isinstance(agent, Agent) or id(agent) in seen:
        return False
    seen.add(id(agent))
    marks = [_mark(tool) for tool in agent.tools if isinstance(tool, FunctionTool)]
    if any(mark is not None and mark.reduction.bound for mark in marks):
        return True
    return any(_binds(item, seen) for item in agent.handoffs)


# --- tools ----------------------------------------------------------------------------


def wrap_db_tool(dory: Dory, tool: FunctionTool, mark: _Mark) -> Callable[..., Any]:
    """What the SDK invokes in place of a tool marked @db_step: each call is
    one Data call with the tool's arguments, whose callback runs the tool's
    function and reduces its result."""
    name, original, reduction = tool.name, tool.on_invoke_tool, mark.reduction

    async def on_invoke_tool(context: ToolContext[Any], arguments_json: str) -> Any:
        run = _run.get()
        if run is None or _inside.get() is not None:
            return await original(context, arguments_json)
        named = variables_of(arguments_json or "", run.shown)
        try:
            arguments = json.loads(arguments_json) if arguments_json else {}
            if not isinstance(arguments, dict):
                raise ValueError("the arguments are not a JSON object")
            if not named:  # else once their values are known, in the call
                _call_arguments(mark.schema, arguments)
        except (ValueError, pydantic.ValidationError) as exc:
            invalid = ModelBehaviorError(f"Invalid JSON input for tool {name}: {exc}")
            return await _failed(mark, context, invalid)

        def call(arguments: dict[str, Any]) -> Any:
            if named:
                arguments = filled(arguments, {name: bound(name) for name in variables() if name in named})
            token = _inside.set(DB)
            try:
                value = _call_function(mark, context, arguments, hide=bool(named))
                result = _finish(name, value) if inspect.iscoroutine(value) else value
                return reduction.reduce(jsonable(result), dory_package) if reduction.declared else result
            finally:
                _inside.reset(token)

        try:
            result = dory.data_call(arguments, call, name=name)
        except DataCallError as exc:
            return await _failed(mark, context, exc)
        run.shown.update(reduction.variables_in(result))
        return result

    return on_invoke_tool


def _wrap_other_tool(dory: Dory, tool: FunctionTool) -> Callable[..., Any]:
    """What the SDK invokes in place of any other function tool (of the
    application, of an MCP server, an agent run as a tool): the SDK's own
    invoker, which runs the tool as it always does, as a Reason call. So the
    tool is not called in V, nor again for a call that a repair reuses."""
    name, original = tool.name, tool.on_invoke_tool

    async def on_invoke_tool(context: ToolContext[Any], arguments_json: str) -> Any:
        run = _run.get()
        if run is None or _inside.get() is not None:
            return await original(context, arguments_json)
        named = variables_of(arguments_json or "", run.shown)
        if named:
            return (
                f"{name} was not called: only the database tools and your reply can take a variable"
                f" ({', '.join('$' + variable for variable in named)})."
            )

        async def call(_: str) -> Any:
            token = _inside.set(REASON)
            try:
                return await original(context, arguments_json)
            finally:
                _inside.reset(token)

        return await dory.reason_call(arguments_json, call, name=name)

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
        return jsonable({"agent": data.agent.name, **checked})
    _, agent, what = args
    return jsonable({"agent": agent.name, "checks": what})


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


def _call_function(mark: _Mark, context: ToolContext[Any], arguments: dict[str, Any], *, hide: bool) -> Any:
    """Call the tool's function, on this thread; for an async function this
    returns its coroutine. hide: the arguments have the values of variables,
    which an error about them must not show."""
    try:
        args, kwargs = _call_arguments(mark.schema, arguments)
    except pydantic.ValidationError as exc:
        if not hide:
            raise
        wrong = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        raise ModelBehaviorError(f"Invalid JSON input: {wrong}") from None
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
    if current() is not None:
        refuse(what)
    raise DoryError(Reason.UNSUPPORTED, f"{what} in a Dory run")


def _in_v() -> bool:
    now = current()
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


# --- models ------------------------------------------------------------------------


class DoryProvider(ModelProvider):
    """Where the SDK gets the models of a run: each is the model the
    application's provider finds, wrapped. One found outside V serves the
    whole run; in V no model is called."""

    def __init__(self, dory: Dory, inner: ModelProvider) -> None:
        self.dory = dory
        self.inner = inner.inner if isinstance(inner, DoryProvider) else inner
        self._found: dict[Optional[str], Model] = {}

    def get_model(self, model_name: Optional[str]) -> Model:
        model = self._found.get(model_name)
        if model is None:
            model = DoryModel(self.dory, self.inner.get_model(model_name))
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
    """A model in a run of a DoryRunner, around the original one: each
    response is a Reason call, named after the model, whose request is
    everything the SDK passes to the model. Anywhere else (in a tool's own
    call, outside a run) it is the model it wraps."""

    def __init__(self, dory: Dory, inner: Model) -> None:
        self.dory = dory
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
            request = request_of(
                self.inner, system_instructions, items, model_settings, tools, output_schema, handoffs,
                kwargs.get("prompt"),
            )

            async def call(_: dict[str, Any]) -> dict[str, Any]:
                token = _inside.set(REASON)
                try:
                    response = await self.inner.get_response(
                        system_instructions, items, model_settings, tools, output_schema, handoffs, tracing,
                        **kwargs,
                    )
                finally:
                    _inside.reset(token)
                return response_data(response)

            policy = retry_of(model_settings.retry) or run.retry
            response: dict[str, Any] = await self.dory.reason_call(request, retrying(call, policy), name=self.call_name)
            return response

        data = await ask(input)
        if output_schema is None or output_schema.is_plain_text():
            items = input
            for form in reply_forms:
                for _ in range(form.retries):
                    note = form.correction(jsonable(items), data["output"])
                    if note is None:
                        break
                    # The model is asked again, with what is wrong; only the
                    # reply it ends with joins the conversation.
                    items = [*ItemHelpers.input_to_new_input_list(items), *data["output"], note]
                    data = await ask(items)
        return response_of(data)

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


# --- the run of the run loop in progress ----------------------------------------------


@dataclasses.dataclass(frozen=True)
class _Run:
    """One run of the run loop under Dory."""

    retry: Optional[RetryPolicy]  # the runner's compute_retry
    listed: dict[str, Any] = dataclasses.field(default_factory=dict)  # the MCP servers' tools, by call
    shown: set[str] = dataclasses.field(default_factory=set)  # the variables the model has seen


# The run of the run loop in progress, set by _Call.run.
_run: contextvars.ContextVar[Optional[_Run]] = contextvars.ContextVar("dory_openai_agents_run", default=None)


@dataclasses.dataclass(frozen=True)
class ReplyForm:
    """What another way to reduce observations (observed.py) does with the
    agent's final reply, a text."""

    correction: Callable[[Any, list[Any]], Optional[dict[str, Any]]]  # what is wrong with it: a message, or None
    retries: int  # how often the model is asked again for that
    rendered: Callable[[Dory, str], str]  # in V: the reply with V's values


reply_forms: list[ReplyForm] = []


# --- what a run is given ----------------------------------------------------------------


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
