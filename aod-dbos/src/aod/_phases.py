"""The three phases of a round (design §4.1). LifecycleController._run_round
calls them in order through its validate(), repair() and prepare() methods:

    committed = ValidatePhase(ctx).run(trace)       # replay only
    committed = RepairPhase(ctx).run(spec, ...)     # body in V
    candidate = PreparePhase(ctx).run(spec, ...)    # body again, in W

validate replays the candidate trace in V without running the body. repair
runs the body in V and stops it at the first compute miss, after rolling V
back. prepare then runs the body again from the top: db tasks in W segments,
computes from the memo or the model with no transaction open. Only validate
and repair commit; prepare returns the candidate for the next round.

Every task call is also a step of the AgentBridge, named after the round,
the phase and what was done ("r2 VALIDATE replay 3:read_refund_total"); on
DBOS it is the DBOS step "AoD r2 VALIDATE replay 3:read_refund_total".
"""

from __future__ import annotations

import copy
import dataclasses
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, TypeVar, Union

from ._binding import BusinessTx, DatabaseBinding, is_conflict_sqlstate
from ._bridge import AgentBridge
from ._codec import Canonicalizer
from ._config import AodConfig
from ._errors import (
    AodError,
    CanonicalError,
    EarlyEnd,
    EndRound,
    NeedsPrepare,
    Reason,
    RetryableDbError,
    RoundSignal,
    TaskError,
)
from ._log import TaskLog, Trace
from ._memo import MemoKey, MemoStore
from ._requests import BudgetKind, RequestManager
from ._types import (
    IsolationLevel,
    Outcome,
    RequestHandle,
    RequestStatus,
    RetryPolicy,
    TaskCall,
    TaskKind,
    TaskResult,
    WorkflowSpec,
)

R = TypeVar("R")

# Part of every memo contract version (§7.1).
AOD_VERSION = "aod/1.6-skeleton"
# Savepoint taken when V begins; a business failure rolls back to it (§8.4).
ROUND_START = "aod_round_start"


@dataclass(eq=False)
class RoundState:
    """State of one round, shared by its phases and the scheduler."""

    round_no: int
    handle: RequestHandle
    log: TaskLog = field(default_factory=TaskLog)  # prepare starts a fresh one
    v: Optional[BusinessTx] = None
    w: Optional[BusinessTx] = None
    w_count: int = 0
    next_seq: int = 0  # task call sequence, reset for each run of the body (§3.3)
    executing: Optional[TaskCall] = None  # task whose function is running now
    db_handle: Any = None  # of the running db task: ControlledSession or ControlledConnection
    lock: threading.RLock = field(default_factory=threading.RLock)


class DeviationTracker:
    """Counts deviations per (task name, canonical input) over all rounds of
    a request; past the limit the request fails with NONDETERMINISTIC_TASK (§8.6)."""

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._counts: dict[tuple[str, bytes], int] = {}

    def record(self, call: TaskCall) -> None:
        k = (call.name, call.input_bytes)
        self._counts[k] = self._counts.get(k, 0) + 1
        if self._counts[k] >= self._limit:
            raise AodError(
                Reason.NONDETERMINISTIC_TASK,
                f"{call.name} deviated {self._counts[k]} times with the same input",
                task_key=str(call.key),
            )


@dataclass(frozen=True)
class Committed:
    outcome: Outcome
    round_no: int


RoundResult = Union[Committed, Trace]


@dataclass(frozen=True)
class BodyResult:
    """How one run of the body ended: an outcome (a value or a business
    failure, §8.4), or an unhandled non-business error."""

    outcome: Optional[Outcome] = None
    error: Optional[Exception] = None


@dataclass(eq=False)
class PhaseContext:
    """What every phase of one round shares."""

    state: RoundState
    binding: DatabaseBinding
    memo: MemoStore
    requests: RequestManager
    canon: Canonicalizer
    config: AodConfig
    bridge: AgentBridge
    deviations: DeviationTracker

    def run_body(
        self, spec: WorkflowSpec, args: tuple[Any, ...], kwargs: dict[str, Any]
    ) -> BodyResult:
        """Run the body once on fresh copies of its arguments. Round signals
        and AodError pass through; other exceptions become the result."""
        body_args, body_kwargs = copy.deepcopy((args, kwargs))
        try:
            value = spec.body(*body_args, **body_kwargs)
        except (RoundSignal, AodError):
            raise
        except Exception as exc:
            business = self._business_outcome(spec, exc)
            return BodyResult(error=exc) if business is None else BodyResult(outcome=business)
        return BodyResult(outcome=Outcome("value", self.canon.result_bytes(value)))

    def step(
        self,
        phase: str,
        action: str,
        call: Optional[TaskCall],
        fn: Callable[[], R],
        retry: Optional[RetryPolicy] = None,
    ) -> R:
        """Run fn as the bridge step "r<n> <phase> <action> [<task key>]"."""
        return self.bridge.step(self._name(phase, action, call), fn, retry)

    def record(self, phase: str, action: str, call: Optional[TaskCall] = None) -> None:
        """Record, through the bridge, something done without executing a task."""
        self.bridge.record(self._name(phase, action, call))

    def execute_db(self, tx: BusinessTx, call: TaskCall) -> TaskResult:
        """Run one db task in tx. Each execution gets fresh copies of the
        arguments, and the task's aod.sql_session() or aod.cursor() reaches
        the binding's controlled handle."""
        st = self.state
        inv = call.invocation

        def runner(db_handle: Any) -> Any:
            st.db_handle, st.executing = db_handle, call
            try:
                return inv.fn(*copy.deepcopy(inv.args), **copy.deepcopy(inv.kwargs))
            finally:
                st.db_handle, st.executing = None, None

        return self.binding.run_in_savepoint(tx, call, runner)

    def memo_hit(self, call: TaskCall) -> Optional[TaskResult]:
        """The memoized result of this exact compute call, if any (§7)."""
        output = self.memo.get(self.state.handle, self.memo_key(call), call.input_bytes)
        return None if output is None else TaskResult(value=output)

    def memo_key(self, call: TaskCall) -> MemoKey:
        handle = self.state.handle
        # FAKE: the semantic-configuration fingerprint of §7.1 is not included.
        contract = f"{call.version}|{AOD_VERSION}|{self.canon.codec.name}"
        return MemoKey(
            handle.tenant_id,
            handle.request_id,
            call.name,
            contract,
            self.canon.digest(call.input_bytes),
        )

    def commit(self, phase: str, outcome: Outcome) -> Committed:
        """Commit V with its terminal state (§8.3). A business failure first
        undoes the round's writes and is committed as FAILED (§8.4)."""
        st = self.state
        assert st.v is not None
        self.bridge.check_before_commit(st.handle.request_id)
        self.record(phase, "commit")
        if outcome.kind == "business_error":
            self.binding.rollback_to_savepoint(st.v, ROUND_START)
            self.binding.commit(
                st.v, st.handle, RequestStatus.FAILED, outcome, Reason.BUSINESS_ERROR
            )
        else:
            self.binding.commit(st.v, st.handle, RequestStatus.COMMITTED, outcome)
        return Committed(outcome, st.round_no)

    def _business_outcome(self, spec: WorkflowSpec, exc: Exception) -> Optional[Outcome]:
        """Only a db task's error result re-raised by the body, or a declared
        business exception, is a business failure (§8.4)."""
        if isinstance(exc, TaskError):
            data: dict[str, Any] = {
                "kind": "task_error",
                "task_key": exc.task_key,
                "error": dataclasses.asdict(exc.error),
            }
        elif spec.business_errors and isinstance(exc, spec.business_errors):
            data = {
                "kind": "declared",
                "type": f"{type(exc).__module__}.{type(exc).__qualname__}",
                "args": list(exc.args),
            }
        else:
            return None
        return Outcome("business_error", self.canon.result_bytes(data))

    def _name(self, phase: str, action: str, call: Optional[TaskCall]) -> str:
        name = f"r{self.state.round_no} {phase} {action}"
        return f"{name} {call.key}" if call is not None else name


class ValidatePhase:
    """Phase 1 (§4.2): replay the candidate's db tasks in V and compare the
    results. The body does not run; compute entries are taken from the trace."""

    label = "VALIDATE"

    def __init__(self, ctx: PhaseContext) -> None:
        self.ctx = ctx

    def run(self, trace: Trace) -> Optional[Committed]:
        """Commit when every replayed result matches and the trace is
        complete. Otherwise return None; the replayed entries stay in the
        log, unclaimed, for repair to claim."""
        ctx, st = self.ctx, self.ctx.state
        assert st.v is not None
        v = st.v
        for entry in trace.entries:
            call = entry.call
            if call.kind is TaskKind.COMPUTE:
                if entry.result.is_error:
                    return None  # an error is not reusable
                ctx.record(self.label, "reuse", call)
                st.log.add_replayed(call, entry.result)
                continue
            try:
                out = ctx.step(self.label, "replay", call, lambda: ctx.execute_db(v, call))
            except RetryableDbError as exc:
                raise EndRound(exc.sqlstate) from exc
            st.log.add_replayed(call, out)
            if not out.same_as(entry.result):
                ctx.record(self.label, "differs", call)
                ctx.deviations.record(call)
                return None  # deviation point
        if trace.complete and trace.outcome is not None:
            return ctx.commit(self.label, trace.outcome)
        return None


class RepairPhase:
    """Phase 2 (§4.3): run the body from the top in V. Tasks that validate
    already ran this round are claimed from the log; new db tasks run in V;
    computes come from the memo. The first compute miss rolls V back and
    stops the body, and prepare takes over (§4.4)."""

    label = "REPAIR"

    def __init__(self, ctx: PhaseContext) -> None:
        self.ctx = ctx

    def run(
        self, spec: WorkflowSpec, args: tuple[Any, ...], kwargs: dict[str, Any]
    ) -> Optional[Committed]:
        """Commit and return Committed, or return None when prepare must run."""
        ctx = self.ctx
        ctx.record(self.label, "start body")
        try:
            result = ctx.run_body(spec, args, kwargs)
        except NeedsPrepare:
            return None
        if result.error is not None:
            # Unhandled non-business error while still in V: the request fails (§8.4).
            raise AodError(
                Reason.BODY_ERROR, repr(result.error), round_no=ctx.state.round_no
            ) from result.error
        assert result.outcome is not None
        ctx.state.log.require_all_claimed()
        return ctx.commit(self.label, result.outcome)

    def handle(self, call: TaskCall) -> TaskResult:
        """One task call of the body: claim, run in V, memo hit, or stop."""
        ctx, log = self.ctx, self.ctx.state.log
        if log.next_unclaimed_matches(call):
            result = log.claim(call).result
            ctx.record(self.label, "claim", call)
            return result
        log.require_all_claimed()  # unclaimed entries and a new task: nondeterministic
        if call.kind is TaskKind.DB:
            return log.add(call, self._run_db(call)).result
        hit = ctx.memo_hit(call)
        if hit is not None:
            ctx.record(self.label, "memo-hit", call)
            return log.add(call, hit).result
        ctx.record(self.label, "memo-miss", call)
        self._leave_v()
        raise NeedsPrepare(str(call.key))

    def _run_db(self, call: TaskCall) -> TaskResult:
        ctx, st = self.ctx, self.ctx.state
        assert st.v is not None
        v = st.v
        try:
            return ctx.step(self.label, "run", call, lambda: ctx.execute_db(v, call))
        except RetryableDbError as exc:
            raise EndRound(exc.sqlstate) from exc

    def _leave_v(self) -> None:
        """Roll V back, confirmed, before any real compute (§4.4)."""
        st = self.ctx.state
        assert st.v is not None
        self.ctx.record(self.label, "→ PREPARE")
        tx, st.v = st.v, None
        self.ctx.binding.rollback_confirmed(tx)


class PreparePhase:
    """Phase 3 (§4.4, §4.5): run the body again from the top with a fresh
    log. db tasks run in W segments, each of which first replays this run's
    writes; computes come from the memo or the model, with no transaction
    open. Never commits: the log becomes the next round's candidate."""

    label = "PREPARE"

    def __init__(self, ctx: PhaseContext) -> None:
        self.ctx = ctx

    def run(
        self, spec: WorkflowSpec, args: tuple[Any, ...], kwargs: dict[str, Any]
    ) -> Trace:
        """Return the candidate trace: complete when the body returned or
        failed with a business error, incomplete otherwise."""
        ctx, st = self.ctx, self.ctx.state
        assert st.v is None  # repair rolled V back
        st.log, st.next_seq = TaskLog(), 0
        ctx.record(self.label, "start body")
        try:
            result = ctx.run_body(spec, args, kwargs)
        except EarlyEnd:
            # W replay deviated or a W segment failed twice (§4.5).
            ctx.record(self.label, "early-end")
            return st.log.snapshot(None, complete=False)
        finally:
            self._close_w_segment()
        if result.error is not None:
            # Only a candidate; the next round's V judges it again (§8.4).
            ctx.record(self.label, "candidate-incomplete")
            return st.log.snapshot(None, complete=False)
        ctx.record(self.label, "candidate")
        return st.log.snapshot(result.outcome, complete=True)

    def handle(self, call: TaskCall) -> TaskResult:
        """One task call of the body: run in W, memo hit, or real compute."""
        ctx, log = self.ctx, self.ctx.state.log
        if call.kind is TaskKind.DB:
            return log.add(call, self._run_db(call)).result
        hit = ctx.memo_hit(call)
        if hit is not None:
            ctx.record(self.label, "memo-hit", call)
            return log.add(call, hit).result
        ctx.record(self.label, "memo-miss", call)
        result, exc = self._compute(call)
        log.add(call, result)
        if exc is not None:
            raise exc  # logged but never memoized (§7.3)
        return result

    def _run_db(self, call: TaskCall) -> TaskResult:
        ctx = self.ctx
        for attempt in range(2):  # a conflicting W segment is reopened once (§4.5)
            try:
                w = self._w_segment()
                return ctx.step(self.label, "run", call, lambda: ctx.execute_db(w, call))
            except RetryableDbError as exc:
                self._close_w_segment()
                if attempt == 0 and is_conflict_sqlstate(exc.sqlstate):
                    continue
                raise EarlyEnd(f"W segment failed with {exc.sqlstate}") from exc
        raise AssertionError("unreachable")

    def _compute(self, call: TaskCall) -> tuple[TaskResult, Optional[BaseException]]:
        """Close the W segment, reserve budget, call the model as a bridge
        step with the task's retry policy, and persist the memo (§7.3)."""
        ctx, st = self.ctx, self.ctx.state
        self._close_w_segment()  # no transaction is open during a real compute (§1.2)
        ctx.requests.check_epoch_and_reserve_budget(st.handle, BudgetKind.COMPUTE)
        inv = call.invocation

        def model_call() -> bytes:
            st.executing = call
            try:
                return ctx.canon.result_bytes(inv.fn(*inv.args, **inv.kwargs))
            finally:
                st.executing = None

        try:
            output = ctx.step(self.label, "compute", call, model_call, inv.retry)
        except Exception as exc:
            return TaskResult(error=_compute_error(exc)), exc
        output = ctx.memo.put(st.handle, ctx.memo_key(call), call.input_bytes, output)
        return TaskResult(value=output), None

    def _w_segment(self) -> BusinessTx:
        """Return the open W segment, or open one and replay this run's
        write tasks into it first (§4.5)."""
        ctx, st = self.ctx, self.ctx.state
        if st.w is not None:
            return st.w
        st.w_count += 1
        ctx.record(self.label, f"begin W{st.w_count}")
        w = st.w = ctx.binding.begin(IsolationLevel.REPEATABLE_READ, label=f"W{st.w_count}")
        try:
            for entry in st.log.write_entries():
                call = entry.call
                out = ctx.step(self.label, "w-replay", call, lambda: ctx.execute_db(w, call))
                if not out.same_as(entry.result):
                    ctx.record(self.label, "differs", call)
                    ctx.deviations.record(call)
                    raise EarlyEnd(f"W replay deviated at {call.key}")
        except BaseException:
            self._close_w_segment()
            raise
        return w

    def _close_w_segment(self) -> None:
        st = self.ctx.state
        if st.w is not None:
            tx, st.w = st.w, None
            self.ctx.binding.rollback(tx)


# The phases that run the body; TaskScheduler hands each task call to one of them.
BodyPhase = Union[RepairPhase, PreparePhase]


def _compute_error(exc: BaseException) -> CanonicalError:
    text = str(exc).strip()
    return CanonicalError(
        category=type(exc).__name__,
        sqlstate=None,
        constraint=None,
        object_name=None,
        message=text.splitlines()[0] if text else type(exc).__name__,
    )
