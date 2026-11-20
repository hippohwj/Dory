"""
Task 8 on SQL Server: what the benchmark does differently there. It is used
when TASK8_DATABASE_URL names a SQL Server (a mssql+pyodbc URL); without
that variable task 8 runs on PostgreSQL as before, and nothing here is
imported. task8_common.py calls into this module where the two differ:

- the business database: db.json's tables in T-SQL with the colleague's
  columns in his order, loaded straight from db.json (his loader speaks
  PostgreSQL), and booking_audit;
- the template: PostgreSQL copies a template database; here the built
  database is backed up once and that backup restored before each run. A
  copy of it is also kept as the template database, which the checks read
  as they do on PostgreSQL;
- Change Tracking, which Dory's progress rule reads on SQL Server, turned
  on in the runs of the Dory methods only;
- the request deadline: the driver's query timeout, in whole seconds;
- errors: SQL Server's error number, filed under the SQLSTATEs the
  benchmark already counts (a deadlock victim, 1205, as 40P01);
- the environment check and the server settings recorded with a run;
- a run's DBOS system database;
- b_oltp's statements that are PostgreSQL's own (B_OLTP_SQL).

Strings are NVARCHAR, the type pyodbc sends a str as: against a VARCHAR key
a lookup scans, and under SERIALIZABLE that locks the whole table. They are
compared exactly (a binary collation), as PostgreSQL compares them.

PHYSICAL_DESIGN here is only what the tools need to find their rows. The
design that keeps unrelated requests from blocking each other depends on
the isolation level and the locks it takes, and is not settled yet.

TASK8_MSSQL_TABLES=memory builds the same tables memory-optimized (In-Memory
OLTP), in a database of its own (tau2_task8_occ unless TASK8_DATABASE names
one). SQL Server runs transactions on such tables under its optimistic
protocol: no locks, a transaction reads as of its start, and what it read is
checked when it commits. What changes with it:

- each table is <name>_m, and <name> is a view on it that carries the
  isolation level, SELECT * FROM <name>_m WITH (SERIALIZABLE): SQL Server
  takes SERIALIZABLE for these tables only as a table hint and refuses it
  on the session (41333). So the tools' and the checks' SQL stays as it is,
  and the long transaction runs with the session at READ COMMITTED
  (task8_dbos_cc.py); Dory leaves the session alone by itself there;
- the template is built in autocommit, since these tables' DDL is refused
  inside a transaction, and the DDL the builder runs is rewritten on the way
  (memory_ddl); task8_fixture, which has no key, stays on disk;
- conflicts are the engine's checks, filed under 40001: 41302 at the
  statement (a row written since the transaction began, or being written
  by another, committed or not), 41305 and 41325 at COMMIT (a row read has
  changed, a row has appeared in a range read), 41301 (a transaction it
  depended on failed). Nothing waits;
- Change Tracking does not see these tables and is left off, so Dory counts
  validations and deviations, with limits the benchmark sets out of the way
  (task8_dory.py).

TASK8_MSSQL_UPDATE_LOCKS=1, with the disk-based tables, has the seat rows
read under update locks, in a database of its own again (tau2_task8_ulock
unless TASK8_DATABASE names one). Under lock-based SERIALIZABLE a search
shares its lock on the seat row with every other search and keeps it to the
end of the transaction, so of the requests that then want to book, none can
take the exclusive lock: a deadlock, which the server ends by aborting all
but one. With the update lock taken at the search, the second request waits
there until the first has committed, and this conflict aborts none of them
(the deadlocks that remain are on key-range locks). Only the physical design
changes: flight_dates is a view on its table, SELECT * FROM
flight_dates_rows WITH (UPDLOCK); the tools' SQL, the rows, and
SERIALIZABLE for every transaction stay as they are.

    TASK8_DATABASE_URL='mssql+pyodbc://USER:PASSWORD@HOST:PORT/master?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=yes'

The URL's database name is not used: the databases are TASK8_DATABASE, its
template's backup and each run's system database, as on PostgreSQL.
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.metadata
import math
import os
import re
from pathlib import Path
from typing import Any, Callable

import pyodbc
import sqlalchemy as sa

# SQLAlchemy pools the connections. pyodbc's own pooling would hand a closed
# session back with its settings (isolation level, timeouts) to whichever
# engine connects next. It can only be turned off before the first connection.
pyodbc.pooling = False

MIN_MAJOR_VERSION = 16  # SQL Server 2022

# The tables memory-optimized, each behind a view (see the module text).
MEMORY = os.environ.get("TASK8_MSSQL_TABLES", "disk") == "memory"
MEMORY_SUFFIX = "_m"

# Disk-based tables with the seat rows read under update locks: flight_dates
# is a view on this table (see the module text).
UPDATE_LOCKS = os.environ.get("TASK8_MSSQL_UPDATE_LOCKS", "0") == "1"
SEAT_ROWS = "flight_dates_rows"

_NATIVE = re.compile(r"\((\d+)\) \(SQL\w+\)")
# SQL Server's error numbers under the SQLSTATEs task 8 counts and reports.
_SQLSTATE = {
    1205: "40P01",  # deadlock victim
    3960: "40001",  # snapshot isolation: the row changed since the snapshot
    1222: "55P03",  # lock request time out
    # Memory-optimized tables: the engine's optimistic checks.
    41302: "40001",  # a row it writes was written since it began, or is being written
    41305: "40001",  # at COMMIT: a row it read has changed
    41325: "40001",  # at COMMIT: a row has appeared in a range it read
    41301: "40001",  # a transaction it depended on failed to commit
}
_QUERY_TIMEOUT = "HYT00"

EXACT = "COLLATE Latin1_General_100_BIN2"


def _ddl(statement: str) -> str:
    return statement.replace("{T}", EXACT)


# db.json's tables as airline_to_odbc.py creates them: the same columns in
# the same order, VARCHAR(n) as NVARCHAR(n) and TEXT as NVARCHAR(MAX).
AIRLINE_DDL = tuple(_ddl(statement) for statement in (
    """
    CREATE TABLE users (
        user_id NVARCHAR(255) {T} NOT NULL PRIMARY KEY,
        first_name NVARCHAR(MAX) {T} NOT NULL,
        last_name NVARCHAR(MAX) {T} NOT NULL,
        address1 NVARCHAR(MAX) {T} NOT NULL,
        address2 NVARCHAR(MAX) {T} NULL,
        city NVARCHAR(MAX) {T} NOT NULL,
        country NVARCHAR(MAX) {T} NOT NULL,
        state NVARCHAR(MAX) {T} NOT NULL,
        zip NVARCHAR(MAX) {T} NOT NULL,
        email NVARCHAR(MAX) {T} NOT NULL,
        dob NVARCHAR(32) {T} NOT NULL,
        membership NVARCHAR(64) {T} NOT NULL
    )
    """,
    """
    CREATE TABLE user_payment_methods (
        user_id NVARCHAR(255) {T} NOT NULL,
        payment_method_id NVARCHAR(255) {T} NOT NULL,
        source NVARCHAR(64) {T} NOT NULL,
        brand NVARCHAR(64) {T} NULL,
        last_four NVARCHAR(16) {T} NULL,
        amount FLOAT NULL,
        PRIMARY KEY (user_id, payment_method_id),
        FOREIGN KEY (user_id) REFERENCES users (user_id)
    )
    """,
    """
    CREATE TABLE user_saved_passengers (
        user_id NVARCHAR(255) {T} NOT NULL,
        passenger_index INT NOT NULL,
        first_name NVARCHAR(MAX) {T} NOT NULL,
        last_name NVARCHAR(MAX) {T} NOT NULL,
        dob NVARCHAR(32) {T} NOT NULL,
        PRIMARY KEY (user_id, passenger_index),
        FOREIGN KEY (user_id) REFERENCES users (user_id)
    )
    """,
    """
    CREATE TABLE flights (
        flight_number NVARCHAR(255) {T} NOT NULL PRIMARY KEY,
        origin NVARCHAR(32) {T} NOT NULL,
        destination NVARCHAR(32) {T} NOT NULL,
        scheduled_departure_time_est NVARCHAR(64) {T} NOT NULL,
        scheduled_arrival_time_est NVARCHAR(64) {T} NOT NULL
    )
    """,
    """
    CREATE TABLE flight_dates (
        flight_number NVARCHAR(255) {T} NOT NULL,
        date NVARCHAR(32) {T} NOT NULL,
        status NVARCHAR(64) {T} NOT NULL,
        available_business INT NULL,
        available_economy INT NULL,
        available_basic_economy INT NULL,
        price_business INT NULL,
        price_economy INT NULL,
        price_basic_economy INT NULL,
        estimated_departure_time_est NVARCHAR(64) {T} NULL,
        estimated_arrival_time_est NVARCHAR(64) {T} NULL,
        actual_departure_time_est NVARCHAR(64) {T} NULL,
        actual_arrival_time_est NVARCHAR(64) {T} NULL,
        PRIMARY KEY (flight_number, date),
        FOREIGN KEY (flight_number) REFERENCES flights (flight_number)
    )
    """,
    """
    CREATE TABLE reservations (
        reservation_id NVARCHAR(255) {T} NOT NULL PRIMARY KEY,
        user_id NVARCHAR(255) {T} NOT NULL,
        origin NVARCHAR(32) {T} NOT NULL,
        destination NVARCHAR(32) {T} NOT NULL,
        flight_type NVARCHAR(64) {T} NOT NULL,
        cabin NVARCHAR(64) {T} NOT NULL,
        created_at NVARCHAR(64) {T} NOT NULL,
        total_baggages INT NOT NULL,
        nonfree_baggages INT NOT NULL,
        insurance NVARCHAR(64) {T} NOT NULL,
        status NVARCHAR(64) {T} NULL,
        FOREIGN KEY (user_id) REFERENCES users (user_id)
    )
    """,
    """
    CREATE TABLE reservation_flights (
        reservation_id NVARCHAR(255) {T} NOT NULL,
        flight_index INT NOT NULL,
        flight_number NVARCHAR(255) {T} NOT NULL,
        origin NVARCHAR(32) {T} NOT NULL,
        destination NVARCHAR(32) {T} NOT NULL,
        date NVARCHAR(32) {T} NOT NULL,
        price INT NOT NULL,
        PRIMARY KEY (reservation_id, flight_index),
        FOREIGN KEY (reservation_id) REFERENCES reservations (reservation_id),
        FOREIGN KEY (flight_number) REFERENCES flights (flight_number)
    )
    """,
    """
    CREATE TABLE reservation_passengers (
        reservation_id NVARCHAR(255) {T} NOT NULL,
        passenger_index INT NOT NULL,
        first_name NVARCHAR(MAX) {T} NOT NULL,
        last_name NVARCHAR(MAX) {T} NOT NULL,
        dob NVARCHAR(32) {T} NOT NULL,
        PRIMARY KEY (reservation_id, passenger_index),
        FOREIGN KEY (reservation_id) REFERENCES reservations (reservation_id)
    )
    """,
    """
    CREATE TABLE reservation_payments (
        reservation_id NVARCHAR(255) {T} NOT NULL,
        payment_index INT NOT NULL,
        payment_id NVARCHAR(255) {T} NOT NULL,
        amount INT NOT NULL,
        PRIMARY KEY (reservation_id, payment_index),
        FOREIGN KEY (reservation_id) REFERENCES reservations (reservation_id)
    )
    """,
))

BOOKING_AUDIT_DDL = _ddl("""
CREATE TABLE booking_audit (
    request_id NVARCHAR(255) {T} NOT NULL PRIMARY KEY,
    booking_id NVARCHAR(255) {T} NOT NULL UNIQUE,
    flight_number NVARCHAR(255) {T} NOT NULL,
    date NVARCHAR(32) {T} NOT NULL,
    seats_before INT NOT NULL,
    seats_after INT NOT NULL,
    passengers INT NOT NULL,
    charge INT NOT NULL,
    arguments NVARCHAR(MAX) {T} NOT NULL
)
""")

# Only what the tools need to find their rows: get_user_details looks
# reservations up by user_id. Which locks requests then share, and what to do
# about it, belongs to the isolation level the runs will use (see the module text).
PHYSICAL_DESIGN = (
    "CREATE INDEX reservations_user_id ON reservations (user_id)",
)


# ============================================================
# Connections
# ============================================================

def server_url() -> sa.URL:
    url = os.environ.get("TASK8_DATABASE_URL")
    if not url or not url.startswith("mssql"):
        raise RuntimeError("TASK8_DATABASE_URL does not name a SQL Server (mssql+pyodbc://...)")
    return sa.make_url(url)


def database_url(database: str) -> str:
    return server_url().set(database=database).render_as_string(hide_password=False)


def admin_engine() -> sa.Engine:
    """On master, in autocommit: CREATE, DROP, BACKUP and RESTORE refuse a transaction."""

    return sa.create_engine(database_url("master"), isolation_level="AUTOCOMMIT")


def run_to_end(conn: sa.Connection, statement: str) -> None:
    """
    BACKUP and RESTORE report their progress as further results; a statement
    whose results are not all read is cancelled when its cursor closes.
    """

    cursor = conn.connection.dbapi_connection.cursor()  # type: ignore[union-attr]
    try:
        cursor.execute(statement)
        while cursor.nextset():
            pass
    finally:
        cursor.close()


def quote(name: str) -> str:
    return "[" + name.replace("]", "]]") + "]"


def database_exists(conn: sa.Connection, name: str) -> bool:
    return conn.exec_driver_sql("SELECT DB_ID(?)", (name,)).scalar() is not None


def drop_database(conn: sa.Connection, name: str) -> None:
    """With whoever is connected to it thrown out, as DROP DATABASE ... WITH (FORCE) does."""

    if database_exists(conn, name):
        conn.exec_driver_sql(f"ALTER DATABASE {quote(name)} SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
        conn.exec_driver_sql(f"DROP DATABASE {quote(name)}")


def database_of(dbapi_connection: Any) -> str | None:
    """The database a pooled connection is on (pool statistics)."""

    try:
        return str(dbapi_connection.getinfo(pyodbc.SQL_DATABASE_NAME))
    except Exception:
        return None


# ============================================================
# Errors and the deadline
# ============================================================

def native_error(error: BaseException) -> int | None:
    """SQL Server's error number, which pyodbc gives only in its message."""

    args = getattr(error, "args", ())
    found = _NATIVE.search(str(args[1])) if len(args) > 1 else None
    return int(found.group(1)) if found else None


def sqlstate(error: BaseException | None) -> str | None:
    """
    A pyodbc error's code as task 8 reports it. ODBC's SQLSTATE does not
    tell SQL Server's errors apart (a lock timeout is 42000, like a syntax
    error), so the ones task 8 acts on go by their number: a deadlock victim
    is 40P01, the driver's query timeout 57014.
    """

    if error is None:
        return None
    mapped = _SQLSTATE.get(native_error(error) or 0)
    if mapped is not None:
        return mapped
    args = getattr(error, "args", ())
    state = args[0] if args and isinstance(args[0], str) else None
    return "57014" if state == _QUERY_TIMEOUT else state


def error_detail(error: BaseException) -> str | None:
    """The server's message with its error number, without the driver's prefixes."""

    args = getattr(error, "args", ())
    if len(args) < 2:
        return None
    return re.sub(r"^(?:\[[^\]]*\]\s*)+", "", str(args[1]).strip())[:200]


def set_statement_timeout(session: Any, seconds_left: float | None) -> None:
    """
    Every later statement on the transaction's connection is cancelled
    seconds_left from now (the driver's query timeout: whole seconds, rounded
    up), also one that waits for a lock. None for no timeout. The setting
    stays on the pooled connection, so every transaction sets it.
    """

    driver = session.connection().connection.dbapi_connection
    driver.timeout = 0 if seconds_left is None else max(1, math.ceil(seconds_left))


# ============================================================
# b_oltp
# ============================================================

# task8_b_oltp.py's statements where PostgreSQL's are its own: OUTPUT for
# RETURNING, IN for = ANY, and for FOR UPDATE the update lock as a table hint.
# Memory-optimized tables take no lock hints (there the read is checked when
# the transaction commits, like every read), and with
# TASK8_MSSQL_UPDATE_LOCKS=1 the view reads the row under that lock already.
_PRICE_LOCK = "" if MEMORY or UPDATE_LOCKS else " WITH (UPDLOCK)"
B_OLTP_SQL = {
    "prices": sa.text(
        "SELECT date, price_economy FROM flight_dates "
        "WHERE flight_number = :flight AND date IN :dates"
    ).bindparams(sa.bindparam("dates", expanding=True)),
    "hold": sa.text(
        "UPDATE flight_dates SET available_economy = available_economy - :step "
        "OUTPUT inserted.available_economy "
        "WHERE flight_number = :flight AND date = :date AND available_economy >= :step"
    ),
    "release": sa.text(
        "UPDATE flight_dates SET available_economy = available_economy + :step "
        "OUTPUT inserted.available_economy "
        "WHERE flight_number = :flight AND date = :date"
    ),
    "price": sa.text(
        f"SELECT price_economy FROM flight_dates{_PRICE_LOCK} "
        "WHERE flight_number = :flight AND date = :date"
    ),
}
# b_oltp's transactions are SERIALIZABLE: on the session, or, with
# memory-optimized tables, from the tables' views (the session must not ask).
B_OLTP_ISOLATION = "READ COMMITTED" if MEMORY else "SERIALIZABLE"


# ============================================================
# The business database and its template
# ============================================================

_CREATE_TABLE = re.compile(r"\s*CREATE TABLE (\w+)", re.IGNORECASE)
_CREATE_INDEX = re.compile(r"\s*CREATE INDEX (\w+) ON (\w+)\s*\((.*)\)\s*$", re.IGNORECASE | re.DOTALL)


def memory_ddl(statement: str) -> str:
    """
    The builder's DDL for memory-optimized tables (TASK8_MSSQL_TABLES=memory):
    CREATE TABLE t becomes the memory-optimized t_m, its keys NONCLUSTERED
    as such tables want them, and the view t on it that asks for
    SERIALIZABLE; CREATE INDEX on t becomes an index of t_m. A table without
    a key stays on disk (a memory-optimized table needs an index), and any
    other statement stays as it is.
    """

    index = _CREATE_INDEX.match(statement)
    if index is not None:
        name, table, columns = index.groups()
        return f"ALTER TABLE {table}{MEMORY_SUFFIX} ADD INDEX {name} NONCLUSTERED ({columns})"
    table = _CREATE_TABLE.match(statement)
    if table is None or "PRIMARY KEY" not in statement.upper():
        return statement
    name = table.group(1)
    body = statement.strip()
    body = re.sub(r"CREATE TABLE \w+", f"CREATE TABLE {name}{MEMORY_SUFFIX}", body, count=1, flags=re.IGNORECASE)
    body = re.sub(r"REFERENCES (\w+)", rf"REFERENCES \1{MEMORY_SUFFIX}", body, flags=re.IGNORECASE)
    body = re.sub(r"\bPRIMARY KEY\b", "PRIMARY KEY NONCLUSTERED", body, flags=re.IGNORECASE)
    body = re.sub(r"\bUNIQUE\b", "UNIQUE NONCLUSTERED", body, flags=re.IGNORECASE)
    view = f"CREATE VIEW {name} AS SELECT * FROM dbo.{name}{MEMORY_SUFFIX} WITH (SERIALIZABLE)"
    return (
        f"{body} WITH (MEMORY_OPTIMIZED = ON, DURABILITY = SCHEMA_AND_DATA);"
        f" EXEC(N'{view}')"  # CREATE VIEW must begin its batch
    )


def _rewrite_ddl(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> Any:
    return memory_ddl(statement), parameters


def add_memory_filegroup(conn: sa.Connection, database: str) -> None:
    """What a database needs before it can hold memory-optimized tables."""

    directory = conn.exec_driver_sql(
        "SELECT CAST(SERVERPROPERTY('InstanceDefaultDataPath') AS nvarchar(260))"
    ).scalar()
    conn.exec_driver_sql(
        f"ALTER DATABASE {quote(database)} ADD FILEGROUP memory_optimized CONTAINS MEMORY_OPTIMIZED_DATA"
    )
    conn.exec_driver_sql(
        f"ALTER DATABASE {quote(database)} ADD FILE (NAME = N'{database}_memory',"
        f" FILENAME = N'{directory}{database}_memory') TO FILEGROUP memory_optimized"
    )


def lock_seat_reads(conn: sa.Connection) -> None:
    """
    TASK8_MSSQL_UPDATE_LOCKS=1: flight_dates becomes a view on its table,
    flight_dates_rows, that reads under update locks (UPDLOCK). A request
    that will book takes the lock that lets it change the seat row when its
    search first reads the row, so the requests after it wait at their search
    instead of holding a shared lock that none of them can upgrade. The
    tools' SQL, the rows and the isolation level are as before.
    """

    conn.exec_driver_sql(f"EXEC sp_rename N'dbo.flight_dates', N'{SEAT_ROWS}'")
    conn.exec_driver_sql(
        f"EXEC(N'CREATE VIEW flight_dates AS SELECT * FROM dbo.{SEAT_ROWS} WITH (UPDLOCK)')"
    )


def seat_reads_locked(conn: sa.Connection, database: str) -> bool:
    return bool(conn.exec_driver_sql(
        f"SELECT COUNT(*) FROM {quote(database)}.sys.views WHERE name = N'flight_dates'"
    ).scalar()) and bool(conn.exec_driver_sql(
        f"SELECT COUNT(*) FROM {quote(database)}.sys.tables WHERE name = N'{SEAT_ROWS}'"
    ).scalar())


def memory_optimized_tables(conn: sa.Connection, database: str) -> int:
    return int(conn.exec_driver_sql(
        f"SELECT COUNT(*) FROM {quote(database)}.sys.tables WHERE is_memory_optimized = 1"
    ).scalar() or 0)


def template_backup(template: str) -> str:
    """The template's backup file, in the server's default backup directory."""

    return f"{template}.bak"


def template_version(template: str) -> int | None:
    """
    The fixture version of the kept template database, or None without one,
    or with one whose tables are not of the kind TASK8_MSSQL_TABLES and
    TASK8_MSSQL_UPDATE_LOCKS ask for.
    """

    admin = admin_engine()
    try:
        with admin.connect() as conn:
            if not database_exists(conn, template):
                return None
            if (memory_optimized_tables(conn, template) > 0) != MEMORY:
                return None
            if seat_reads_locked(conn, template) != UPDATE_LOCKS:
                return None
    finally:
        admin.dispose()
    engine = sa.create_engine(database_url(template))
    try:
        with engine.connect() as conn:
            return conn.exec_driver_sql("SELECT version FROM task8_fixture").scalar()
    except sa.exc.DBAPIError:
        return None
    finally:
        engine.dispose()


def restore(conn: sa.Connection, database: str, backup: str) -> None:
    """
    The database as the backup has it, under this name: its files are named
    after it in the server's default directories (a backup remembers the
    files of the database it was taken from). Whoever is connected to the
    database is thrown out first.
    """

    files = conn.exec_driver_sql(f"RESTORE FILELISTONLY FROM DISK = N'{backup}'").mappings().all()
    data, log = conn.exec_driver_sql(
        "SELECT CAST(SERVERPROPERTY('InstanceDefaultDataPath') AS nvarchar(260)),"
        " CAST(SERVERPROPERTY('InstanceDefaultLogPath') AS nvarchar(260))"
    ).one()
    moves = []
    for n, file in enumerate(files):
        is_log = file["Type"] == "L"
        suffix = ("_log" if is_log else "") + ("" if n < 2 else f"_{n}") + (".ldf" if is_log else ".mdf")
        moves.append(f"MOVE N'{file['LogicalName']}' TO N'{log if is_log else data}{database}{suffix}'")
    if database_exists(conn, database):
        conn.exec_driver_sql(f"ALTER DATABASE {quote(database)} SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
    run_to_end(
        conn,
        f"RESTORE DATABASE {quote(database)} FROM DISK = N'{backup}' WITH REPLACE, " + ", ".join(moves),
    )
    conn.exec_driver_sql(f"ALTER DATABASE {quote(database)} SET MULTI_USER")


def _insert(conn: sa.Connection, table: str, rows: list[tuple[Any, ...]]) -> None:
    """Rows in the table's column order, many per statement (2100 parameters at most)."""

    if not rows:
        return
    width = len(rows[0])
    per_statement = max(1, min(1000, 2000 // width))
    one = "(" + ", ".join("?" * width) + ")"
    for start in range(0, len(rows), per_statement):
        chunk = rows[start:start + per_statement]
        conn.exec_driver_sql(
            f"INSERT INTO {table} VALUES " + ", ".join([one] * len(chunk)),
            tuple(value for row in chunk for value in row),
        )


def load_airline(conn: sa.Connection, db: Any) -> None:
    """db.json's tables and rows, as airline_to_odbc.materialize_airline_db loads them."""

    for statement in AIRLINE_DDL:
        conn.exec_driver_sql(statement)

    users, methods, saved = [], [], []
    for user_id, user in db.users.items():
        users.append((
            user_id, user.name.first_name, user.name.last_name, user.address.address1,
            user.address.address2, user.address.city, user.address.country, user.address.state,
            user.address.zip, user.email, user.dob, user.membership,
        ))
        for method_id, method in user.payment_methods.items():
            methods.append((
                user_id, method_id, method.source, getattr(method, "brand", None),
                getattr(method, "last_four", None), getattr(method, "amount", None),
            ))
        for index, passenger in enumerate(user.saved_passengers):
            saved.append((user_id, index, passenger.first_name, passenger.last_name, passenger.dob))

    flights, dates = [], []
    for number, flight in db.flights.items():
        flights.append((
            number, flight.origin, flight.destination,
            flight.scheduled_departure_time_est, flight.scheduled_arrival_time_est,
        ))
        for date, status in flight.dates.items():
            seats = getattr(status, "available_seats", None) or {}
            prices = getattr(status, "prices", None) or {}
            dates.append((
                number, date, status.status,
                seats.get("business"), seats.get("economy"), seats.get("basic_economy"),
                prices.get("business"), prices.get("economy"), prices.get("basic_economy"),
                getattr(status, "estimated_departure_time_est", None),
                getattr(status, "estimated_arrival_time_est", None),
                getattr(status, "actual_departure_time_est", None),
                getattr(status, "actual_arrival_time_est", None),
            ))

    reservations, legs, passengers, payments = [], [], [], []
    for reservation_id, reservation in db.reservations.items():
        reservations.append((
            reservation_id, reservation.user_id, reservation.origin, reservation.destination,
            reservation.flight_type, reservation.cabin, reservation.created_at,
            reservation.total_baggages, reservation.nonfree_baggages, reservation.insurance,
            reservation.status,
        ))
        for index, leg in enumerate(reservation.flights):
            legs.append((
                reservation_id, index, leg.flight_number, leg.origin, leg.destination,
                leg.date, leg.price,
            ))
        for index, passenger in enumerate(reservation.passengers):
            passengers.append((
                reservation_id, index, passenger.first_name, passenger.last_name, passenger.dob,
            ))
        for index, payment in enumerate(reservation.payment_history):
            payments.append((reservation_id, index, payment.payment_id, payment.amount))

    for table, rows in (
        ("users", users), ("user_payment_methods", methods), ("user_saved_passengers", saved),
        ("flights", flights), ("flight_dates", dates), ("reservations", reservations),
        ("reservation_flights", legs), ("reservation_passengers", passengers),
        ("reservation_payments", payments),
    ):
        _insert(conn, table, rows)


def build_template(
    database: str,
    template: str,
    version: int,
    add_fixtures: Callable[[sa.Connection, Any], None],
    force: bool = False,
) -> bool:
    """
    Build the template unless one of this fixture version is kept: db.json
    into a new database, the task 8 fixtures on top (add_fixtures:
    task8_common.add_task8_fixtures), then a backup of it, and the backup
    restored as the template database. No DBOS or Dory has run on it. True
    when it was built.
    """

    from premise_bench.task7_dory_common import source_db

    if not force and template_version(template) == version:
        return False
    admin = admin_engine()
    try:
        with admin.connect() as conn:
            drop_database(conn, template)
            drop_database(conn, database)
            conn.exec_driver_sql(f"CREATE DATABASE {quote(database)}")
            if MEMORY:
                add_memory_filegroup(conn, database)
        if MEMORY:
            # In autocommit: these tables' DDL is refused inside a transaction.
            engine = sa.create_engine(database_url(database), isolation_level="AUTOCOMMIT")
            sa.event.listen(engine, "before_cursor_execute", _rewrite_ddl, retval=True)
        else:
            engine = sa.create_engine(database_url(database))
        try:
            with engine.connect() if MEMORY else engine.begin() as conn:
                load_airline(conn, source_db)
                add_fixtures(conn, source_db)
                if UPDATE_LOCKS:
                    lock_seat_reads(conn)
        finally:
            engine.dispose()
        with admin.connect() as conn:
            run_to_end(
                conn,
                f"BACKUP DATABASE {quote(database)} TO DISK = N'{template_backup(template)}'"
                " WITH FORMAT, INIT",
            )
            restore(conn, template, template_backup(template))
    finally:
        admin.dispose()
    return True


def reset_business_database(database: str, template: str, version: int) -> None:
    """The database as the template's backup has it. Whoever is connected to it is thrown out."""

    if template_version(template) != version:
        raise RuntimeError(f"no template of fixture version {version}: run build-template")
    admin = admin_engine()
    try:
        with admin.connect() as conn:
            restore(conn, database, template_backup(template))
    finally:
        admin.dispose()


def enable_change_tracking(database: str) -> list[str]:
    """
    Turn Change Tracking on in the database and on each of its tables that
    has a primary key (the business tables; task8_fixture has none). Dory's
    progress rule reads it; the tables Dory and DBOS create later stay
    untracked, so their bookkeeping is not progress. Returns the tables:
    none with memory-optimized tables, which Change Tracking does not see.
    """

    if MEMORY:
        return []
    admin = admin_engine()
    try:
        with admin.connect() as conn:
            conn.exec_driver_sql(
                f"ALTER DATABASE {quote(database)} SET CHANGE_TRACKING = ON"
                " (CHANGE_RETENTION = 2 DAYS, AUTO_CLEANUP = ON)"
            )
    finally:
        admin.dispose()
    engine = sa.create_engine(database_url(database), isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            tables = list(conn.exec_driver_sql(
                "SELECT t.name FROM sys.tables t JOIN sys.indexes i ON i.object_id = t.object_id"
                " WHERE i.is_primary_key = 1 AND t.schema_id = SCHEMA_ID('dbo') ORDER BY t.name"
            ).scalars())
            for table in tables:
                conn.exec_driver_sql(f"ALTER TABLE {quote(table)} ENABLE CHANGE_TRACKING")
            return tables
    finally:
        engine.dispose()


def table_hashes(database: str) -> dict[str, str]:
    """An md5 of each dbo table's rows, in a fixed order."""

    # In autocommit a memory-optimized table needs no hint.
    engine = sa.create_engine(database_url(database), **({"isolation_level": "AUTOCOMMIT"} if MEMORY else {}))
    try:
        with engine.connect() as conn:
            tables = conn.exec_driver_sql(
                "SELECT name FROM sys.tables WHERE schema_id = SCHEMA_ID('dbo') ORDER BY name"
            ).scalars().all()
            return {
                table: hashlib.md5("|".join(sorted(
                    repr(tuple(row)) for row in conn.exec_driver_sql(f"SELECT * FROM {quote(table)}")
                )).encode()).hexdigest()
                for table in tables
            }
    finally:
        engine.dispose()


def schemas(database: str) -> list[str]:
    """The schemas of a database that hold tables."""

    engine = sa.create_engine(database_url(database))
    try:
        with engine.connect() as conn:
            return conn.exec_driver_sql(
                "SELECT DISTINCT SCHEMA_NAME(schema_id) FROM sys.tables ORDER BY 1"
            ).scalars().all()
    finally:
        engine.dispose()


# ============================================================
# A run's DBOS system database
# ============================================================

def create_system_database(name: str) -> str:
    """
    A fresh, empty database for one run; its URL. Readers do not wait for
    writers in it (READ_COMMITTED_SNAPSHOT), as on PostgreSQL.
    """

    admin = admin_engine()
    try:
        with admin.connect() as conn:
            drop_database(conn, name)
            conn.exec_driver_sql(f"CREATE DATABASE {quote(name)}")
            conn.exec_driver_sql(f"ALTER DATABASE {quote(name)} SET READ_COMMITTED_SNAPSHOT ON")
    finally:
        admin.dispose()
    return database_url(name)


def drop_system_database(name: str) -> None:
    admin = admin_engine()
    try:
        with admin.connect() as conn:
            drop_database(conn, name)
    finally:
        admin.dispose()


# ============================================================
# The environment and what a run records of it
# ============================================================

def database_options(conn: sa.Connection, database: str) -> dict[str, Any]:
    row = conn.exec_driver_sql(
        "SELECT snapshot_isolation_state_desc, is_read_committed_snapshot_on, recovery_model_desc,"
        " collation_name, (SELECT COUNT(*) FROM sys.change_tracking_databases c"
        " WHERE c.database_id = d.database_id) FROM sys.databases d WHERE name = ?",
        (database,),
    ).first()
    if row is None:
        return {}
    return {
        "snapshot_isolation": row[0],
        "read_committed_snapshot": bool(row[1]),
        "recovery_model": row[2],
        "collation": row[3],
        "change_tracking": bool(row[4]),
        "memory_optimized_tables": memory_optimized_tables(conn, database),
        "seat_rows_under_update_locks": seat_reads_locked(conn, database),
    }


def server_settings(database: str) -> dict[str, Any]:
    """
    SQL Server's version number, the settings a run depends on, and the
    business database's options as the run left them.
    """

    admin = admin_engine()
    try:
        with admin.connect() as conn:
            version = conn.exec_driver_sql(
                "SELECT CAST(SERVERPROPERTY('ProductVersion') AS nvarchar(32))"
            ).scalar()
            configured = dict(conn.exec_driver_sql(
                "SELECT name, CAST(value_in_use AS nvarchar(64)) FROM sys.configurations"
                " WHERE name IN ('max server memory (MB)', 'user connections',"
                " 'max degree of parallelism', 'locks')"
            ).all())
            return {
                "server": "SQL Server",
                "server_version": version,
                # The connections the server allows: the runner checks them against a sweep's needs.
                "max_connections": conn.exec_driver_sql("SELECT @@MAX_CONNECTIONS").scalar(),
                **{name.replace(" ", "_"): value for name, value in sorted(configured.items())},
                "business_database": database_options(conn, database),
            }
    finally:
        admin.dispose()


def check_env(workers: int, needed_connections: int) -> tuple[bool, dict[str, Any]]:
    """Each check as (name, passed, detail), and the server's settings when it could be reached."""

    checks: list[dict[str, Any]] = []
    settings: dict[str, Any] = {}

    def check(name: str, test: Callable[[], str]) -> None:
        try:
            checks.append({"check": name, "passed": True, "detail": test()})
        except Exception as e:
            checks.append({"check": name, "passed": False, "detail": f"{type(e).__name__}: {e}"})

    def dbos_package() -> str:
        import dbos

        importlib.import_module("dbos._dory_adapter")
        importlib.import_module("dbos._sys_db_mssql")
        version = importlib.metadata.version("dbos")
        if "+dory" not in version:
            raise RuntimeError(f"dbos {version} is not dory-dbos's")
        return f"dbos {version} from {Path(dbos.__file__).parent.parent.name}"

    def dory_package() -> str:
        import dory

        importlib.import_module("dory._mssql")
        return f"dory from {Path(dory.__file__).parent.parent.name}"

    def airline_tools() -> str:
        from tau2.domains.airline.tools import AirlineTools

        return AirlineTools.__name__

    def odbc_driver() -> str:
        driver = server_url().query.get("driver")
        if driver not in pyodbc.drivers():
            raise RuntimeError(f"driver {driver!r} not in {pyodbc.drivers()}")
        return f"pyodbc {pyodbc.version}, driver {driver!r}"

    check("dbos is dory-dbos's, with SQL Server support", dbos_package)
    check("dory imports, with SQL Server support", dory_package)
    check("tau2's airline tools import", airline_tools)
    check("SQL Server ODBC driver installed", odbc_driver)

    def server() -> dict[str, Any]:
        admin = admin_engine()
        try:
            with admin.connect() as conn:
                row = conn.exec_driver_sql(
                    "SELECT CAST(SERVERPROPERTY('ProductVersion') AS nvarchar(32)),"
                    " CAST(SERVERPROPERTY('ProductMajorVersion') AS int), SUSER_SNAME(),"
                    " IS_SRVROLEMEMBER('sysadmin'), IS_SRVROLEMEMBER('dbcreator'), @@MAX_CONNECTIONS,"
                    " CAST(SERVERPROPERTY('InstanceDefaultBackupPath') AS nvarchar(260))"
                ).one()
                return {
                    "server": "SQL Server",
                    "server_version": row[0],
                    "major_version": row[1],
                    "login": row[2],
                    "login_can_create_databases": bool(row[3]) or bool(row[4]),
                    "login_is_sysadmin": bool(row[3]),
                    "max_connections": row[5],
                    "backup_directory": row[6],
                }
        finally:
            admin.dispose()

    try:
        settings = server()
    except Exception as e:
        checks.append({"check": "SQL Server reachable", "passed": False, "detail": f"{type(e).__name__}: {e}"})
    else:
        checks.append({"check": "SQL Server reachable", "passed": True, "detail": f"as {settings['login']}"})

        def version() -> str:
            if settings["major_version"] < MIN_MAJOR_VERSION:
                raise RuntimeError(f"{settings['server_version']} is older than SQL Server 2022")
            return settings["server_version"]

        def create_databases() -> str:
            # Creating, backing up, restoring and dropping databases, and
            # throwing sessions out of one before a restore.
            if not settings["login_can_create_databases"]:
                raise RuntimeError(f"login {settings['login']} is neither sysadmin nor dbcreator")
            return f"login {settings['login']}"

        def connections() -> str:
            if settings["max_connections"] < needed_connections:
                raise RuntimeError(
                    f"{settings['max_connections']} connections, {needed_connections} needed for"
                    f" {workers} workers"
                )
            return f"{settings['max_connections']} allowed, {needed_connections} needed"

        def in_memory() -> str:
            admin = admin_engine()
            try:
                with admin.connect() as conn:
                    if not conn.exec_driver_sql("SELECT CAST(SERVERPROPERTY('IsXTPSupported') AS int)").scalar():
                        raise RuntimeError("this SQL Server has no In-Memory OLTP")
            finally:
                admin.dispose()
            return "supported"

        check("SQL Server 2022 or later", version)
        if MEMORY:
            check("In-Memory OLTP, for TASK8_MSSQL_TABLES=memory", in_memory)
        check("login can create and restore databases", create_databases)
        check(f"connections cover {workers} workers", connections)

    return all(c["passed"] for c in checks), {"checks": checks, "settings": settings}
