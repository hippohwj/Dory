"""Lifecycle controller: one Dory workflow from its first execution to its
recorded outcome (design §2.4, §4, §8).

    init_workflow                        # take the workflow for this execution
    attempt 1: prepare
               validate → commit, or repair → validate → ...  (while others commit,
                                                               up to the deadline)
               (early_validation = "repair": a run that found an earlier db step
                changed ends there, and repair runs at once, before any validate)
    attempt 2: prepare again ...                                (max_attempts)

The controller works at the level of the workflow: it records the running
execution's ID, runs attempts until one commits or a budget runs out, and
returns the committed output. What happens inside an attempt is
Attempt's.
"""

from __future__ import annotations

import itertools
import logging
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Callable, Optional

from . import _progress as progress
from ._attempt import Attempt, Committed, DeviationTracker
from ._backoff import growing_wait
from ._binding import DatabaseBinding
from ._codec import Canonicalizer
from ._config import DoryConfig
from ._memo import Memo
from ._errors import DoryError, Nondeterminism, Reason, ValidationConflict
from ._status import BudgetKind, InitResult, WorkflowStatusManager
from ._types import Outcome, WorkflowExecution, WorkflowSpec, WorkflowStatus

logger = logging.getLogger(__name__)

# Failures that are recorded as ERROR here. The others are not ours to
# record: the outcome is unknown, another execution owns the workflow, or the
# error was already committed in V.
_NOT_RECORDED = frozenset(
    {
        Reason.UNKNOWN_OUTCOME,
        Reason.LOST_OWNERSHIP,
        Reason.CANCELLED,
        Reason.BUSINESS_ERROR,
        Reason.INPUT_MISMATCH,
    }
)


# How often a workflow that waits to open V checks its row (_turn_to_validate).
WAITING_CHECK_SECONDS = 30.0


class LifecycleController:
    def __init__(
        self,
        *,
        config: DoryConfig,
        binding: DatabaseBinding,
        status: WorkflowStatusManager,
        canon: Canonicalizer,
    ) -> None:
        self._config = config
        self._binding = binding
        self._status = status
        self._canon = canon
        self._lock = threading.Condition()
        self._active: set[str] = set()
        limit = config.max_concurrent_validates
        self._validates = None if limit is None else threading.BoundedSemaphore(limit)

    def run(
        self,
        spec: WorkflowSpec,
        workflow_id: str,
        execution_id: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        cancelled: Optional[Callable[[], bool]] = None,
    ) -> Any:
        """Run one execution of the workflow (§2.5): take the workflow for
        execution_id, or return its recorded outcome if it has finished; then
        run attempts. DoryRuntime.run calls it for every execution: the first
        call, a retry, a recovery after a crash.

        Once the row is taken, the host is asked whether it cancelled the
        workflow. A cancel that came before the row existed found nothing to
        mark; one that comes later finds the row (§2.2)."""
        input_bytes = self._canon.input_bytes(args, kwargs)
        with self._exclusive(workflow_id):
            init = self._status.init_workflow(workflow_id, spec.name, input_bytes, execution_id)
            if init.status is not WorkflowStatus.PENDING:
                _event(workflow_id, f"is {init.status.value} already: return the recorded outcome")
                return self._deliver_recorded(workflow_id, init)
            assert init.execution is not None
            _event(workflow_id, f"taken by execution {execution_id}")
            if cancelled is not None and cancelled():
                _event(workflow_id, "cancelled by the host before the first attempt")
                self._status.cancel(workflow_id)
                raise DoryError(Reason.CANCELLED, workflow_id=workflow_id)
            return self._run_attempts(spec, init.execution, args, kwargs)

    def _run_attempts(
        self,
        spec: WorkflowSpec,
        execution: WorkflowExecution,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> Any:
        """Attempts until one commits (§4.1). Each attempt starts with
        prepare; when validate has failed max_validations times, the next
        attempt starts again with prepare."""
        workflow_id = execution.workflow_id
        deviations = DeviationTracker(self._deviation_limit())
        ends_at = time.monotonic() + self._config.deadline_seconds  # later than the database's, if at all
        strikes = 0
        try:
            for n in itertools.count(1):
                self._status.reserve(execution, BudgetKind.ATTEMPT)
                attempt = Attempt(
                    attempt=n,
                    execution=execution,
                    spec=spec,
                    args=args,
                    kwargs=kwargs,
                    binding=self._binding,
                    status=self._status,
                    canon=self._canon,
                    config=self._config,
                    deviations=deviations,
                )
                try:
                    committed = self._run_attempt(attempt, ends_at)
                except Nondeterminism as exc:
                    strikes += 1
                    _event(workflow_id, f"a{n} repair could not claim the memo: {exc}")
                    if strikes > 1:
                        raise DoryError(
                            Reason.NONDETERMINISTIC_WORKFLOW, str(exc), attempt=n
                        ) from exc
                    continue
                if committed is not None:
                    status = "SUCCESS" if committed.outcome.kind == "output" else "ERROR (business error)"
                    _event(workflow_id, f"committed {status} in attempt {n}")
                    return self._deliver(workflow_id, committed.outcome)
            raise AssertionError("unreachable")
        except DoryError as exc:
            _event(workflow_id, f"fails: {exc}")
            exc.workflow_id = exc.workflow_id or workflow_id
            if exc.reason not in _NOT_RECORDED:
                try:
                    self._status.record_error(execution, exc.reason, exc.sqlstate)
                except DoryError:
                    pass  # a newer execution owns the workflow now; keep exc
            raise

    def _validation_limit(self) -> Optional[int]:
        limit = self._config.max_validations
        if limit is None and not self._binding.tracks_progress:
            return progress.VALIDATIONS_WITHOUT_PROGRESS
        return limit

    def _deviation_limit(self) -> Optional[int]:
        limit = self._config.max_step_deviations
        if limit is None and not self._binding.tracks_progress:
            return progress.DEVIATIONS_WITHOUT_PROGRESS
        return limit

    def _run_attempt(self, attempt: Attempt, ends_at: float) -> Optional[Committed]:
        """prepare, then validate and repair in turn, for as long as others
        commit while validate fails (_progress.py) and the deadline has not
        passed. None when validate failed max_validations times, if that is
        set (on SQLite, 5 times). ends_at is the deadline by time.monotonic()."""
        limit = self._validation_limit()
        name = f"a{attempt.attempt}"
        workflow_id = attempt.execution.workflow_id
        with attempt.entered():
            memo = attempt.prepare()
            progressed_at = time.monotonic()
            since: Optional[str] = None  # the snapshot of the last failed validate's V
            conflicts = 0  # validates of this attempt that met a conflict or a timing error
            for n in itertools.count(1):
                if limit is not None and n > limit:
                    break
                if self._repair_early(attempt, memo):
                    progressed_at = time.monotonic()
                try:
                    with self._turn_to_validate(attempt.execution, ends_at):
                        result = attempt.validate(memo)
                except ValidationConflict as exc:
                    # 40001/40P01/timing in V: back off, validate the same memo again.
                    progressed_at, since = self._progress(attempt, progressed_at, since)
                    conflicts += 1
                    delay = growing_wait(
                        self._config.conflict_backoff_seconds,
                        self._config.conflict_backoff_max_seconds,
                        conflicts,
                    )
                    _event(
                        workflow_id,
                        f"{name} VALIDATE {exc.sqlstate}: validate again in {delay * 1000:.0f} ms",
                    )
                    time.sleep(delay)
                    continue
                if result.committed is not None:
                    return result.committed
                assert result.deviations
                progressed_at, since = self._progress(attempt, progressed_at, since)
                if limit is None or n < limit:
                    attempt.repair(memo, result.deviations)  # runs again what the deviations affect
            _event(workflow_id, f"{name} validate failed {limit} times: the attempt ends")
            return None

    @contextmanager
    def _turn_to_validate(self, execution: WorkflowExecution, ends_at: float) -> Iterator[None]:
        """Hold one of the process's max_concurrent_validates places while V
        is open. The deadline is checked before V: a round that claims or
        reuses every compute step reserves no budget, so nothing else would
        check it. A workflow that waits for a place asks the database only
        when its deadline has passed by this process's clock (ends_at), and
        every WAITING_CHECK_SECONDS for a cancel or a deadline an earlier
        execution started: many workflows wait when the process has too much
        to do already."""
        if self._validates is None:
            self._status.check_deadline(execution)
            yield
            return
        while not self._validates.acquire(
            timeout=min(max(ends_at - time.monotonic(), 1.0), WAITING_CHECK_SECONDS)
        ):
            self._status.check_deadline(execution)
        try:
            self._status.check_deadline(execution)
            yield
        finally:
            self._validates.release()

    def _repair_early(self, attempt: Attempt, memo: Memo) -> bool:
        """Early repair (early_validation = "repair", §4.5): while the last
        run ended because a transaction outside V found an earlier db step
        changed, repair from that step at once, without V, after checking
        the deadline. Early repairs are not validates: max_validations does
        not count them. Returns whether one of them proved progress: others
        had committed since the step read (or that cannot be told)."""
        progressed = False
        while attempt.early_deviation is not None:
            if attempt.early_progressed is not False:
                progressed = True
            self._status.check_deadline(attempt.execution)
            attempt.repair(memo, (attempt.early_deviation,))
        return progressed

    def _progress(
        self, attempt: Attempt, progressed_at: float, since: Optional[str]
    ) -> tuple[float, Optional[str]]:
        """After a failed validate: when the database last made progress,
        and the snapshot the next check starts from. A commit by anyone
        since the previous failed validate's V began (for the first, since
        this V began) is progress. Repair runs between the two and may call
        a model for seconds; others commit then, and need not commit while
        a V is open. Nothing committed for progress_stall_seconds fails the
        workflow with STALLED."""
        progressed = self._binding.committed_since(since or attempt.v_snapshot)
        now = time.monotonic()
        if progressed is None or progressed:
            return now, attempt.v_snapshot
        stall = self._config.progress_stall_seconds
        if now - progressed_at >= stall:
            raise DoryError(
                Reason.STALLED,
                f"validate kept failing and nothing was committed on the database for {stall:g}s",
                attempt=attempt.attempt,
            )
        return progressed_at, attempt.v_snapshot

    def _deliver(self, workflow_id: str, outcome: Outcome) -> Any:
        data = self._canon.decode(outcome.payload)
        if outcome.kind == "output":
            return data
        raise DoryError(Reason.BUSINESS_ERROR, workflow_id=workflow_id, detail=data)

    def _deliver_recorded(self, workflow_id: str, init: InitResult) -> Any:
        """A retry or recovery of a finished workflow returns its recorded
        outcome without running anything (§1.2, §6.1)."""
        if init.outcome is not None:
            return self._deliver(workflow_id, init.outcome)
        if init.status is WorkflowStatus.CANCELLED:
            raise DoryError(Reason.CANCELLED, workflow_id=workflow_id)
        raise DoryError(init.error_reason or Reason.WORKFLOW_ERROR, workflow_id=workflow_id)

    @contextmanager
    def _exclusive(self, workflow_id: str) -> Iterator[None]:
        """One execution of a workflow at a time in this process. A new one,
        such as a recovery the host started, waits for the attempt still
        running here to end, then takes the workflow over or finds its
        recorded outcome (§8.2). So the host records the same outcome as
        Dory: refusing the new execution would have the host record an
        error while the old one may still commit."""
        with self._lock:
            if workflow_id in self._active:
                _event(workflow_id, "waits for the execution running in this process")
            while workflow_id in self._active:
                self._lock.wait()
            self._active.add(workflow_id)
        try:
            yield
        finally:
            with self._lock:
                self._active.discard(workflow_id)
                self._lock.notify_all()


def _event(workflow_id: str, text: str) -> None:
    """What the controller did, at DEBUG, as Attempt.event says what an
    attempt did: "Dory refund-0001 committed SUCCESS in attempt 1"."""
    logger.debug(f"Dory {workflow_id} {text}")
