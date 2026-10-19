"""Lifecycle controller: one AoD workflow from its first execution to its
recorded outcome (design §2.4, §4, §8).

    init_workflow                        # take the workflow for this execution
    attempt 1: prepare
               validate → commit, or repair → validate → ...  (max_validations)
    attempt 2: prepare again ...                                (max_attempts)

The controller works at the level of the workflow: it records the running
execution's owner_xid, runs attempts until one commits or a budget runs
out, and returns the committed output. What happens inside an attempt is
Attempt's.
"""

from __future__ import annotations

import itertools
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, Optional

from ._attempt import Attempt, Committed, DeviationTracker
from ._binding import DatabaseBinding
from ._codec import Canonicalizer
from ._config import AodConfig
from ._errors import AodError, Nondeterminism, Reason, ValidationConflict
from ._status import BudgetKind, InitResult, WorkflowStatusStore
from ._step_outputs import StepOutputStore
from ._types import Outcome, WorkflowExecution, WorkflowSpec, WorkflowStatusString

if TYPE_CHECKING:
    from .._context import DBOSContext

# Failures that are recorded as ERROR here. The others are not ours to
# record: the outcome is unknown, another execution owns the workflow, or the
# error was already committed in V.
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
        outputs: StepOutputStore,
        status: WorkflowStatusStore,
        canon: Canonicalizer,
    ) -> None:
        self._config = config
        self._binding = binding
        self._outputs = outputs
        self._status = status
        self._canon = canon
        self._lock = threading.Lock()
        self._active: set[str] = set()

    def run(
        self,
        spec: WorkflowSpec,
        workflow_id: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        dbos_ctx: DBOSContext,
    ) -> Any:
        """Run one execution of the workflow (§2.5). DBOS calls it each time
        it runs the workflow: first, on a retry, and after a crash."""
        owner_xid = dbos_ctx.owner_xid
        assert owner_xid is not None, "DBOS sets owner_xid before a workflow runs"
        input_bytes = self._canon.input_bytes(args, kwargs)
        with self._exclusive(workflow_id):
            init = self._status.init_workflow(workflow_id, spec.name, input_bytes, owner_xid)
            if init.status is not WorkflowStatusString.PENDING:
                return self._deliver_recorded(workflow_id, init)
            assert init.execution is not None
            return self._run_attempts(spec, init.execution, args, kwargs, dbos_ctx)

    def _run_attempts(
        self,
        spec: WorkflowSpec,
        execution: WorkflowExecution,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        dbos_ctx: DBOSContext,
    ) -> Any:
        """Attempts until one commits (§4.1). Each attempt starts with
        prepare; when validate has failed max_validations times, the next
        attempt starts again with prepare."""
        deviations = DeviationTracker(self._config.max_step_deviations)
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
                    dbos_ctx=dbos_ctx,
                    binding=self._binding,
                    outputs=self._outputs,
                    status=self._status,
                    canon=self._canon,
                    config=self._config,
                    deviations=deviations,
                )
                try:
                    committed = self._run_attempt(attempt)
                except Nondeterminism as exc:
                    strikes += 1
                    if strikes > 1:
                        raise AodError(
                            Reason.NONDETERMINISTIC_WORKFLOW, str(exc), attempt=n
                        ) from exc
                    continue
                if committed is not None:
                    return self._deliver(execution.workflow_id, committed.outcome)
            raise AssertionError("unreachable")
        except AodError as exc:
            exc.workflow_id = exc.workflow_id or execution.workflow_id
            if exc.reason not in _NOT_RECORDED:
                self._status.record_error(execution, exc.reason, exc.sqlstate)
            raise

    def _run_attempt(self, attempt: Attempt) -> Optional[Committed]:
        """prepare, then validate and repair in turn. None when validate
        failed max_validations times."""
        limit = self._config.max_validations
        with attempt.entered():
            trace = attempt.prepare()
            for n in range(1, limit + 1):
                try:
                    result = attempt.validate(trace)
                except ValidationConflict:
                    # 40001/40P01/timing in V: back off, validate the same trace again.
                    time.sleep(self._config.conflict_backoff_seconds * n)
                    continue
                if result.committed is not None:
                    return result.committed
                assert result.deviation is not None
                if n < limit:
                    trace = attempt.repair(trace, result.deviation)
            return None

    def _deliver(self, workflow_id: str, outcome: Outcome) -> Any:
        data = self._canon.decode(outcome.payload)
        if outcome.kind == "output":
            return data
        raise AodError(Reason.BUSINESS_ERROR, workflow_id=workflow_id, detail=data)

    def _deliver_recorded(self, workflow_id: str, init: InitResult) -> Any:
        """A retry or recovery of a finished workflow returns its recorded
        outcome without running anything (§1.2, §6.1)."""
        if init.outcome is not None:
            return self._deliver(workflow_id, init.outcome)
        if init.status is WorkflowStatusString.CANCELLED:
            raise AodError(Reason.CANCELLED, workflow_id=workflow_id)
        raise AodError(init.error_reason or Reason.WORKFLOW_ERROR, workflow_id=workflow_id)

    @contextmanager
    def _exclusive(self, workflow_id: str) -> Iterator[None]:
        """A new execution may take the workflow over only when no attempt of
        it is still running in this process (§8.2)."""
        with self._lock:
            if workflow_id in self._active:
                raise AodError(
                    Reason.RUNNING_ELSEWHERE,
                    "an attempt of this workflow is still running in this process",
                    workflow_id=workflow_id,
                )
            self._active.add(workflow_id)
        try:
            yield
        finally:
            with self._lock:
                self._active.discard(workflow_id)
