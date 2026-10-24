"""LangGraph's adapter to the Dory Runtime (Dory design §6): the one place where
LangGraph's data structures meet Dory. LangGraph hosts Dory beside DBOS, not
through it: LangGraph is not changed, and nothing of DBOS is used.

    one invoke of a Dory graph                  → DoryRuntime.run
        the graph, run from the thread's latest → the workflow function; prepare
        checkpoint with the input, writing         and repair run it again
        nothing to the thread
        "dory_workflow_id" in configurable, or  → workflow_id
        thread + start checkpoint + input
        a new UUID for every invoke             → execution_id
    a node with metadata {"dory": "db"}         → run_db_step; its SQL goes
                                                  through sql_session()
    a node with metadata {"dory": "compute"}    → run_compute_step; the node's
        and its retry_policy                      RetryPolicy becomes Dory's
    the steps that wrote the state a node gets  → parents
    interrupt() in a node, sql_session()        → refuse
        outside a db node
    a store, a cache, a subgraph, interrupts    → refused when the graph is
        before or after nodes, a retry_policy     wrapped
        outside compute nodes
    the committed outcome                       → the thread's next checkpoint,
                                                  written once
    a DoryError UNKNOWN_OUTCOME                 → raised to the caller, who
                                                  invokes again later with the
                                                  same thread and input

So a db node is a db step of the Dory workflow and a compute node a compute
step; the dict form of a marking is {"kind": "db" or "compute", "version":
...} (version for compute nodes). Any other node is workflow code: prepare
and repair run it again, and it may not use the database. The nodes of one
super-step run one at a time, in LangGraph's task order, on the thread that
runs the graph, so every run numbers the steps alike.

Nodes pass data through the state, not through return values, so a step's
parents (Dory design §3.1) are the steps that wrote, earlier in the run, a
key of the state the node gets: the whole state, or the keys of a TypedDict
input_schema (a dataclass or pydantic state or input_schema gives the node
an object, so its parents are the writers of every key). A key that
workflow code writes gets the writers of the state that code got. A key's writers accumulate; a later write does not replace
them.
"""

from __future__ import annotations

import contextvars
import uuid
from collections.abc import Mapping, Sequence
from concurrent.futures import Future
from typing import TYPE_CHECKING, Any, Callable, Optional

from dory import _runtime as dory
from dory._errors import DoryError, Reason
from dory._types import DoryStepOptions, DoryWorkflowOptions, RetryPolicy, StepKey, WorkflowStatus
from langchain_core.runnables import RunnableConfig, RunnableLambda
from langchain_core.runnables.config import ensure_config
from langgraph._internal._constants import CONFIG_KEY_RUNNER_SUBMIT
from langgraph.checkpoint.base import BaseCheckpointSaver, CheckpointTuple
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphInterrupt
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

if TYPE_CHECKING:
    from dory import DoryRuntime
    from langgraph.types import RetryPolicy as GraphRetryPolicy
    from sqlalchemy.orm import Session

DB = "db"
COMPUTE = "compute"

# The session of the db node running in this context.
_session: contextvars.ContextVar[Optional[Session]] = contextvars.ContextVar(
    "dory_langgraph_session", default=None
)


def sql_session() -> Session:
    """The SQLAlchemy session of the running db node, which Dory controls: V,
    or a transaction outside V that is rolled back (Dory Appendix A.3)."""
    session = _session.get()
    if session is None:
        operation = "sql_session() outside a db node of a Dory graph"
        if dory.in_attempt():
            dory.refuse(operation)
        raise DoryError(Reason.UNSUPPORTED, operation)
    return session


def workflow_id() -> str:
    """The workflow ID of the Dory graph run in this context, the same in
    every run of the graph."""
    return dory.current_workflow_id()


def graph(
    compiled: CompiledStateGraph,
    runtime: DoryRuntime,
    *,
    name: Optional[str] = None,
    business_errors: Sequence[type[BaseException]] = (),
) -> DoryGraph:
    """The compiled graph as a Dory graph: each invoke is one Dory workflow."""
    return DoryGraph(compiled, runtime, name=name, business_errors=business_errors)


class DoryGraph:
    """A compiled StateGraph whose every invoke commits once, as one Dory
    workflow, or not at all. Its nodes are marked with node metadata:
    {"dory": "db"}, {"dory": "compute"}, or {"dory": {"kind": "compute",
    "version": "..."}} to declare the contract version (Dory §7.1)."""

    def __init__(
        self,
        compiled: CompiledStateGraph,
        runtime: DoryRuntime,
        *,
        name: Optional[str] = None,
        business_errors: Sequence[type[BaseException]] = (),
    ) -> None:
        if not isinstance(compiled, CompiledStateGraph):
            raise TypeError("a Dory graph is a compiled StateGraph")
        _check_graph(compiled)
        self.compiled = compiled
        self.runtime = runtime
        self.name = name or compiled.get_name()
        self.options: DoryWorkflowOptions = {}
        if business_errors:
            self.options["business_errors"] = tuple(business_errors)
        saver = compiled.checkpointer
        self.checkpointer: Optional[BaseCheckpointSaver] = (
            saver if isinstance(saver, BaseCheckpointSaver) else None
        )
        self._nodes = {n: self._node(n, node) for n, node in compiled.nodes.items()}

    # --- one invoke: one Dory workflow -------------------------------------------

    def invoke(self, input: Any, config: Optional[RunnableConfig] = None) -> Any:
        """Run the graph as one Dory workflow and return its committed output.
        Raises DoryError when the workflow fails; with UNKNOWN_OUTCOME, invoke
        again later with the same thread and input to learn the outcome."""
        config = ensure_config(config)
        conf = config.get("configurable") or {}
        thread_id = conf.get("thread_id")
        base: Optional[CheckpointTuple] = None
        if self.checkpointer is not None:
            if thread_id is None:
                raise ValueError("a Dory graph with a checkpointer needs configurable thread_id")
            base = self.checkpointer.get_tuple(_thread(thread_id))
        wid = self._workflow_id(conf, base, input)

        def run(graph_input: Any) -> dict[str, Any]:
            return self._run(graph_input, thread_id or wid, base, config)

        outcome = self.runtime.run(
            wid, uuid.uuid4().hex, self.name, run, (input,), {}, self.options
        )
        if self.checkpointer is not None and outcome["checkpoint"] is not None:
            self._write(thread_id, base, outcome["checkpoint"])
        return outcome["output"]

    def cancel(self, workflow_id: str) -> WorkflowStatus:
        """Mark a running (PENDING) Dory workflow CANCELLED, so that no invoke
        can commit it, and return its status. A finished workflow stays as it
        is. LangGraph keeps no status of its own, so a workflow that has not
        started yet is not affected."""
        return self.runtime.cancel(workflow_id)

    def _workflow_id(
        self, conf: Mapping[str, Any], base: Optional[CheckpointTuple], input: Any
    ) -> str:
        """The same for an invoke tried again (after a crash, a lost reply or
        UNKNOWN_OUTCOME) as long as the thread has not moved on: until the
        committed outcome is written to it."""
        given = conf.get("dory_workflow_id")
        if given:
            return str(given)
        thread_id, namespace = conf.get("thread_id"), conf.get("checkpoint_ns")
        digest = self.runtime.input_digest((input,), {})[:16]
        if self.checkpointer is not None:
            start = base.checkpoint["id"] if base is not None else "start"
            return f"{thread_id}/{start}/{digest}"
        if thread_id is not None and namespace:
            # Called from a node of another graph: its task ID depends on that
            # graph's checkpoint, so a resumed node gets the same ID.
            return f"{thread_id}/{namespace}/{digest}"
        return uuid.uuid4().hex

    def _run(
        self,
        graph_input: Any,
        thread_id: str,
        base: Optional[CheckpointTuple],
        config: RunnableConfig,
    ) -> dict[str, Any]:
        """One run of the workflow function: the graph from the thread's latest
        checkpoint, on a checkpointer of its own that nothing else sees."""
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
        inner_config: RunnableConfig = {
            "configurable": conf,
            "max_concurrency": 1,  # also the tool calls of a ToolNode, one at a time
            "callbacks": config.get("callbacks"),
            "tags": list(config.get("tags") or ()),
            "metadata": dict(config.get("metadata") or {}),
            "recursion_limit": config["recursion_limit"],
        }
        token = _lineage.set(_Lineage())
        try:
            output = inner.invoke(graph_input, inner_config, durability="exit")
        finally:
            _lineage.reset(token)
        checkpoint = None
        if self.checkpointer is not None:
            final = saver.get_tuple(_thread(thread_id))
            assert final is not None
            checkpoint = self.checkpointer.serde.dumps_typed(
                {"checkpoint": final.checkpoint, "metadata": final.metadata}
            )
        return {"output": output, "checkpoint": checkpoint}

    def _write(
        self, thread_id: str, base: Optional[CheckpointTuple], typed: Sequence[Any]
    ) -> None:
        """Write the committed final state to the thread, once, as the child
        of the checkpoint the run started from."""
        assert self.checkpointer is not None
        data = self.checkpointer.serde.loads_typed((typed[0], typed[1]))
        checkpoint, metadata = data["checkpoint"], data["metadata"]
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
        kind, options = _marking(name, node.metadata)
        policies = list(node.retry_policy or ())
        if policies and kind != COMPUTE:
            raise DoryError(
                Reason.UNSUPPORTED,
                f"{name}: a retry_policy on a node that is not a compute node",
            )
        bound = node.bound
        function = getattr(bound, "func", None) or bound  # the node's own function
        if kind == DB:
            database_url = self.runtime.config.database_url

            def db_node(state: Any, config: RunnableConfig) -> Any:
                def invoke(session: Session, a: tuple[Any, ...], kw: dict[str, Any]) -> Any:
                    token = _session.set(session)
                    try:
                        return _refuse_interrupt(name, lambda: bound.invoke(a[0], config))
                    finally:
                        _session.reset(token)

                lineage = _lineage.get()
                update = dory.run_db_step(
                    name, invoke, (state,), {}, database_url, lineage.parents(state)
                )
                lineage.wrote(update, dory.sources_of(update))
                return update

            wrapper: Callable[..., Any] = db_node
        elif kind == COMPUTE:
            retry = _retry(name, policies)

            def compute_node(state: Any, config: RunnableConfig) -> Any:
                def step(s: Any) -> Any:
                    return _refuse_interrupt(name, lambda: bound.invoke(s, config))

                step.__wrapped__ = function  # type: ignore[attr-defined]  # the contract version digests the node's code
                lineage = _lineage.get()
                update = dory.run_compute_step(
                    name, options, step, (state,), {}, retry, lineage.parents(state)
                )
                lineage.wrote(update, dory.sources_of(update))
                return update

            wrapper = compute_node
        else:

            def code_node(state: Any, config: RunnableConfig) -> Any:
                lineage = _lineage.get()
                update = _refuse_interrupt(name, lambda: bound.invoke(state, config))
                lineage.wrote(update, lineage.parents(state))
                return update

            wrapper = code_node
        return node.copy({"bound": RunnableLambda(wrapper, name=name), "retry_policy": None})


_OWN_KEYS = frozenset({"thread_id", "checkpoint_ns", "checkpoint_id", "checkpoint_map", "dory_workflow_id"})


class _Lineage:
    """The step calls that wrote each state key in one run of the graph."""

    def __init__(self) -> None:
        self._writers: dict[str, set[StepKey]] = {}
        self._anywhere: set[StepKey] = set()  # the writers of updates whose keys are not known

    def parents(self, state: Any) -> set[StepKey]:
        """The writers of the keys of the state a node gets: its parents."""
        keys = set(state) if isinstance(state, Mapping) else None
        found = set(self._anywhere)
        for key, writers in self._writers.items():
            if keys is None or key in keys:
                found |= writers
        return found

    def wrote(self, update: Any, writers: set[StepKey]) -> None:
        """A node returned update; writers are the steps it carries."""
        if not writers:
            return
        keys = _written(update)
        if keys is None:
            self._anywhere |= writers
            return
        for key in keys:
            self._writers.setdefault(key, set()).update(writers)


# The lineage of the run of the graph in progress, set by DoryGraph._run.
_lineage: contextvars.ContextVar[_Lineage] = contextvars.ContextVar("dory_lineage")


def _written(update: Any) -> Optional[set[str]]:
    """The state keys a node's update writes; None when that is not known."""
    if update is None:
        return set()
    if isinstance(update, Mapping):
        return set(update)
    if isinstance(update, Command):
        return _written(update.update) if update.update is not None else set()
    if isinstance(update, (list, tuple)):
        keys: set[str] = set()
        for item in update:
            if isinstance(item, tuple) and len(item) == 2 and isinstance(item[0], str):
                keys.add(item[0])  # a (key, value) pair of Command.update
                continue
            written = _written(item)
            if written is None:
                return None
            keys |= written
        return keys
    return None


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
        refuse("a graph-wide retry_policy (give it to the compute nodes)")
    if compiled.interrupt_before_nodes or compiled.interrupt_after_nodes:
        refuse("interrupts before or after nodes")
    for name, node in compiled.nodes.items():
        if node.subgraphs:
            refuse(f"{name}: a subgraph")
        if node.cache_policy is not None:
            refuse(f"{name}: a cache_policy")


def _marking(
    name: str, metadata: Optional[Mapping[str, Any]]
) -> tuple[Optional[str], DoryStepOptions]:
    """A node's marking: its kind and its compute step options."""
    value = (metadata or {}).get("dory")
    if value is None:
        return None, {}
    if value in (DB, COMPUTE):
        return value, {}
    if isinstance(value, Mapping):
        kind = value.get("kind")
        keys = {"kind"} | ({"version"} if kind == COMPUTE else set())
        if kind in (DB, COMPUTE) and set(value) <= keys:
            options: DoryStepOptions = {}
            if "version" in value:
                options["version"] = str(value["version"])
            return kind, options
    raise DoryError(
        Reason.UNSUPPORTED,
        f'{name}: node metadata "dory" must be "db", "compute" or'
        ' {"kind": "db" or "compute", "version": ...}',
    )


def _retry(name: str, policies: list[GraphRetryPolicy]) -> RetryPolicy:
    """A compute node's LangGraph RetryPolicy as Dory's (Dory §7.3): Dory
    retries the step, and every try counts against the step budget.
    max_interval and jitter have no counterpart."""
    if not policies:
        return RetryPolicy()
    if len(policies) > 1:
        raise DoryError(Reason.UNSUPPORTED, f"{name}: more than one retry_policy")
    policy = policies[0]
    return RetryPolicy(
        retries_allowed=True,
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


def _refuse_interrupt(name: str, call: Callable[[], Any]) -> Any:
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
