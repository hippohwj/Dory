"""LangGraph's adapter to Dory: the one place where LangGraph's data
structures meet the core. It contains no protocol logic, and LangGraph is not
changed.

It integrates LangGraph in three steps, one for each operation of the core
(the paper's Section 6.2):

    (1) the run loop      DoryGraph.invoke   the compiled graph's own invoke,
                                             on a copy of it          → run
    (2) model calls       model(llm)         every call of a LangChain chat
                                             model, with the whole
                                             request          → reason_call
    (3) database tools    @db_step           a tool of a ToolNode, or a
                                             function that a node calls or
                                             that is a node   → data_call

LangGraph calls a tool of a ToolNode through the node, so the adapter's copy of
the graph has ToolNodes that call the wrappers. A model and a function are the
application's own objects inside its nodes, where the graph does not show them,
so the application wraps the one with model() and marks the other @db_step.

    engine = create_engine(DB_URL)
    llm = dory_langgraph.model(ChatOpenAI(model="gpt-4o"))

    @tool
    @dory_langgraph.db_step                  # a tool that uses the database
    def read_order(order_id: str) -> dict:
        with Session(engine) as session: ...

    agent = dory_langgraph.graph(builder.compile(checkpointer=...), engine)
    agent.invoke(input, config)              # in place of the compiled graph's

One invoke is one Dory workflow: it commits once, like one database
transaction, or not at all. How the application lays out its nodes makes no
difference: a node, an edge, a routing function and a reducer are workflow code.

    a call of a tool marked @db_step, of a      → a Data call; the sessions its
        function marked so, or a node whose       function opens run in the
        function is marked so                     transaction the core chose
        predicate=, bind=                       → the call's result is reduced
                                                  inside the call
                                                  (toolspec.reduction)
    a call of a model from model()              → a Reason call
    any other tool of a ToolNode                → a Reason call: validation
                                                  takes its recorded result
    a model that is not from model(),           → refused
        interrupt(), a session on the database
        outside a db step
    a store, a cache, a subgraph, interrupts    → refused when the graph is
        before or after nodes                     wrapped
    a node's retry_policy, or compute_retry     → the node's model calls are
                                                  tried again inside their
                                                  Reason calls
    "dory_workflow_id" in configurable, or      → the workflow ID: Once writes a
        thread + start checkpoint + input         completion record in the
                                                  committing transaction
                                                  (Section 3.5). An invoke with
                                                  neither has no ID, and Dory
                                                  writes nothing for it
    step=                                       → a durable framework's step
                                                  (Section 3.5)
    the committed output                        → the thread's next checkpoint,
                                                  written once, after the commit
    a DoryError UNKNOWN_OUTCOME                 → raised to the caller, who
                                                  invokes again later with the
                                                  same thread and input

Safe re-execution. The core executes the graph again in every repair, and in V,
the committing transaction, when a db step returned something else there: the
graph is glue code between the calls, which V skips otherwise. Every execution starts from the thread's latest
checkpoint, on a checkpointer of its own that nothing else sees. The nodes of a
super-step, and the tool calls of a turn, run one at a time, in LangGraph's
order, on the thread that invoked the graph, so every execution numbers the
calls alike. A streamed model response reaches the node whole.
"""

from __future__ import annotations

import contextlib
import contextvars
import copy
import dataclasses
import functools
import inspect
import json
import time
import types
import typing
import uuid
from collections.abc import Iterable, Iterator, Mapping, Sequence
from concurrent.futures import Future
from typing import TYPE_CHECKING, Any, Callable, Optional, TypeVar, overload

import dory
import langgraph.prebuilt.tool_node as tool_node
from dory import DataCallError, Dory, DoryError, Once, Reason, ReasonCallError, RetryPolicy, Step, bound, guarded, variables
from dory._sqlstate import sqlstate_of
from langchain_core.messages import BaseMessage, ToolMessage, message_to_dict, messages_from_dict
from langchain_core.runnables import RunnableConfig, RunnableLambda
from langchain_core.runnables.config import ensure_config, merge_configs
from langchain_core.tools import BaseTool
from langgraph._internal._constants import CONFIG_KEY_RUNNER_SUBMIT
from langgraph.checkpoint.base import BaseCheckpointSaver, CheckpointTuple
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.errors import GraphInterrupt
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode, ToolRuntime
from langgraph.runtime import Runtime
from langgraph.store.base import BaseStore
from toolspec.reduction import Reduction, filled, variables_of

from ._langchain import Unwrapped, jsonable, recorded, register, with_values
from ._run import DATA, REASON, Run, entered, executing, in_a_run, inside, running

if TYPE_CHECKING:
    from langgraph.types import RetryPolicy as GraphRetryPolicy

# What of a LangChain or LangGraph object counts in a call's input and result.
# An application's own rules (dory.register_projection) come later, and win.
register()


def workflow_id() -> str:
    """The workflow ID of the invoke running in this context, the same in
    every run of the graph. An invoke has one when it is given one or its graph
    has a checkpointer."""
    found = dory.current_workflow_id()
    if found is None:
        raise DoryError(Reason.UNSUPPORTED, "workflow_id() outside an invoke that has a workflow ID")
    return found


# --- database tools ---------------------------------------------------------------------

_MARK = "__dory_db_step__"
_F = TypeVar("_F", bound=Callable[..., Any])


@dataclasses.dataclass(eq=False)
class _DbTool:
    """Inside the Data call of a ToolNode's db tool: the tool whose function
    is to run, and the error the function raised."""

    reduction: Reduction
    error: Optional[Exception] = None


@overload
def db_step(function: _F, /) -> _F: ...
@overload
def db_step(
    *, predicate: Optional[Mapping[str, str]] = None, bind: Optional[Iterable[str]] = None
) -> Callable[[_F], _F]: ...
def db_step(function: Any = None, /, *, predicate: Any = None, bind: Any = None) -> Any:
    """Mark a function that uses the business database: a tool's, under @tool,

        @tool
        @db_step
        def read_order(order_id: str) -> dict: ...

    or one that a node calls, or a node's own. In an invoke of a Dory graph
    each call of it is a Data call: the SQLAlchemy sessions it opens run in the
    transaction the core chose, where the function's own commit and rollback
    only end a savepoint. What a marked function calls runs in its Data call.

    Two optional parameters reduce what every call returns to the model
    (toolspec.reduction):

        predicate   {"seats_for_2": "seats >= 2"}: the outcome of the
                    condition stands in place of the field it tests
        bind        ["order_id"]: a variable, $order_id, stands in place of the
                    field, and the value is put in wherever the model writes
                    the variable, in a later db tool's arguments or the state
                    the graph ends with

    The mark changes nothing anywhere else: in the plain compiled graph the
    function is what it is without the mark."""
    reduction = Reduction(predicate, bind)

    def mark(function: Any) -> Any:
        if isinstance(function, BaseTool) or not inspect.isroutine(function):
            raise TypeError("@db_step marks a Python function: put it under @tool")
        if inspect.iscoroutinefunction(function):
            raise TypeError("@db_step marks a sync function: a Dory graph is invoked, not awaited")
        signature, name = inspect.signature(function), function.__name__

        @functools.wraps(function)
        def marked(*args: Any, **kwargs: Any) -> Any:
            tool = executing()
            if isinstance(tool, _DbTool) and tool.reduction is reduction:
                tool.error = None
                try:
                    return _reduced(reduction, function(*args, **kwargs))
                except Exception as exc:
                    tool.error = exc
                    raise
            run = running()
            if run is None:
                return function(*args, **kwargs)
            given = signature.bind(*args, **kwargs)
            given.apply_defaults()
            injected = {k: v for k, v in given.arguments.items() if _injected(function, k, v)}
            plain = {k: v for k, v in given.arguments.items() if k not in injected}

            def call(plain: dict[str, Any], named: Sequence[str]) -> Any:
                own = inspect.BoundArguments(signature, given.arguments | _with_variables(plain, named))
                return _reduced(reduction, function(*own.args, **own.kwargs))

            result = _data_call(run, name, plain, call)
            run.shown.update(reduction.variables_in(result))
            return result

        setattr(marked, _MARK, reduction)
        return marked

    return mark if function is None else mark(function)


def _reduction_of(tool: Any) -> Optional[Reduction]:
    """What the @db_step of a tool's function says; None for any other tool."""
    function = getattr(tool, "func", None) or getattr(tool, "_run", None)
    return getattr(function, _MARK, None)


def _reduced(reduction: Reduction, result: Any) -> Any:
    return reduction.reduce(jsonable(result), dory) if reduction.declared else result


def _injected(function: Any, name: str, value: Any) -> bool:
    """Whether LangGraph gave the function this argument beside its input: the
    config, the runtime, the stream writer. It is no part of the call's input."""
    if isinstance(value, (Runtime, ToolRuntime, BaseStore)) or inspect.isroutine(value):
        return True
    try:
        annotation = typing.get_type_hints(function).get(name)
    except Exception:  # an annotation that cannot be resolved here
        return False
    return annotation in (RunnableConfig, Optional[RunnableConfig])


def _data_call(run: Run, name: str, args: dict[str, Any], call: Callable[..., Any]) -> Any:
    """call(args, named) as a Data call; named has the variables the model was
    shown that the arguments name."""
    named = variables_of(json.dumps(args, default=str), run.shown)
    # As they are now, and new ones each time: the graph and the function may
    # change what they hold.
    args = copy.deepcopy(args)

    def in_transaction() -> Any:
        with inside(DATA):
            return recorded(_no_interrupt(name, lambda: call(copy.deepcopy(args), named)))

    return run.dory.data_call(args, in_transaction, name=name)


def _with_variables(args: dict[str, Any], named: Sequence[str]) -> dict[str, Any]:
    """The arguments with the values this transaction has for the variables."""
    if not named:
        return args
    known = set(variables())
    return typing.cast("dict[str, Any]", filled(args, {name: bound(name) for name in named if name in known}))


# --- a ToolNode's calls ----------------------------------------------------------------------


class _Handled(Exception):
    """A db tool's function failed, and its ToolNode made a message for the
    model of the error. Raised out of the Data call, so that what the function
    wrote is undone; the message is in the text."""

    def __init__(self, message: ToolMessage, error: Exception) -> None:
        super().__init__(json.dumps(jsonable(message_to_dict(message))))
        self.sqlstate = sqlstate_of(error)  # a conflict stays one


def _tool_call(run_one: Callable[..., Any], call: dict[str, Any], input_type: str, runtime: ToolRuntime) -> Any:
    """What a ToolNode runs in place of run_one, its own method for one tool
    call: a tool marked @db_step is a Data call, any other a Reason call. Its
    argument checks, its own wrapper and its handling of errors run inside."""
    run, node = running(), typing.cast(ToolNode, run_one.__self__)  # type: ignore[attr-defined]
    tool, name = node.tools_by_name.get(call["name"]), call["name"]
    if run is None or tool is None:  # ToolNode tells the model which tools there are
        return run_one(call, input_type, runtime)
    reduction = _reduction_of(tool)
    if reduction is None:
        return _other_tool_call(run, node, run_one, call, input_type, runtime)

    def execute(args: dict[str, Any], named: Sequence[str]) -> Any:
        db_tool = _DbTool(reduction)
        with inside(db_tool):
            result = run_one({**call, "args": _with_variables(args, named)}, input_type, runtime)
        if db_tool.error is not None:
            raise _Handled(result, db_tool.error) if isinstance(result, ToolMessage) else db_tool.error
        return result

    try:
        result = _data_call(run, name, call["args"], execute)
    except DataCallError as exc:
        if exc.error.category != _Handled.__name__:
            raise
        return messages_from_dict([json.loads(exc.error.message)])[0]
    for item in result if isinstance(result, list) else [result]:
        if isinstance(item, ToolMessage):
            run.shown.update(reduction.variables_in(item.content))
    return result


def _other_tool_call(
    run: Run, node: ToolNode, run_one: Callable[..., Any], call: dict[str, Any], input_type: str, runtime: ToolRuntime
) -> Any:
    name = call["name"]
    named = variables_of(json.dumps(call["args"], default=str), run.shown)
    if named:
        return ToolMessage(
            f"{name} was not called: only the database tools and your reply can take a variable"
            f" ({', '.join('$' + variable for variable in named)}).",
            name=name, tool_call_id=call["id"], status="error",
        )
    request = {"tool": name, "args": call["args"]}
    given = node._injected_args.get(name)
    if given is not None and (given.state or given.runtime):
        request["state"] = runtime.state  # the tool reads it too

    def execute() -> Any:
        with inside(REASON):
            return recorded(_no_interrupt(name, lambda: run_one(call, input_type, runtime)))

    return run.dory.reason_call(request, dory.retrying(execute, run.node_retry), name=name)


class _InTurn:
    """In place of the thread pool in which a ToolNode runs a turn's calls: one
    at a time, in the model's order, on the thread that runs the graph."""

    def map(self, run_one: Callable[..., Any], *calls: Iterable[Any]) -> list[Any]:
        return [_tool_call(run_one, *each) for each in zip(*calls)]


@contextlib.contextmanager
def _in_turn(config: Any) -> Iterator[_InTurn]:
    yield _InTurn()


def _tool_node(node: ToolNode) -> ToolNode:
    """A copy of the ToolNode whose calls go to Dory. It runs ToolNode's own
    code, in which only the thread pool is another."""
    pool, function = "get_executor_for_config", ToolNode._func
    if type(node)._func is not function or pool not in function.__code__.co_names:
        raise DoryError(Reason.UNSUPPORTED, f"{type(node).__name__}: not the ToolNode this adapter knows")
    in_turn = types.FunctionType(function.__code__, {**vars(tool_node), pool: _in_turn}, function.__name__)
    clone = copy.copy(node)
    clone.func = types.MethodType(in_turn, clone)
    return clone


# --- the graph ----------------------------------------------------------------------------------


def graph(
    compiled: CompiledStateGraph,
    engine: Any,
    *,
    tenant_id: str = "default",
    name: Optional[str] = None,
    compute_retry: Optional[Mapping[str, Any]] = None,
    **settings: Any,
) -> DoryGraph:
    """The compiled graph as a Dory graph: each invoke is one Dory workflow."""
    return DoryGraph(compiled, engine, tenant_id=tenant_id, name=name, compute_retry=compute_retry, **settings)


class DoryGraph:
    """A compiled StateGraph whose every invoke commits once, as one Dory
    workflow, or not at all. An application calls its invoke in place of the
    compiled graph's:

        agent = dory_langgraph.graph(builder.compile(), engine)
        state = agent.invoke(input, config)

        engine          the application's engine, or the URL, of the database
                        the db tools use: Dory runs its transaction there, on
                        connections of its own, and records there which
                        workflow IDs have completed (dory_meta.completion,
                        made at the first invoke that has an ID). Or a Dory,
                        for graphs that share one
        tenant_id       which workflow IDs these are; "default" without it
        name            what the log calls the graph; its own name without it
        compute_retry   how a model call in a node without a retry_policy is
                        tried again: max_attempts, interval_seconds,
                        backoff_rate (dory.RetryPolicy); not at all without it
        **settings      Dory's settings (K, deadline_seconds, repair_mode,
                        engine_kwargs, ...)

    The functions that use that database are marked @db_step, the models come
    from model(), and everything else stays LangGraph's. The compiled graph's
    own invoke is not Dory's: there the marks do nothing, and each tool commits
    by itself."""

    def __init__(
        self,
        compiled: CompiledStateGraph,
        engine: Any,
        *,
        tenant_id: str = "default",
        name: Optional[str] = None,
        compute_retry: Optional[Mapping[str, Any]] = None,
        **settings: Any,
    ) -> None:
        if not isinstance(compiled, CompiledStateGraph):
            raise TypeError("a Dory graph is a compiled StateGraph")
        if isinstance(engine, Dory) and settings:
            raise TypeError("the settings are those of the Dory given")
        _check_graph(compiled)
        self.compiled = compiled
        self.dory = engine if isinstance(engine, Dory) else Dory(engine, **settings)
        self.once = Once(self.dory, tenant_id)
        self.name = name or compiled.get_name()
        self._retry = RetryPolicy.of(compute_retry)
        saver = compiled.checkpointer
        self.checkpointer: Optional[BaseCheckpointSaver] = (
            saver if isinstance(saver, BaseCheckpointSaver) else None
        )
        self._serde = self.checkpointer.serde if self.checkpointer is not None else JsonPlusSerializer()
        self._db_tools: dict[str, Reduction] = {}
        self._nodes = {n: self._node(n, node) for n, node in compiled.nodes.items()}

    # --- one invoke: one Dory workflow -------------------------------------------

    def invoke(self, input: Any, config: Optional[RunnableConfig] = None, *, step: Optional[Step] = None) -> Any:
        """Run the graph as one Dory workflow and return its committed output.
        It takes what the compiled graph's invoke takes, an input and a config,
        and:

        "dory_workflow_id"  in config["configurable"]: the workflow's ID (the
                            application's own request ID, say). Once an invoke
                            with an ID has committed, one with the same ID
                            writes nothing again and returns what was
                            committed. Without one the ID comes from the
                            thread, its latest checkpoint and the input. An
                            invoke with neither has no ID: it cannot be
                            cancelled or asked for again
        step                a durable framework's step (dory.Step), for an
                            invoke that goes on after a crash: step(call,
                            execute) returns what it recorded for the call, or
                            calls execute and records what that returns. It
                            needs an ID, so that an invoke that had committed
                            does not commit again

        Raises what a node raised in V, and DoryError when Dory ends the
        workflow; either way nothing committed. With UNKNOWN_OUTCOME, invoke
        again later with the same thread and input, or the same ID, to learn
        the outcome."""
        if in_a_run():
            dory.refuse("an invoke of a Dory graph inside another's")
        config = ensure_config(config)
        conf = config.get("configurable") or {}
        thread_id = conf.get("thread_id")
        base: Optional[CheckpointTuple] = None
        if self.checkpointer is not None:
            if thread_id is None:
                raise ValueError("a Dory graph with a checkpointer needs configurable thread_id")
            base = self.checkpointer.get_tuple(_thread(thread_id))
        wid = self._workflow_id(conf, base, input)

        def run(graph_input: Any) -> _Outcome:
            with guarded(self.dory.config.database_url, "@db_step"):
                return self._run(graph_input, thread_id or wid or "run", base, config)

        if wid is None:
            if step is not None:
                raise DoryError(Reason.UNSUPPORTED, "a step without a workflow ID or a checkpointer")
            # Nothing of the invoke is kept. The log needs a name for it.
            outcome = self.dory.run(input, run, finish=self._finish, name=uuid.uuid4().hex)
        else:
            outcome = self.once.run(wid, input, run, finish=self._finish, step=step, name=self.name)
        if self.checkpointer is not None and outcome["checkpoint"] is not None:
            self._write(thread_id, base, self._serde.loads_typed(tuple(outcome["checkpoint"])))
        return self._serde.loads_typed(tuple(outcome["output"]))

    def cancel(self, workflow_id: str) -> str:
        """Cancel a workflow, also one that has not begun, so that no invoke
        can commit it. Returns "CANCELLED", or "SUCCESS" when it had committed
        before: that stays."""
        return self.once.cancel(workflow_id)

    def close(self) -> None:
        """Close the connections Dory keeps to the database. A later invoke
        opens them again."""
        self.dory.close()

    def _workflow_id(
        self, conf: Mapping[str, Any], base: Optional[CheckpointTuple], input: Any
    ) -> Optional[str]:
        """The same for an invoke tried again (after a crash, a lost reply or
        UNKNOWN_OUTCOME) as long as the thread has not moved on: until the
        committed output is written to it."""
        given = conf.get("dory_workflow_id")
        if given:
            return str(given)
        thread_id, namespace = conf.get("thread_id"), conf.get("checkpoint_ns")
        if self.checkpointer is not None:
            start = base.checkpoint["id"] if base is not None else "start"
        elif thread_id is not None and namespace:
            # Called from a node of another graph: its task ID depends on that
            # graph's checkpoint, so a resumed node gets the same ID.
            start = namespace
        else:
            return None
        return f"{thread_id}/{start}/{self.once.digest(input)[:16]}"

    def _run(
        self,
        graph_input: Any,
        thread_id: str,
        base: Optional[CheckpointTuple],
        config: RunnableConfig,
    ) -> _Outcome:
        """One run of the workflow function: the graph from the thread's latest
        checkpoint, on a checkpointer of its own that nothing else sees. The
        application's callbacks see the runs outside V."""
        saver = InMemorySaver()
        if base is not None:
            saver.put(
                _thread(thread_id), base.checkpoint, base.metadata, base.checkpoint["channel_versions"]
            )
        inner = self.compiled.copy(
            {"nodes": self._nodes, "checkpointer": saver, "retry_policy": ()}
        )
        conf = {
            k: v
            for k, v in (config.get("configurable") or {}).items()
            if not k.startswith("__") and k not in _OWN_KEYS
        }
        conf.update(thread_id=thread_id, checkpoint_ns="")
        conf[CONFIG_KEY_RUNNER_SUBMIT] = _submit_factory
        where = dory.current()
        in_v = where is not None and where.in_v
        inner_config: RunnableConfig = {
            "configurable": conf,
            "callbacks": None if in_v else config.get("callbacks"),
            "tags": list(config.get("tags") or ()),
            "metadata": dict(config.get("metadata") or {}),
            "recursion_limit": config["recursion_limit"],
        }
        with entered(Run(self.dory, self._db_tools, self.name, self._retry)) as run:
            output = inner.invoke(
                graph_input, merge_configs(inner_config, {"callbacks": [Unwrapped()]}), durability="exit"
            )
        checkpoint = None
        if self.checkpointer is not None:
            final = saver.get_tuple(_thread(thread_id))
            assert final is not None
            checkpoint = {"checkpoint": final.checkpoint, "metadata": final.metadata}
        return _Outcome(output, checkpoint, run.shown)

    def _finish(self, outcome: _Outcome) -> dict[str, Any]:
        """The end of the workflow in V, before the commit: the state the graph
        ended with, V's values put in for the variables in it, in LangGraph's own
        serialization. The outcome is V's own run's, or, when V skipped the
        graph since nothing changed, that of the run before V, and the next V
        may get it again: it stays as it is."""
        output, checkpoint = outcome.output, outcome.checkpoint
        if outcome.shown:

            def bound_values() -> dict[str, Any]:
                return {name: bound(name) for name in variables() if name in outcome.shown}

            values = self.dory.data_call(None, bound_values, name="variables")
            output = with_values(output, values)
            if checkpoint is not None:
                saved = checkpoint["checkpoint"]
                channels = with_values(saved["channel_values"], values)
                checkpoint = {**checkpoint, "checkpoint": {**saved, "channel_values": channels}}
        return {
            "output": self._serde.dumps_typed(output),
            "checkpoint": None if checkpoint is None else self._serde.dumps_typed(checkpoint),
        }

    def _write(self, thread_id: str, base: Optional[CheckpointTuple], final: Mapping[str, Any]) -> None:
        """Write the committed final state to the thread, once, as the child
        of the checkpoint the run started from."""
        assert self.checkpointer is not None
        checkpoint, metadata = final["checkpoint"], final["metadata"]
        latest = self.checkpointer.get_tuple(_thread(thread_id))
        if latest is not None and latest.checkpoint["id"] == checkpoint["id"]:
            return
        start = base.checkpoint["channel_versions"] if base is not None else {}
        versions = {
            k: v for k, v in checkpoint["channel_versions"].items() if start.get(k) != v
        }
        parent = base.config if base is not None else _thread(thread_id)
        self.checkpointer.put(parent, checkpoint, metadata, versions)

    # --- nodes -----------------------------------------------------------------

    def _node(self, name: str, node: Any) -> Any:
        """The node as Dory runs it: its own code, workflow code, with a
        ToolNode's calls going to Dory."""
        action = node.bound
        if isinstance(action, ToolNode):
            for tool_name, tool in action.tools_by_name.items():
                reduction = _reduction_of(tool)
                if reduction is not None:
                    self._db_tools[tool_name] = reduction
            action = _tool_node(action)
        retry = _retry(name, list(node.retry_policy or ()))

        def run_node(state: Any, config: RunnableConfig) -> Any:
            run = running()
            assert run is not None
            run.node, run.node_retry = name, retry
            return _again(retry, lambda: _no_interrupt(name, lambda: action.invoke(state, config)))

        return node.copy({"bound": RunnableLambda(run_node, name=name), "retry_policy": None})


@dataclasses.dataclass
class _Outcome:
    """What one run of the graph ended with."""

    output: Any
    checkpoint: Optional[dict[str, Any]]
    shown: set[str]  # the variables the model was shown


_OWN_KEYS = frozenset({"thread_id", "checkpoint_ns", "checkpoint_id", "checkpoint_map", "dory_workflow_id"})


def _thread(thread_id: str) -> RunnableConfig:
    return {"configurable": {"thread_id": thread_id, "checkpoint_ns": ""}}


def _check_graph(compiled: CompiledStateGraph) -> None:
    """What a Dory graph may not have, refused when it is wrapped."""

    def refuse(what: str) -> None:
        raise DoryError(Reason.UNSUPPORTED, f"{what} in a Dory graph")

    if compiled.store is not None:
        refuse("a store (its writes would not commit with the workflow)")
    if compiled.cache is not None or compiled.cache_policy is not None:
        refuse("a cache")
    if compiled.retry_policy:
        refuse("a graph-wide retry_policy (give it to the nodes)")
    if compiled.interrupt_before_nodes or compiled.interrupt_after_nodes:
        refuse("interrupts before or after nodes")
    for name, node in compiled.nodes.items():
        if node.subgraphs:
            refuse(f"{name}: a subgraph")
        if node.cache_policy is not None:
            refuse(f"{name}: a cache_policy")


def _retry(name: str, policies: list[GraphRetryPolicy]) -> Optional[RetryPolicy]:
    """A node's LangGraph RetryPolicy as Dory's. max_interval and jitter have no
    counterpart."""
    if not policies:
        return None
    if len(policies) > 1:
        raise DoryError(Reason.UNSUPPORTED, f"{name}: more than one retry_policy")
    policy = policies[0]
    return RetryPolicy(
        interval_seconds=policy.initial_interval,
        max_attempts=policy.max_attempts,
        backoff_rate=policy.backoff_factor,
        should_retry=_retry_on(policy.retry_on),
    )


def _retry_on(retry_on: Any) -> Callable[[BaseException], bool]:
    if isinstance(retry_on, type) and issubclass(retry_on, BaseException):
        return lambda exc: isinstance(exc, retry_on)
    if isinstance(retry_on, Sequence):
        types = tuple(retry_on)
        return lambda exc: isinstance(exc, types)
    return lambda exc: bool(retry_on(exc))


def _again(retry: Optional[RetryPolicy], node: Callable[[], Any]) -> Any:
    """A node with a retry_policy whose own code raises runs again, as in
    LangGraph, and makes further calls: every run of the graph does the same. A
    model call that fails is tried again inside its Reason call, so an error a
    call ended with is not tried again here. Nothing waits in V."""
    tries = 1
    while True:
        try:
            return node()
        except (DoryError, DataCallError, ReasonCallError):
            raise
        except Exception as exc:
            if retry is None or tries >= retry.max_attempts or not (retry.should_retry and retry.should_retry(exc)):
                raise
        where = dory.current()
        if where is not None and not where.in_v:
            time.sleep(retry.interval_seconds * retry.backoff_rate ** (tries - 1))
        tries += 1


def _no_interrupt(name: str, call: Callable[[], Any]) -> Any:
    """interrupt() waits for the outside world, which a transaction cannot."""
    try:
        return call()
    except GraphInterrupt:
        dory.refuse(f"{name}: interrupt() in a Dory graph")


def _submit_inline(
    fn: Callable[..., Any],
    *args: Any,
    __name__: Optional[str] = None,
    __cancel_on_exit__: bool = False,
    __reraise_on_exit__: bool = True,
    __next_tick__: bool = False,
    **kwargs: Any,
) -> Future[Any]:
    """LangGraph's task submission, replaced: the task runs at once, on this
    thread, in a copy of this context, as LangGraph's executor would run it
    on one of its threads."""
    future: Future[Any] = Future()
    try:
        future.set_result(contextvars.copy_context().run(fn, *args, **kwargs))
    except BaseException as exc:  # noqa: BLE001 - the runner reads it from the future
        future.set_exception(exc)
    return future


def _submit_factory() -> Callable[..., Future[Any]]:
    return _submit_inline
