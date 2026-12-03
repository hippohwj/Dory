"""Dory's workflow status, kept on the business database (design §8.1, §8.2).

Dory keeps a status row for each Dory workflow in the business database,
dory_meta.workflow_status, because the outcome must commit in the same
transaction as the workflow's writes: V. A retry or a recovery of a
workflow that already committed reads its outcome from here and runs
nothing.

The row also fences stale executions. Each execution of a workflow has its
own execution ID, given by the host. init_workflow writes the running
execution's ID into the row. Taking budget (before every attempt and every
compute step) and the commit in V both check that the row still holds that
ID, so an execution that a newer one has replaced, or a workflow that was
cancelled, can no longer go on or commit. Which execution runs is the host's decision; Dory only follows the
newest execution ID.
"""

from __future__ import annotations

import enum
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Optional, Protocol

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine

from ._config import DoryConfig
from ._errors import DoryError, Reason
from ._progress import OWN_XID, OwnTransactions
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


class WorkflowStatusManager(Protocol):
    def init_workflow(
        self, workflow_id: str, name: str, input_bytes: bytes, execution_id: str
    ) -> InitResult:
        """Create the row, or take it over for this execution by writing its
        execution ID. A finished workflow returns its recorded status (§8.2).
        UNKNOWN_OUTCOME when the row cannot be taken in time: an earlier
        execution's V may still hold it, or the database cannot be reached
        (§8.5)."""
        ...

    def check_owner(self, execution: WorkflowExecution) -> None:
        """Raise LOST_OWNERSHIP or CANCELLED unless the execution still owns
        a PENDING workflow."""
        ...

    def reserve(self, execution: WorkflowExecution, kind: BudgetKind) -> None:
        """Check the owner and the deadline and take one unit of budget.
        Before every attempt and every step execution; never while V is open."""
        ...

    def check_deadline(self, execution: WorkflowExecution) -> None:
        """Check the owner and the deadline, taking no budget: before every
        validate, since a round of validate and repair that reuses every
        compute step reserves nothing. Raise DEADLINE_EXCEEDED once the
        deadline has passed; never while V is open."""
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

    def resolve_commit(self, execution: WorkflowExecution) -> Optional[Outcome]:
        """RESOLVING, after the acknowledgement of V's COMMIT was lost (§8.5):
        wait until no transaction holds the workflow's row, so the lost V has
        ended, then read it. Return the committed outcome, or None when V did
        not commit and the execution still owns the PENDING workflow. Raise
        LOST_OWNERSHIP or CANCELLED when that has changed, and UNKNOWN_OUTCOME
        when the row cannot be read in time."""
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


class InMemoryWorkflowStatusManager:
    """FAKE, for SQLite only: dory_meta.workflow_status as a dict behind one
    lock, so the examples run without PostgreSQL. The row is checked before
    COMMIT and updated after it, and nothing survives the process. On
    PostgreSQL the runtime uses PostgresWorkflowStatusManager.
    """

    def __init__(
        self,
        config: DoryConfig,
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
                raise DoryError(Reason.INPUT_MISMATCH, workflow_id=workflow_id)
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
                raise DoryError(Reason.DEADLINE_EXCEEDED, workflow_id=wid)
            if kind is BudgetKind.ATTEMPT:
                if row.attempts_used >= self._config.max_attempts:
                    raise DoryError(Reason.BUDGET_EXHAUSTED, "attempts", workflow_id=wid)
                row.attempts_used += 1
            else:
                if row.step_executions_used >= self._config.max_step_executions:
                    raise DoryError(Reason.BUDGET_EXHAUSTED, "step executions", workflow_id=wid)
                row.step_executions_used += 1

    def check_deadline(self, execution: WorkflowExecution) -> None:
        with self._lock:
            row = self._owned(execution)
            if self._clock() > row.deadline_at:
                raise DoryError(Reason.DEADLINE_EXCEEDED, workflow_id=execution.workflow_id)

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

    def resolve_commit(self, execution: WorkflowExecution) -> Optional[Outcome]:
        # The row is only updated after COMMIT returns, so it cannot tell.
        raise DoryError(
            Reason.UNKNOWN_OUTCOME,
            "commit acknowledgement lost",
            workflow_id=execution.workflow_id,
        )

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
            raise DoryError(Reason.LOST_OWNERSHIP, workflow_id=wid)
        if row.status is WorkflowStatus.CANCELLED:
            raise DoryError(Reason.CANCELLED, workflow_id=wid)
        if row.status is not WorkflowStatus.PENDING or row.execution_id != execution.execution_id:
            raise DoryError(Reason.LOST_OWNERSHIP, workflow_id=wid)
        return row


class PostgresWorkflowStatusManager:
    """dory_meta.workflow_status on the business database (design §8.1, §8.2).

    Every method but update_outcome_in runs in a short metadata transaction
    of its own: READ COMMITTED, with the workflow's row locked FOR UPDATE, so
    concurrent executions of a workflow take it over one at a time. These
    are not business transactions, and never run while V is open.
    update_outcome_in runs on V's own connection, so the outcome commits
    together with the workflow's writes or not at all (§8.3).

    The manager for SQL Server (_mssql.py) is a subclass: it replaces the
    SQL that differs, _NOW, _CREATE and the methods metadata_tx,
    _set_lock_timeout, _lock_row and _not_taken, and nothing else.
    """

    _NOW = "now()"
    # Create the workflow's row unless it exists.
    _CREATE = (
        "INSERT INTO dory_meta.workflow_status (tenant_id, workflow_id, name,"
        " input_digest, input_bytes, code_version, policy_version,"
        " execution_id, status, max_attempts, max_step_executions, deadline_at)"
        " VALUES (:tenant, :workflow, :name, :digest, :input, :code_version,"
        " :policy_version, :execution, 'PENDING', :max_attempts,"
        " :max_step_executions, now() + make_interval(secs => :deadline))"
        " ON CONFLICT (tenant_id, workflow_id) DO NOTHING"
    )

    def __init__(
        self,
        engine: Engine,
        config: DoryConfig,
        digest: Callable[[bytes], bytes],
        codec_name: str,
    ) -> None:
        self._engine = engine
        self._config = config
        self._digest = digest
        self._codec = codec_name
        self.own = OwnTransactions()  # this bookkeeping is not progress (_progress.py)

    @contextmanager
    def metadata_tx(self) -> Iterator[Connection]:
        """A short metadata transaction on the business database. Its ID, if
        it wrote, goes to own: Dory's bookkeeping is not progress."""
        with self._engine.connect() as conn:
            conn.execution_options(isolation_level="READ COMMITTED")
            with conn.begin():
                yield conn
                xid = conn.execute(sa.text(OWN_XID)).scalar()
                if xid is not None:
                    self.own.add(int(xid))

    def init_workflow(
        self, workflow_id: str, name: str, input_bytes: bytes, execution_id: str
    ) -> InitResult:
        """An earlier execution's V may still hold the row, its COMMIT
        acknowledgement lost, or the database may not be reachable: then
        whether the workflow has committed is unknown (§8.5)."""
        try:
            return self._init_workflow(workflow_id, name, input_bytes, execution_id)
        except sa.exc.DBAPIError as exc:
            if self._not_taken(exc):
                raise DoryError(
                    Reason.UNKNOWN_OUTCOME,
                    f"the workflow's row could not be taken: {exc.orig or exc}",
                    workflow_id=workflow_id,
                ) from exc
            raise

    def _not_taken(self, exc: sa.exc.DBAPIError) -> bool:
        """Whether the error means the row is held or the database cannot be
        reached, rather than a mistake in the statement."""
        return isinstance(exc, sa.exc.OperationalError) or exc.connection_invalidated

    def _set_lock_timeout(self, conn: Connection, milliseconds: int) -> None:
        """How long this metadata transaction waits for the workflow's row."""
        conn.exec_driver_sql(f"SET LOCAL lock_timeout = {milliseconds}")

    def _init_workflow(
        self, workflow_id: str, name: str, input_bytes: bytes, execution_id: str
    ) -> InitResult:
        digest = self._digest(input_bytes)
        key = self._key(workflow_id)
        wait_ms = max(int(self._config.resolve_timeout_seconds * 1000), 1)
        with self.metadata_tx() as conn:
            self._set_lock_timeout(conn, wait_ms)
            created = conn.execute(
                sa.text(self._CREATE),
                {
                    **key,
                    "name": name,
                    "digest": digest,
                    "input": input_bytes,
                    "code_version": self._config.code_version,
                    "policy_version": self._config.policy_version,
                    "execution": execution_id,
                    "max_attempts": self._config.max_attempts,
                    "max_step_executions": self._config.max_step_executions,
                    "deadline": self._config.deadline_seconds,
                },
            ).rowcount
            if not created:
                row = self._lock_row(conn, key)
                assert row is not None
                if row.input_digest != digest or row.name != name:
                    raise DoryError(Reason.INPUT_MISMATCH, workflow_id=workflow_id)
                status = WorkflowStatus(row.status)
                if status is not WorkflowStatus.PENDING:
                    reason = Reason(row.error_reason) if row.error_reason else None
                    return InitResult(status, None, self._outcome(row), reason)
                # A new execution of the workflow (a retry or a recovery).
                conn.execute(
                    sa.text(
                        "UPDATE dory_meta.workflow_status SET execution_id = :execution"
                        " WHERE tenant_id = :tenant AND workflow_id = :workflow"
                    ),
                    {**key, "execution": execution_id},
                )
        return InitResult(
            WorkflowStatus.PENDING,
            WorkflowExecution(self._config.tenant_id, workflow_id, execution_id),
        )

    def check_owner(self, execution: WorkflowExecution) -> None:
        with self.metadata_tx() as conn:
            self.lock_owned(conn, execution)

    def reserve(self, execution: WorkflowExecution, kind: BudgetKind) -> None:
        wid = execution.workflow_id
        with self.metadata_tx() as conn:
            row = self.lock_owned(conn, execution)
            if row.expired:
                raise DoryError(Reason.DEADLINE_EXCEEDED, workflow_id=wid)
            if kind is BudgetKind.ATTEMPT:
                if row.attempts_used >= row.max_attempts:
                    raise DoryError(Reason.BUDGET_EXHAUSTED, "attempts", workflow_id=wid)
                column = "attempts_used"
            else:
                if row.step_executions_used >= row.max_step_executions:
                    raise DoryError(Reason.BUDGET_EXHAUSTED, "step executions", workflow_id=wid)
                column = "step_executions_used"
            conn.execute(
                sa.text(
                    f"UPDATE dory_meta.workflow_status SET {column} = {column} + 1"
                    " WHERE tenant_id = :tenant AND workflow_id = :workflow"
                ),
                self._key(wid),
            )

    def check_deadline(self, execution: WorkflowExecution) -> None:
        with self.metadata_tx() as conn:
            if self.lock_owned(conn, execution).expired:
                raise DoryError(Reason.DEADLINE_EXCEEDED, workflow_id=execution.workflow_id)

    def update_outcome_in(
        self,
        tx: BusinessTx,
        execution: WorkflowExecution,
        status: WorkflowStatus,
        outcome: Outcome,
        error_reason: Optional[Reason],
    ) -> None:
        """§8.3, on V's connection right before COMMIT."""
        self.lock_owned(tx.connection, execution)
        updated = tx.connection.execute(
            sa.text(
                "UPDATE dory_meta.workflow_status SET status = :status,"
                " error_reason = :reason, output_codec = :codec, output_bytes = :output,"
                f" completed_at = {self._NOW}"
                " WHERE tenant_id = :tenant AND workflow_id = :workflow"
                " AND execution_id = :execution AND status = 'PENDING'"
            ),
            {
                **self._key(execution.workflow_id),
                "execution": execution.execution_id,
                "status": status.value,
                "reason": error_reason.value if error_reason else None,
                "codec": self._codec,
                "output": outcome.payload,
            },
        ).rowcount
        if updated != 1:
            raise DoryError(Reason.LOST_OWNERSHIP, workflow_id=execution.workflow_id)

    def record_error(
        self, execution: WorkflowExecution, reason: Reason, sqlstate: Optional[str] = None
    ) -> None:
        with self.metadata_tx() as conn:
            self.lock_owned(conn, execution)
            conn.execute(
                sa.text(
                    "UPDATE dory_meta.workflow_status SET status = 'ERROR',"
                    f" error_reason = :reason, completed_at = {self._NOW}"
                    " WHERE tenant_id = :tenant AND workflow_id = :workflow"
                ),
                {**self._key(execution.workflow_id), "reason": reason.value},
            )

    def resolve_commit(self, execution: WorkflowExecution) -> Optional[Outcome]:
        wid = execution.workflow_id
        deadline = time.monotonic() + self._config.resolve_timeout_seconds
        delay = 0.05
        while True:
            try:
                with self.metadata_tx() as conn:
                    # The lost V locked the row FOR UPDATE before its COMMIT; while it
                    # is still open on the server, this waits for it to end.
                    left_ms = max(int((deadline - time.monotonic()) * 1000), 1)
                    self._set_lock_timeout(conn, left_ms)
                    row = self._lock_row(conn, self._key(wid))
                    if row is None:
                        raise DoryError(Reason.LOST_OWNERSHIP, workflow_id=wid)
                    outcome = self._outcome(row)
                    if outcome is not None:
                        return outcome  # committed in V
                    if row.status == WorkflowStatus.CANCELLED.value:
                        raise DoryError(Reason.CANCELLED, workflow_id=wid)
                    if (
                        row.status != WorkflowStatus.PENDING.value
                        or row.execution_id != execution.execution_id
                    ):
                        raise DoryError(Reason.LOST_OWNERSHIP, workflow_id=wid)
                    return None  # V ended without committing
            except sa.exc.DBAPIError as exc:
                # 55P03: the lost V still holds the row. Otherwise the database may
                # still be unreachable. Either way, try again until the deadline.
                if time.monotonic() >= deadline:
                    raise DoryError(
                        Reason.UNKNOWN_OUTCOME,
                        "commit acknowledgement lost and not resolved in time",
                        workflow_id=wid,
                    ) from exc
                time.sleep(min(delay, max(deadline - time.monotonic(), 0.0)))
                delay = min(delay * 2, 1.0)

    def cancel(self, workflow_id: str) -> WorkflowStatus:
        key = self._key(workflow_id)
        with self.metadata_tx() as conn:
            row = self._lock_row(conn, key)
            if row is None:
                return WorkflowStatus.CANCELLED
            if row.status != WorkflowStatus.PENDING.value:
                return WorkflowStatus(row.status)
            conn.execute(
                sa.text(
                    "UPDATE dory_meta.workflow_status SET status = 'CANCELLED',"
                    f" completed_at = {self._NOW}"
                    " WHERE tenant_id = :tenant AND workflow_id = :workflow"
                ),
                key,
            )
            return WorkflowStatus.CANCELLED

    def lock_owned(self, conn: Connection, execution: WorkflowExecution) -> Any:
        """Lock the workflow's row FOR UPDATE and return it; raise
        LOST_OWNERSHIP or CANCELLED unless the execution still owns a PENDING
        workflow."""
        wid = execution.workflow_id
        row = self._lock_row(conn, self._key(wid))
        if row is None:
            raise DoryError(Reason.LOST_OWNERSHIP, workflow_id=wid)
        if row.status == WorkflowStatus.CANCELLED.value:
            raise DoryError(Reason.CANCELLED, workflow_id=wid)
        if row.status != WorkflowStatus.PENDING.value or row.execution_id != execution.execution_id:
            raise DoryError(Reason.LOST_OWNERSHIP, workflow_id=wid)
        return row

    def _lock_row(self, conn: Connection, key: dict[str, str]) -> Any:
        return conn.execute(
            sa.text(
                "SELECT name, input_digest, execution_id, status, error_reason,"
                " attempts_used, max_attempts, step_executions_used, max_step_executions,"
                " deadline_at < now() AS expired, output_bytes"
                " FROM dory_meta.workflow_status"
                " WHERE tenant_id = :tenant AND workflow_id = :workflow FOR UPDATE"
            ),
            key,
        ).one_or_none()

    def _key(self, workflow_id: str) -> dict[str, str]:
        return {"tenant": self._config.tenant_id, "workflow": workflow_id}

    @staticmethod
    def _outcome(row: Any) -> Optional[Outcome]:
        """The committed outcome: the output of SUCCESS, or the business
        error of an ERROR committed in V (§8.4)."""
        if row.status == WorkflowStatus.SUCCESS.value:
            return Outcome("output", bytes(row.output_bytes))
        if row.error_reason == Reason.BUSINESS_ERROR.value and row.output_bytes is not None:
            return Outcome("business_error", bytes(row.output_bytes))
        return None

