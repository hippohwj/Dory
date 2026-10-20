"""AoD's workflow status, kept on the business database (design §8.1, §8.2).

AoD keeps a status row for each AoD workflow in the business database,
aod_meta.workflow_status, because the outcome must commit in the same
transaction as the workflow's writes: V. A retry or a recovery of a
workflow that already committed reads its outcome from here and runs
nothing.

The row also fences stale executions. Each execution of a workflow has its
own execution ID, given by the host. init_workflow writes the running
execution's ID into the row. Writing the memo and the commit in V both
check that the row still holds that ID, so an execution that a newer one
has replaced, or a workflow that was cancelled, can no longer write or
commit. Which execution runs is the host's decision; AoD only follows the
newest execution ID.
"""

from __future__ import annotations

import enum
import threading
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Optional, Protocol

from ._config import AodConfig
from ._errors import AodError, Reason
from ._types import Outcome, WorkflowExecution, WorkflowStatus

if TYPE_CHECKING:
    from ._binding import BusinessTx


class BudgetKind(enum.Enum):
    ATTEMPT = "attempt"  # one prepare and its validate/repair cycles
    STEP_EXECUTION = "step_execution"  # one execution of a compute step (model call)


@dataclass(frozen=True)
class InitResult:
    """Result of init_workflow. `execution` is set when the caller now owns a
    PENDING workflow; `outcome` holds a committed output or business error."""

    status: WorkflowStatus
    execution: Optional[WorkflowExecution] = None
    outcome: Optional[Outcome] = None
    error_reason: Optional[Reason] = None


class WorkflowStatusStore(Protocol):
    def init_workflow(
        self, workflow_id: str, name: str, input_bytes: bytes, execution_id: str
    ) -> InitResult:
        """Create the row, or take it over for this execution by writing its
        execution ID. A finished workflow returns its recorded status (§8.2)."""
        ...

    def check_owner(self, execution: WorkflowExecution) -> None:
        """Raise LOST_OWNERSHIP or CANCELLED unless the execution still owns
        a PENDING workflow."""
        ...

    def reserve(self, execution: WorkflowExecution, kind: BudgetKind) -> None:
        """Check the owner and the deadline and take one unit of budget.
        Before every attempt and every step execution; never while V is open."""
        ...

    def update_outcome_in(
        self,
        tx: BusinessTx,
        execution: WorkflowExecution,
        status: WorkflowStatus,
        outcome: Outcome,
        error_reason: Optional[Reason],
    ) -> None:
        """Inside V, right before COMMIT: lock the row FOR UPDATE, check the
        execution ID and PENDING, then write the outcome (§8.3)."""
        ...

    def record_error(
        self, execution: WorkflowExecution, reason: Reason, sqlstate: Optional[str] = None
    ) -> None:
        """Record an ERROR outcome that was not committed in V."""
        ...

    def cancel(self, workflow_id: str) -> WorkflowStatus:
        """Mark a PENDING workflow CANCELLED; any execution of it can no
        longer commit. A finished workflow is left as it is (§8.2)."""
        ...


@dataclass
class _StatusRow:
    name: str
    input_digest: bytes
    input_bytes: bytes
    execution_id: str
    status: WorkflowStatus
    deadline_at: float
    error_reason: Optional[Reason] = None
    attempts_used: int = 0
    step_executions_used: int = 0
    outcome: Optional[Outcome] = None


class InMemoryWorkflowStatusStore:
    """FAKE: aod_meta.workflow_status as a dict behind one lock.

    The real store uses short metadata transactions, and update_outcome_in
    runs its SELECT ... FOR UPDATE / UPDATE on V's own connection so the
    outcome commits atomically with the workflow's writes. Here the row is
    checked before COMMIT and updated after it.
    """

    def __init__(
        self,
        config: AodConfig,
        digest: Callable[[bytes], bytes],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = config
        self._digest = digest
        self._clock = clock
        self._lock = threading.Lock()
        self._rows: dict[str, _StatusRow] = {}

    def init_workflow(
        self, workflow_id: str, name: str, input_bytes: bytes, execution_id: str
    ) -> InitResult:
        digest = self._digest(input_bytes)
        with self._lock:
            row = self._rows.get(workflow_id)
            if row is None:
                row = _StatusRow(
                    name=name,
                    input_digest=digest,
                    input_bytes=input_bytes,
                    execution_id=execution_id,
                    status=WorkflowStatus.PENDING,
                    deadline_at=self._clock() + self._config.deadline_seconds,
                )
                self._rows[workflow_id] = row
            elif row.input_digest != digest or row.name != name:
                raise AodError(Reason.INPUT_MISMATCH, workflow_id=workflow_id)
            elif row.status is not WorkflowStatus.PENDING:
                return InitResult(row.status, None, row.outcome, row.error_reason)
            else:
                # A new execution of the workflow (a retry or a recovery).
                row.execution_id = execution_id
            return InitResult(
                WorkflowStatus.PENDING,
                WorkflowExecution(self._config.tenant_id, workflow_id, execution_id),
            )

    def check_owner(self, execution: WorkflowExecution) -> None:
        with self._lock:
            self._owned(execution)

    def reserve(self, execution: WorkflowExecution, kind: BudgetKind) -> None:
        with self._lock:
            row = self._owned(execution)
            wid = execution.workflow_id
            if self._clock() > row.deadline_at:
                raise AodError(Reason.DEADLINE_EXCEEDED, workflow_id=wid)
            if kind is BudgetKind.ATTEMPT:
                if row.attempts_used >= self._config.max_attempts:
                    raise AodError(Reason.BUDGET_EXHAUSTED, "attempts", workflow_id=wid)
                row.attempts_used += 1
            else:
                if row.step_executions_used >= self._config.max_step_executions:
                    raise AodError(Reason.BUDGET_EXHAUSTED, "step executions", workflow_id=wid)
                row.step_executions_used += 1

    def update_outcome_in(
        self,
        tx: BusinessTx,
        execution: WorkflowExecution,
        status: WorkflowStatus,
        outcome: Outcome,
        error_reason: Optional[Reason],
    ) -> None:
        with self._lock:
            self._owned(execution)

        def apply() -> None:
            with self._lock:
                row = self._rows[execution.workflow_id]
                row.status = status
                row.outcome = outcome
                row.error_reason = error_reason

        tx.after_commit.append(apply)

    def record_error(
        self, execution: WorkflowExecution, reason: Reason, sqlstate: Optional[str] = None
    ) -> None:
        with self._lock:
            row = self._owned(execution)
            row.status = WorkflowStatus.ERROR
            row.error_reason = reason

    def cancel(self, workflow_id: str) -> WorkflowStatus:
        with self._lock:
            row = self._rows.get(workflow_id)
            if row is None:
                return WorkflowStatus.CANCELLED
            if row.status is WorkflowStatus.PENDING:
                row.status = WorkflowStatus.CANCELLED
            return row.status

    def _owned(self, execution: WorkflowExecution) -> _StatusRow:
        row = self._rows.get(execution.workflow_id)
        wid = execution.workflow_id
        if row is None:
            raise AodError(Reason.LOST_OWNERSHIP, workflow_id=wid)
        if row.status is WorkflowStatus.CANCELLED:
            raise AodError(Reason.CANCELLED, workflow_id=wid)
        if row.status is not WorkflowStatus.PENDING or row.execution_id != execution.execution_id:
            raise AodError(Reason.LOST_OWNERSHIP, workflow_id=wid)
        return row
