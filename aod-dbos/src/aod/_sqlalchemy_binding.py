"""DatabaseBinding over an SQLAlchemy engine, and the controlled session a
db task gets from aod.sql_session() (Appendix A.3). AoD(engine=...)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Optional

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine, NestedTransaction, Transaction
from sqlalchemy.orm import Session

from ._binding import (
    BusinessTx,
    TaskRunner,
    canonical_error,
    is_conflict_sqlstate,
    is_retryable_sqlstate,
    sqlstate_of,
)
from ._codec import Canonicalizer
from ._config import AodConfig
from ._errors import AodError, EndRound, Reason, RetryableDbError, RoundSignal
from ._requests import RequestManager
from ._schema import DDL
from ._types import (
    IsolationLevel,
    Outcome,
    RequestHandle,
    RequestStatus,
    TaskCall,
    TaskResult,
)


@dataclass(eq=False, kw_only=True)
class SqlAlchemyTx(BusinessTx):
    connection: Connection
    transaction: Transaction
    savepoints: dict[str, NestedTransaction] = field(default_factory=dict)


class ControlledSession(Session):
    """What aod.sql_session() returns inside an AoD db task (Appendix A.3).

    Bound to V or the current W segment with join_transaction_mode=
    "create_savepoint", so the session's own transaction is the task's
    savepoint. Transaction control is refused; only the runtime ends it.
    """

    def commit(self) -> None:
        raise AodError(Reason.UNSUPPORTED, "commit() inside an AoD task")

    def rollback(self) -> None:
        raise AodError(Reason.UNSUPPORTED, "rollback() inside an AoD task")

    def close(self) -> None:
        """Ends the task's logical handle only; the transaction stays open."""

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


class SqlAlchemyBinding:
    """Binding over the SQLAlchemy engine of the business database.

    FAKE on SQLite: one isolation level (V uses BEGIN IMMEDIATE for writer
    exclusion), no SET LOCAL, no deferred-constraint check, "database is
    locked" stands in for 55P03, and writes are detected with total_changes().
    On PostgreSQL every db task counts as a write until write detection is
    designed, which only costs extra W replay (§4.5).
    """

    accessor: Literal["sql_session", "cursor"] = "sql_session"

    def __init__(
        self,
        engine: Engine,
        *,
        canon: Canonicalizer,
        requests: RequestManager,
        config: AodConfig,
    ) -> None:
        self._engine = engine
        self._canon = canon
        self._requests = requests
        self._config = config
        self._sqlite = engine.dialect.name == "sqlite"

    def begin(self, level: IsolationLevel, *, label: str) -> BusinessTx:
        conn = self._engine.connect()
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
                        f"SET LOCAL lock_timeout = {int(self._config.w_lock_timeout_ms)}"
                    )
                    conn.exec_driver_sql(
                        "SET LOCAL statement_timeout = "
                        f"{int(self._config.w_statement_timeout_ms)}"
                    )
        except Exception:
            conn.close()
            raise
        return SqlAlchemyTx(label, level, connection=conn, transaction=trans)

    def run_in_savepoint(
        self, tx: BusinessTx, call: TaskCall, runner: TaskRunner
    ) -> TaskResult:
        sa_tx = _sa(tx)
        session = ControlledSession(
            bind=sa_tx.connection, join_transaction_mode="create_savepoint"
        )
        before = self._write_marker(sa_tx)
        try:
            value = runner(session)
            session.flush()  # unflushed ORM writes are invisible to SQL (Appendix A.3)
            self._check_deferred_constraints(session)
            payload = self._canon.result_bytes(value)
            session._aod_release()
        except (RoundSignal, AodError):
            session._aod_abort()
            raise
        except Exception as exc:
            session._aod_abort()
            sqlstate = sqlstate_of(exc)
            if sqlstate is not None and is_retryable_sqlstate(sqlstate):
                raise RetryableDbError(sqlstate, str(exc)) from exc
            return TaskResult(error=canonical_error(exc, sqlstate))
        finally:
            session._aod_close()
        after = self._write_marker(sa_tx)
        wrote = before is None or after is None or after != before
        return TaskResult(value=payload, wrote=wrote)

    def savepoint(self, tx: BusinessTx, name: str) -> None:
        sa_tx = _sa(tx)
        sa_tx.savepoints[name] = sa_tx.connection.begin_nested()

    def rollback_to_savepoint(self, tx: BusinessTx, name: str) -> None:
        _sa(tx).savepoints.pop(name).rollback()

    def rollback(self, tx: BusinessTx) -> None:
        sa_tx = _sa(tx)
        if not sa_tx.active:
            return
        sa_tx.active = False
        try:
            sa_tx.transaction.rollback()
        except Exception:
            sa_tx.connection.invalidate()
        finally:
            sa_tx.connection.close()

    def rollback_confirmed(self, tx: BusinessTx) -> None:
        sa_tx = _sa(tx)
        if not sa_tx.active:
            return
        sa_tx.active = False
        try:
            sa_tx.transaction.rollback()
        except Exception as exc:
            sa_tx.connection.invalidate()
            raise AodError(
                Reason.UNKNOWN_OUTCOME, f"rollback of {sa_tx.label} not confirmed"
            ) from exc
        finally:
            sa_tx.connection.close()

    def commit(
        self,
        tx: BusinessTx,
        handle: RequestHandle,
        status: RequestStatus,
        outcome: Outcome,
        failure_reason: Optional[Reason] = None,
    ) -> None:
        sa_tx = _sa(tx)
        try:
            self._requests.finalize_in(sa_tx, handle, status, outcome, failure_reason)
            for sp in reversed(list(sa_tx.savepoints.values())):
                if sp.is_active:
                    sp.commit()
            sa_tx.transaction.commit()
        except AodError:
            raise
        except Exception as exc:
            self.rollback(sa_tx)
            sqlstate = sqlstate_of(exc)
            if sqlstate is not None and is_conflict_sqlstate(sqlstate):
                raise EndRound(sqlstate) from exc
            if isinstance(exc, sa.exc.DBAPIError) and exc.connection_invalidated:
                # FAKE: RESOLVING (§8.5) is not implemented; the outcome stays unknown.
                raise AodError(Reason.UNKNOWN_OUTCOME, "commit acknowledgement lost") from exc
            raise AodError(Reason.COMMIT_FAILED, str(exc), sqlstate=sqlstate) from exc
        sa_tx.active = False
        sa_tx.connection.close()
        for hook in sa_tx.after_commit:
            hook()

    def run_outside(self, isolation_level: str, runner: TaskRunner) -> Any:
        engine = self._engine.execution_options(isolation_level=isolation_level)
        with Session(engine) as session, session.begin():
            return runner(session)

    def migrate(self) -> None:
        """Create the aod_meta tables. FAKE: no versioned upgrades, grants or
        retention jobs yet (Appendix B)."""
        if self._sqlite:
            return  # FAKE: the in-memory request and memo stores need no tables
        with self._engine.begin() as conn:
            conn.exec_driver_sql(DDL)

    def _write_marker(self, tx: SqlAlchemyTx) -> Optional[int]:
        if not self._sqlite:
            return None
        return int(tx.connection.exec_driver_sql("SELECT total_changes()").scalar_one())

    def _check_deferred_constraints(self, session: Session) -> None:
        """§4.6: check deferred constraints inside the task's savepoint.
        FAKE: the real binding restores each constraint's initial mode afterwards."""
        if not self._sqlite:
            session.execute(sa.text("SET CONSTRAINTS ALL IMMEDIATE"))


def _sa(tx: BusinessTx) -> SqlAlchemyTx:
    assert isinstance(tx, SqlAlchemyTx), f"{tx.label} was not begun by SqlAlchemyBinding"
    return tx
