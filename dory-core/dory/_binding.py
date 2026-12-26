"""Database binding: the only component that opens and ends transactions on
the business database, and runs Data calls in them.

It works on its own SQLAlchemy engine for the business database (the
database_url setting). Every business transaction it opens is SERIALIZABLE,
and there are two kinds, which differ only in how they end: V, in which
Validate runs the workflow function, commits; a private transaction, in which
Speculate and Repair execute one Data call after replaying the ones before it,
is always rolled back. Every Data call runs in a savepoint of one of them.

The call's callback runs with its sessions bound to that savepoint
(_sessions.py), which refuses what would end or reconfigure Dory's
transaction. After the callback returns the binding checks what cannot be
refused beforehand: that no savepoint of the callback is still open, and that
the transaction is still open, which raw COMMIT or ROLLBACK in SQL would have
ended. Dory parses no SQL.

On PostgreSQL a commit guard keeps such a COMMIT from committing anything:
each business transaction holds two equal rows in a temp table whose unique
constraint is checked at COMMIT, so a COMMIT fails and rolls everything
back; only Dory deletes the rows, right before it commits V. Once the
call's SQL has ended the transaction, the binding refuses its further
statements, which the driver would run in a new transaction without the
guard.

On SQL Server (_mssql.py) there is no such guard, and an error can end the
whole transaction: the binding compares the transaction's ID at the end of
every Data call and before COMMIT, and never commits another transaction than
the one it began.
"""

from __future__ import annotations

import copy
import dataclasses
import logging
import time
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine, Transaction

from . import _mssql as mssql
from . import _sessions as sessions
from . import _variables as variables
from ._codec import Canonicalizer
from ._config import DoryConfig
from ._errors import (
    CommitOutcomeUnknown,
    DoryError,
    DorySignal,
    Reason,
    RetryableDbError,
    VAborted,
)
from ._function import executing
from ._sessions import ControlledSession
from ._sqlstate import (
    CONFLICT,
    CONNECTION_LOST,
    canonical_error,
    is_retryable_sqlstate,
    sqlstate_of,
)
from ._types import Call, Result

_log = logging.getLogger("dory")

@dataclass(eq=False)
class BusinessTx:
    """One physical business transaction: V, or a private one."""

    connection: Connection
    transaction: Transaction
    active: bool = True
    # Constraints declared INITIALLY DEFERRED, read once per transaction:
    # each Data call puts them back in that mode after its check.
    initially_deferred: Optional[list[str]] = None
    # PostgreSQL, V only: its session on the server (pid, backend_start) and
    # its transaction ID, to find out what became of V when the connection is
    # lost at COMMIT (has_committed).
    backend: Optional[tuple[int, Any]] = None
    xid: Optional[str] = None
    # SQL Server: the transaction's ID, and whether an error or the call's
    # SQL has ended that transaction since (_mssql.py).
    txid: Optional[int] = None
    lost: bool = False
    # The variables the transaction's Data calls bound, by name (_variables.py):
    # empty when it begins, cleared when it ends.
    env: dict[str, Any] = field(default_factory=dict)


class DatabaseBinding:
    """FAKE on SQLite: no isolation levels (SQLite transactions are
    serializable anyway; V uses BEGIN IMMEDIATE for writer exclusion), no
    SET LOCAL, no deferred-constraint check, no commit guard (a raw COMMIT
    in a Data call commits), and "database is locked" stands in for 55P03.
    On SQL Server see _mssql.py.
    """

    def __init__(self, config: DoryConfig, engine: Engine, canon: Canonicalizer) -> None:
        self.engine = engine
        self._canon = canon
        self._config = config
        self._sqlite = self.engine.dialect.name == "sqlite"
        self._mssql = self.engine.dialect.name == mssql.NAME
        if self._mssql:
            mssql.listen(engine)
        self._memory_optimized: Optional[bool] = None  # SQL Server: see optimistic
        sessions.install(engine)
        self._writes: Optional[str] = None  # the query rows_written asks
        self._writes_asked = False  # whether writes_query has tried it
        if not sa.event.contains(engine, "before_cursor_execute", _refuse_after_end):
            sa.event.listen(engine, "before_cursor_execute", _refuse_after_end)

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

    def begin(self, *, private: bool = False) -> BusinessTx:
        """Open a SERIALIZABLE business transaction, V or a private one, with
        the commit guard armed. A private one also gets short lock and
        statement timeouts, since it holds real locks while it runs. On SQL
        Server's memory-optimized tables the tables carry the level and the
        session keeps its default (_mssql.py). A conflict, a timing error or a
        lost connection raises RetryableDbError."""
        optimistic = self.optimistic
        config = self._config
        conn = self.engine.connect()
        tx = BusinessTx(conn, conn.begin()) if self._sqlite else None
        try:
            if tx is not None:
                conn.exec_driver_sql("BEGIN" if private else "BEGIN IMMEDIATE")
            elif self._mssql:
                if not optimistic:
                    conn.execution_options(isolation_level="SERIALIZABLE")
                tx = BusinessTx(conn, conn.begin())
                tx.txid = mssql.begin(
                    conn,
                    lock_timeout_ms=config.outside_v_lock_timeout_ms if private else None,
                    statement_timeout_ms=config.outside_v_statement_timeout_ms if private else None,
                )
            else:
                if not conn.info.get(_GUARD_CREATED):  # once per physical connection
                    conn.exec_driver_sql(_CREATE_GUARD)
                    conn.commit()
                    conn.info[_GUARD_CREATED] = True
                conn.execution_options(isolation_level="SERIALIZABLE")
                tx = BusinessTx(conn, conn.begin())
                conn.exec_driver_sql(_ARM_GUARD)
                if private:
                    conn.exec_driver_sql(
                        f"SET LOCAL lock_timeout = {int(config.outside_v_lock_timeout_ms)}"
                    )
                    conn.exec_driver_sql(
                        f"SET LOCAL statement_timeout = {int(config.outside_v_statement_timeout_ms)}"
                    )
                else:
                    pid, started, tx.xid = conn.execute(sa.text(_V)).one()
                    tx.backend = (pid, started)
        except Exception as exc:
            conn.close()
            sqlstate = sqlstate_of(exc)
            if sqlstate is not None and is_retryable_sqlstate(sqlstate):
                raise RetryableDbError(sqlstate, str(exc)) from exc
            raise
        return tx

    def run_private(
        self,
        calls: Sequence[Call],
        measure: Collection[int] = (),
        stop: Optional[Callable[[int, Result], bool]] = None,
    ) -> list[Result]:
        """One private transaction: execute the Data calls in order, each
        seeing the writes of those before it, then roll everything back.
        Returns their results. ExecPrivate gives the run's earlier Data calls
        and then the one to execute.

        measure holds the positions of the calls whose results are to say what
        they left (Result.left). stop, when given, sees each result with its
        index as it comes; when it says so the calls after that one are not
        executed. Conflict and timing errors raise RetryableDbError."""
        if measure:
            self.writes_query()  # tried once, before the transaction is open
        results: list[Result] = []
        tx = self.begin(private=True)
        try:
            for n, call in enumerate(calls):
                results.append(self.run_in_savepoint(tx, call, measure=call.position in measure))
                if stop is not None and stop(n, results[-1]):
                    break
            return results
        finally:
            self.rollback(tx)

    def writes_query(self) -> Optional[str]:
        """The query that counts the rows the current transaction changed so
        far (rows_written), or None where the database cannot be asked.
        Tried once, on a connection of its own: on SQL Server the dynamic
        management views it reads need VIEW SERVER STATE (VIEW DATABASE
        STATE for memory-optimized tables), and PostgreSQL counts nothing
        with track_counts off. Without it every Data call counts as one that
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
                    "Dory cannot count a Data call's writes on %s (%s): skip_read_only"
                    " leaves out no call", name, why,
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

    def run_in_savepoint(self, tx: BusinessTx, call: Call, *, measure: bool = False) -> Result:
        """Run one Data call in its own savepoint. Its errors roll back the
        savepoint and come back as error results; conflict, timing and
        connection errors raise RetryableDbError. A call that broke the rules
        of its session fails the workflow with UNSUPPORTED. SQL Server's
        memory-optimized tables have no savepoints (_mssql.py): there the
        call runs in the transaction itself.

        While the callback runs, the call can bind variables in tx's
        environment and read the ones earlier calls of tx bound (_variables.py).
        Its new bindings join the environment only when it ends with a
        result, its savepoint released; an error result or a failure drops
        them.

        With measure, the result says whether the call left something in tx
        for the later Data calls (Result.left): variables it bound, or rows it
        changed, counted inside its savepoint before Dory's own check of
        deferred constraints. An error result left nothing."""
        session = ControlledSession(
            bind=tx.connection,
            join_transaction_mode="rollback_only" if self.optimistic else "create_savepoint",
        )
        scope = variables.CallScope(tx.env, call.number)
        token = variables.enter(scope)
        info = tx.connection.info
        info[_IN_CALL] = True  # see _refuse_after_end
        try:
            try:
                result = self._run_call(tx, session, call, measure)
            except BaseException:
                try:
                    session._dory_close()
                except Exception:
                    pass  # the call failed already: keep its error
                raise
            session._dory_close()
            if result.error is None:  # the savepoint was released
                if measure and scope.new:
                    result = dataclasses.replace(result, left=True)
                scope.publish()
            return result
        finally:
            info.pop(_IN_CALL, None)
            variables.leave(token)

    def _run_call(
        self, tx: BusinessTx, session: ControlledSession, call: Call, measure: bool
    ) -> Result:
        try:
            session._dory_begin()
        except Exception as exc:
            sqlstate = sqlstate_of(exc)
            if sqlstate is not None and is_retryable_sqlstate(sqlstate):
                raise RetryableDbError(sqlstate, str(exc)) from exc
            raise
        try:
            before = self.rows_written(tx) if measure else None
            with executing(call):
                value = sessions.run_bound(
                    session, self._config.database_url, lambda: call.perform(copy.deepcopy(call.input))
                )
            violation = session._dory_violation()
            if violation is not None:
                raise DoryError(Reason.UNSUPPORTED, violation)
            session.flush()  # unflushed ORM writes are invisible to SQL
            wrote = None if before is None else self.rows_written(tx) != before
            self._check_deferred_constraints(tx)
            payload = self._canon.result_bytes(value)
        except (DorySignal, DoryError):
            self._end_call(tx, session, release=False)
            raise
        except Exception as exc:
            # A refused call stays refused when the function caught it.
            violation = session._dory_violation()
            self._end_call(tx, session, release=False)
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
            return Result(error=canonical_error(exc, sqlstate), left=False if measure else None)
        self._end_call(tx, session, release=True)
        return Result(output=payload, left=wrote)

    def _end_call(self, tx: BusinessTx, session: ControlledSession, *, release: bool) -> None:
        """Release the call's savepoint, or roll back to it. When that fails
        and the transaction is gone, the call's SQL ended it (raw COMMIT or
        ROLLBACK): UNSUPPORTED. A lost connection is retryable. On SQL
        Server an error of the call may have ended the transaction too
        (_mssql.py): tx.lost says so, and _run_call decides what the error
        means."""
        try:
            if release and _driver_in_transaction(tx.connection) is False:
                raise DoryError(Reason.UNSUPPORTED, _ENDED)
            if release and self._mssql and self._lost(tx):
                raise DoryError(Reason.UNSUPPORTED, mssql.LOST)
            if not release and self._mssql and (self.optimistic or self._lost(tx)):
                # The call's error ended the transaction on the server, and the
                # savepoint with it; or the tables are memory-optimized and the
                # call never had one. Rolling back to the savepoint could only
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
                return  # the call failed anyway, and its transaction is gone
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

    def rollback(self, tx: BusinessTx) -> None:
        """Best effort: a private transaction, or an abandoned V."""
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

    def rollback_confirmed(self, v: BusinessTx) -> None:
        """Roll V back before repair may call an LLM. When the connection is
        lost, end V's session on the server: V never ran COMMIT, so that
        rolls it back. Raise UNKNOWN_OUTCOME when neither can be confirmed."""
        if not v.active:
            return
        v.active = False
        v.env.clear()
        try:
            v.transaction.rollback()
        except Exception as exc:
            v.connection.invalidate()
            if not self._end_session(v):
                raise DoryError(Reason.UNKNOWN_OUTCOME, "rollback of V not confirmed") from exc
        finally:
            v.connection.close()

    def commit(self, v: BusinessTx) -> None:
        """COMMIT V; when that fails it is rolled back. Raises VAborted for a
        conflict, CommitOutcomeUnknown when the connection was lost, and
        DoryError COMMIT_FAILED for anything else, such as a deferred
        constraint of the application's."""
        try:
            if self._mssql:
                if self._lost(v):  # never commit another transaction than V
                    raise DoryError(Reason.UNSUPPORTED, mssql.LOST)
            elif not self._sqlite:
                v.connection.exec_driver_sql(_LIFT_GUARD)
            v.transaction.commit()
        except DoryError:
            self.rollback(v)
            raise
        except Exception as exc:
            self.rollback(v)
            sqlstate = sqlstate_of(exc)
            if sqlstate in CONFLICT:
                raise VAborted(str(sqlstate)) from exc
            if isinstance(exc, sa.exc.DBAPIError) and exc.connection_invalidated:
                raise CommitOutcomeUnknown(str(exc)) from exc
            raise DoryError(Reason.COMMIT_FAILED, str(exc), sqlstate=sqlstate) from exc
        v.active = False
        v.env.clear()
        v.connection.close()

    def has_committed(self, v: BusinessTx) -> Optional[bool]:
        """After the connection was lost at COMMIT: whether V committed. None
        when that cannot be told: the database cannot be reached within
        resolve_timeout_seconds, or it is not PostgreSQL, which alone answers
        for a transaction that has ended (pg_xact_status). V's session is
        ended first, if it still runs: one that has run COMMIT has committed,
        any other ends rolled back, and its locks go with it."""
        if v.xid is None:
            return None
        ends_at = time.monotonic() + self._config.resolve_timeout_seconds
        delay = 0.05
        while True:
            if self._end_session(v):
                try:
                    with self.engine.connect() as conn:
                        status = conn.execute(sa.text(_XACT_STATUS), {"xid": v.xid}).scalar()
                    if status in ("committed", "aborted"):
                        return bool(status == "committed")
                except sa.exc.DBAPIError:
                    pass  # the database may still be unreachable: ask again
            left = ends_at - time.monotonic()
            if left <= 0:
                return None
            time.sleep(min(delay, left))
            delay = min(delay * 2, 1.0)

    def _end_session(self, v: BusinessTx) -> bool:
        """End V's session on the server, from a new connection. Returns
        whether it is gone; False when that cannot be confirmed, as when the
        database cannot be reached. The session's start time keeps a reused
        pid from ending another session."""
        if v.backend is None:
            return False
        pid, started = v.backend
        wait_ms = max(int(self._config.resolve_timeout_seconds * 1000), 1)
        try:
            with self.engine.connect() as conn:
                ended = conn.execute(
                    sa.text(_END_SESSION), {"pid": pid, "started": started, "wait_ms": wait_ms}
                ).scalar()
        except Exception:
            return False
        return ended is None or bool(ended)  # no row: the session was gone already

    def dispose(self) -> None:
        self.engine.dispose()

    def _check_deferred_constraints(self, tx: BusinessTx) -> None:
        """Check the call's deferred constraints inside its savepoint,
        then put the constraints declared INITIALLY DEFERRED back in that
        mode, so that the next call starts as it would in a transaction of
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


# V's session on the server, and its transaction ID.
_V = (
    "SELECT pid, backend_start, pg_current_xact_id()::text FROM pg_catalog.pg_stat_activity"
    " WHERE pid = pg_backend_pid()"
)
_XACT_STATUS = "SELECT pg_xact_status(CAST(:xid AS xid8))"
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
_IN_CALL = "dory_in_call"

_ENDED = "a Dory Data call ended Dory's database transaction or its savepoint"
_GUARD_CHECKED = (
    "SET CONSTRAINTS ALL IMMEDIATE inside a Dory Data call: it checks Dory's "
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


def _refuse_after_end(conn: Connection, *_: Any) -> None:
    """before_cursor_execute: while a Data call runs, refuse each statement
    once the call's SQL has ended Dory's transaction. The driver would begin
    a new transaction for it, without the commit guard, which another COMMIT
    in the call would commit."""
    if conn.info.get(_IN_CALL) and _driver_in_transaction(conn) is False:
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
