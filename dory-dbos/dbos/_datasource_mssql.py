"""A SQLAlchemy datasource on SQL Server (a mssql+pyodbc URL), beside the
PostgreSQL and SQLite ones. The sync datasource only.

What differs from PostgreSQL:

Errors. ODBC's SQLSTATE does not tell SQL Server's errors apart, so the
native error number decides, and pyodbc gives it only in the message. A
deadlock victim (1205) and a snapshot isolation write conflict (3960) are
the errors a transaction is run again for.

Recording a step. There is no ON CONFLICT: the row is inserted, and a
duplicate key (2627) means another execution recorded the step first. That
error fails only the statement.

Lost transactions. Other errors end the whole transaction, not the
statement: a deadlock victim, a failed conversion ('abc' to int). The ODBC
driver then begins a new transaction for the next statement without a word.
A function that caught such an error and went on would commit only what it
did afterwards, where PostgreSQL refuses every statement of an aborted
transaction. So a datasource transaction remembers its transaction ID when
it begins and refuses to commit another one.

Timeouts. The driver's query timeout (the DBAPI connection's `timeout`, in
whole seconds) cancels the statement and leaves the transaction intact.
SQLAlchemy would take its error for a lost connection, and DBOS would then
run the transaction again; here it stays what it is, as on PostgreSQL,
where a statement timeout is not retried either.

The table. Strings are NVARCHAR, the type pyodbc sends a str as; against
VARCHAR keys every lookup would scan. The key workflow_id is bounded (255
characters) and compared exactly (a binary collation).
"""

import re
from typing import Any, Dict, List, Optional, Union

import sqlalchemy as sa
from sqlalchemy import (
    BigInteger,
    Column,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    Table,
    Unicode,
    UnicodeText,
    event,
)
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from dbos._datasource import SQLAlchemyDatasource, _StepAlreadyRecorded

from ._datasource_migration import DATASOURCE_MIGRATIONS_TABLE
from ._error import DBOSException, DBOSInitializationError
from ._logger import dbos_logger

MAX_WORKFLOW_ID = 255

_NATIVE = re.compile(r"\((\d+)\) \(SQL\w+\)")
# 413xx: a memory-optimized table's optimistic checks, at the statement
# (41302) or at COMMIT (41305, 41325), and a failed dependency (41301).
_SERIALIZATION = frozenset({1205, 3960, 41302, 41305, 41325, 41301})
_DUPLICATE_KEY = frozenset({2627, 2601})
_QUERY_TIMEOUT = "HYT00"
_PG_ONLY_CONNECT_ARGS = frozenset(("application_name", "connect_timeout"))
_TRANSACTION_ID = "SELECT CURRENT_TRANSACTION_ID()"
_BEGAN_AS = "dbos_mssql_transaction_id"  # in Session.info


def is_mssql_url(database_url: str) -> bool:
    return database_url.startswith("mssql")


def native_error(driver_error: Optional[BaseException]) -> Optional[int]:
    """SQL Server's error number of a pyodbc error."""
    args = getattr(driver_error, "args", ())
    found = _NATIVE.search(str(args[1])) if len(args) > 1 else None
    return int(found.group(1)) if found else None


def _is_mssql_serialization_error(error: Exception) -> bool:
    """A deadlock victim (1205), a snapshot isolation write conflict (3960)
    or a memory-optimized table's conflict (413xx): SQL Server rolled the
    transaction back, so run it again."""
    return isinstance(error, DBAPIError) and native_error(error.orig) in _SERIALIZATION


def _query_timeout_is_no_disconnect(context: Any) -> None:
    """handle_error: the query timeout shares SQLSTATE HYT00 with the login
    timeout, which SQLAlchemy rightly reads as no connection."""
    args = getattr(context.original_exception, "args", ())
    if len(args) > 1 and args[0] == _QUERY_TIMEOUT and "Query timeout" in str(args[1]):
        context.is_disconnect = False


def _quote(name: str) -> str:
    return "[" + name.replace("]", "]]") + "]"


# --- the table and its migrations ---------------------------------------------


def _outputs_table(schema: Optional[str]) -> Table:
    """datasource_outputs with Unicode types, so that parameters go as NVARCHAR."""
    return Table(
        "datasource_outputs",
        MetaData(schema=schema),
        Column("workflow_id", Unicode(MAX_WORKFLOW_ID)),
        Column("step_id", Integer),
        Column("output", UnicodeText, nullable=True),
        Column("error", UnicodeText, nullable=True),
        Column("serialization", UnicodeText, nullable=True),
        Column("created_at", BigInteger, nullable=False),
        PrimaryKeyConstraint("workflow_id", "step_id"),
    )


def get_mssql_datasource_migrations(schema: str) -> List[str]:
    return [
        f"""
        CREATE TABLE {_quote(schema)}.datasource_outputs (
            workflow_id NVARCHAR({MAX_WORKFLOW_ID}) COLLATE Latin1_General_100_BIN2 NOT NULL,
            step_id INT NOT NULL,
            output NVARCHAR(MAX) NULL,
            error NVARCHAR(MAX) NULL,
            serialization NVARCHAR(MAX) NULL,
            created_at BIGINT NOT NULL
                DEFAULT (DATEDIFF_BIG(millisecond, '1970-01-01', SYSUTCDATETIME())),
            PRIMARY KEY (workflow_id, step_id)
        )""",
    ]


def _table_exists(conn: sa.Connection, schema: str, table: str) -> bool:
    name = f"{_quote(schema)}.{_quote(table)}"
    return conn.exec_driver_sql("SELECT OBJECT_ID(?, N'U')", (name,)).scalar() is not None


def _version(conn: sa.Connection, schema: str) -> int:
    if not _table_exists(conn, schema, DATASOURCE_MIGRATIONS_TABLE):
        return 0
    row = conn.exec_driver_sql(
        f"SELECT version FROM {_quote(schema)}.{DATASOURCE_MIGRATIONS_TABLE}"
    ).fetchone()
    return int(row[0]) if row else 0


def migrate_mssql_datasource(conn: sa.Connection, schema: str) -> None:
    """Bring the datasource schema to the latest version inside conn's transaction."""
    migrations = get_mssql_datasource_migrations(schema)
    latest = len(migrations)
    if _version(conn, schema) >= latest:
        return
    # Transaction-owned, so it is released with the migration's commit or rollback.
    conn.exec_driver_sql(
        "DECLARE @taken int;"
        " EXEC @taken = sp_getapplock @Resource = ?, @LockMode = N'Exclusive',"
        " @LockOwner = N'Transaction', @LockTimeout = 60000;"
        " IF @taken < 0 THROW 50000, N'another DBOS datasource migration holds the lock', 1;",
        (f"dbos.datasource_migrations.{schema}",),
    )
    current = _version(conn, schema)
    if current >= latest:
        return
    table = f"{_quote(schema)}.{DATASOURCE_MIGRATIONS_TABLE}"
    if conn.exec_driver_sql("SELECT SCHEMA_ID(?)", (schema,)).scalar() is None:
        # CREATE SCHEMA must be the only statement of its batch.
        conn.exec_driver_sql(f"EXEC(N'CREATE SCHEMA {_quote(schema).replace(chr(39), chr(39) * 2)}')")
    if not _table_exists(conn, schema, DATASOURCE_MIGRATIONS_TABLE):
        conn.exec_driver_sql(f"CREATE TABLE {table} (version BIGINT NOT NULL PRIMARY KEY)")
    for i, migration_sql in enumerate(migrations, 1):
        if i <= current:
            continue
        dbos_logger.info(f"Applying DBOS datasource schema migration {i}")
        conn.exec_driver_sql(migration_sql)
    if current == 0:
        conn.exec_driver_sql(f"INSERT INTO {table} (version) VALUES (?)", (latest,))
    else:
        conn.exec_driver_sql(f"UPDATE {table} SET version = ?", (latest,))


def verify_mssql_datasource_migrations(conn: sa.Connection, schema: str, url: sa.URL) -> None:
    """Raise unless the datasource schema is migrated, creating and changing nothing."""
    current, latest = _version(conn, schema), len(get_mssql_datasource_migrations(schema))
    if current < latest:
        printable_url = url.render_as_string(hide_password=True)
        raise DBOSInitializationError(
            f"Datasource database {printable_url} is at datasource schema version {current}, but this "
            f"version of DBOS requires {latest}. This datasource was created with run_migrations "
            f"disabled, so it will not migrate it: either migrate it out of band "
            f"(the datasource class's `migrate`) or create it with run_migrations enabled."
        )


def migrate_mssql_datasource_database(
    database_url: str, schema: Optional[str], application_role: Optional[str]
) -> None:
    """Migrate a SQL Server datasource database, then grant application_role
    what a datasource needs at runtime."""
    resolved_schema = schema or "dbos"
    engine = _create_engine(database_url, {})
    try:
        with engine.begin() as conn:
            migrate_mssql_datasource(conn, resolved_schema)
            if application_role:
                dbos_logger.info(
                    f"Granting datasource permissions on schema {resolved_schema} to {application_role}"
                )
                role, quoted = _quote(application_role), _quote(resolved_schema)
                conn.exec_driver_sql(
                    f"GRANT SELECT, INSERT, DELETE ON {quoted}.datasource_outputs TO {role}"
                )
                conn.exec_driver_sql(
                    f"GRANT SELECT ON {quoted}.{DATASOURCE_MIGRATIONS_TABLE} TO {role}"
                )
    finally:
        engine.dispose()


# --- the datasource -----------------------------------------------------------


def _create_engine(database_url: str, engine_kwargs: Optional[Dict[str, Any]]) -> sa.Engine:
    import pyodbc

    # SQLAlchemy pools the connections; pyodbc's own pooling would hand a
    # closed session back with its settings. Only works before the process's
    # first pyodbc connection.
    pyodbc.pooling = False
    kwargs = dict(engine_kwargs or {})
    connect_args = kwargs.get("connect_args")
    if connect_args:
        kwargs["connect_args"] = {
            k: v for k, v in connect_args.items() if k not in _PG_ONLY_CONNECT_ARGS
        }
    return sa.create_engine(database_url, **kwargs)


class SqlServerSyncDatasource(SQLAlchemyDatasource):
    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        assert self.schema is not None
        self._outputs_table = _outputs_table(self.schema)
        if not event.contains(self.engine, "handle_error", _query_timeout_is_no_disconnect):
            event.listen(self.engine, "handle_error", _query_timeout_is_no_disconnect)
        event.listen(self.sessionmaker, "after_begin", self._remember_transaction)
        event.listen(self.sessionmaker, "before_commit", self._refuse_another_transaction)

    def _create_engine(self, database_url: str, engine_kwargs: Dict[str, Any]) -> sa.Engine:
        return _create_engine(database_url, engine_kwargs)

    def run_migrations(self) -> None:
        assert self.schema is not None
        with self.engine.begin() as conn:
            migrate_mssql_datasource(conn, self.schema)

    def verify_migrations(self) -> None:
        assert self.schema is not None
        with self.engine.connect() as conn:
            verify_mssql_datasource_migrations(conn, self.schema, self.engine.url)

    def _is_serialization_error(self, error: Exception) -> bool:
        return _is_mssql_serialization_error(error)

    def _remember_transaction(self, session: Session, transaction: Any, connection: sa.Connection) -> None:
        """after_begin: the ID of the transaction a datasource transaction begins as."""
        if connection.engine is self.engine and not transaction.nested:
            session.info[_BEGAN_AS] = connection.exec_driver_sql(_TRANSACTION_ID).scalar()

    def _refuse_another_transaction(self, session: Session) -> None:
        """before_commit: an error ended the transaction and the function went
        on in the one the driver began for it (see the module text)."""
        began_as = session.info.get(_BEGAN_AS)
        if began_as is None or session.get_bind() is not self.engine:
            return
        if session.connection().exec_driver_sql(_TRANSACTION_ID).scalar() != began_as:
            raise DBOSException(
                "A datasource transaction on SQL Server was ended by an error inside it "
                "(a deadlock or a failed conversion ends the whole transaction, not the "
                "statement) and its function went on. Nothing was committed: what the "
                "function did before the error was already rolled back."
            )

    def _record_result(
        self,
        conn: Union[sa.Connection, Session],
        workflow_id: str,
        step_id: int,
        output: Optional[str],
        error: Optional[str],
        serialization: Optional[str],
    ) -> None:
        """Record this step's outcome, raising _StepAlreadyRecorded if a concurrent execution beat us to it."""
        if len(workflow_id) > MAX_WORKFLOW_ID:
            raise DBOSException(
                f"A workflow ID of {len(workflow_id)} characters: a SQL Server datasource "
                f"records at most {MAX_WORKFLOW_ID}"
            )
        try:
            conn.execute(
                sa.insert(self._outputs_table).values(
                    workflow_id=workflow_id,
                    step_id=step_id,
                    output=output,
                    error=error,
                    serialization=serialization,
                ),
                execution_options=self._pin,
            )
        except IntegrityError as duplicate:
            # A concurrent execution's row: its insert waits for theirs to commit, then fails.
            if native_error(duplicate.orig) in _DUPLICATE_KEY:
                raise _StepAlreadyRecorded() from None
            raise
