"""Lifecycle controller: one Dory workflow from its first execution to its
recorded outcome (design §2.4, §4, §8).

    init_workflow             # take the workflow for this execution
    prepare
    validate → commit
             → conflict       # validate again on the same memo
             → deviation      # repair from there, then validate again

An execution makes one attempt, and goes on while others commit (up to the
deadline, _progress.py) or up to max_validations validates. max_attempts
bounds the attempts over all executions of the workflow, such as its
recoveries. Where the host keeps records of the completed steps, a recovery's
prepare takes their results (_records.py). With early_validation = "repair"
a run outside V that found an earlier db step changed ends there, and repair
runs at once, before any validate.

The controller works at the level of the workflow: it records the running
execution's ID, runs the attempt until it commits or a budget runs out, and
returns the committed output. What a phase does is Attempt's.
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
from ._attempt import Attempt, Committed
from ._backoff import growing_wait
from ._binding import DatabaseBinding
from ._codec import Canonicalizer
from ._config import DoryConfig
from ._errors import DoryError, Reason, ValidationConflict
from ._records import RecordedSteps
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
        run an attempt. DoryRuntime.run calls it for every execution: the
        first call, a retry, a recovery after a crash.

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
                _event(workflow_id, "cancelled by the host before the attempt")
                self._status.cancel(workflow_id)
                raise DoryError(Reason.CANCELLED, workflow_id=workflow_id)
            return self._execute(spec, init.execution, args, kwargs)

    def _execute(
        self,
        spec: WorkflowSpec,
        execution: WorkflowExecution,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> Any:
        """Run this execution's attempt and return the committed output; a
        failure is recorded as the workflow's (§4.1)."""
        workflow_id = execution.workflow_id
        ends_at = time.monotonic() + self._config.deadline_seconds  # later than the database's, if at all
        try:
            self._status.reserve(execution, BudgetKind.ATTEMPT)
            attempt = Attempt(
                attempt=1,
                execution=execution,
                spec=spec,
                args=args,
                kwargs=kwargs,
                binding=self._binding,
                status=self._status,
                canon=self._canon,
                config=self._config,
                deviation_limit=self._deviation_limit(),
                records=RecordedSteps(spec.records, self._canon.digest, workflow_id),
            )
            committed = self._run_attempt(attempt, ends_at)
            status = "SUCCESS" if committed.outcome.kind == "output" else "ERROR (business error)"
            _event(workflow_id, f"committed {status} in attempt {attempt.attempt}")
            return self._deliver(workflow_id, committed.outcome)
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

    def _run_attempt(self, attempt: Attempt, ends_at: float) -> Committed:
        """prepare, then validate and repair in turn, for as long as others
        commit while validate fails (_progress.py) and the deadline has not
        passed. A conflict in V validates the same memo again; a deviation
        repairs from it. The workflow fails when validate has failed
        max_validations times, if that is set (where Dory cannot tell
        whether others commit, 15 times). ends_at is the deadline by
        time.monotonic()."""
        limit = self._validation_limit()
        name = f"a{attempt.attempt}"
        workflow_id = attempt.execution.workflow_id
        with attempt.entered():
            memo = attempt.prepare()
            progressed_at = time.monotonic()
            since: Optional[str] = None  # the snapshot of the last failed validate's V
            conflicts = 0  # validates that met a conflict or a timing error
            for n in itertools.count(1):
                while attempt.early_deviation is not None:
                    # Early repair (§4.5): others had committed since the step
                    # read. Not a validate: max_validations does not count it.
                    self._status.check_deadline(attempt.execution)
                    memo = attempt.repair(memo, attempt.early_deviation)
                    progressed_at = time.monotonic()
                try:
                    with self._turn_to_validate(attempt.execution, ends_at):
                        result = attempt.validate(memo)
                    if isinstance(result, Committed):
                        return result
                    progressed_at, since = self._progress(attempt, progressed_at, since)
                except ValidationConflict as exc:
                    # 40001/40P01/timing in V: back off, validate the same memo again.
                    progressed_at, since = self._progress(attempt, progressed_at, since)
                    if n != limit:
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
                if n == limit:
                    raise DoryError(
                        Reason.BUDGET_EXHAUSTED,
                        f"validate failed {limit} times (max_validations)",
                        attempt=attempt.attempt,
                    )
                memo = attempt.repair(result.memo, result.step_id)
            raise AssertionError("unreachable")

    @contextmanager
    def _turn_to_validate(self, execution: WorkflowExecution, ends_at: float) -> Iterator[None]:
        """Hold one of the process's max_concurrent_validates places while V
        is open. The deadline is checked before V: a round that takes every
        compute step's recorded result reserves no budget, so nothing else
        would check it. A workflow that waits for a place asks the database only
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
