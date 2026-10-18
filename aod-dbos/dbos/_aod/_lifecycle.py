"""Lifecycle controller: one request from claim to committed result
(design §2.4, §4, §8).

The controller works at the level of the request: it claims the request,
keeps its lease, runs rounds until one commits or a budget runs out,
decides what each round starts from, and returns the committed result.
What happens inside a round (prepare, validate, repair) is Round's.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, Optional

from ._binding import DatabaseBinding
from ._codec import Canonicalizer
from ._config import AodConfig
from ._errors import AodError, EndRound, Nondeterminism, Reason
from ._log import Trace
from ._memo import MemoStore
from ._requests import BudgetKind, Claim, LeaseKeeper, RequestManager
from ._round import Committed, DeviationTracker, Round
from ._types import Outcome, RequestHandle, RequestStatus, WorkflowSpec

if TYPE_CHECKING:
    from .._context import DBOSContext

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
        config: AodConfig,
        binding: DatabaseBinding,
        memo: MemoStore,
        requests: RequestManager,
        canon: Canonicalizer,
        executor_id: str,
    ) -> None:
        self._config = config
        self._binding = binding
        self._memo = memo
        self._requests = requests
        self._canon = canon
        self._executor_id = executor_id
        self._lease = LeaseKeeper(requests)
        self._lock = threading.Lock()
        self._active: set[str] = set()

    def run(
        self,
        spec: WorkflowSpec,
        request_id: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        dbos_ctx: DBOSContext,
    ) -> Any:
        """Execute one request to a committed result (§2.5). DBOS calls it
        each time it runs the workflow: first, on a retry, and after a crash."""
        input_bytes = self._canon.input_bytes(args, kwargs)
        with self._exclusive(request_id):
            claim = self._requests.claim(
                request_id, spec.name, input_bytes, self._executor_id
            )
            if claim.status is not RequestStatus.RUNNING:
                return self._deliver_terminal(request_id, claim)
            if claim.handle is None:
                raise AodError(Reason.RUNNING_ELSEWHERE, request_id=request_id)
            with self._lease.keep(claim.handle):
                return self._run_rounds(spec, claim.handle, args, kwargs, dbos_ctx)

    def _run_rounds(
        self,
        spec: WorkflowSpec,
        handle: RequestHandle,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        dbos_ctx: DBOSContext,
    ) -> Any:
        """Rounds until one commits (§4.1). Each round is prepare → validate
        → repair; a round after a conflict skips prepare and validates the
        same candidate again (§4.7)."""
        deviations = DeviationTracker(self._config.max_step_deviations)
        trace: Optional[Trace] = None  # None: the next round starts with prepare
        strikes, round_no = 0, 0
        try:
            while True:
                round_no += 1
                self._requests.check_epoch_and_reserve_budget(handle, BudgetKind.ROUND)
                rnd = Round(
                    round_no=round_no,
                    handle=handle,
                    spec=spec,
                    args=args,
                    kwargs=kwargs,
                    dbos_ctx=dbos_ctx,
                    binding=self._binding,
                    memo=self._memo,
                    requests=self._requests,
                    canon=self._canon,
                    config=self._config,
                    deviations=deviations,
                )
                try:
                    committed = self._run_round(rnd, trace)
                except EndRound:
                    # 40001/40P01/timing in V: validate the same candidate again.
                    trace = rnd.candidate
                    time.sleep(self._config.conflict_backoff_seconds * round_no)
                    continue
                except Nondeterminism as exc:
                    strikes += 1
                    if strikes > 1:
                        raise AodError(
                            Reason.NONDETERMINISTIC_BODY, str(exc), round_no=round_no
                        ) from exc
                    trace = None
                    continue
                if committed is not None:
                    return self._deliver(handle.request_id, committed.outcome)
                trace = None  # repair stopped at a compute the memo does not have
        except AodError as exc:
            exc.request_id = exc.request_id or handle.request_id
            if exc.reason not in _NOT_RECORDED:
                self._requests.mark_failed(handle, exc.reason, exc.sqlstate)
            raise

    def _run_round(self, rnd: Round, trace: Optional[Trace]) -> Optional[Committed]:
        with rnd.entered():
            if trace is None:
                trace = rnd.prepare()
            committed = rnd.validate(trace)
            if committed is None:
                committed = rnd.repair()
            return committed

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
