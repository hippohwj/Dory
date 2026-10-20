"""Database binding: the only component that opens and ends business
transactions (design §2.4, §4.6, §8.3), and the controlled session a db
step's function gets inside a Dory workflow (Appendix A.3).

It works on its own SQLAlchemy engine for the business database (the
database_url setting). Every business transaction it opens is
SERIALIZABLE. V is one of them. In prepare and repair each db step runs
outside V, in a business transaction of its own that first re-executes this
run's earlier db steps (§4.5). The two differ only in how they end: V
commits, a transaction outside V is always rolled back. Every db step runs
in a savepoint of one of them.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine, NestedTransaction, Transaction
from sqlalchemy.orm import Session

from ._codec import Canonicalizer
from ._config import DoryConfig
from ._errors import (
    DoryError,
    CanonicalError,
    CommitOutcomeUnknown,
    Reason,
    RetryableDbError,
    DorySignal,
    ValidationConflict,
)
from ._status import WorkflowStatusManager
from ._schema import DDL
from ._types import (
    Outcome,
    WorkflowExecution,
    WorkflowStatus,
    StepCall,
    StepResult,
)

# Runs the db step's function with its controlled session (see
# Attempt.execute_db_step).
StepRunner = Callable[[Session], Any]

_CONFLICT = frozenset({"40001", "40P01"})
_TIMING = frozenset({"55P03", "57014"})


def is_retryable_sqlstate(sqlstate: str) -> bool:
    """Not step results: in V they end the validation, outside V the
    execution is tried again (§4.5, §4.6)."""
    return sqlstate in _CONFLICT or sqlstate in _TIMING or sqlstate.startswith("53")


def is_conflict_sqlstate(sqlstate: str) -> bool:
    return sqlstate in _CONFLICT


@dataclass(eq=False)
class BusinessTx:
    """One physical business transaction: V, or one transaction outside V."""

    label: str  # "V" or "outside-V"
    connection: Connection
    transaction: Transaction
    savepoints: dict[str, NestedTransaction] = field(default_factory=dict)
    after_commit: list[Callable[[], None]] = field(default_factory=list)
    active: bool = True


class ControlledSession(Session):
    """The session a db step's function gets inside a Dory workflow.

    Bound to V or a transaction outside V with join_transaction_mode=
    "create_savepoint", so the session's own transaction is the step's
    savepoint. Transaction control is refused; only the runtime ends it.
    """

    def commit(self) -> None:
        raise DoryError(Reason.UNSUPPORTED, "commit() inside a Dory step")

    def rollback(self) -> None:
        raise DoryError(Reason.UNSUPPORTED, "rollback() inside a Dory step")

    def close(self) -> None:
        """Ends the step's logical handle only; the transaction stays open."""

    def connection(  # type: ignore[override]
        self,
        bind_arguments: Optional[dict[str, Any]] = None,
        execution_options: Optional[dict[str, Any]] = None,
    ) -> Connection:
        if execution_options and "isolation_level" in execution_options:
            raise DoryError(Reason.UNSUPPORTED, "isolation level is fixed by Dory")
        # FAKE: returns the physical connection; the real session returns a
        # controlled wrapper that hides it.
        return super().connection(
            bind_arguments=bind_arguments, execution_options=execution_options
        )

    # Used by the binding only.
    def _dory_release(self) -> None:
        Session.commit(self)  # RELEASE SAVEPOINT

    def _dory_abort(self) -> None:
        Session.rollback(self)  # ROLLBACK TO SAVEPOINT

    def _dory_close(self) -> None:
        Session.close(self)


class DatabaseBinding:
    """FAKE on SQLite: no isolation levels (SQLite transactions are
    serializable anyway; V uses BEGIN IMMEDIATE for writer exclusion), no
    SET LOCAL, no deferred-constraint check, and "database is locked" stands
    in for 55P03.
    """

    def __init__(
        self,
        config: DoryConfig,
        *,
        engine: Engine,
        canon: Canonicalizer,
        status: WorkflowStatusManager,
    ) -> None:
        self.engine = engine
        self._canon = canon
        self._status = status
        self._config = config
        self._sqlite = self.engine.dialect.name == "sqlite"

    def same_database(self, database_url: str) -> bool:
        """Whether database_url names the business database."""
        a, b = self.engine.url, sa.engine.make_url(database_url)
        return (a.get_backend_name(), a.host, a.port, a.database) == (
            b.get_backend_name(),
            b.host,
            b.port,
            b.database,
        )

    def begin(self, *, outside_v: bool = False) -> BusinessTx:
        """Open a SERIALIZABLE business transaction: V, or one outside V.
        A transaction outside V also gets short lock and statement timeouts,
        since it holds real locks while it runs (§4.5)."""
        conn = self.engine.connect()
        try:
            if self._sqlite:
                trans = conn.begin()
                conn.exec_driver_sql("BEGIN" if outside_v else "BEGIN IMMEDIATE")
            else:
                conn.execution_options(isolation_level="SERIALIZABLE")
                trans = conn.begin()
                if outside_v:
                    conn.exec_driver_sql(
                        f"SET LOCAL lock_timeout = {int(self._config.outside_v_lock_timeout_ms)}"
                    )
                    conn.exec_driver_sql(
                        "SET LOCAL statement_timeout = "
                        f"{int(self._config.outside_v_statement_timeout_ms)}"
                    )
        except Exception:
            conn.close()
            raise
        return BusinessTx("outside-V" if outside_v else "V", conn, trans)

    def run_outside_v(
        self,
        prior: Sequence[StepCall],
        call: StepCall,
        runner_for: Callable[[StepCall], StepRunner],
    ) -> StepResult:
        """Run a db step of prepare or repair outside V (§4.5): in a new
        SERIALIZABLE transaction, re-execute this run's earlier db steps in
        order so that their writes are visible, run the call, then roll
        everything back. The re-executed results are not used; validate
        checks the memo. Conflict and timing errors raise RetryableDbError."""
        tx = self.begin(outside_v=True)
        try:
            for earlier in prior:
                self.run_in_savepoint(tx, earlier, runner_for(earlier))
            return self.run_in_savepoint(tx, call, runner_for(call))
        finally:
            self.rollback(tx)

    def run_in_savepoint(
        self, tx: BusinessTx, call: StepCall, runner: StepRunner
    ) -> StepResult:
        """Run one db step in its own savepoint. Its errors roll back the
        savepoint and come back as error results; conflict and timing errors
        raise RetryableDbError (§4.6)."""
        session = ControlledSession(
            bind=tx.connection, join_transaction_mode="create_savepoint"
        )
        try:
            value = runner(session)
            session.flush()  # unflushed ORM writes are invisible to SQL (Appendix A.3)
            self._check_deferred_constraints(session)
            payload = self._canon.result_bytes(value)
            session._dory_release()
        except (DorySignal, DoryError):
            session._dory_abort()
            raise
        except Exception as exc:
            session._dory_abort()
            sqlstate = sqlstate_of(exc)
            if sqlstate is not None and is_retryable_sqlstate(sqlstate):
                raise RetryableDbError(sqlstate, str(exc)) from exc
            return StepResult(error=canonical_error(exc, sqlstate))
        finally:
            session._dory_close()
        return StepResult(output=payload)

    def savepoint(self, tx: BusinessTx, name: str) -> None:
        tx.savepoints[name] = tx.connection.begin_nested()

    def rollback_to_savepoint(self, tx: BusinessTx, name: str) -> None:
        tx.savepoints.pop(name).rollback()

    def rollback(self, tx: BusinessTx) -> None:
        """Best effort: a transaction outside V, or an abandoned V."""
        if not tx.active:
            return
        tx.active = False
        try:
            if tx.transaction.is_active:  # not after a COMMIT whose answer was lost
                tx.transaction.rollback()
        except Exception:
            tx.connection.invalidate()
        finally:
            tx.connection.close()

    def rollback_confirmed(self, tx: BusinessTx) -> None:
        """Roll V back before repair may execute a compute step; raise
        UNKNOWN_OUTCOME when the rollback cannot be confirmed (§4.4, §8.5)."""
        if not tx.active:
            return
        tx.active = False
        try:
            tx.transaction.rollback()
        except Exception as exc:
            tx.connection.invalidate()
            raise DoryError(
                Reason.UNKNOWN_OUTCOME, f"rollback of {tx.label} not confirmed"
            ) from exc
        finally:
            tx.connection.close()

    def commit(
        self,
        tx: BusinessTx,
        execution: WorkflowExecution,
        status: WorkflowStatus,
        outcome: Outcome,
        error_reason: Optional[Reason] = None,
    ) -> None:
        """Check the execution ID, write the workflow's outcome and COMMIT,
        all in V (§8.3). V is rolled back when any of it fails."""
        try:
            self._status.update_outcome_in(tx, execution, status, outcome, error_reason)
            for sp in reversed(list(tx.savepoints.values())):
                if sp.is_active:
                    sp.commit()
            tx.transaction.commit()
        except DoryError:
            self.rollback(tx)  # e.g. a newer execution owns the workflow
            raise
        except Exception as exc:
            self.rollback(tx)
            sqlstate = sqlstate_of(exc)
            if sqlstate is not None and is_conflict_sqlstate(sqlstate):
                raise ValidationConflict(sqlstate) from exc
            if isinstance(exc, sa.exc.DBAPIError) and exc.connection_invalidated:
                # Only the acknowledgement may have been lost: resolve it (§8.5).
                raise CommitOutcomeUnknown(str(exc)) from exc
            raise DoryError(Reason.COMMIT_FAILED, str(exc), sqlstate=sqlstate) from exc
        tx.active = False
        tx.connection.close()
        for hook in tx.after_commit:
            hook()

    def migrate(self) -> None:
        migrate_engine(self.engine)

    def dispose(self) -> None:
        self.engine.dispose()

    def _check_deferred_constraints(self, session: Session) -> None:
        """§4.6: check deferred constraints inside the step's savepoint.
        FAKE: the real binding restores each constraint's initial mode afterwards."""
        if not self._sqlite:
            session.execute(sa.text("SET CONSTRAINTS ALL IMMEDIATE"))


def migrate_engine(engine: Engine) -> None:
    """Create the dory_meta tables. FAKE: no versioned upgrades, grants or
    retention jobs yet (Appendix B)."""
    if engine.dialect.name == "sqlite":
        return  # SQLite keeps the workflow status in memory and needs no tables
    with engine.begin() as conn:
        conn.exec_driver_sql(DDL)


def sqlstate_of(exc: BaseException) -> Optional[str]:
    orig = getattr(exc, "orig", None) or exc  # SQLAlchemy wraps the driver error
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if code:
        return str(code)
    if "database is locked" in str(orig):  # FAKE: SQLite stand-in for 55P03
        return "55P03"
    return None


def canonical_error(exc: BaseException, sqlstate: Optional[str]) -> CanonicalError:
    """Only stable PostgreSQL error fields; no pids, timestamps or driver objects (§3.4)."""
    orig = getattr(exc, "orig", None) or exc
    diag = getattr(orig, "diag", None)
    text = str(orig).strip()
    message = getattr(diag, "message_primary", None) or (
        text.splitlines()[0] if text else type(orig).__name__
    )
    return CanonicalError(
        category=type(orig).__name__,
        sqlstate=sqlstate,
        constraint=getattr(diag, "constraint_name", None),
        object_name=getattr(diag, "table_name", None),
        message=message,
    )
