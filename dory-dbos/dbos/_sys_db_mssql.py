"""The DBOS system database on SQL Server (a mssql+pyodbc URL), beside the
PostgreSQL and SQLite ones.

Verified: what an application that runs workflows, steps and datasource
transactions uses, with recovery and the internal queue (tests/
test_mssql_system.py). The rest of SystemDatabase runs through the same
code and is not verified on SQL Server; known not to work there: merging
workflow attributes and filtering by them (PostgreSQL JSON operators), and
queues with a concurrency or rate limit shared between executors (their
claim relies on PostgreSQL's isolation levels and error classes).

What differs from PostgreSQL:

Upserts. SQL Server has no INSERT ... ON CONFLICT. _sys_db.py builds every
upsert through self.dialect.insert(table), so here self.dialect hands out
Upsert, which has the same methods and compiles to MERGE ... WITH (HOLDLOCK)
on the conflict target (the given columns, or the primary key). An upsert
that names no target ignores a duplicate in any unique index, as on
PostgreSQL: it runs inside TRY/CATCH and swallows a duplicate key error.

Row locks. SQLAlchemy drops FOR UPDATE for SQL Server; the statements in
_sys_db.py that lock rows also carry table hints (UPDLOCK, and READPAST for
SKIP LOCKED), which only this dialect renders. They lock every row the scan
reads, not only the rows returned, so a claim may leave a peer fewer rows
than PostgreSQL would for that round.

Notifications. There is no LISTEN/NOTIFY: the polling listener runs.

Errors. The native error number, from pyodbc's message, tells them apart:
2627 and 2601 a duplicate key, 547 a foreign key. A deadlock victim (1205)
is retried (retriable_mssql_exception). The driver's query timeout is not
taken for a lost connection.

Schema. One migration creates the tables as PostgreSQL has them after all
of its own. Strings are NVARCHAR, which pyodbc sends a str as, compared
exactly (a binary collation). An index needs bounded columns, so there are
limits PostgreSQL does not have: 255 characters for a workflow ID and the
other IDs, 128 for a queue name, partition key, application name and event
key, 400 for a step's function name.

Reads. When DBOS creates the database it turns READ_COMMITTED_SNAPSHOT on,
so readers do not wait for writers, as on PostgreSQL. A database it is
given keeps its setting.
"""

import re
from typing import Any, Dict, List, Optional, Sequence

import sqlalchemy as sa
from sqlalchemy import event
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.expression import ClauseElement, Executable

from ._datasource_migration import DATASOURCE_MIGRATIONS_TABLE
from ._error import DBOSException
from ._logger import dbos_logger
from ._schemas.system_database import SystemSchema
from ._sys_db import SystemDatabase, WorkflowStatusString

_NATIVE = re.compile(r"\((\d+)\) \(SQL\w+\)")
_DUPLICATE_KEY = frozenset({2627, 2601})
_CONSTRAINT = 547
_QUERY_TIMEOUT = "HYT00"
_PG_ONLY_CONNECT_ARGS = frozenset(("application_name", "connect_timeout"))
_MIGRATIONS_TABLE = "dbos_migrations"


def native_error(driver_error: Optional[BaseException]) -> Optional[int]:
    """SQL Server's error number of a pyodbc error."""
    args = getattr(driver_error, "args", ())
    found = _NATIVE.search(str(args[1])) if len(args) > 1 else None
    return int(found.group(1)) if found else None


def _query_timeout_is_no_disconnect(context: Any) -> None:
    """handle_error: the query timeout shares SQLSTATE HYT00 with the login
    timeout, which SQLAlchemy rightly reads as no connection."""
    args = getattr(context.original_exception, "args", ())
    if len(args) > 1 and args[0] == _QUERY_TIMEOUT and "Query timeout" in str(args[1]):
        context.is_disconnect = False


def _quote(name: str) -> str:
    return "[" + name.replace("]", "]]") + "]"


# --- INSERT ... ON CONFLICT ---------------------------------------------------


class Upsert(Executable, ClauseElement):
    """INSERT ... ON CONFLICT for SQL Server, with the part of the interface
    of SQLAlchemy's PostgreSQL insert that _sys_db.py uses: values of one
    row or a list of rows, on_conflict_do_nothing, on_conflict_do_update
    with index_elements and set_, and returning."""

    inherit_cache = False

    def __init__(self, table: sa.Table) -> None:
        self.table = table
        self._rows: List[Dict[str, Any]] = []
        self._conflict: Optional[str] = None  # "nothing" or "update"
        self._target: Optional[List[str]] = None
        self._set: Dict[str, Any] = {}
        self._output: Sequence[Any] = ()

    def _copy(self) -> "Upsert":
        new = Upsert(self.table)
        new._rows, new._conflict, new._target = self._rows, self._conflict, self._target
        new._set, new._output = self._set, self._output
        return new

    def values(self, *args: Any, **kwargs: Any) -> "Upsert":
        new = self._copy()
        if args:
            rows = args[0] if isinstance(args[0], (list, tuple)) else [args[0]]
            new._rows = [dict(row) for row in rows]
        else:
            new._rows = [dict(kwargs)]
        return new

    @staticmethod
    def _names(index_elements: Optional[Sequence[Any]]) -> Optional[List[str]]:
        if not index_elements:
            return None
        return [e if isinstance(e, str) else e.name for e in index_elements]

    def on_conflict_do_nothing(
        self, index_elements: Optional[Sequence[Any]] = None
    ) -> "Upsert":
        new = self._copy()
        new._conflict, new._target = "nothing", self._names(index_elements)
        return new

    def on_conflict_do_update(
        self,
        index_elements: Optional[Sequence[Any]] = None,
        set_: Optional[Dict[Any, Any]] = None,
    ) -> "Upsert":
        new = self._copy()
        new._conflict, new._target = "update", self._names(index_elements)
        new._set = {
            (k if isinstance(k, str) else k.name): v for k, v in (set_ or {}).items()
        }
        return new

    def returning(self, *columns: Any) -> "Upsert":
        new = self._copy()
        new._output = columns
        return new


@compiles(Upsert, "mssql")
def _compile_upsert(element: Upsert, compiler: Any, **kw: Any) -> str:
    table = element.table
    preparer = compiler.preparer
    target = preparer.format_table(table)
    quote = preparer.quote
    if not element._rows:
        raise DBOSException("An upsert without values")
    columns = list(element._rows[0])

    def render(column: str, value: Any) -> str:
        if isinstance(value, ClauseElement):
            return str(compiler.process(value, **kw))
        bind = sa.bindparam(None, value, type_=table.c[column].type, unique=True)
        return str(compiler.process(bind, **kw))

    names = ", ".join(quote(c) for c in columns)
    rows = ", ".join(
        "(" + ", ".join(render(c, row[c]) for c in columns) + ")"
        for row in element._rows
    )
    output = (
        " OUTPUT " + ", ".join(f"inserted.{quote(c.name)}" for c in element._output)
        if element._output
        else ""
    )
    keys = element._target or [c.name for c in table.primary_key]
    if element._conflict is None or any(k not in columns for k in keys):
        # No conflict to handle, or its key is generated by the database: a plain INSERT.
        statement = f"INSERT INTO {target} ({names}){output} VALUES {rows}"
    else:
        on = " AND ".join(f"{target}.{quote(k)} = s.{quote(k)}" for k in keys)
        matched = ""
        if element._conflict == "update" and element._set:
            assignments = ", ".join(
                f"{quote(c)} = {render(c, v)}" for c, v in element._set.items()
            )
            matched = f" WHEN MATCHED THEN UPDATE SET {assignments}"
        inserted = ", ".join(f"s.{quote(c)}" for c in columns)
        # HOLDLOCK keeps the key's range from the match to the insert, so that
        # two sessions cannot both find it missing.
        statement = (
            f"MERGE INTO {target} WITH (HOLDLOCK) USING (VALUES {rows}) AS s ({names})"
            f" ON {on}{matched}"
            f" WHEN NOT MATCHED THEN INSERT ({names}) VALUES ({inserted}){output};"
        )
    if element._conflict == "nothing" and element._target is None:
        # No target named: a duplicate in any unique index is ignored.
        statement = (
            f"BEGIN TRY {statement.rstrip(';')}; END TRY"
            " BEGIN CATCH IF ERROR_NUMBER() NOT IN (2601, 2627) THROW; END CATCH"
        )
    return statement


class _Dialect:
    """What _sys_db.py asks of self.dialect."""

    @staticmethod
    def insert(table: sa.Table) -> Upsert:
        return Upsert(table)


# --- the schema ---------------------------------------------------------------


def get_mssql_migrations(schema: str) -> List[List[str]]:
    """The system schema's migrations, each a list of statements. The first
    creates the tables and indexes PostgreSQL has after all of its own."""
    s = _quote(schema)
    exact = "COLLATE Latin1_General_100_BIN2"  # compared as PostgreSQL compares text
    ident = f"NVARCHAR(255) {exact}"  # workflow IDs and other identifiers
    name = f"NVARCHAR(128) {exact}"  # names that share an index with an ID
    text = f"NVARCHAR(MAX) {exact}"
    now = "(DATEDIFF_BIG(millisecond, '1970-01-01', SYSUTCDATETIME()))"
    uuid = "(LOWER(CONVERT(NVARCHAR(36), NEWID())))"
    parent = f"REFERENCES {s}.workflow_status (workflow_uuid) ON UPDATE CASCADE ON DELETE CASCADE"
    return [
        [
            f"""
            CREATE TABLE {s}.workflow_status (
                workflow_uuid {ident} NOT NULL PRIMARY KEY,
                status NVARCHAR(64) {exact} NULL,
                name {text} NULL,
                authenticated_user {text} NULL,
                assumed_role {text} NULL,
                authenticated_roles {text} NULL,
                output {text} NULL,
                error {text} NULL,
                executor_id {ident} NULL,
                created_at BIGINT NOT NULL DEFAULT {now},
                updated_at BIGINT NOT NULL DEFAULT {now},
                application_version {ident} NULL,
                application_id {ident} NULL,
                class_name NVARCHAR(255) {exact} NULL,
                config_name NVARCHAR(255) {exact} NULL,
                recovery_attempts BIGINT NULL DEFAULT 0,
                queue_name {name} NULL,
                workflow_timeout_ms BIGINT NULL,
                workflow_deadline_epoch_ms BIGINT NULL,
                started_at_epoch_ms BIGINT NULL,
                deduplication_id {ident} NULL,
                inputs {text} NULL,
                priority INT NOT NULL DEFAULT 0,
                queue_partition_key {name} NULL,
                forked_from {ident} NULL,
                was_forked_from BIT NOT NULL DEFAULT 0,
                owner_xid {ident} NULL,
                creator_xid {ident} NULL,
                parent_workflow_id {ident} NULL,
                serialization {text} NULL,
                delay_until_epoch_ms BIGINT NULL,
                rate_limited BIT NOT NULL DEFAULT 0,
                completed_at BIGINT NULL,
                attributes {text} NULL,
                schedule_name {ident} NULL,
                debounce_deadline_epoch_ms BIGINT NULL,
                is_debounced BIT NOT NULL DEFAULT 0,
                application_name {name} NULL
            )""",
            f"CREATE INDEX workflow_status_created_at_index ON {s}.workflow_status (created_at)",
            f"""CREATE INDEX idx_workflow_status_in_flight_v2 ON {s}.workflow_status
                (queue_name, status, priority, created_at, application_name)
                WHERE status IN ('ENQUEUED', 'PENDING')""",
            f"""CREATE INDEX idx_workflow_status_partition_dequeue_v3 ON {s}.workflow_status
                (queue_name, status, queue_partition_key, priority, created_at, workflow_uuid, application_name)
                WHERE status IN ('ENQUEUED', 'PENDING') AND queue_partition_key IS NOT NULL""",
            f"""CREATE UNIQUE INDEX uq_workflow_status_dedup_id ON {s}.workflow_status
                (queue_name, deduplication_id) WHERE deduplication_id IS NOT NULL""",
            f"""CREATE INDEX idx_workflow_status_deadline ON {s}.workflow_status (workflow_deadline_epoch_ms)
                WHERE status IN ('ENQUEUED', 'PENDING', 'DELAYED') AND workflow_deadline_epoch_ms IS NOT NULL""",
            f"""CREATE INDEX idx_workflow_status_delayed ON {s}.workflow_status (delay_until_epoch_ms)
                WHERE status = 'DELAYED'""",
            f"""CREATE INDEX idx_workflow_status_failed ON {s}.workflow_status (status, created_at)
                WHERE status IN ('ERROR', 'CANCELLED', 'MAX_RECOVERY_ATTEMPTS_EXCEEDED')""",
            f"""CREATE INDEX idx_workflow_status_pending ON {s}.workflow_status (created_at)
                WHERE status = 'PENDING'""",
            f"""CREATE INDEX idx_workflow_status_rate_limited ON {s}.workflow_status
                (queue_name, started_at_epoch_ms) WHERE rate_limited = 1""",
            f"""CREATE INDEX idx_workflow_status_forked_from ON {s}.workflow_status (forked_from)
                WHERE forked_from IS NOT NULL""",
            f"""CREATE INDEX idx_workflow_status_parent_workflow_id ON {s}.workflow_status (parent_workflow_id)
                WHERE parent_workflow_id IS NOT NULL""",
            f"""CREATE INDEX idx_workflow_status_schedule_name ON {s}.workflow_status (schedule_name)
                WHERE schedule_name IS NOT NULL""",
            f"""CREATE INDEX idx_workflow_status_started_at ON {s}.workflow_status (started_at_epoch_ms)
                WHERE started_at_epoch_ms IS NOT NULL""",
            f"""CREATE INDEX idx_workflow_status_completed_at ON {s}.workflow_status (completed_at)
                WHERE completed_at IS NOT NULL""",
            f"""
            CREATE TABLE {s}.workflow_input (
                workflow_uuid {ident} NOT NULL PRIMARY KEY,
                inputs {text} NULL,
                retention_timestamp BIGINT NOT NULL DEFAULT {now}
            )""",
            f"CREATE INDEX idx_workflow_input_retention ON {s}.workflow_input (retention_timestamp)",
            f"""
            CREATE TABLE {s}.workflow_output (
                workflow_uuid {ident} NOT NULL PRIMARY KEY,
                output {text} NULL,
                error {text} NULL,
                retention_timestamp BIGINT NOT NULL DEFAULT {now}
            )""",
            f"CREATE INDEX idx_workflow_output_retention ON {s}.workflow_output (retention_timestamp)",
            f"""
            CREATE TABLE {s}.operation_outputs (
                workflow_uuid {ident} NOT NULL,
                function_id INT NOT NULL,
                function_name NVARCHAR(400) {exact} NOT NULL DEFAULT '',
                output {text} NULL,
                error {text} NULL,
                child_workflow_id {ident} NULL,
                started_at_epoch_ms BIGINT NULL,
                completed_at_epoch_ms BIGINT NULL,
                serialization {text} NULL,
                application_name {name} NULL,
                retention_timestamp BIGINT NOT NULL DEFAULT {now},
                PRIMARY KEY (workflow_uuid, function_id)
            )""",
            f"""CREATE INDEX idx_operation_outputs_completed_at_function_name_v2 ON {s}.operation_outputs
                (completed_at_epoch_ms, function_name, application_name)""",
            f"CREATE INDEX idx_operation_outputs_retention ON {s}.operation_outputs (retention_timestamp)",
            f"""
            CREATE TABLE {s}.notifications (
                message_uuid NVARCHAR(64) {exact} NOT NULL DEFAULT {uuid} PRIMARY KEY,
                destination_uuid {ident} NOT NULL {parent},
                topic {ident} NULL,
                message {text} NOT NULL,
                created_at_epoch_ms BIGINT NOT NULL DEFAULT {now},
                serialization {text} NULL,
                consumed BIT NOT NULL DEFAULT 0,
                consumed_by_function_id INT NULL
            )""",
            f"CREATE INDEX idx_workflow_topic ON {s}.notifications (destination_uuid, topic)",
            f"""
            CREATE TABLE {s}.workflow_events (
                workflow_uuid {ident} NOT NULL {parent},
                [key] {name} NOT NULL,
                value {text} NOT NULL,
                serialization {text} NULL,
                PRIMARY KEY (workflow_uuid, [key])
            )""",
            f"""
            CREATE TABLE {s}.workflow_events_history (
                workflow_uuid {ident} NOT NULL {parent},
                function_id INT NOT NULL,
                [key] {name} NOT NULL,
                value {text} NOT NULL,
                serialization {text} NULL,
                PRIMARY KEY (workflow_uuid, function_id, [key])
            )""",
            f"""
            CREATE TABLE {s}.streams (
                workflow_uuid {ident} NOT NULL {parent},
                [key] {name} NOT NULL,
                value {text} NOT NULL,
                [offset] INT NOT NULL,
                function_id INT NOT NULL DEFAULT 0,
                serialization {text} NULL,
                PRIMARY KEY (workflow_uuid, [key], [offset])
            )""",
            f"""
            CREATE TABLE {s}.workflow_schedules (
                schedule_id {ident} NOT NULL PRIMARY KEY,
                schedule_name {ident} NOT NULL UNIQUE,
                workflow_name {text} NOT NULL,
                workflow_class_name {text} NULL,
                schedule {text} NOT NULL,
                status NVARCHAR(64) {exact} NOT NULL DEFAULT 'ACTIVE',
                context {text} NOT NULL,
                last_fired_at {text} NULL,
                automatic_backfill BIT NOT NULL DEFAULT 0,
                cron_timezone {text} NULL,
                queue_name {name} NULL,
                application_name {name} NULL
            )""",
            f"""
            CREATE TABLE {s}.application_versions (
                version_id {ident} NOT NULL PRIMARY KEY,
                version_name {ident} NOT NULL UNIQUE,
                version_timestamp BIGINT NOT NULL DEFAULT {now},
                created_at BIGINT NOT NULL DEFAULT {now},
                application_name {name} NULL
            )""",
            f"""CREATE UNIQUE INDEX uq_application_versions_owner_version ON {s}.application_versions
                (application_name, version_name) WHERE application_name IS NOT NULL""",
            f"""CREATE UNIQUE INDEX uq_application_versions_unclaimed_version ON {s}.application_versions
                (version_name) WHERE application_name IS NULL""",
            f"""
            CREATE TABLE {s}.queues (
                queue_id NVARCHAR(64) {exact} NOT NULL DEFAULT {uuid} PRIMARY KEY,
                name {name} NOT NULL UNIQUE,
                concurrency INT NULL,
                worker_concurrency INT NULL,
                rate_limit_max INT NULL,
                rate_limit_period_sec FLOAT NULL,
                priority_enabled BIT NOT NULL DEFAULT 0,
                partition_queue BIT NOT NULL DEFAULT 0,
                partition_concurrency INT NULL,
                partition_worker_concurrency INT NULL,
                partition_rate_limit_max INT NULL,
                partition_rate_limit_period_sec FLOAT NULL,
                polling_interval_sec FLOAT NOT NULL DEFAULT 1.0,
                created_at BIGINT NOT NULL DEFAULT {now},
                updated_at BIGINT NOT NULL DEFAULT {now},
                application_name {name} NULL
            )""",
        ],
    ]


def _table_exists(conn: sa.Connection, schema: str, table: str) -> bool:
    name = f"{_quote(schema)}.{_quote(table)}"
    return conn.exec_driver_sql("SELECT OBJECT_ID(?, N'U')", (name,)).scalar() is not None


def get_mssql_migration_versions(conn: sa.Connection, schema: str) -> "tuple[int, int]":
    """The (recorded, latest) migration versions; a missing table reads as 0."""
    latest = len(get_mssql_migrations(schema))
    if not _table_exists(conn, schema, _MIGRATIONS_TABLE):
        return 0, latest
    row = conn.exec_driver_sql(
        f"SELECT version FROM {_quote(schema)}.{_MIGRATIONS_TABLE}"
    ).fetchone()
    return (int(row[0]) if row else 0), latest


def migrate_mssql_system_database(conn: sa.Connection, schema: str) -> None:
    """Bring the system schema to the latest version inside conn's transaction."""
    current, latest = get_mssql_migration_versions(conn, schema)
    if current >= latest:
        return
    # Transaction-owned, so it is released with the migration's commit or rollback.
    conn.exec_driver_sql(
        "DECLARE @taken int;"
        " EXEC @taken = sp_getapplock @Resource = ?, @LockMode = N'Exclusive',"
        " @LockOwner = N'Transaction', @LockTimeout = 60000;"
        " IF @taken < 0 THROW 50000, N'another DBOS migration holds the lock', 1;",
        (f"dbos.migrations.{schema}",),
    )
    current, latest = get_mssql_migration_versions(conn, schema)
    if current >= latest:
        return
    table = f"{_quote(schema)}.{_MIGRATIONS_TABLE}"
    if conn.exec_driver_sql("SELECT SCHEMA_ID(?)", (schema,)).scalar() is None:
        # CREATE SCHEMA must be the only statement of its batch.
        create = f"CREATE SCHEMA {_quote(schema)}".replace("'", "''")
        conn.exec_driver_sql(f"EXEC(N'{create}')")
    if not _table_exists(conn, schema, _MIGRATIONS_TABLE):
        conn.exec_driver_sql(f"CREATE TABLE {table} (version BIGINT NOT NULL PRIMARY KEY)")
    for i, statements in enumerate(get_mssql_migrations(schema), 1):
        if i <= current:
            continue
        dbos_logger.info(f"Applying DBOS SQL Server system database schema migration {i}")
        for statement in statements:
            conn.exec_driver_sql(statement)
    if current == 0:
        conn.exec_driver_sql(f"INSERT INTO {table} (version) VALUES (?)", (latest,))
    else:
        conn.exec_driver_sql(f"UPDATE {table} SET version = ?", (latest,))


# --- the system database ------------------------------------------------------


def _create_engine(url: Any, engine_kwargs: Optional[Dict[str, Any]]) -> sa.Engine:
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
    engine = sa.create_engine(url, **kwargs)
    event.listen(engine, "handle_error", _query_timeout_is_no_disconnect)
    return engine


class SqlServerSystemDatabase(SystemDatabase):
    """SQL Server implementation of SystemDatabase (see the module text)."""

    def __init__(self, **kwargs: Any) -> None:
        kwargs["use_listen_notify"] = False  # SQL Server has none: the listener polls
        super().__init__(**kwargs)
        self.dialect = _Dialect  # type: ignore[assignment]

    def _create_engine(
        self, system_database_url: str, engine_kwargs: Dict[str, Any]
    ) -> sa.Engine:
        return _create_engine(system_database_url, engine_kwargs)

    def run_migrations(self) -> None:
        url = self.engine.url
        name = str(url.database)
        if self.created_engine:
            # Unless we were provided an engine, create the system database if it does not exist.
            try:
                master = _create_engine(url.set(database="master"), self._engine_kwargs)
                try:
                    with master.connect().execution_options(
                        isolation_level="AUTOCOMMIT"
                    ) as conn:
                        if conn.exec_driver_sql("SELECT DB_ID(?)", (name,)).scalar() is None:
                            dbos_logger.info(f"Creating system database {name}")
                            conn.exec_driver_sql(f"CREATE DATABASE {_quote(name)}")
                            # Readers then do not wait for writers, as on PostgreSQL.
                            conn.exec_driver_sql(
                                f"ALTER DATABASE {_quote(name)} SET READ_COMMITTED_SNAPSHOT ON"
                            )
                finally:
                    master.dispose()
            except Exception:
                dbos_logger.warning(
                    f"Could not connect to the master database to verify existence of {name}. Continuing..."
                )
        else:
            with self.engine.connect() as conn:
                conn.execute(sa.text("SELECT 1"))
        assert self.schema
        with self.engine.begin() as conn:
            migrate_mssql_system_database(conn, self.schema)

    def verify_migrations(self) -> None:
        """Check the system database is migrated, creating and changing nothing."""
        assert self.schema
        with self.engine.connect() as conn:
            current, latest = get_mssql_migration_versions(conn, self.schema)
        self._assert_migration_version(current, latest)

    def _cleanup_connections(self) -> None:
        pass

    def _now_ms_sql(self) -> Any:
        return sa.literal_column(
            "DATEDIFF_BIG(millisecond, '1970-01-01', SYSUTCDATETIME())", type_=sa.BigInteger
        )

    def _sql_true(self) -> Any:
        return sa.literal_column("1")

    def _sql_random(self) -> Any:
        return sa.func.newid()

    def _in_flight_status_prover(self) -> sa.ColumnElement[bool]:
        """A literal copy of the in-flight filtered indexes' predicate: SQL
        Server uses a filtered index only for a query that states its filter
        in literals, which a parameter does not."""
        return SystemSchema.workflow_status.c.status.in_(
            [
                sa.literal_column(f"'{WorkflowStatusString.ENQUEUED.value}'"),
                sa.literal_column(f"'{WorkflowStatusString.PENDING.value}'"),
            ]
        )

    def _is_unique_constraint_violation(self, dbapi_error: DBAPIError) -> bool:
        return native_error(dbapi_error.orig) in _DUPLICATE_KEY

    def _is_foreign_key_violation(self, dbapi_error: DBAPIError) -> bool:
        # 547 is every constraint conflict; the message names the kind.
        return native_error(dbapi_error.orig) == _CONSTRAINT and "FOREIGN KEY" in str(
            dbapi_error.orig
        )

    def _attributes_contains_clause(
        self, attributes: Dict[str, Any]
    ) -> sa.ColumnElement[bool]:
        raise DBOSException(
            "Filtering workflows by attributes is not supported on SQL Server. "
            "Use a Postgres system database to filter by attributes."
        )

    def _notification_listener(self) -> None:
        self._notification_listener_polling()

    @staticmethod
    def _truncate_system_database(database_url: str, schema: str) -> None:
        """Empty every DBOS table in the system schema, leaving the schema intact.

        Version tables are spared: clearing them would re-run applied migrations."""
        engine = _create_engine(database_url, {})
        try:
            with engine.begin() as conn:
                tables = [
                    table
                    for table in conn.exec_driver_sql(
                        "SELECT name FROM sys.tables WHERE schema_id = SCHEMA_ID(?)", (schema,)
                    ).scalars()
                    if table not in (_MIGRATIONS_TABLE, DATASOURCE_MIGRATIONS_TABLE)
                ]
                # workflow_status last: its delete cascades to rows that reference it.
                for table in sorted(tables, key=lambda t: t == "workflow_status"):
                    conn.exec_driver_sql(f"DELETE FROM {_quote(schema)}.{_quote(table)}")
        except Exception as e:
            # Best effort: an absent or unreachable database must not fail the caller.
            dbos_logger.warning(f"Could not empty system database {database_url}: {e}")
        finally:
            engine.dispose()

    @staticmethod
    def _reset_system_database(
        database_url: str, *, truncate: bool = False, schema: Optional[str] = None
    ) -> None:
        """Reset the SQL Server system database by dropping it, or by emptying its tables."""
        url = sa.make_url(database_url)
        name = url.database
        if name is None:
            raise ValueError(f"System database name not found in URL {url}")
        if truncate:
            SqlServerSystemDatabase._truncate_system_database(
                database_url, schema if schema else "dbos"
            )
            return
        engine = _create_engine(url.set(database="master"), {})
        try:
            with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                if conn.exec_driver_sql("SELECT DB_ID(?)", (name,)).scalar() is not None:
                    # Throw other sessions out, as DROP DATABASE ... WITH (FORCE) does.
                    conn.exec_driver_sql(
                        f"ALTER DATABASE {_quote(name)} SET SINGLE_USER WITH ROLLBACK IMMEDIATE"
                    )
                    conn.exec_driver_sql(f"DROP DATABASE {_quote(name)}")
        except Exception as e:
            dbos_logger.error(f"Error resetting SQL Server system database: {str(e)}")
            raise e
        finally:
            engine.dispose()
