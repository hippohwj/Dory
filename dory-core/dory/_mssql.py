"""SQL Server as the business database (a mssql+pyodbc URL): what differs
from PostgreSQL, in one place. The binding, the runtime and the workflow
status manager use it when the engine's dialect is "mssql"; nothing here
runs on PostgreSQL or SQLite.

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

Every other error keeps the driver's SQLSTATE and is a db step's result.

Lost transactions. Some errors end the whole transaction, not only the
statement: a deadlock victim, a write conflict, a failed conversion ('abc'
to int: 245, 241, 8114). A ROLLBACK or COMMIT in the step's own SQL ends it
too. The ODBC driver then begins a new transaction for the next statement
without a word, so what follows would run, and commit, without what came
before. The binding therefore remembers CURRENT_TRANSACTION_ID() when a
business transaction begins and compares it at the end of every db step and
before COMMIT (same_transaction). A step that lost the transaction to an
error Dory does not retry fails the workflow with UNSUPPORTED; on PostgreSQL
such an error is the step's result, because the savepoint contains it.
There is no commit guard, since SQL Server has no deferred constraints: a
COMMIT in a step's SQL is noticed afterwards, not prevented. A V whose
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

Progress (_progress.py). SQL Server has no function that tells whether a
finished transaction committed. Change Tracking does the job: the database
keeps a version that moves when a transaction that changed a tracked table
commits, and not when it rolls back. A business transaction reads the
version when it begins; a later read that is larger means someone committed
since. Commits flushed to the log together share a version, so the version
does not count commits, but a commit that starts after a read always leaves
it larger. That is enough here because the transactions read under locks: a
commit already in flight when the version was read holds its locks, and a
read of its rows waits for it. With a snapshot-based isolation level this
would need another look. dory_meta's table is not tracked, so Dory's own
status updates are not progress; a business table that is not tracked is
not seen either. With Change Tracking off in the database Dory counts, as
on SQLite.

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
    savepoints            none: they are refused too (12326). A db step's
                          error that is not a conflict cannot be undone
                          alone, so it fails the workflow with UNSUPPORTED,
                          and so does a workflow that ends with a business
                          error, whose writes a savepoint would undo (§8.4).
    conflicts             41302 at the statement, at once: a row it writes
                          was written since the transaction began, or
                          another transaction is writing it, committed or
                          not. At COMMIT: 41305, a row it read has changed;
                          41325, a row has appeared in a range it read;
                          41301, a transaction it depended on failed. All
                          are filed under 40001.
    progress              Change Tracking does not see these tables, so Dory
                          counts, as on SQLite.

Keys. dory_meta.workflow_status keeps tenant_id and workflow_id in bounded
columns (128 and 255 characters), which an index needs, compared exactly as
on PostgreSQL (a binary collation), except that SQL Server's = ignores
trailing spaces.
"""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Optional

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine

from ._errors import CanonicalError, DoryError, Reason
from ._status import InitResult, PostgresWorkflowStatusManager

NAME = "mssql"  # SQLAlchemy's dialect name

_log = logging.getLogger("dory")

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
    "Dory's database transaction ended inside a db step: on SQL Server an error such as a"
    " failed conversion, or ROLLBACK or COMMIT in the step's SQL, ends the whole transaction"
)
NO_SAVEPOINT = (
    "a db step failed on memory-optimized tables: SQL Server has no savepoints there, so"
    " Dory cannot undo the step alone"
)
NO_UNDO = (
    "the workflow ended with a business error on memory-optimized tables: SQL Server has no"
    " savepoints there, so Dory cannot undo the workflow's writes and commit the error"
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
    prefixes and the name of the ODBC call (§3.4)."""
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
    savepoint with nothing written since; a db step's function sets one
    whenever an application session joins the step (begin_nested), and the
    step's own savepoint, set first, has begun the log. A rollback to a
    savepoint after a write logs more than one record, and counts as a
    write. Only the difference between two counts means anything."""
    return int(conn.exec_driver_sql(WRITES).scalar() or 0) - conn.info.get(_SAVEPOINT_STATEMENTS, 0)


def set_statement_timeout(conn: Connection, milliseconds: Optional[int]) -> None:
    """The driver's query timeout for the statements that follow on this
    connection, in whole seconds, rounded up; None or 0 for no timeout."""
    seconds = math.ceil(milliseconds / 1000) if milliseconds else 0
    conn.connection.dbapi_connection.timeout = seconds  # type: ignore[union-attr]


def _lock_wait(milliseconds: Optional[int]) -> int:
    """LOCK_TIMEOUT's value: -1 waits without limit. None or 0, which
    PostgreSQL reads as no timeout, would mean not waiting at all here."""
    return int(milliseconds) if milliseconds else -1


_VERSION = "SELECT CHANGE_TRACKING_CURRENT_VERSION()"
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
) -> tuple[Optional[str], int]:
    """The first statement of a business transaction: set the session's
    timeouts for it, and read the Change Tracking version (None when
    tracking is off) and the transaction's ID."""
    set_statement_timeout(conn, statement_timeout_ms)
    version, txid = conn.exec_driver_sql(
        f"SET LOCK_TIMEOUT {_lock_wait(lock_timeout_ms)};"
        " SELECT CHANGE_TRACKING_CURRENT_VERSION(), CURRENT_TRANSACTION_ID()"
    ).one()
    return (None if version is None else str(version)), int(txid)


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


def tracking_enabled(engine: Engine) -> bool:
    """Whether Change Tracking is on in the database."""
    with engine.connect() as conn:
        version = conn.exec_driver_sql(_VERSION).scalar()
        conn.rollback()
    if version is None:
        _log.info(
            "Dory: Change Tracking is off on the business database, so Dory cannot tell"
            " whether others committed; it counts validations and deviations instead"
        )
    return version is not None


def committed_since(engine: Engine, snapshot: str) -> Optional[bool]:
    """Whether a transaction that changed a tracked table committed since a
    business transaction read the version `snapshot`. None when tracking
    has been turned off since."""
    with engine.connect() as conn:
        conn.execution_options(isolation_level="READ COMMITTED")
        version = conn.exec_driver_sql(_VERSION).scalar()
        conn.rollback()
    return None if version is None else int(version) > int(snapshot)


# --- dory_meta ----------------------------------------------------------------

MAX_TENANT_ID = 128
MAX_WORKFLOW_ID = 255

_EXACT = "COLLATE Latin1_General_100_BIN2"
_MIGRATION_LOCK = """
DECLARE @taken int;
EXEC @taken = sp_getapplock @Resource = N'dory_meta', @LockMode = N'Exclusive',
    @LockOwner = N'Transaction', @LockTimeout = 60000;
IF @taken < 0 THROW 50000, N'dory_meta: another migration holds the lock', 1;
"""
_CREATE_SCHEMA = "IF SCHEMA_ID(N'dory_meta') IS NULL EXEC(N'CREATE SCHEMA dory_meta')"
_CREATE_TABLE = f"""
IF OBJECT_ID(N'dory_meta.workflow_status', N'U') IS NULL
CREATE TABLE dory_meta.workflow_status (
  tenant_id NVARCHAR({MAX_TENANT_ID}) {_EXACT} NOT NULL,
  workflow_id NVARCHAR({MAX_WORKFLOW_ID}) {_EXACT} NOT NULL,
  name NVARCHAR(MAX) NOT NULL,
  input_digest VARBINARY(MAX) NOT NULL,
  input_bytes VARBINARY(MAX) NOT NULL,
  code_version NVARCHAR(MAX) NOT NULL,
  policy_version NVARCHAR(MAX) NOT NULL,
  execution_id NVARCHAR(MAX) {_EXACT} NOT NULL,
  status NVARCHAR(16) NOT NULL CHECK
    (status IN (N'PENDING', N'SUCCESS', N'ERROR', N'CANCELLED')),
  error_reason NVARCHAR(64) NULL,
  attempts_used INT NOT NULL DEFAULT 0,
  max_attempts INT NOT NULL,
  step_executions_used INT NOT NULL DEFAULT 0,
  max_step_executions INT NOT NULL,
  deadline_at DATETIMEOFFSET NOT NULL,
  output_codec NVARCHAR(64) NULL,
  output_bytes VARBINARY(MAX) NULL,
  completed_at DATETIMEOFFSET NULL,
  PRIMARY KEY (tenant_id, workflow_id),
  CHECK (attempts_used >= 0 AND attempts_used <= max_attempts),
  CHECK (step_executions_used >= 0
     AND step_executions_used <= max_step_executions),
  CHECK (status <> N'SUCCESS'
     OR (output_codec IS NOT NULL AND output_bytes IS NOT NULL
         AND completed_at IS NOT NULL)),
  CHECK (error_reason IS NULL OR error_reason <> N'BUSINESS_ERROR'
     OR (status = N'ERROR' AND output_codec IS NOT NULL
         AND output_bytes IS NOT NULL AND completed_at IS NOT NULL))
)
"""


def migrate(engine: Engine) -> None:
    """Create dory_meta.workflow_status, the table of _schema.py in T-SQL.
    The application lock keeps two processes from creating it at once."""
    with engine.begin() as conn:
        conn.exec_driver_sql(_MIGRATION_LOCK)
        conn.exec_driver_sql(_CREATE_SCHEMA)
        conn.exec_driver_sql(_CREATE_TABLE)


_LOCK_WAIT = "dory_lock_wait"  # in Connection.info: the wait of the metadata transaction on it

_LOCK_ROW = (
    "SELECT name, input_digest, execution_id, status, error_reason,"
    " attempts_used, max_attempts, step_executions_used, max_step_executions,"
    " CAST(CASE WHEN deadline_at < SYSDATETIMEOFFSET() THEN 1 ELSE 0 END AS bit) AS expired,"
    " output_bytes"
    " FROM dory_meta.workflow_status WITH (UPDLOCK, ROWLOCK)"
    " WHERE tenant_id = :tenant AND workflow_id = :workflow"
)


class SqlServerWorkflowStatusManager(PostgresWorkflowStatusManager):
    """dory_meta.workflow_status on SQL Server: the PostgreSQL manager with
    T-SQL where the two differ. Ownership, budgets and outcomes are its code.

        ON CONFLICT DO NOTHING        INSERT ... WHERE NOT EXISTS, the key
                                      range locked (UPDLOCK, HOLDLOCK)
        FOR UPDATE                    WITH (UPDLOCK, ROWLOCK)
        SET LOCAL lock_timeout        SET LOCK_TIMEOUT, which stays on the
                                      session: every lock of the row sets it
        the transaction's xid         nothing: the table is not tracked, so
                                      these updates are not progress anyway
    """

    _NOW = "SYSDATETIMEOFFSET()"
    _CREATE = (
        "INSERT INTO dory_meta.workflow_status (tenant_id, workflow_id, name,"
        " input_digest, input_bytes, code_version, policy_version,"
        " execution_id, status, max_attempts, max_step_executions, deadline_at)"
        " SELECT :tenant, :workflow, :name, :digest, :input, :code_version,"
        " :policy_version, :execution, N'PENDING', :max_attempts, :max_step_executions,"
        " DATEADD(millisecond, CAST((:deadline - FLOOR(:deadline)) * 1000 AS int),"
        " DATEADD(second, CAST(FLOOR(:deadline) AS int), SYSDATETIMEOFFSET()))"
        " WHERE NOT EXISTS (SELECT 1 FROM dory_meta.workflow_status WITH (UPDLOCK, HOLDLOCK)"
        " WHERE tenant_id = :tenant AND workflow_id = :workflow)"
    )

    @contextmanager
    def metadata_tx(self) -> Iterator[Connection]:
        with self._engine.connect() as conn:
            conn.execution_options(isolation_level="READ COMMITTED")
            set_statement_timeout(conn, None)
            conn.info[_LOCK_WAIT] = -1
            try:
                with conn.begin():
                    yield conn
            finally:
                conn.info[_LOCK_WAIT] = -1

    def init_workflow(
        self, workflow_id: str, name: str, input_bytes: bytes, execution_id: str
    ) -> InitResult:
        for what, value, limit in (
            ("workflow ID", workflow_id, MAX_WORKFLOW_ID),
            ("tenant ID", self._config.tenant_id, MAX_TENANT_ID),
        ):
            if len(value) > limit:
                raise DoryError(
                    Reason.UNSUPPORTED,
                    f"a {what} of {len(value)} characters; on SQL Server at most {limit}",
                    workflow_id=workflow_id,
                )
        return super().init_workflow(workflow_id, name, input_bytes, execution_id)

    def _set_lock_timeout(self, conn: Connection, milliseconds: int) -> None:
        conn.info[_LOCK_WAIT] = _lock_wait(milliseconds)
        conn.exec_driver_sql(f"SET LOCK_TIMEOUT {conn.info[_LOCK_WAIT]}")

    def _lock_row(self, conn: Connection, key: dict[str, str]) -> Any:
        wait = int(conn.info.get(_LOCK_WAIT, -1))
        return conn.execute(sa.text(f"SET LOCK_TIMEOUT {wait}; {_LOCK_ROW}"), key).one_or_none()

    def _not_taken(self, exc: sa.exc.DBAPIError) -> bool:
        # A lock timeout is a ProgrammingError here (SQLSTATE 42000).
        state = sqlstate(exc.orig) if exc.orig is not None else None
        return super()._not_taken(exc) or state in ("55P03", "57014")
