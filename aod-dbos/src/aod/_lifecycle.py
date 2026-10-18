"""Lifecycle controller: execution rights and rounds (design §2.4, §4, §8)."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Optional

from ._binding import DatabaseBinding
from ._bridge import AgentBridge
from ._codec import Canonicalizer
from ._config import AodConfig
from ._errors import AodError, EndRound, Nondeterminism, Reason
from ._log import Trace
from ._memo import MemoStore
from ._phases import (
    ROUND_START,
    Committed,
    DeviationTracker,
    PhaseContext,
    PreparePhase,
    RepairPhase,
    RoundResult,
    RoundState,
    ValidatePhase,
)
from ._requests import BudgetKind, Claim, LeaseKeeper, RequestManager
from ._scheduler import TaskScheduler
from ._scope import RoundScope, enter_scope
from ._types import IsolationLevel, Outcome, RequestHandle, RequestStatus, WorkflowSpec

# Failures that are recorded as FAILED. The others are not ours to record:
# the outcome is unknown, another executor owns the request, or the failure
# was already committed through V.
_NOT_RECORDED = frozenset(
    {
        Reason.UNKNOWN_OUTCOME,
        Reason.LOST_OWNERSHIP,
        Reason.RUNNING_ELSEWHERE,
        Reason.CANCELLED,
        Reason.BUSINESS_ERROR,
        Reason.INPUT_MISMATCH,
    }
)


class LifecycleController:
    def __init__(
        self,
        *,
        owner: object,
        config: AodConfig,
        binding: DatabaseBinding,
        memo: MemoStore,
        requests: RequestManager,
        canon: Canonicalizer,
        bridge: AgentBridge,
        lease_keeper: LeaseKeeper,
    ) -> None:
        self._owner = owner
        self._config = config
        self._binding = binding
        self._memo = memo
        self._requests = requests
        self._canon = canon
        self._bridge = bridge
        self._lease = lease_keeper
        self._lock = threading.Lock()
        self._active: set[str] = set()

    def run(
        self,
        spec: WorkflowSpec,
        request_id: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> Any:
        """Execute one request to a committed result (§2.5). Called by AoD.run;
        a retry or a framework's recovery calls it again with the same request_id."""
        input_bytes = self._canon.input_bytes(args, kwargs)
        with self._exclusive(request_id):
            claim = self._requests.claim(
                request_id, spec.name, input_bytes, self._bridge.executor_id()
            )
            if claim.status is not RequestStatus.RUNNING:
                return self._deliver_terminal(request_id, claim)
            if claim.handle is None:
                raise AodError(Reason.RUNNING_ELSEWHERE, request_id=request_id)
            # A new execution of the request (after a crash or a retry): let
            # the framework prepare for it before the first round.
            self._bridge.start_request(request_id)
            with self._lease.keep(claim.handle):
                return self._run_rounds(spec, claim.handle, args, kwargs)

    def _run_round(
        self,
        spec: WorkflowSpec,
        handle: RequestHandle,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        trace: Trace,
        round_no: int,
        deviations: DeviationTracker,
    ) -> RoundResult:
        """One round (§4.1): ① validate, ② repair, ③ prepare. The round ends
        at the first phase that commits; prepare returns the next candidate."""
        rnd = self._new_round(handle, round_no, deviations)
        try:
            with enter_scope(rnd):
                committed = self.validate(rnd, trace)
                if committed is not None:
                    return committed
                committed = self.repair(rnd, spec, args, kwargs)
                if committed is not None:
                    return committed
                return self.prepare(rnd, spec, args, kwargs)
        finally:
            self._end_round(rnd)

    def validate(self, rnd: RoundScope, trace: Trace) -> Optional[Committed]:
        """① Open V and replay the candidate trace in it (§4.2). Commits when
        every result matches and the trace is complete; otherwise returns
        None and V stays open for repair."""
        st = rnd.state
        rnd.ctx.record(ValidatePhase.label, "begin V")
        st.v = self._binding.begin(IsolationLevel.SERIALIZABLE, label="V")
        self._binding.savepoint(st.v, ROUND_START)  # for business failures (§8.4)
        return ValidatePhase(rnd.ctx).run(trace)

    def repair(
        self,
        rnd: RoundScope,
        spec: WorkflowSpec,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> Optional[Committed]:
        """② Run the body from the top in the same V (§4.3). Commits when the
        body finishes without a compute miss; otherwise V has been rolled
        back and None is returned."""
        phase = RepairPhase(rnd.ctx)
        rnd.scheduler.phase = phase
        return phase.run(spec, args, kwargs)

    def prepare(
        self,
        rnd: RoundScope,
        spec: WorkflowSpec,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> Trace:
        """③ Run the body again from the top: db tasks in W segments, real
        computes with no transaction open (§4.4, §4.5). Never commits;
        returns the candidate trace for the next round."""
        phase = PreparePhase(rnd.ctx)
        rnd.scheduler.phase = phase
        return phase.run(spec, args, kwargs)

    def _new_round(
        self, handle: RequestHandle, round_no: int, deviations: DeviationTracker
    ) -> RoundScope:
        ctx = PhaseContext(
            state=RoundState(round_no, handle),
            binding=self._binding,
            memo=self._memo,
            requests=self._requests,
            canon=self._canon,
            config=self._config,
            bridge=self._bridge,
            deviations=deviations,
        )
        return RoundScope(self._owner, ctx, TaskScheduler(ctx))

    def _end_round(self, rnd: RoundScope) -> None:
        """Roll back whatever is still open: V after an error, or a W segment."""
        st = rnd.state
        if st.v is not None:
            self._binding.rollback(st.v)
        if st.w is not None:
            self._binding.rollback(st.w)

    def _run_rounds(
        self,
        spec: WorkflowSpec,
        handle: RequestHandle,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> Any:
        deviations = DeviationTracker(self._config.max_task_deviations)
        trace, strikes, round_no = Trace.empty(), 0, 0
        try:
            while True:
                round_no += 1
                self._requests.check_epoch_and_reserve_budget(handle, BudgetKind.ROUND)
                try:
                    result = self._run_round(
                        spec, handle, args, kwargs, trace, round_no, deviations
                    )
                except EndRound:
                    # 40001/40P01/timing: keep the round-start trace (§4.7).
                    time.sleep(self._config.conflict_backoff_seconds * round_no)
                    continue
                except Nondeterminism as exc:
                    strikes += 1
                    if strikes > 1:
                        raise AodError(
                            Reason.NONDETERMINISTIC_BODY, str(exc), round_no=round_no
                        ) from exc
                    trace = Trace.empty()
                    continue
                if isinstance(result, Committed):
                    return self._deliver(handle.request_id, result.outcome)
                trace = result
        except AodError as exc:
            exc.request_id = exc.request_id or handle.request_id
            if exc.reason not in _NOT_RECORDED:
                self._requests.mark_failed(handle, exc.reason, exc.sqlstate)
            raise

    def _deliver(self, request_id: str, outcome: Outcome) -> Any:
        data = self._canon.decode(outcome.payload)
        if outcome.kind == "value":
            return data
        raise AodError(Reason.BUSINESS_ERROR, request_id=request_id, detail=data)

    def _deliver_terminal(self, request_id: str, claim: Claim) -> Any:
        """A retry or recovery of a finished request returns its saved
        state without executing anything (§1.2, §6.1)."""
        if claim.outcome is not None:
            return self._deliver(request_id, claim.outcome)
        if claim.status is RequestStatus.CANCELLED:
            raise AodError(Reason.CANCELLED, request_id=request_id)
        raise AodError(claim.failure_reason or Reason.BODY_ERROR, request_id=request_id)

    @contextmanager
    def _exclusive(self, request_id: str) -> Iterator[None]:
        """Same-owner re-entry may bump the epoch only when no round of the
        request is still running in this process (§8.2)."""
        with self._lock:
            if request_id in self._active:
                raise AodError(
                    Reason.RUNNING_ELSEWHERE,
                    "a round of this request is still running in this process",
                    request_id=request_id,
                )
            self._active.add(request_id)
        try:
            yield
        finally:
            with self._lock:
                self._active.discard(request_id)
