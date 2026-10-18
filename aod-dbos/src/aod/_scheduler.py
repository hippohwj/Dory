"""Task scheduler: turns each task call of the body into a TaskCall and hands
it to the phase that is running the body (design §2.4, §4.7)."""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any, Callable, Optional

from ._errors import AodError, Reason, TaskError
from ._types import Invocation, RetryPolicy, TaskCall, TaskKey, TaskKind, TaskResult

if TYPE_CHECKING:
    from ._phases import BodyPhase, PhaseContext


class TaskScheduler:
    def __init__(self, ctx: PhaseContext) -> None:
        self.ctx = ctx
        self.phase: Optional[BodyPhase] = None  # set by LifecycleController.repair / prepare

    def call_task(
        self,
        kind: TaskKind,
        name: str,
        version: Optional[str],
        task_input: tuple[tuple[Any, ...], dict[str, Any]],
        fn: Callable[..., Any],
        key: Optional[TaskKey] = None,
        retry: Optional[RetryPolicy] = None,
    ) -> Any:
        """Returns a decoded copy of the canonical result, or raises TaskError
        for a db task's error result (§3.4, §4.6)."""
        st = self.ctx.state
        if st.executing is not None:
            raise AodError(
                Reason.UNSUPPORTED,
                f"{name} called inside task {st.executing.name}",
                round_no=st.round_no,
            )
        assert self.phase is not None, "the body runs only inside repair or prepare"
        call = self._new_call(kind, name, version, task_input, fn, key, retry)
        with st.lock:
            result = self.phase.handle(call)
        return self._deliver(call, result)

    async def call_task_async(
        self,
        kind: TaskKind,
        name: str,
        version: Optional[str],
        task_input: tuple[tuple[Any, ...], dict[str, Any]],
        fn: Callable[..., Any],
        key: Optional[TaskKey] = None,
        retry: Optional[RetryPolicy] = None,
    ) -> Any:
        """Parallel groups (§3.3): concurrent compute tasks, db tasks serialized
        on the round's single session, members ordered by task key."""
        raise NotImplementedError("FAKE: parallel groups are not implemented yet")

    def _new_call(
        self,
        kind: TaskKind,
        name: str,
        version: Optional[str],
        task_input: tuple[tuple[Any, ...], dict[str, Any]],
        fn: Callable[..., Any],
        key: Optional[TaskKey],
        retry: Optional[RetryPolicy],
    ) -> TaskCall:
        st = self.ctx.state
        args, kwargs = task_input
        input_bytes = self.ctx.canon.input_bytes(args, kwargs)
        task_key = key if key is not None else TaskKey(st.next_seq, name)
        st.next_seq += 1
        if kind is TaskKind.DB:
            # db tasks are re-executed later; keep a private copy of the arguments.
            inv = Invocation(fn, copy.deepcopy(args), copy.deepcopy(kwargs))
        else:
            inv = Invocation(fn, args, kwargs, retry)
        return TaskCall(task_key, kind, name, version, input_bytes, inv)

    def _deliver(self, call: TaskCall, result: TaskResult) -> Any:
        if result.error is not None:
            raise TaskError(result.error, str(call.key))
        assert result.value is not None
        return self.ctx.canon.decode(result.value)
