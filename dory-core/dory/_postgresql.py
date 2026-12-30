"""PostgreSQL's database binding.

The commit guard keeps a COMMIT in a Data call's own SQL from committing
anything: each business transaction holds two equal rows in a temp table whose
unique constraint is checked at COMMIT, so a COMMIT fails and rolls everything
back; only Dory deletes the rows, right before it commits V. Once the call's
SQL has ended the transaction, the binding refuses its further statements,
which the driver would run in a new transaction without the guard.

Deferred constraints are checked at the end of every Data call, inside its
savepoint, so that a violation is that call's result, as it would be in a
transaction of its own.

A V whose connection was lost may stay open on the server and hold its locks.
The binding remembers V's session there and its transaction ID: it ends the
session before anything else runs, and after a COMMIT it asks for the
transaction's status.

A row that a Data call locks (SELECT ... FOR UPDATE) is locked at the very
beginning of a transaction that executes the call. A SERIALIZABLE transaction
reads as of its first statement, and a row that has changed since can be neither
locked nor updated (40001). An application that puts the lock first in its own
transaction is safe from that, but Dory's transactions execute the calls
before that one first: when others write the row more often than that takes,
none would get through. So the binding remembers with each call the row locks
it took (_note_row_lock), and the next transaction for that call, V or a
private one, begins with them (_take_row_locks). The first one that meets such
a conflict is thus the last. The locks are the application's own statements,
only earlier, so what commits is what would have; they end with the
transaction, and none is held while a model is called.

The first lock can still meet a conflict, when it had to wait and the one that
had the row commits: the snapshot is from before the wait. Nothing was done in
the transaction yet, so it is begun again at once. And two transactions of this
process that begin with the same lock take turns (_turns.py).

From the first lock to the end of the transaction, one that others write to is
a pivot for SSI as soon as one of them waits for the row, so what counts is how
long that takes. Dory's own statements are therefore sent in as few messages as
possible: the beginning in one round trip (_execute_all), the savepoints and
checks with the calls' own statements (_savepoints.py, _end_checks).
"""

from __future__ import annotations

import re
import time
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Optional

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine, Transaction

from ._binding import BusinessTx, DatabaseBinding
from ._codec import Canonicalizer
from ._config import DoryConfig
from ._errors import RetryableDbError
from ._function import executing_call
from ._savepoints import Savepoints
from ._savepoints import install as install_savepoints
from ._sqlstate import CONFLICT, LOCK_TIMEOUT, is_retryable_sqlstate, sqlstate_of
from ._turns import Turns
from ._types import Call

# The defaults of the connection; a parameter in the URL overrides its own.
_CONNECT: dict[str, Any] = {"application_name": "dory", "connect_timeout": 10}


@dataclass(eq=False, kw_only=True)
class PostgreSQLTx(BusinessTx):
    savepoints: Savepoints
    # Constraints declared INITIALLY DEFERRED, read once per transaction: each
    # Data call puts them back in that mode after its check. The commit guard's
    # is one of them.
    initially_deferred: str
    turns: Collection[str] = ()  # the row locks it has its turn for (_turns.py)
    # V only: its session on the server (pid, backend_start), to end it when
    # the connection is lost, and its transaction ID, to find out what became
    # of V when that happens at COMMIT (has_committed).
    backend: Optional[tuple[int, Any]] = None
    xid: Optional[str] = None


class PostgreSQLBinding(DatabaseBinding[PostgreSQLTx]):
    # The transaction's tuple counters, which a row lock leaves alone. Catalogs
    # are included, so that DDL counts. The counters include the live
    # savepoints' and also hold the session's counts not yet reported, so only
    # a difference means anything. NULL without track_counts, which would leave
    # them at 0.
    _writes = (
        "SELECT CASE WHEN current_setting('track_counts')::boolean THEN"
        " coalesce(sum(pg_stat_get_xact_tuples_inserted(c.oid)"
        " + pg_stat_get_xact_tuples_updated(c.oid) + pg_stat_get_xact_tuples_deleted(c.oid)), 0) END"
        " FROM pg_catalog.pg_class c WHERE c.relkind IN ('r', 't', 'm', 'p')"
    )
    # invalid_savepoint_specification, no_active_sql_transaction
    _no_savepoint = frozenset({"3B001", "25P01"})
    _completed_at = "now()"
    conflicts_are_over = True

    def __init__(self, config: DoryConfig, canon: Canonicalizer) -> None:
        super().__init__(config, canon)
        self._turns = Turns()
        install_savepoints(self.engine)
        sa.event.listen(self.engine, "before_cursor_execute", self._note_row_lock)

    def _engine(self, url: sa.engine.URL, kwargs: dict[str, Any]) -> Engine:
        connect = {k: v for k, v in _CONNECT.items() if k not in url.query}
        kwargs["connect_args"] = {**connect, **kwargs.get("connect_args", {})}
        return super()._engine(url, kwargs)

    # --- a transaction ----------------------------------------------------------

    def begin(self, *, private: bool = False, calls: Sequence[Call] = ()) -> PostgreSQLTx:
        """Waits for the transaction's turn first, a private one no longer than
        it would wait for the lock itself."""
        turns = sorted({f"{sql} {values!r}" for call in calls for sql, values in call.row_locks})
        limit = int(self._config.outside_v_lock_timeout_ms) / 1000 if private else None
        if not self._turns.take(turns, first=not private, timeout=limit or None):
            raise RetryableDbError(LOCK_TIMEOUT, "another transaction of this process has the row")
        try:
            tx = super().begin(private=private, calls=calls)
        except BaseException:
            self._turns.give_back(turns)
            raise
        tx.turns = turns
        return tx

    def _over(self, tx: PostgreSQLTx) -> None:
        turns, tx.turns = tx.turns, ()
        self._turns.give_back(turns)

    def _roll_back(self, tx: PostgreSQLTx) -> bool:
        try:
            return super()._roll_back(tx)
        finally:
            self._over(tx)

    def commit(self, v: PostgreSQLTx) -> None:
        try:
            super().commit(v)
        finally:
            self._over(v)

    def _open(self, conn: Connection, private: bool, calls: Sequence[Call]) -> PostgreSQLTx:
        backend = conn.info.get(_BACKEND)
        if backend is None:  # once per physical connection
            conn.exec_driver_sql(_CREATE_GUARD)
            backend = conn.info[_BACKEND] = tuple(conn.exec_driver_sql(_SESSION).one())
            conn.commit()
        conn.execution_options(isolation_level="SERIALIZABLE")
        transaction, (xid, deferred) = self._begin_with_locks(conn, private, calls)
        return PostgreSQLTx(
            connection=conn,
            transaction=transaction,
            savepoints=Savepoints(conn, _only_reads),
            initially_deferred=deferred,
            backend=None if private else backend,
            xid=None if private else xid,
        )

    def _begin_with_locks(
        self, conn: Connection, private: bool, calls: Sequence[Call]
    ) -> tuple[Transaction, Sequence[Any]]:
        """Begin the transaction, lock the rows the calls lock and arm the
        guard, whose row is returned (_ARM_AND_READ): only SET comes before
        the locks, so the snapshot is the first lock's. A conflict there
        means that the row was locked and has changed since, and the
        transaction is begun again at once. When a statement fails otherwise
        (the table is gone, say), the locks are forgotten and the transaction
        begins without them; the error is then the call's, if it still is one."""
        config, tries = self._config, 0
        settings: list[tuple[str, Any]] = []
        if private:
            settings = [
                (f"SET LOCAL lock_timeout = {int(config.outside_v_lock_timeout_ms)}", None),
                (f"SET LOCAL statement_timeout = {int(config.outside_v_statement_timeout_ms)}", None),
            ]
        while True:
            transaction = conn.begin()
            conn.info[_ROW_LOCKS] = {}
            locks = [lock for call in calls for lock in call.row_locks]
            try:
                return transaction, _execute_all(conn, [*settings, *locks, (_ARM_AND_READ, None)])
            except sa.exc.DBAPIError as exc:
                sqlstate, tries = sqlstate_of(exc), tries + 1
                if exc.connection_invalidated:
                    raise
                if sqlstate is None or not is_retryable_sqlstate(sqlstate):
                    if not locks:
                        raise
                    for call in calls:
                        call.row_locks.clear()
                elif sqlstate not in CONFLICT or tries == _LOCK_TRIES:
                    raise
            transaction.rollback()

    def _note_row_lock(
        self, conn: Connection, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool
    ) -> None:
        """before_cursor_execute: when a Data call locks rows, keep the
        statement with the call, also when it then fails with a conflict.
        What the call locked in an earlier transaction is replaced at its
        first lock in this one."""
        call = executing_call()
        if call is None or executemany or not _locks_rows(statement):
            return
        taken = conn.info[_ROW_LOCKS].setdefault(call.position, [])
        taken.append((statement, parameters))
        call.row_locks[:] = taken

    def in_transaction(self, conn: Connection) -> Optional[bool]:
        try:
            dbapi = conn.connection.dbapi_connection
        except Exception:
            return None
        # psycopg 3, psycopg2: libpq's PQtransactionStatus
        status = getattr(getattr(dbapi, "info", None), "transaction_status", None)
        return None if status is None else int(status) in (1, 2, 3)  # ACTIVE, INTRANS, INERROR

    def rows_written(self, tx: PostgreSQLTx) -> Optional[int]:
        if not self.counts_writes():
            return None
        count = tx.savepoints.reading(self._writes)
        return None if count is None else int(count)

    def _end_checks(self, tx: PostgreSQLTx) -> None:
        """Check the call's deferred constraints, then put the constraints
        declared INITIALLY DEFERRED back in that mode, so that the next call
        starts as it would in a transaction of its own. The commit guard is
        lifted for the check and armed again after it; the list of those
        constraints includes it. One message, with the end of the call's
        savepoint; none after a call that only read, which has nothing to
        check."""
        tx.savepoints.end_call(
            [
                _LIFT_GUARD,
                "SET CONSTRAINTS ALL IMMEDIATE",
                f"SET CONSTRAINTS {tx.initially_deferred} DEFERRED",
                _ARM_GUARD,
            ]
        )

    def _refused(self, exc: BaseException) -> Optional[str]:
        diag = getattr(getattr(exc, "orig", None) or exc, "diag", None)
        return _GUARD_CHECKED if getattr(diag, "constraint_name", None) == _GUARD_CONSTRAINT else None

    def _before_commit(self, v: PostgreSQLTx) -> None:
        v.connection.exec_driver_sql(_LIFT_GUARD)

    # --- after a lost connection ---------------------------------------------------

    def has_committed(self, v: PostgreSQLTx) -> Optional[bool]:
        """V's session is ended first, if it still runs: one that has run
        COMMIT has committed, any other ends rolled back, and its locks go
        with it. None when the database cannot be reached within
        resolve_timeout_seconds."""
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

    def _end_session(self, v: PostgreSQLTx) -> bool:
        """The session's start time keeps a reused pid from ending another
        session."""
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

    # --- the completion record --------------------------------------------------------

    def create_completion_table(self) -> None:
        with self.engine.begin() as conn:
            if conn.exec_driver_sql(f"SELECT to_regclass('{self.completion_table}')").scalar() is None:
                conn.exec_driver_sql("SELECT pg_advisory_xact_lock(hashtext('dory_meta'))")
                conn.exec_driver_sql(_CREATE_COMPLETION)


_ROW_LOCKS = "dory_row_locks"  # in Connection.info: the current transaction's, by the call's position


def _execute_all(conn: Connection, statements: Sequence[tuple[str, Any]]) -> Sequence[Any]:
    """Execute them in this order and return the last one's row. In one round
    trip where the driver can (psycopg's pipeline); the first error is raised,
    and nothing after it is executed."""
    driver = conn.connection.dbapi_connection
    assert driver is not None
    if not _has_pipeline(driver):
        for statement, parameters in statements:
            result = conn.exec_driver_sql(statement, parameters)
            row = result.fetchone() if result.returns_rows else None
            result.close()
        assert row is not None
        return row
    base = conn.dialect.loaded_dbapi.Error
    try:
        with driver.pipeline():
            for statement, parameters in statements:
                cursor = driver.execute(statement, parameters)
        return cursor.fetchone()  # type: ignore[no-any-return]
    except base as exc:
        # As SQLAlchemy raises it, which did not see the statement.
        lost = conn.dialect.is_disconnect(exc, driver, None)
        if lost:
            conn.invalidate(exc)
        raise sa.exc.DBAPIError.instance(
            None, None, exc, base, connection_invalidated=lost, dialect=conn.dialect
        ) from exc


def _has_pipeline(driver: Any) -> bool:
    """psycopg 3 with a libpq that has it."""
    if not hasattr(driver, "pipeline"):
        return False
    import psycopg

    return bool(psycopg.Pipeline.is_supported())


@lru_cache(maxsize=1024)
def _locks_rows(statement: str) -> bool:
    """Whether it is a SELECT ... FOR UPDATE that may be executed once more:
    one statement that calls no function, since a function might write. Told
    by the text; one that is not recognized is executed in its call only."""
    text = _PLACEHOLDER.sub("?", statement)
    return _FOR_UPDATE.fullmatch(text) is not None and _FUNCTION.search(text) is None


@lru_cache(maxsize=1024)
def _only_reads(statement: str) -> bool:
    """Whether it is a SELECT that changes nothing: one statement that locks no
    rows and calls no function. Told by the text, as above; a view that hides a
    function that writes is taken for a table."""
    text = _PLACEHOLDER.sub("?", statement)
    return (
        _SELECT.fullmatch(text) is not None and _LOCKS.search(text) is None and _FUNCTION.search(text) is None
    )


_PLACEHOLDER = re.compile(r"%\(\w+\)s")
_SELECT = re.compile(r"\s*SELECT\b[^;]*;?\s*", re.IGNORECASE)
_LOCKS = re.compile(r"\bFOR\s+(NO\s+KEY\s+UPDATE|UPDATE|KEY\s+SHARE|SHARE)\b", re.IGNORECASE)
_FOR_UPDATE = re.compile(
    r"\s*SELECT\b[^;]*\bFOR\s+(NO\s+KEY\s+)?UPDATE(\s+OF\s+[\w\s,.\"]+)?(\s+(NOWAIT|SKIP\s+LOCKED))?\s*;?\s*",
    re.IGNORECASE,
)
# A name before a parenthesis that is no keyword, and SELECT ... INTO.
_FUNCTION = re.compile(
    r"\"\s*\(|\bINTO\b|\b(?!(?:ALL|AND|ANY|BY|CAST|ELSE|EXISTS|FROM|IN|JOIN|LATERAL"
    r"|NOT|ON|OR|SELECT|THEN|VALUES|WHEN|WHERE)\b)\w+\s*\(",
    re.IGNORECASE,
)

# How often a transaction whose first row locks meet a conflict is begun again
# at once, before the conflict goes the usual way.
_LOCK_TRIES = 20

# The session on the server.
_SESSION = "SELECT pid, backend_start FROM pg_catalog.pg_stat_activity WHERE pid = pg_backend_pid()"
_XACT_STATUS = "SELECT pg_xact_status(CAST(:xid AS xid8))"
_END_SESSION = (
    "SELECT pg_catalog.pg_terminate_backend(pid, :wait_ms) FROM pg_catalog.pg_stat_activity"
    " WHERE pid = :pid AND backend_start = :started"
)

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
_BACKEND = "dory_backend"  # in Connection.info, which belongs to the physical connection
# At the begin of a transaction, with its ID and the constraints declared INITIALLY DEFERRED.
_ARM_AND_READ = f"""
{_ARM_GUARD} RETURNING pg_current_xact_id()::text, (
  SELECT string_agg(quote_ident(n.nspname) || '.' || quote_ident(c.conname), ', ')
  FROM pg_catalog.pg_constraint c JOIN pg_catalog.pg_namespace n ON n.oid = c.connamespace
  WHERE c.condeferred AND NOT pg_catalog.pg_is_other_temp_schema(n.oid))
"""
_GUARD_CHECKED = (
    "SET CONSTRAINTS ALL IMMEDIATE inside a Dory Data call: it checks Dory's "
    "commit guard; name the constraints to check instead"
)

_CREATE_COMPLETION = f"""
CREATE SCHEMA IF NOT EXISTS dory_meta;
CREATE TABLE IF NOT EXISTS {DatabaseBinding.completion_table} (
  tenant_id text NOT NULL,
  workflow_id text NOT NULL,
  name text NOT NULL,
  input_digest text NOT NULL,
  status text NOT NULL CHECK (status IN ('SUCCESS', 'CANCELLED')),
  codec text NOT NULL,
  output bytea NOT NULL,
  completed_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, workflow_id)
)
"""
