"""Database binding: the only component that opens and ends business
transactions (design §2.4, §4.6, §8.3), and the controlled session that
ds.sql_session() returns inside an AoD workflow (Appendix A.3).

It works on its own SQLAlchemy engine for the business database
(DBOSConfig["aod"]["database_url"]). V is one SERIALIZABLE transaction.
In prepare and repair each transaction runs outside V, in a REPEATABLE READ
transaction of its own that first re-executes this run's earlier
transactions and is always rolled back (§4.5). Every transaction the
workflow function calls runs in a savepoint of one of them.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine, NestedTransaction, Transaction
from sqlalchemy.orm import Session

from ._codec import Canonicalizer
from ._config import AodConfig
from ._errors import (
    AodError,
    CanonicalError,
    Reason,
    RetryableDbError,
    AodSignal,
    ValidationConflict,
)
from ._status import WorkflowStatusStore
from ._schema import DDL
from ._types import (
    IsolationLevel,
    Outcome,
    WorkflowExecution,
    WorkflowStatusString,
    StepCall,
    StepResult,
)

# Runs the transaction's function with its controlled session bound (see
# Attempt.execute_transaction).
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
    level: IsolationLevel
    connection: Connection
    transaction: Transaction
    savepoints: dict[str, NestedTransaction] = field(default_factory=dict)
    after_commit: list[Callable[[], None]] = field(default_factory=list)
    active: bool = True


class ControlledSession(Session):
    """What ds.sql_session() returns inside a transaction of an AoD workflow.

    Bound to V or a transaction outside V with join_transaction_mode=
    "create_savepoint", so the session's own transaction is the step's
    savepoint. Transaction control is refused; only the runtime ends it.
    """

    def commit(self) -> None:
        raise AodError(Reason.UNSUPPORTED, "commit() inside an AoD step")

    def rollback(self) -> None:
        raise AodError(Reason.UNSUPPORTED, "rollback() inside an AoD step")

    def close(self) -> None:
        """Ends the step's logical handle only; the transaction stays open."""

    def connection(  # type: ignore[override]
        self,
        bind_arguments: Optional[dict[str, Any]] = None,
        execution_options: Optional[dict[str, Any]] = None,
    ) -> Connection:
        if execution_options and "isolation_level" in execution_options:
            raise AodError(Reason.UNSUPPORTED, "isolation level is fixed by AoD")
        # FAKE: returns the physical connection; the real session returns a
        # controlled wrapper that hides it.
        return super().connection(
            bind_arguments=bind_arguments, execution_options=execution_options
        )

    # Used by the binding only.
    def _aod_release(self) -> None:
        Session.commit(self)  # RELEASE SAVEPOINT

    def _aod_abort(self) -> None:
        Session.rollback(self)  # ROLLBACK TO SAVEPOINT

    def _aod_close(self) -> None:
        Session.close(self)


class DatabaseBinding:
    """FAKE on SQLite: one isolation level (V uses BEGIN IMMEDIATE for writer
    exclusion), no SET LOCAL, no deferred-constraint check, and "database is
    locked" stands in for 55P03.
    """

    def __init__(
        self,
        config: AodConfig,
        *,
        canon: Canonicalizer,
        status: WorkflowStatusStore,
    ) -> None:
        self.engine: Engine = sa.create_engine(config.database_url)
        self._canon = canon
        self._status = status
        self._config = config
        self._sqlite = self.engine.dialect.name == "sqlite"

    def same_database(self, engine: Engine) -> bool:
        """Whether a DBOS datasource's engine is on the business database."""
        a, b = self.engine.url, engine.url
        return (a.get_backend_name(), a.host, a.port, a.database) == (
            b.get_backend_name(),
            b.host,
            b.port,
            b.database,
        )

    def begin(self, level: IsolationLevel, *, label: str) -> BusinessTx:
        conn = self.engine.connect()
        try:
            if self._sqlite:
                trans = conn.begin()
                conn.exec_driver_sql(
                    "BEGIN IMMEDIATE" if level is IsolationLevel.SERIALIZABLE else "BEGIN"
                )
            else:
                conn.execution_options(isolation_level=level.value)
                trans = conn.begin()
                if level is IsolationLevel.REPEATABLE_READ:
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
        return BusinessTx(label, level, conn, trans)

    def run_outside_v(
        self,
        prior: Sequence[StepCall],
        call: StepCall,
        runner_for: Callable[[StepCall], StepRunner],
    ) -> StepResult:
        """Run a transaction of prepare or repair outside V (§4.5): in a new
        transaction, re-execute this run's earlier transactions in order so
        that their writes are visible, run the call, then roll everything
        back. The re-executed results are not used; validate checks the
        trace. Conflict and timing errors raise RetryableDbError."""
        tx = self.begin(IsolationLevel.REPEATABLE_READ, label="outside-V")
        try:
            for earlier in prior:
                self.run_in_savepoint(tx, earlier, runner_for(earlier))
            return self.run_in_savepoint(tx, call, runner_for(call))
        finally:
            self.rollback(tx)

    def run_in_savepoint(
        self, tx: BusinessTx, call: StepCall, runner: StepRunner
    ) -> StepResult:
        """Run one transaction in its own savepoint. Its errors roll back the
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
            session._aod_release()
        except (AodSignal, AodError):
            session._aod_abort()
            raise
        except Exception as exc:
            session._aod_abort()
            sqlstate = sqlstate_of(exc)
            if sqlstate is not None and is_retryable_sqlstate(sqlstate):
                raise RetryableDbError(sqlstate, str(exc)) from exc
            return StepResult(error=canonical_error(exc, sqlstate))
        finally:
            session._aod_close()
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
            tx.transaction.rollback()
        except Exception:
            tx.connection.invalidate()
        finally:
            tx.connection.close()

    def rollback_confirmed(self, tx: BusinessTx) -> None:
        """Roll V back before repair may execute a step; raise
        UNKNOWN_OUTCOME when the rollback cannot be confirmed (§4.4, §8.5)."""
        if not tx.active:
            return
        tx.active = False
        try:
            tx.transaction.rollback()
        except Exception as exc:
            tx.connection.invalidate()
            raise AodError(
                Reason.UNKNOWN_OUTCOME, f"rollback of {tx.label} not confirmed"
            ) from exc
        finally:
            tx.connection.close()

    def commit(
        self,
        tx: BusinessTx,
        execution: WorkflowExecution,
        status: WorkflowStatusString,
        outcome: Outcome,
        error_reason: Optional[Reason] = None,
    ) -> None:
        """Check the owner_xid, write the workflow's outcome and COMMIT, all
        in V (§8.3)."""
        try:
            self._status.update_outcome_in(tx, execution, status, outcome, error_reason)
            for sp in reversed(list(tx.savepoints.values())):
                if sp.is_active:
                    sp.commit()
            tx.transaction.commit()
        except AodError:
            raise
        except Exception as exc:
            self.rollback(tx)
            sqlstate = sqlstate_of(exc)
            if sqlstate is not None and is_conflict_sqlstate(sqlstate):
                raise ValidationConflict(sqlstate) from exc
            if isinstance(exc, sa.exc.DBAPIError) and exc.connection_invalidated:
                # FAKE: RESOLVING (§8.5) is not implemented; the outcome stays unknown.
                raise AodError(Reason.UNKNOWN_OUTCOME, "commit acknowledgement lost") from exc
            raise AodError(Reason.COMMIT_FAILED, str(exc), sqlstate=sqlstate) from exc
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
    """Create the aod_meta tables. FAKE: no versioned upgrades, grants or
    retention jobs yet (Appendix B)."""
    if engine.dialect.name == "sqlite":
        return  # FAKE: the in-memory status and step output stores need no tables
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
