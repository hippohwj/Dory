"""SQL Server as the business database (a mssql+pyodbc URL): what differs
from PostgreSQL, in one place. The binding uses it when the engine's dialect
is "mssql"; nothing here runs on PostgreSQL or SQLite.

Errors. ODBC's SQLSTATE does not tell SQL Server's errors apart: a lock
timeout and a syntax error are both 42000. The native error number does,
and the driver gives it only in the message. sqlstate() files the errors
Dory acts on under the SQLSTATEs the rest of Dory knows:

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
before COMMIT (same_transaction). A call that lost the transaction to an
error Dory does not retry fails the workflow with UNSUPPORTED; on PostgreSQL
such an error is the call's result, because the savepoint contains it.
There is no commit guard, since SQL Server has no deferred constraints: a
COMMIT in a call's SQL is noticed afterwards, not prevented. A V whose
connection was lost is not ended from another session either; when its
rollback cannot be confirmed the workflow ends with UNKNOWN_OUTCOME.

Session settings. LOCK_TIMEOUT belongs to the session and outlives the
transaction: on SQLAlchemy's pooled connections, and with pyodbc's own
pooling even on connections SQLAlchemy opens anew (prepare_driver turns
that pooling off when it still can). So every transaction sets it when it
begins and none relies on the default. The statement timeout is the
driver's query timeout, in whole seconds. SQLAlchemy would take its error
for a lost connection and discard the connection; the statement was only
cancelled and the transaction is intact, so the engine says so (listen).

Memory-optimized tables. A database's memory-optimized tables (In-Memory
OLTP) run under the engine's optimistic protocol: no locks, a transaction
reads as of its start, and what it read is checked when it commits. The
binding asks once whether the business database has any (memory_optimized)
and, if so, treats the whole database so:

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
from typing import Any, Optional

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine

from ._errors import CanonicalError

NAME = "mssql"  # SQLAlchemy's dialect name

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

LOST = (
    "Dory's database transaction ended inside a Data call: on SQL Server an error such as a"
    " failed conversion, or ROLLBACK or COMMIT in the call's SQL, ends the whole transaction"
)
NO_SAVEPOINT = (
    "a Data call failed on memory-optimized tables: SQL Server has no savepoints there, so"
    " Dory cannot undo the call alone"
)


def is_driver_error(orig: BaseException) -> bool:
    return type(orig).__module__.partition(".")[0] == "pyodbc"


def native_error(orig: BaseException) -> Optional[int]:
    """SQL Server's error number, which pyodbc gives only in its message."""
    args = getattr(orig, "args", ())
    found = _NATIVE.search(str(args[1])) if len(args) > 1 else None
    return int(found.group(1)) if found else None


def sqlstate(orig: BaseException) -> Optional[str]:
    """The SQLSTATE Dory files a pyodbc error under (see the module text)."""
    mapped = _NATIVE_SQLSTATE.get(native_error(orig) or 0)
    if mapped is not None:
        return mapped
    args = getattr(orig, "args", ())
    state = args[0] if args and isinstance(args[0], str) else None
    return "57014" if state == _QUERY_TIMEOUT else state


def canonical_error(orig: BaseException, state: Optional[str]) -> CanonicalError:
    """The server's message with its error number, without the driver's
    prefixes and the name of the ODBC call."""
    args = getattr(orig, "args", ())
    text = str(args[1]) if len(args) > 1 else str(orig)
    message = _DRIVER_SUFFIX.sub("", _DRIVER_PREFIX.sub("", text.strip())).strip()
    return CanonicalError(
        category=type(orig).__name__,
        sqlstate=state,
        constraint=None,
        object_name=None,
        message=message or type(orig).__name__,
    )


# --- the engine and its sessions ----------------------------------------------


def prepare_driver() -> None:
    """Turn off pyodbc's own connection pooling, as SQLAlchemy asks for: it
    hands a session back, settings and all, to whoever connects next with
    the same connection string. It only works before the process's first
    pyodbc connection; after that it changes nothing."""
    import pyodbc

    pyodbc.pooling = False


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


def listen(engine: Engine) -> None:
    """The engine events a SQL Server business database needs."""
    if not sa.event.contains(engine, "handle_error", _query_timeout_is_no_disconnect):
        sa.event.listen(engine, "handle_error", _query_timeout_is_no_disconnect)
    for name in ("savepoint", "rollback_savepoint"):
        if not sa.event.contains(engine, name, _count_savepoint_statement):
            sa.event.listen(engine, name, _count_savepoint_statement)


def rows_written(conn: Connection) -> int:
    """How many rows the connection's transaction changed so far, as
    DatabaseBinding.rows_written: its log records and memory-optimized write
    set (WRITES), less one log record for each savepoint statement issued on
    the connection. SQL Server logs one record for SAVE TRANSACTION, once the
    transaction has logged anything, and one for a ROLLBACK TRANSACTION to a
    savepoint with nothing written since; a Data call's function sets one
    whenever an application session joins the call (begin_nested), and the
    call's own savepoint, set first, has begun the log. A rollback to a
    savepoint after a write logs more than one record, and counts as a
    write. Only the difference between two counts means anything."""
    return int(conn.exec_driver_sql(WRITES).scalar() or 0) - conn.info.get(_SAVEPOINT_STATEMENTS, 0)


def set_statement_timeout(conn: Connection, milliseconds: Optional[int]) -> None:
    """The driver's query timeout for the statements that follow on this
    connection, in whole seconds, rounded up; None or 0 for no timeout."""
    seconds = math.ceil(milliseconds / 1000) if milliseconds else 0
    conn.connection.dbapi_connection.timeout = seconds  # type: ignore[union-attr]


def lock_wait(milliseconds: Optional[int]) -> int:
    """LOCK_TIMEOUT's value: -1 waits without limit. None or 0, which
    PostgreSQL reads as no timeout, would mean not waiting at all here."""
    return int(milliseconds) if milliseconds else -1


_MEMORY_OPTIMIZED = "SELECT COUNT(*) FROM sys.tables WHERE is_memory_optimized = 1"
_TRANSACTION_ID = "SELECT CURRENT_TRANSACTION_ID()"
# The rows the current transaction changed so far (rows_written): its log
# records in this database for disk-based tables, which a lock or a read does
# not write but a savepoint statement does, and its write set on
# memory-optimized tables, which log only at commit.
_SAVEPOINT_STATEMENTS = "dory_savepoint_statements"  # in Connection.info
WRITES = (
    "SELECT ISNULL((SELECT SUM(database_transaction_log_record_count)"
    " FROM sys.dm_tran_database_transactions"
    " WHERE transaction_id = CURRENT_TRANSACTION_ID() AND database_id = DB_ID()), 0)"
    " + ISNULL((SELECT SUM(write_set_row_count) FROM sys.dm_db_xtp_transactions"
    " WHERE transaction_id = CURRENT_TRANSACTION_ID()), 0)"
)


def begin(
    conn: Connection, *, lock_timeout_ms: Optional[int], statement_timeout_ms: Optional[int]
) -> int:
    """The first statement of a business transaction: set the session's
    timeouts for it, and read the transaction's ID."""
    set_statement_timeout(conn, statement_timeout_ms)
    txid = conn.exec_driver_sql(
        f"SET LOCK_TIMEOUT {lock_wait(lock_timeout_ms)}; {_TRANSACTION_ID}"
    ).scalar()
    assert txid is not None
    return int(txid)


def same_transaction(conn: Connection, txid: Optional[int]) -> bool:
    """Whether the connection is still in the transaction that began as txid."""
    return conn.exec_driver_sql(_TRANSACTION_ID).scalar() == txid


def memory_optimized(engine: Engine) -> bool:
    """Whether the business database has memory-optimized tables (see the
    module text)."""
    with engine.connect() as conn:
        found = conn.exec_driver_sql(_MEMORY_OPTIMIZED).scalar()
        conn.rollback()
    return bool(found)
