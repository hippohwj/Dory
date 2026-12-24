"""Database binding: the only component that opens and ends business
transactions (design §2.4, §4.6, §8.3), and the controlled session a db
step's function gets inside a Dory workflow (Appendix A.3).

It works on its own SQLAlchemy engine for the business database (the
database_url setting). Every business transaction it opens is
SERIALIZABLE. V is one of them. In prepare and repair each db step runs
outside V, in a business transaction of its own that first re-executes this
run's earlier db steps (§4.5; with the setting replay_writers_only those
that wrote, which the binding then measures). The two differ only in how they
end: V commits, a transaction outside V is always rolled back. Every db step
runs in a savepoint of one of them.

The step's function gets a ControlledSession on that savepoint. It refuses
what would end or reconfigure Dory's transaction (Appendix A.3), and after
the function returns the binding checks what it cannot refuse beforehand:
that no savepoint of the function is still open, and that the transaction
is still open, which raw COMMIT or ROLLBACK in SQL would have ended. Dory
parses no SQL.

On PostgreSQL a commit guard keeps such a COMMIT from committing anything:
each business transaction holds two equal rows in a temp table whose unique
constraint is checked at COMMIT, so a COMMIT fails and rolls everything
back; only Dory deletes the rows, right before it commits V. Once the
step's SQL has ended the transaction, the binding refuses the step's further
statements, which the driver would run in a new transaction without the
guard.

On SQL Server (_mssql.py) there is no such guard, and an error can end the
whole transaction: the binding compares the transaction's ID at the end of
every db step and before COMMIT, and never commits another transaction than
the one it began.
"""

from __future__ import annotations

import dataclasses
import logging
import sys
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Callable, NamedTuple, NoReturn, Optional

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine, NestedTransaction, Transaction
from sqlalchemy.orm import Session

from . import _handles as handles
from . import _mssql as mssql
from . import _progress as progress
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

_log = logging.getLogger("dory")

# Runs the db step's function with its controlled session (see
# Attempt.execute_db_step).
StepRunner = Callable[[Session], Any]

CONFLICT = "40001"  # serialization_failure: a conflict with another transaction
_CONFLICT = frozenset({CONFLICT, "40P01"})
LOCK_TIMEOUT = "55P03"  # lock_not_available: a lock wait given up
_TIMING = frozenset({LOCK_TIMEOUT, "57014"})
# The server went away: admin_shutdown, crash_shutdown, cannot_connect_now.
_SHUTDOWN = frozenset({"57P01", "57P02", "57P03"})
# A lost connection the driver reports without a SQLSTATE (connection_failure).
CONNECTION_LOST = "08006"


def is_retryable_sqlstate(sqlstate: str) -> bool:
    """Not step results: in V they end the validation, outside V the
    execution is tried again (§4.5, §4.6). Besides conflicts and timeouts
    these are resource errors (class 53) and a lost connection (class 08)."""
    return (
        sqlstate in _CONFLICT
        or sqlstate in _TIMING
        or sqlstate in _SHUTDOWN
        or sqlstate.startswith(("53", "08"))
    )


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
    # Constraints declared INITIALLY DEFERRED, read once per transaction:
    # each db step puts them back in that mode after its check (§4.6).
    initially_deferred: Optional[list[str]] = None
    # V's session on the server (pid, backend_start), to end it when the
    # client loses the connection (§8.5). None outside V and on SQLite.
    backend: Optional[tuple[int, Any]] = None
    # The PostgreSQL snapshot the transaction reads on, taken when it begins
    # (_progress.py); on SQL Server the Change Tracking version read then.
    # None on SQLite, and on SQL Server with Change Tracking off.
    snapshot: Optional[str] = None
    # SQL Server: the transaction's ID, and whether an error or the step's
    # SQL has ended that transaction since (_mssql.py).
    txid: Optional[int] = None
    lost: bool = False
    # The handles the transaction's db steps bound, by ID (_handles.py):
    # empty when it begins, cleared when it ends.
    env: dict[str, Any] = field(default_factory=dict)


class ControlledSession(Session):
    """The session a db step's function gets inside a Dory workflow
    (Appendix A.3).

    Bound to V or a transaction outside V with join_transaction_mode=
    "create_savepoint", so the session's own transaction is the step's
    savepoint. Only the runtime ends it:

        commit, rollback, begin, invalidate   refused; the workflow fails
                                              with UNSUPPORTED
        begin_nested                          allowed: a savepoint inside the
                                              step's, to end before returning
        get_transaction,                      a ControlledTransaction; the
        get_nested_transaction                step's own savepoint is Dory's
        an isolation level for a statement    refused; Dory fixes it
        execution options for the connection, refused: the session's
        bind = ..., bind_mapper, bind_table   configuration is frozen
                                              (statements take options)
        close, reset                          end the logical handle only:
                                              ORM objects are detached, the
                                              savepoint stays
        connection, get_bind, bind            a ControlledConnection, not the
                                              physical connection

    A refused call stays refused when the function catches the DoryError:
    the step fails all the same when the function returns. SQLAlchemy's own
    calls of get_bind and bind still get the physical connection.
    """

    _dory_refused: Optional[str] = None
    _dory_root: Any = None

    def commit(self) -> NoReturn:
        self._dory_refuse("Session.commit()")

    def rollback(self) -> NoReturn:
        self._dory_refuse("Session.rollback()")

    def begin(self, nested: bool = False) -> Any:
        if nested:  # begin_nested() calls begin(nested=True)
            return ControlledTransaction(self, super().begin(nested=True))
        self._dory_refuse("Session.begin()")

    def invalidate(self) -> NoReturn:
        self._dory_refuse("Session.invalidate()")

    def get_transaction(self) -> Optional[ControlledTransaction]:  # type: ignore[override]
        return self._dory_controlled(Session.get_transaction(self))

    def get_nested_transaction(self) -> Optional[ControlledTransaction]:  # type: ignore[override]
        return self._dory_controlled(Session.get_nested_transaction(self))

    def get_bind(self, *args: Any, **kwargs: Any) -> Any:
        bind = super().get_bind(*args, **kwargs)
        return bind if _called_by_sqlalchemy() else ControlledConnection(self, bind)

    @property  # type: ignore[override]
    def bind(self) -> Any:
        bind = self.__dict__.get("_dory_bind")
        if bind is None or _called_by_sqlalchemy():
            return bind
        return ControlledConnection(self, bind)

    @bind.setter
    def bind(self, value: Any) -> None:
        if not _called_by_sqlalchemy():  # Session.__init__ sets it
            self._dory_refuse("binding the session to another connection")
        self.__dict__["_dory_bind"] = value

    def bind_mapper(self, *args: Any, **kwargs: Any) -> NoReturn:
        self._dory_refuse("Session.bind_mapper()")

    def bind_table(self, *args: Any, **kwargs: Any) -> NoReturn:
        self._dory_refuse("Session.bind_table()")

    def close(self) -> None:
        """Ends the step's logical handle only; the savepoint stays open."""
        self.expunge_all()

    def reset(self) -> None:
        self.close()

    def connection(  # type: ignore[override]
        self,
        bind_arguments: Optional[dict[str, Any]] = None,
        execution_options: Optional[dict[str, Any]] = None,
    ) -> ControlledConnection:
        if execution_options:  # they would stay on the connection for later steps
            self._dory_refuse("setting execution options on Dory's connection")
        return ControlledConnection(self, super().connection(bind_arguments=bind_arguments))

    def execute(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
        self._dory_check_options(kwargs.get("execution_options"))
        return super().execute(statement, *args, **kwargs)

    def scalar(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
        self._dory_check_options(kwargs.get("execution_options"))
        return super().scalar(statement, *args, **kwargs)

    def scalars(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
        self._dory_check_options(kwargs.get("execution_options"))
        return super().scalars(statement, *args, **kwargs)

    def _dory_refuse(self, what: str) -> NoReturn:
        self._dory_refused = self._dory_refused or what
        raise DoryError(Reason.UNSUPPORTED, f"{what} inside a Dory db step")

    def _dory_check_options(self, options: Optional[Mapping[str, Any]]) -> None:
        if options and "isolation_level" in options:
            self._dory_refuse("setting the isolation level")

    def _dory_controlled(self, transaction: Any) -> Optional[ControlledTransaction]:
        return None if transaction is None else ControlledTransaction(self, transaction)

    # Used by the binding only.
    def _dory_begin(self) -> None:
        """Begin the session's transaction now: SAVEPOINT on the connection."""
        Session.connection(self)
        self._dory_root = Session.get_transaction(self)

    def _dory_violation(self) -> Optional[str]:
        """What the function did that the step cannot end with, if anything."""
        if self._dory_refused is not None:
            return f"{self._dory_refused} inside a Dory db step"
        root = self._dory_root
        if Session.get_transaction(self) is not root or not root.is_active:
            return "a Dory db step ended its savepoint"
        if self.in_nested_transaction():
            return "a savepoint the db step began with begin_nested() is still open"
        return None

    def _dory_release(self) -> None:
        Session.commit(self)  # RELEASE SAVEPOINT

    def _dory_abort(self) -> None:
        Session.rollback(self)  # ROLLBACK TO SAVEPOINT

    def _dory_close(self) -> None:
        Session.close(self)


class ControlledConnection:
    """What ControlledSession.connection() returns: SQL runs on the step's
    savepoint as before, but the physical connection, its DBAPI connection,
    its engine (whose new connections would be outside V) and the ends of
    its transaction stay with Dory (Appendix A.3)."""

    def __init__(self, session: ControlledSession, connection: Connection) -> None:
        self._session = session
        self._connection = connection

    def execute(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
        self._session._dory_check_options(kwargs.get("execution_options"))
        return self._connection.execute(statement, *args, **kwargs)

    def exec_driver_sql(self, statement: str, *args: Any, **kwargs: Any) -> Any:
        self._session._dory_check_options(kwargs.get("execution_options"))
        return self._connection.exec_driver_sql(statement, *args, **kwargs)

    def scalar(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
        self._session._dory_check_options(kwargs.get("execution_options"))
        return self._connection.scalar(statement, *args, **kwargs)

    def scalars(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
        self._session._dory_check_options(kwargs.get("execution_options"))
        return self._connection.scalars(statement, *args, **kwargs)

    def begin_nested(self) -> ControlledTransaction:
        """A savepoint inside the step's, to end before the step returns."""
        return ControlledTransaction(self._session, self._connection.begin_nested())

    def in_transaction(self) -> bool:
        return True

    def in_nested_transaction(self) -> bool:
        return self._connection.in_nested_transaction()

    def get_isolation_level(self) -> Any:
        return self._connection.get_isolation_level()

    def execution_options(self, **options: Any) -> ControlledConnection:
        """Refused with options: they would stay on the connection for the
        later steps. A statement takes them: execute(..., execution_options=)."""
        if options:
            self._session._dory_refuse("setting execution options on Dory's connection")
        return self

    def get_execution_options(self) -> Any:
        return self._connection.get_execution_options()

    @property
    def dialect(self) -> Any:
        return self._connection.dialect

    def close(self) -> None:
        """Ends the logical handle only."""

    def commit(self) -> NoReturn:
        self._session._dory_refuse("Connection.commit()")

    def rollback(self) -> NoReturn:
        self._session._dory_refuse("Connection.rollback()")

    def begin(self) -> NoReturn:
        self._session._dory_refuse("Connection.begin()")

    def invalidate(self, exception: Optional[BaseException] = None) -> NoReturn:
        self._session._dory_refuse("Connection.invalidate()")

    def detach(self) -> NoReturn:
        self._session._dory_refuse("Connection.detach()")

    def get_transaction(self) -> NoReturn:
        self._session._dory_refuse("Connection.get_transaction()")

    @property
    def connection(self) -> NoReturn:
        self._session._dory_refuse("the DBAPI connection")

    @property
    def engine(self) -> NoReturn:
        self._session._dory_refuse("the engine")

    def __getattr__(self, name: str) -> NoReturn:
        raise AttributeError(f"{name} is not available on a Dory db step's connection")


class ControlledTransaction:
    """A savepoint as the db step's function sees it: one it began with
    begin_nested(), which it ends as usual, or the step's own, from
    get_transaction(), which only Dory ends. Neither hands out its
    connection (Appendix A.3)."""

    def __init__(self, session: ControlledSession, transaction: Any) -> None:
        self._session = session
        self._transaction = transaction

    def commit(self) -> None:
        self._dory_check("commit()")
        self._transaction.commit()

    def rollback(self) -> None:
        self._dory_check("rollback()")
        self._transaction.rollback()

    def close(self) -> None:
        self._dory_check("close()")
        self._transaction.close()

    @property
    def is_active(self) -> bool:
        return bool(self._transaction.is_active)

    def __enter__(self) -> ControlledTransaction:
        self._dory_check("a with block")
        self._transaction.__enter__()
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self._transaction.__exit__(*exc_info)

    @property
    def connection(self) -> NoReturn:
        self._session._dory_refuse("a savepoint's connection")

    def __getattr__(self, name: str) -> NoReturn:
        raise AttributeError(f"{name} is not available on a Dory db step's savepoint")

    def _dory_check(self, what: str) -> None:
        if self._transaction is self._session._dory_root:
            self._session._dory_refuse(f"{what} on the db step's own savepoint")


class OutsideV(NamedTuple):
    """What a transaction outside V did (run_outside_v): the call's result,
    None when it stopped before the call; the snapshot it read on; and the
    results of the earlier db steps it re-executed, in order."""

    result: Optional[StepResult]
    snapshot: Optional[str]
    earlier: list[StepResult]


class DatabaseBinding:
    """FAKE on SQLite: no isolation levels (SQLite transactions are
    serializable anyway; V uses BEGIN IMMEDIATE for writer exclusion), no
    SET LOCAL, no deferred-constraint check, no commit guard (a raw COMMIT
    in a db step commits), and "database is locked" stands in for 55P03.
    On SQL Server see _mssql.py.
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
        self._mssql = self.engine.dialect.name == mssql.NAME
        if self._mssql:
            mssql.listen(engine)
        self._tracking: Optional[bool] = None  # SQL Server: is Change Tracking on
        self._memory_optimized: Optional[bool] = None  # SQL Server: see optimistic
        self._writes: Optional[str] = None  # the query rows_written asks
        self._writes_asked = False  # whether writes_query has tried it
        # Servers by their start time: whether each is this database's (not_progress).
        self._own_server: dict[str, bool] = {}
        if not sa.event.contains(engine, "before_cursor_execute", _refuse_after_end):
            sa.event.listen(engine, "before_cursor_execute", _refuse_after_end)

    def same_database(self, database_url: str) -> bool:
        """Whether database_url names the business database."""
        a, b = self.engine.url, sa.engine.make_url(database_url)
        return (a.get_backend_name(), a.host, a.port, a.database) == (
            b.get_backend_name(),
            b.host,
            b.port,
            b.database,
        )

    @property
    def optimistic(self) -> bool:
        """SQL Server: whether the business database has memory-optimized
        tables, which run under the engine's optimistic protocol (_mssql.py).
        Asked once, when the first business transaction begins."""
        if not self._mssql:
            return False
        if self._memory_optimized is None:
            self._memory_optimized = mssql.memory_optimized(self.engine)
        return self._memory_optimized

    def begin(self, *, outside_v: bool = False) -> BusinessTx:
        """Open a SERIALIZABLE business transaction: V, or one outside V,
        with the commit guard armed. A transaction outside V also gets short
        lock and statement timeouts, since it holds real locks while it runs
        (§4.5). On SQL Server's memory-optimized tables the tables carry the
        level and the session keeps its default (_mssql.py)."""
        optimistic = self.optimistic
        conn = self.engine.connect()
        backend: Optional[tuple[int, Any]] = None
        snapshot: Optional[str] = None
        txid: Optional[int] = None
        try:
            if self._sqlite:
                trans = conn.begin()
                conn.exec_driver_sql("BEGIN" if outside_v else "BEGIN IMMEDIATE")
            elif self._mssql:
                if not optimistic:
                    conn.execution_options(isolation_level="SERIALIZABLE")
                trans = conn.begin()
                config = self._config
                snapshot, txid = mssql.begin(
                    conn,
                    lock_timeout_ms=config.outside_v_lock_timeout_ms if outside_v else None,
                    statement_timeout_ms=config.outside_v_statement_timeout_ms if outside_v else None,
                )
            else:
                if not conn.info.get(_GUARD_CREATED):  # once per physical connection
                    conn.exec_driver_sql(_CREATE_GUARD)
                    conn.commit()
                    conn.info[_GUARD_CREATED] = True
                conn.execution_options(isolation_level="SERIALIZABLE")
                trans = conn.begin()
                conn.exec_driver_sql(_ARM_GUARD)
                snapshot = conn.execute(sa.text(progress.SNAPSHOT)).scalar_one()
                if not outside_v:
                    pid, started = conn.execute(sa.text(_BACKEND)).one()
                    backend = (pid, started)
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
        return BusinessTx(
            "outside-V" if outside_v else "V", conn, trans, backend=backend,
            snapshot=snapshot, txid=txid,
        )

    @property
    def tracks_progress(self) -> bool:
        """Whether committed_since can tell: on PostgreSQL, on SQL Server
        with Change Tracking on (asked once), not on SQLite."""
        if self._mssql:
            if self.optimistic:  # Change Tracking does not see those tables
                return False
            if self._tracking is None:
                self._tracking = mssql.tracking_enabled(self.engine)
            return self._tracking
        return not self._sqlite

    def committed_since(self, snapshot: Optional[str]) -> Optional[bool]:
        """Whether any transaction but Dory's own bookkeeping in this process
        committed on the database since snapshot was taken (_progress.py).
        None when that cannot be told: on SQLite, or without a snapshot."""
        if self._sqlite or snapshot is None:
            return None
        if self._mssql:
            return None if self.optimistic else mssql.committed_since(self.engine, snapshot)
        own = getattr(self._status, "own", None)
        with self.engine.connect() as conn:
            conn.execution_options(isolation_level="READ COMMITTED")
            found = conn.execute(
                sa.text(progress.COMMITTED_SINCE),
                {"snapshot": snapshot, "own": own.recent() if own is not None else []},
            ).scalar_one()
            conn.rollback()
        return bool(found)

    def not_progress(self, conn: Connection) -> None:
        """The transaction open on conn, the host's, is bookkeeping and not
        progress. It matters only on the business database's own PostgreSQL
        server, whose transaction IDs committed_since reads; servers are told
        apart by when they started. On SQL Server only transactions that
        change a tracked table count, and the host's change none."""
        own = getattr(self._status, "own", None)
        if own is None or conn.dialect.name != "postgresql":
            return
        started, xid = conn.exec_driver_sql(_STARTED_AND_XID).one()
        if self._own_server.get(started) is None:
            with self.engine.connect() as business:
                here = business.exec_driver_sql(_STARTED_AND_XID).one()[0]
                business.rollback()
            self._own_server[started] = here == started
        if self._own_server[started] and xid is not None:
            own.add(int(xid))

    def run_outside_v(
        self,
        prior: Sequence[StepCall],
        call: StepCall,
        runner_for: Callable[[StepCall], StepRunner],
        stop: Optional[Callable[[int, StepResult], bool]] = None,
        measure: Collection[int] = (),
    ) -> OutsideV:
        """Run a db step of prepare or repair outside V (§4.5): in a new
        SERIALIZABLE transaction, re-execute prior, this run's earlier db
        steps or those that wrote, in order so that their writes are
        visible, run the call, then roll everything back. Returns the call's result, the snapshot it read on
        and the re-executed results, which early validation compares with
        the memo; validate checks the memo in any case. stop, when given,
        sees each re-executed result with its index in prior as it comes;
        when it says so the transaction is rolled back without running the
        call, and the result is None. measure holds the step IDs of the steps
        whose results are to say what they left (StepResult.left). Conflict
        and timing errors raise RetryableDbError."""
        if measure:
            self.writes_query()  # tried once, before the transaction is open
        tx = self.begin(outside_v=True)

        def execute(step: StepCall) -> StepResult:
            return self.run_in_savepoint(
                tx, step, runner_for(step), measure=step.key.step_id in measure
            )

        try:
            earlier: list[StepResult] = []
            for i, step in enumerate(prior):
                earlier.append(execute(step))
                if stop is not None and stop(i, earlier[-1]):
                    return OutsideV(None, tx.snapshot, earlier)
            return OutsideV(execute(call), tx.snapshot, earlier)
        finally:
            self.rollback(tx)

    def writes_query(self) -> Optional[str]:
        """The query that counts the rows the current transaction changed so
        far (rows_written), or None where the database cannot be asked.
        Tried once, on a connection of its own: on SQL Server the dynamic
        management views it reads need VIEW SERVER STATE (VIEW DATABASE
        STATE for memory-optimized tables), and PostgreSQL counts nothing
        with track_counts off. Without it every db step counts as one that
        wrote."""
        if not self._writes_asked:
            name = self.engine.dialect.name
            sql = {"postgresql": _PG_WRITES, "sqlite": _SQLITE_WRITES, mssql.NAME: mssql.WRITES}[name]
            why = ""
            try:
                with self.engine.connect() as conn:
                    if conn.exec_driver_sql(sql).scalar() is None:
                        why = "track_counts is off"
                    conn.rollback()
            except Exception as exc:
                why = type(exc).__name__
            if why:
                _log.warning(
                    "Dory cannot count a db step's writes on %s (%s): replay_writers_only"
                    " leaves out no step", name, why,
                )
            self._writes = None if why else sql
            self._writes_asked = True
        return self._writes

    def rows_written(self, tx: BusinessTx) -> Optional[int]:
        """How many rows tx changed so far: inserted, updated and deleted
        (PostgreSQL: the transaction's tuple counters, which a row lock
        leaves alone; SQL Server: mssql.rows_written; SQLite: the
        connection's changes). Only the difference between two counts means
        anything. None where it cannot be asked."""
        sql = self.writes_query()
        if sql is None:
            return None
        if self._mssql:
            return mssql.rows_written(tx.connection)
        count = tx.connection.exec_driver_sql(sql).scalar()
        return None if count is None else int(count)

    def run_in_savepoint(
        self, tx: BusinessTx, call: StepCall, runner: StepRunner, *, measure: bool = False
    ) -> StepResult:
        """Run one db step in its own savepoint. Its errors roll back the
        savepoint and come back as error results; conflict, timing and
        connection errors raise RetryableDbError (§4.6). A step that broke
        the rules of its session (Appendix A.3) fails the workflow with
        UNSUPPORTED. SQL Server's memory-optimized tables have no savepoints
        (_mssql.py): there the step runs in the transaction itself.

        While the function runs, the step can bind handles in tx's
        environment and read the ones earlier steps of tx bound (_handles.py).
        Its new bindings join the environment only when it ends with a
        result, its savepoint released; an error result or a failure drops
        them.

        With measure, the result says whether the step left something in tx
        for the later db steps (StepResult.left): handles it bound, or rows it
        changed, counted inside its savepoint before Dory's own check of
        deferred constraints. An error result left nothing."""
        session = ControlledSession(
            bind=tx.connection,
            join_transaction_mode="rollback_only" if self.optimistic else "create_savepoint",
        )
        scope = handles.StepScope(tx.env, call.db_number)
        token = handles.enter(scope)
        info = tx.connection.info
        info[_IN_STEP] = True  # see _refuse_after_end
        try:
            try:
                result = self._run_step(tx, session, runner, measure)
            except BaseException:
                try:
                    session._dory_close()
                except Exception:
                    pass  # the step failed already: keep its error
                raise
            session._dory_close()
            if not result.is_error:  # the savepoint was released
                if measure and scope.new:
                    result = dataclasses.replace(result, left=True)
                scope.publish()
            return result
        finally:
            info.pop(_IN_STEP, None)
            handles.leave(token)

    def _run_step(
        self, tx: BusinessTx, session: ControlledSession, runner: StepRunner, measure: bool
    ) -> StepResult:
        try:
            session._dory_begin()
        except Exception as exc:
            sqlstate = sqlstate_of(exc)
            if sqlstate is not None and is_retryable_sqlstate(sqlstate):
                raise RetryableDbError(sqlstate, str(exc)) from exc
            raise
        try:
            before = self.rows_written(tx) if measure else None
            value = runner(session)
            violation = session._dory_violation()
            if violation is not None:
                raise DoryError(Reason.UNSUPPORTED, violation)
            session.flush()  # unflushed ORM writes are invisible to SQL (Appendix A.3)
            wrote = None if before is None else self.rows_written(tx) != before
            self._check_deferred_constraints(tx)
            payload = self._canon.result_bytes(value)
        except (DorySignal, DoryError):
            self._end_step(tx, session, release=False)
            raise
        except Exception as exc:
            # A refused call stays refused when the function caught it.
            violation = session._dory_violation()
            self._end_step(tx, session, release=False)
            if violation is not None:
                raise DoryError(Reason.UNSUPPORTED, violation) from exc
            if _is_commit_guard(exc):  # the transaction is still open
                raise DoryError(Reason.UNSUPPORTED, _GUARD_CHECKED) from exc
            sqlstate = sqlstate_of(exc)
            if sqlstate is not None and is_retryable_sqlstate(sqlstate):
                raise RetryableDbError(sqlstate, str(exc)) from exc
            if tx.lost:  # SQL Server: no savepoint holds this error
                why = mssql.NO_SAVEPOINT if self.optimistic else mssql.LOST
                raise DoryError(Reason.UNSUPPORTED, why, sqlstate=sqlstate) from exc
            return StepResult(error=canonical_error(exc, sqlstate), left=False if measure else None)
        self._end_step(tx, session, release=True)
        return StepResult(output=payload, left=wrote)

    def _end_step(self, tx: BusinessTx, session: ControlledSession, *, release: bool) -> None:
        """Release the step's savepoint, or roll back to it. When that fails
        and the transaction is gone, the step's SQL ended it (raw COMMIT or
        ROLLBACK): UNSUPPORTED. A lost connection is retryable. On SQL
        Server an error of the step may have ended the transaction too
        (_mssql.py): tx.lost says so, and _run_step decides what the error
        means."""
        try:
            if release and _driver_in_transaction(tx.connection) is False:
                raise DoryError(Reason.UNSUPPORTED, _ENDED)
            if release and self._mssql and self._lost(tx):
                raise DoryError(Reason.UNSUPPORTED, mssql.LOST)
            if not release and self._mssql and (self.optimistic or self._lost(tx)):
                # The step's error ended the transaction on the server, and the
                # savepoint with it; or the tables are memory-optimized and the
                # step never had one. Rolling back to the savepoint could only
                # fail: end SQLAlchemy's transaction instead, which ends its
                # savepoints without a statement.
                tx.lost = True
                tx.transaction.rollback()
                return
            if release:
                session._dory_release()
            else:
                session._dory_abort()
        except DoryError:
            raise
        except Exception as exc:
            sqlstate = sqlstate_of(exc)
            if tx.connection.invalidated or (sqlstate or "").startswith("08"):
                if release:
                    raise RetryableDbError(sqlstate or CONNECTION_LOST, str(exc)) from exc
                return  # the step failed anyway, and its transaction is gone
            if self._mssql and not release and self._lost(tx):
                return  # the savepoint went with the transaction
            if _driver_in_transaction(tx.connection) is False or sqlstate in _NO_SAVEPOINT:
                raise DoryError(Reason.UNSUPPORTED, _ENDED) from exc
            raise

    def _lost(self, tx: BusinessTx) -> bool:
        """SQL Server: whether the connection has left the transaction that
        tx began as. A check that fails counts as lost."""
        if not tx.lost:
            try:
                tx.lost = not mssql.same_transaction(tx.connection, tx.txid)
            except Exception:
                tx.lost = True
        return tx.lost

    def savepoint(self, tx: BusinessTx, name: str) -> None:
        if not self.optimistic:  # memory-optimized tables have none (_mssql.py)
            tx.savepoints[name] = tx.connection.begin_nested()

    def rollback_to_savepoint(self, tx: BusinessTx, name: str) -> None:
        if self.optimistic:
            self.rollback(tx)
            raise DoryError(Reason.UNSUPPORTED, mssql.NO_UNDO)
        tx.savepoints.pop(name).rollback()

    def rollback(self, tx: BusinessTx) -> None:
        """Best effort: a transaction outside V, or an abandoned V."""
        if not tx.active:
            return
        tx.active = False
        tx.env.clear()
        try:
            if tx.transaction.is_active:  # not after a COMMIT whose answer was lost
                tx.transaction.rollback()
        except Exception:
            tx.connection.invalidate()
        finally:
            tx.connection.close()

    def rollback_confirmed(self, tx: BusinessTx) -> None:
        """Roll V back before repair may execute a compute step (§4.4). When
        the connection is lost, end V's session on the server: V never ran
        COMMIT, so that rolls it back. Raise UNKNOWN_OUTCOME when neither can
        be confirmed (§8.5)."""
        if not tx.active:
            return
        tx.active = False
        tx.env.clear()
        try:
            tx.transaction.rollback()
        except Exception as exc:
            tx.connection.invalidate()
            if not self.end_session(tx):
                raise DoryError(
                    Reason.UNKNOWN_OUTCOME, f"rollback of {tx.label} not confirmed"
                ) from exc
        finally:
            tx.connection.close()

    def end_session(self, tx: BusinessTx) -> bool:
        """End V's session on the server, from a new connection, after the
        client lost V's (§8.5). A session that has run COMMIT has committed;
        any other ends rolled back, and its locks go with it. Return whether
        the session is gone; False when that cannot be confirmed, as when
        the database cannot be reached. The session's start time keeps a
        reused pid from ending another session."""
        if tx.backend is None:
            return False
        pid, started = tx.backend
        wait_ms = max(int(self._config.resolve_timeout_seconds * 1000), 1)
        try:
            with self.engine.connect() as conn:
                ended = conn.execute(
                    sa.text(_END_SESSION), {"pid": pid, "started": started, "wait_ms": wait_ms}
                ).scalar()
        except Exception:
            return False
        return ended is None or bool(ended)  # no row: the session was gone already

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
            if self._mssql:
                if self._lost(tx):  # never commit another transaction than V
                    raise DoryError(Reason.UNSUPPORTED, mssql.LOST)
            elif not self._sqlite:
                tx.connection.exec_driver_sql(_LIFT_GUARD)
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
        tx.env.clear()
        tx.connection.close()
        for hook in tx.after_commit:
            hook()

    def migrate(self) -> None:
        migrate_engine(self.engine)

    def dispose(self) -> None:
        self.engine.dispose()

    def _check_deferred_constraints(self, tx: BusinessTx) -> None:
        """§4.6: check the step's deferred constraints inside its savepoint,
        then put the constraints declared INITIALLY DEFERRED back in that
        mode, so that the next step starts as it would in a transaction of
        its own. The commit guard is lifted for the check and armed again
        after it; that list includes it. SQLite checks deferred constraints
        only at COMMIT, and SQL Server has none."""
        if self._sqlite or self._mssql:
            return
        conn = tx.connection
        if tx.initially_deferred is None:
            tx.initially_deferred = list(conn.execute(sa.text(_INITIALLY_DEFERRED)).scalars())
        conn.exec_driver_sql(_LIFT_GUARD)
        conn.exec_driver_sql("SET CONSTRAINTS ALL IMMEDIATE")
        conn.exec_driver_sql(f"SET CONSTRAINTS {', '.join(tx.initially_deferred)} DEFERRED")
        conn.exec_driver_sql(_ARM_GUARD)


_STARTED_AND_XID = (
    "SELECT extract(epoch FROM pg_postmaster_start_time())::text,"
    " pg_current_xact_id_if_assigned()::text"
)
_BACKEND = (
    "SELECT pid, backend_start FROM pg_catalog.pg_stat_activity WHERE pid = pg_backend_pid()"
)
_END_SESSION = (
    "SELECT pg_catalog.pg_terminate_backend(pid, :wait_ms) FROM pg_catalog.pg_stat_activity"
    " WHERE pid = :pid AND backend_start = :started"
)

_INITIALLY_DEFERRED = """
SELECT quote_ident(n.nspname) || '.' || quote_ident(c.conname)
FROM pg_catalog.pg_constraint c
JOIN pg_catalog.pg_namespace n ON n.oid = c.connamespace
WHERE c.condeferred AND NOT pg_catalog.pg_is_other_temp_schema(n.oid)
"""

# The commit guard: two equal rows violate a unique constraint that is
# checked at COMMIT. Temp tables take no SIREAD locks and are private to the
# connection, so the guard adds no conflicts.
_GUARD_CONSTRAINT = "dory_commit_guard_k"
_CREATE_GUARD = (
    "CREATE TEMP TABLE IF NOT EXISTS dory_commit_guard (k int, "
    f"CONSTRAINT {_GUARD_CONSTRAINT} UNIQUE (k) DEFERRABLE INITIALLY DEFERRED)"
)
_ARM_GUARD = "INSERT INTO pg_temp.dory_commit_guard VALUES (0), (0)"
_LIFT_GUARD = "DELETE FROM pg_temp.dory_commit_guard"
# The rows the current transaction changed so far (rows_written), catalogs
# included, so that DDL counts. PostgreSQL's per-transaction tuple counters
# include its live savepoints' and also hold the session's counts not yet
# reported, so only a difference means anything. NULL without track_counts,
# which would leave them at 0.
_PG_WRITES = (
    "SELECT CASE WHEN current_setting('track_counts')::boolean THEN"
    " coalesce(sum(pg_stat_get_xact_tuples_inserted(c.oid)"
    " + pg_stat_get_xact_tuples_updated(c.oid) + pg_stat_get_xact_tuples_deleted(c.oid)), 0) END"
    " FROM pg_catalog.pg_class c WHERE c.relkind IN ('r', 't', 'm', 'p')"
)
_SQLITE_WRITES = "SELECT total_changes()"
# Keys in Connection.info, which belongs to the physical connection.
_GUARD_CREATED = "dory_commit_guard"
_IN_STEP = "dory_in_step"

_ENDED = "a Dory db step ended Dory's database transaction or its savepoint"
_GUARD_CHECKED = (
    "SET CONSTRAINTS ALL IMMEDIATE inside a Dory db step: it checks Dory's "
    "commit guard; name the constraints to check instead"
)

# invalid_savepoint_specification, no_active_sql_transaction
_NO_SAVEPOINT = frozenset({"3B001", "25P01"})


def _driver_in_transaction(connection: Connection) -> Optional[bool]:
    """Whether the driver has a transaction open on the connection; None
    when it cannot tell. Asks the driver, not the server: no round trip."""
    try:
        dbapi = connection.connection.dbapi_connection
    except Exception:
        return None
    status = getattr(getattr(dbapi, "info", None), "transaction_status", None)
    if status is not None:  # psycopg 3, psycopg2: libpq's PQtransactionStatus
        return int(status) in (1, 2, 3)  # ACTIVE, INTRANS, INERROR
    in_transaction = getattr(dbapi, "in_transaction", None)  # sqlite3
    return in_transaction if isinstance(in_transaction, bool) else None


def _called_by_sqlalchemy() -> bool:
    """Whether the method that calls this was called by SQLAlchemy itself,
    which needs the physical connection, rather than by the step's function."""
    return str(sys._getframe(2).f_globals.get("__name__", "")).startswith("sqlalchemy.")


def _refuse_after_end(conn: Connection, *_: Any) -> None:
    """before_cursor_execute: while a db step runs, refuse each statement
    once the step's SQL has ended Dory's transaction. The driver would begin
    a new transaction for it, without the commit guard, which another COMMIT
    in the step would commit."""
    if conn.info.get(_IN_STEP) and _driver_in_transaction(conn) is False:
        raise DoryError(Reason.UNSUPPORTED, _ENDED)


def _is_commit_guard(exc: BaseException) -> bool:
    orig = getattr(exc, "orig", None) or exc
    diag = getattr(orig, "diag", None)
    return getattr(diag, "constraint_name", None) == _GUARD_CONSTRAINT


# The defaults of DBOS's system database engine (_dbos_config.py).
_POOL_DEFAULTS: dict[str, Any] = {
    "pool_size": 20,
    "max_overflow": 0,
    "pool_timeout": 30,
    "pool_pre_ping": True,
}
_CONNECT_DEFAULTS: dict[str, Any] = {"application_name": "dory", "connect_timeout": 10}


def business_engine(database_url: str, engine_kwargs: Mapping[str, Any]) -> Engine:
    """The engine Dory opens on the business database. On PostgreSQL
    engine_kwargs override the pool and connection defaults, and a
    connection parameter in the URL overrides its default too; with a
    poolclass of their own the pool defaults are left out. SQL Server gets
    the same pool defaults. SQLite gets engine_kwargs only."""
    url = sa.engine.make_url(database_url)
    kwargs = dict(engine_kwargs)
    if url.get_backend_name() == "postgresql":
        pool = {} if "poolclass" in kwargs else _POOL_DEFAULTS
        connect = {k: v for k, v in _CONNECT_DEFAULTS.items() if k not in url.query}
        kwargs = {**pool, **kwargs, "connect_args": {**connect, **kwargs.get("connect_args", {})}}
    elif url.get_backend_name() == mssql.NAME:
        mssql.prepare_driver()
        kwargs = {**({} if "poolclass" in kwargs else _POOL_DEFAULTS), **kwargs}
    return sa.create_engine(url, **kwargs)


def migrate_engine(engine: Engine) -> None:
    """Create the dory_meta tables. FAKE: no versioned upgrades, grants or
    retention jobs yet (Appendix B)."""
    if engine.dialect.name == "sqlite":
        return  # SQLite keeps the workflow status in memory and needs no tables
    if engine.dialect.name == mssql.NAME:
        mssql.migrate(engine)
        return
    with engine.begin() as conn:
        conn.exec_driver_sql(DDL)


def sqlstate_of(exc: BaseException) -> Optional[str]:
    orig = getattr(exc, "orig", None) or exc  # SQLAlchemy wraps the driver error
    if mssql.is_driver_error(orig):
        # SQL Server: by its error number, under the SQLSTATEs used here.
        code = mssql.sqlstate(orig)
        if isinstance(exc, sa.exc.DBAPIError) and exc.connection_invalidated:
            if not (code and is_retryable_sqlstate(code)):
                return CONNECTION_LOST
        return code
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if code:
        return str(code)
    if isinstance(exc, sa.exc.DBAPIError) and exc.connection_invalidated:
        return CONNECTION_LOST
    if "database is locked" in str(orig):  # FAKE: SQLite stand-in for 55P03
        return LOCK_TIMEOUT
    return None


def canonical_error(exc: BaseException, sqlstate: Optional[str]) -> CanonicalError:
    """Only stable PostgreSQL error fields; no pids, timestamps or driver objects (§3.4).
    From SQL Server, the server's message with its error number."""
    orig = getattr(exc, "orig", None) or exc
    if mssql.is_driver_error(orig):
        return mssql.canonical_error(orig, sqlstate)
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
