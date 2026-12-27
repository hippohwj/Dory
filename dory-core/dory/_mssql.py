"""SQL Server's database binding (a mssql+pyodbc URL).

Errors. ODBC's SQLSTATE does not tell SQL Server's errors apart: a lock
timeout and a syntax error are both 42000. The native error number does,
and the driver gives it only in the message. _PyODBC files the errors Dory
acts on under the SQLSTATEs the rest of Dory knows:

    1205   deadlock victim                    40P01   conflict
    3960   snapshot isolation write conflict  40001   conflict
    41302, 41305, 41325, 41301
           a memory-optimized table's         40001   conflict
           conflicts (below)
    1222   lock request timed out             55P03   timing
    HYT00  the driver's query timeout         57014   timing
    08...  connection lost                    as it is

Every other error keeps the driver's SQLSTATE and is a Data call's result.

Lost transactions. Some errors end the whole transaction, not only the
statement: a deadlock victim, a write conflict, a failed conversion ('abc'
to int: 245, 241, 8114). A ROLLBACK or COMMIT in the call's own SQL ends it
too. The ODBC driver then begins a new transaction for the next statement
without a word, so what follows would run, and commit, without what came
before. The binding therefore remembers CURRENT_TRANSACTION_ID() when a
business transaction begins and compares it at the end of every Data call and
before COMMIT (has_ended). A call that lost the transaction to an
error Dory does not retry fails the workflow with UNSUPPORTED; on PostgreSQL
such an error is the call's result, because the savepoint contains it.
There is no commit guard, since SQL Server has no deferred constraints: a
COMMIT in a call's SQL is noticed afterwards, not prevented. A V whose
connection was lost is not ended from another session either: the V after it
may wait for its locks until the server notices, and when repair is next,
which must not call an LLM while a V may be open, the workflow ends with
UNKNOWN_OUTCOME.

Session settings. LOCK_TIMEOUT belongs to the session and outlives the
transaction: on SQLAlchemy's pooled connections, and with pyodbc's own
pooling even on connections SQLAlchemy opens anew (_engine turns that
pooling off when it still can). So every transaction sets it when it
begins and none relies on the default. The statement timeout is the
driver's query timeout, in whole seconds. SQLAlchemy would take its error
for a lost connection and discard the connection; the statement was only
cancelled and the transaction is intact, so the engine says so.

Memory-optimized tables. A database's memory-optimized tables (In-Memory
OLTP) run under the engine's optimistic protocol: no locks, a transaction
reads as of its start, and what it read is checked when it commits. The
binding asks once whether the business database has any (optimistic) and, if
so, treats the whole database so:

    the session's level   left at its default. SERIALIZABLE on the session is
                          refused for these tables (41333); they are read
                          SERIALIZABLE through a table hint, WITH
                          (SERIALIZABLE), which the application's views
                          carry, since Dory parses no SQL. A table read
                          without the hint is not read SERIALIZABLE, and
                          neither is a disk-based table of such a database.
    savepoints            none: they are refused too (12326). A Data call's
                          error that is not a conflict cannot be undone
                          alone, so it fails the workflow with UNSUPPORTED.
    conflicts             41302 at the statement, at once: a row it writes
                          was written since the transaction began, or
                          another transaction is writing it, committed or
                          not. At COMMIT: 41305, a row it read has changed;
                          41325, a row has appeared in a range it read;
                          41301, a transaction it depended on failed. All
                          are filed under 40001.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Optional

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine

from ._binding import BusinessTx, DatabaseBinding
from ._codec import Canonicalizer
from ._config import DoryConfig
from ._errors import CanonicalError, DoryError, Reason
from ._sqlstate import CONNECTION_LOST, Driver, is_retryable_sqlstate, register_driver
from ._types import Call


@dataclass(eq=False)
class SQLServerTx(BusinessTx):
    txid: Optional[int] = None  # CURRENT_TRANSACTION_ID() when it began


class SQLServerBinding(DatabaseBinding[SQLServerTx]):
    # The transaction's log records in this database for disk-based tables,
    # which a lock or a read does not write but a savepoint statement does
    # (rows_written), and its write set on memory-optimized tables, which log
    # only at commit. The dynamic management views need VIEW SERVER STATE, or
    # VIEW DATABASE STATE for memory-optimized tables.
    _writes = (
        "SELECT ISNULL((SELECT SUM(database_transaction_log_record_count)"
        " FROM sys.dm_tran_database_transactions"
        " WHERE transaction_id = CURRENT_TRANSACTION_ID() AND database_id = DB_ID()), 0)"
        " + ISNULL((SELECT SUM(write_set_row_count) FROM sys.dm_db_xtp_transactions"
        " WHERE transaction_id = CURRENT_TRANSACTION_ID()), 0)"
    )
    ended_by_error = (
        "Dory's database transaction ended inside a Data call: on SQL Server an error such as a"
        " failed conversion, or ROLLBACK or COMMIT in the call's SQL, ends the whole transaction"
    )
    no_savepoints = (
        "a Data call failed on memory-optimized tables: SQL Server has no savepoints there, so"
        " Dory cannot undo the call alone"
    )
    _completed_at = "SYSDATETIMEOFFSET()"
    _find_hint = " WITH (READCOMMITTEDLOCK)"

    def __init__(self, config: DoryConfig, canon: Canonicalizer) -> None:
        super().__init__(config, canon)
        self._memory_optimized: Optional[bool] = None
        sa.event.listen(self.engine, "handle_error", _query_timeout_is_no_disconnect)
        for name in ("savepoint", "rollback_savepoint"):
            sa.event.listen(self.engine, name, _count_savepoint_statement)

    def _engine(self, url: sa.engine.URL, kwargs: dict[str, Any]) -> Engine:
        """pyodbc's own connection pooling is turned off, as SQLAlchemy asks
        for: it hands a session back, settings and all, to whoever connects
        next with the same connection string. It only works before the
        process's first pyodbc connection; after that it changes nothing."""
        import pyodbc

        pyodbc.pooling = False
        return super()._engine(url, kwargs)

    @property
    def optimistic(self) -> bool:
        """Whether the business database has memory-optimized tables, which
        run under the engine's optimistic protocol (module text). Asked once,
        on a connection of its own."""
        if self._memory_optimized is None:
            with self.engine.connect() as conn:
                self._memory_optimized = bool(conn.exec_driver_sql(_MEMORY_OPTIMIZED).scalar())
                conn.rollback()
        return self._memory_optimized

    @property
    def savepoints(self) -> bool:
        return not self.optimistic

    # --- a transaction --------------------------------------------------------------

    def begin(self, *, private: bool = False, calls: Sequence[Call] = ()) -> SQLServerTx:
        self.optimistic  # asked before the transaction has a connection
        return super().begin(private=private, calls=calls)

    def _open(self, conn: Connection, private: bool, calls: Sequence[Call]) -> SQLServerTx:
        """The first statement sets the session's timeouts for this
        transaction, and reads the transaction's ID."""
        if not self.optimistic:
            conn.execution_options(isolation_level="SERIALIZABLE")
        tx = SQLServerTx(conn, conn.begin())
        config = self._config
        _set_statement_timeout(conn, config.outside_v_statement_timeout_ms if private else None)
        wait = _lock_wait(config.outside_v_lock_timeout_ms if private else None)
        txid = conn.exec_driver_sql(f"SET LOCK_TIMEOUT {wait}; {_TRANSACTION_ID}").scalar()
        assert txid is not None
        tx.txid = int(txid)
        return tx

    def has_ended(self, tx: SQLServerTx) -> bool:
        """Whether the connection has left the transaction that tx began as. A
        check that fails counts as one that has."""
        if not tx.lost:
            try:
                tx.lost = tx.connection.exec_driver_sql(_TRANSACTION_ID).scalar() != tx.txid
            except Exception:
                tx.lost = True
        return tx.lost

    def rows_written(self, tx: SQLServerTx) -> Optional[int]:
        """Less one log record for each savepoint statement issued on the
        connection. SQL Server logs one record for SAVE TRANSACTION, once the
        transaction has logged anything, and one for a ROLLBACK TRANSACTION to
        a savepoint with nothing written since; a Data call's function sets
        one whenever an application session joins the call (begin_nested), and
        the call's own savepoint, set first, has begun the log. A rollback to
        a savepoint after a write logs more than one record, and counts as a
        write."""
        count = super().rows_written(tx)
        return None if count is None else count - tx.connection.info.get(_SAVEPOINT_STATEMENTS, 0)

    # --- the completion record ----------------------------------------------------------

    def connect(self) -> Connection:
        conn = super().connect()
        # Both stay on the session: set them each time.
        _set_statement_timeout(conn, None)
        wait = _lock_wait(int(self._config.resolve_timeout_seconds * 1000))
        conn.exec_driver_sql(f"SET LOCK_TIMEOUT {wait}")
        return conn

    def check_key(self, tenant_id: str, workflow_id: str) -> None:
        for what, value, limit in (
            ("workflow ID", workflow_id, _MAX_WORKFLOW_ID),
            ("tenant ID", tenant_id, _MAX_TENANT_ID),
        ):
            if len(value) > limit:
                message = f"a {what} of {len(value)} characters; on SQL Server at most {limit}"
                raise DoryError(Reason.UNSUPPORTED, message, workflow_id=workflow_id)

    def create_completion_table(self) -> None:
        with self.engine.begin() as conn:
            for statement in _CREATE_COMPLETION:
                conn.exec_driver_sql(statement)


# --- the session ------------------------------------------------------------------

_TRANSACTION_ID = "SELECT CURRENT_TRANSACTION_ID()"
_MEMORY_OPTIMIZED = "SELECT COUNT(*) FROM sys.tables WHERE is_memory_optimized = 1"
_SAVEPOINT_STATEMENTS = "dory_savepoint_statements"  # in Connection.info


def _set_statement_timeout(conn: Connection, milliseconds: Optional[int]) -> None:
    """The driver's query timeout for the statements that follow on this
    connection, in whole seconds, rounded up; None or 0 for no timeout."""
    seconds = math.ceil(milliseconds / 1000) if milliseconds else 0
    conn.connection.dbapi_connection.timeout = seconds  # type: ignore[union-attr]


def _lock_wait(milliseconds: Optional[int]) -> int:
    """LOCK_TIMEOUT's value: -1 waits without limit. None or 0, which
    PostgreSQL reads as no timeout, would mean not waiting at all here."""
    return int(milliseconds) if milliseconds else -1


def _query_timeout_is_no_disconnect(context: Any) -> None:
    """handle_error: the driver's query timeout shares its SQLSTATE with the
    login timeout, which SQLAlchemy rightly reads as no connection."""
    args = getattr(context.original_exception, "args", ())
    if len(args) > 1 and args[0] == _QUERY_TIMEOUT and "Query timeout" in str(args[1]):
        context.is_disconnect = False


def _count_savepoint_statement(conn: Connection, *args: Any) -> None:
    """savepoint, rollback_savepoint: one more savepoint statement on the
    connection (rows_written)."""
    conn.info[_SAVEPOINT_STATEMENTS] = conn.info.get(_SAVEPOINT_STATEMENTS, 0) + 1


# --- errors -------------------------------------------------------------------

_NATIVE_SQLSTATE = {
    1205: "40P01",  # deadlock victim
    3960: "40001",  # snapshot isolation: the row changed since the snapshot
    1222: "55P03",  # lock request time out period exceeded
    # Memory-optimized tables: the engine's optimistic checks (module text).
    41302: "40001",  # a row it writes was written since it began, or is being written
    41305: "40001",  # at COMMIT: a row it read has changed
    41325: "40001",  # at COMMIT: a row has appeared in a range it read
    41301: "40001",  # a transaction it depended on failed to commit
}
_QUERY_TIMEOUT = "HYT00"  # the driver cancelled the statement
_NATIVE = re.compile(r"\((\d+)\) \(SQL\w+\)")
_DRIVER_PREFIX = re.compile(r"^(?:\[[^\]]*\]\s*)+")
_DRIVER_SUFFIX = re.compile(r"\s*\(SQL\w+\)\s*$")


class _PyODBC(Driver):
    def sqlstate(self, orig: BaseException, invalidated: bool) -> Optional[str]:
        code = _sqlstate(orig)
        if invalidated and not (code and is_retryable_sqlstate(code)):
            return CONNECTION_LOST
        return code

    def canonical_error(self, orig: BaseException, sqlstate: Optional[str]) -> CanonicalError:
        """The server's message with its error number, without the driver's
        prefixes and the name of the ODBC call."""
        args = getattr(orig, "args", ())
        text = str(args[1]) if len(args) > 1 else str(orig)
        message = _DRIVER_SUFFIX.sub("", _DRIVER_PREFIX.sub("", text.strip())).strip()
        return CanonicalError(
            category=type(orig).__name__,
            sqlstate=sqlstate,
            constraint=None,
            object_name=None,
            message=message or type(orig).__name__,
        )


register_driver("pyodbc", _PyODBC())


def _sqlstate(orig: BaseException) -> Optional[str]:
    """By SQL Server's error number, which pyodbc gives only in its message."""
    args = getattr(orig, "args", ())
    found = _NATIVE.search(str(args[1])) if len(args) > 1 else None
    mapped = _NATIVE_SQLSTATE.get(int(found.group(1))) if found else None
    if mapped is not None:
        return mapped
    state = args[0] if args and isinstance(args[0], str) else None
    return "57014" if state == _QUERY_TIMEOUT else state


# --- the completion table ----------------------------------------------------------

_MAX_TENANT_ID, _MAX_WORKFLOW_ID = 128, 255  # an index's keys are bounded
_EXACT = "COLLATE Latin1_General_100_BIN2"
_CREATE_COMPLETION = (
    # Only one process creates it.
    """
DECLARE @taken int;
EXEC @taken = sp_getapplock @Resource = N'dory_meta', @LockMode = N'Exclusive',
    @LockOwner = N'Transaction', @LockTimeout = 60000;
IF @taken < 0 THROW 50000, N'dory_meta: another migration holds the lock', 1;
""",
    "IF SCHEMA_ID(N'dory_meta') IS NULL EXEC(N'CREATE SCHEMA dory_meta')",
    f"""
IF OBJECT_ID(N'{DatabaseBinding.completion_table}', N'U') IS NULL
CREATE TABLE {DatabaseBinding.completion_table} (
  tenant_id NVARCHAR({_MAX_TENANT_ID}) {_EXACT} NOT NULL,
  workflow_id NVARCHAR({_MAX_WORKFLOW_ID}) {_EXACT} NOT NULL,
  name NVARCHAR(MAX) NOT NULL,
  input_digest NVARCHAR(64) NOT NULL,
  status NVARCHAR(16) NOT NULL CHECK (status IN (N'SUCCESS', N'CANCELLED')),
  codec NVARCHAR(64) NOT NULL,
  output VARBINARY(MAX) NOT NULL,
  completed_at DATETIMEOFFSET NOT NULL,
  PRIMARY KEY (tenant_id, workflow_id)
)
""",
)
