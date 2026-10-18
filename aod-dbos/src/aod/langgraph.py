"""AoD in LangGraph, and the only module that imports langgraph (the
`langgraph` extra).

An AoD transaction runs inside one LangGraph node or functional @task: the
node calls an @aod.workflow() function and returns its committed result.
LangGraph checkpoints the node's output only after the node returns, so
nothing uncommitted reaches the graph state.

    aod = LangGraphAoD(engine=create_engine(DSN), tenant_id="shop")   # or conninfo=DSN

    @aod.transaction()                   # db task, written with aod.sql_session()
    @aod.compute(version="review-v1")    # compute task (model call)
    @aod.workflow()                      # AoD transaction, called from a node

    def refund_node(state):
        return {"decision": refund_agent(state["customer_id"], state["order_id"])}

Every task call is written to the graph's "custom" stream as {"aod": name},
so graph.stream(..., stream_mode="custom") shows which phase it ran in.
"""

from __future__ import annotations

import functools
import inspect
from typing import Any, Callable, Optional, TypeVar

from langgraph.config import get_stream_writer
from langgraph.errors import GraphBubbleUp
from langgraph.runtime import get_runtime

from ._api import AoD
from ._bridge import PlainBridge
from ._config import AodConfig
from ._errors import AodError, Reason
from ._types import RetryPolicy

F = TypeVar("F", bound=Callable[..., Any])
R = TypeVar("R")


class LangGraphAoD(AoD):
    """AoD whose transactions run inside LangGraph nodes. Tasks called outside
    an AoD transaction run as in plain AoD: a compute is a direct call, a db
    task a transaction of its own."""

    def __init__(
        self,
        config: Optional[AodConfig] = None,
        /,
        *,
        executor_id: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """`executor_id` names this worker as the request owner. Give a stable
        name so that a restarted worker resumes its requests at once, instead
        of waiting for the old lease to expire (§8.2). The database (engine=
        or conninfo=) and other keywords as for AoD."""
        super().__init__(config, bridge=LangGraphBridge(executor_id), **kwargs)

    def workflow(
        self,
        *,
        name: Optional[str] = None,
        business_errors: tuple[type[BaseException], ...] = (),
    ) -> Callable[[F], F]:
        """Declare an AoD transaction, to be called from inside a LangGraph node
        or functional @task. Each call runs the body as one AoD transaction and
        returns its committed result, or raises AodError.

        The request id is "<thread_id>/<task_id>/<workflow name>". It stays the
        same when LangGraph retries the node or resumes the thread after a
        crash, and is new for every new execution of the node, so a node calls
        each AoD workflow at most once. The body must not use interrupt(),
        Command or LangGraph @task functions: LangGraph would act on them, or
        persist their results, before the AoD transaction commits.
        `business_errors` lists exception types that, unhandled, are
        committed as FAILED through V (§8.4).
        """

        def decorator(body: F) -> F:
            if inspect.iscoroutinefunction(body):
                raise AodError(Reason.UNSUPPORTED, "async AoD workflows")
            workflow_name = name or body.__qualname__
            guarded = _without_graph_control(body)

            @functools.wraps(body)
            def entry(*args: Any, **kwargs: Any) -> Any:
                return self.run(
                    _request_id(workflow_name), guarded, args, kwargs,
                    name=workflow_name, business_errors=business_errors,
                )

            return entry  # type: ignore[return-value]

        return decorator


class LangGraphBridge(PlainBridge):
    """AgentBridge in LangGraph. AoD tasks are not LangGraph tasks, so
    LangGraph replays none of them and there is nothing to skip or check.
    Steps and records also go to the graph's custom stream."""

    def step(
        self, name: str, fn: Callable[[], R], retry: Optional[RetryPolicy] = None
    ) -> R:
        _emit(name)
        return super().step(name, fn, retry)

    def record(self, name: str) -> None:
        _emit(name)
        super().record(name)


def _request_id(workflow_name: str) -> str:
    """The AoD request of this workflow call in the running LangGraph task."""
    try:
        runtime = get_runtime()
    except RuntimeError:  # not inside a LangGraph run
        runtime = None
    info = runtime.execution_info if runtime is not None else None
    if info is None:
        raise AodError(
            Reason.UNSUPPORTED, "an AoD workflow is called from a LangGraph node or task"
        )
    parts = (info.thread_id, info.task_id) if info.thread_id else (info.task_id,)
    return "/".join((*parts, workflow_name))


def _without_graph_control(body: F) -> Callable[..., Any]:
    """interrupt() and Command(graph=Command.PARENT) raise GraphBubbleUp to
    pause or redirect the graph. Inside an AoD transaction that would leave
    the request half done, so the request fails instead."""

    @functools.wraps(body)
    def guarded(*args: Any, **kwargs: Any) -> Any:
        try:
            return body(*args, **kwargs)
        except GraphBubbleUp as exc:
            raise AodError(
                Reason.UNSUPPORTED,
                f"{type(exc).__name__} inside an AoD transaction",
            ) from exc

    return guarded


def _emit(name: str) -> None:
    try:
        writer = get_stream_writer()
    except RuntimeError:  # not inside a LangGraph run
        return
    writer({"aod": name})
