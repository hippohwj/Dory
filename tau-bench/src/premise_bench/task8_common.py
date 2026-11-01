"""
What the task 8 benchmark versions share: plain DBOS (task8_isos.py), one
long SERIALIZABLE transaction on DBOS (task8_dbos_cc.py) and Dory on DBOS
(task8_dory.py), each running the same task 8 request (book the same flight
as an earlier trip) in concurrent workers. The task 8 design doc describes
the experiment.

So far this module holds:

- check-env: the dbos package must be dory-dbos's (every method imports it,
  Dory is enabled only for the Dory method), dory and tau2's airline tools
  must import, psqlODBC must be installed (the colleague's AirlineTools
  import pyodbc), and the PostgreSQL server that connect_db() uses
  (TAU2_POSTGRES_*) must be recent enough, let the role create databases
  and allow enough connections for 40 workers.
- The fixtures: db.json loaded by the colleague's loader, then 224
  flight/date groups (ORD->PHL's three flights cloned onto new dates; 64
  shared, 160 private) and 160 request fixtures (customer, past
  reservation on HAT271, $500 certificate), saved as a template database
  before any DBOS or Dory launch, so it holds no execution records.
- The manifest: which group each request books on, for a policy
  (private, hotspot:h or zipf:theta) and a seed.
- The four database tools, each on the session it is given (it never
  commits or opens a connection; the method decides whose transaction the
  session belongs to): the three reads run the colleague's SQL through
  SessionAirlineTools, and book_reservation is task 8's booking in SQL,
  idempotent on its booking ID and recorded in booking_audit.
- The request deadline: request_deadline() sets it for the calling
  thread, enforce_deadline() applies it to a transaction of plain or
  long-ssi.

The business database is TASK8_DATABASE (tau2_task8); its template is
<TASK8_DATABASE>_template. From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m premise_bench.task8_common check-env [--write FILE]
    ... python -m premise_bench.task8_common build-template [--force]
    ... python -m premise_bench.task8_common manifest --workers 40 \\
        --policy hotspot:0.9 --seed 0 --write manifest.json
"""

from __future__ import annotations

import argparse
import contextlib
import contextvars
import datetime as dt
import hashlib
import importlib
import importlib.metadata
import json
import math
import os
import random
import sys
import time
from pathlib import Path
from typing import Any, Callable, Iterator

import sqlalchemy as sa


# ============================================================
# Configuration
# ============================================================

TASK8_DATABASE = os.environ.get("TASK8_DATABASE", "tau2_task8")
TASK8_TEMPLATE = f"{TASK8_DATABASE}_template"

# connect_db() and the colleague's loader read their database from this
# variable when premise_bench.odbc_db_connect is first imported, which
# this module does only inside functions.
os.environ["TAU2_POSTGRES_DATABASE"] = TASK8_DATABASE

# Raised when the fixtures change, so that build_template() rebuilds a kept
# template.
FIXTURE_VERSION = 1

# The largest number of concurrent workers the design runs.
MAX_WORKERS = 40

# Each pool a run opens (Dory's or the datasource's business pool, and
# DBOS's system database pool) gets a connection per worker plus this many.
POOL_MARGIN = 5

# Connections for psql, the audit and the template reset.
ADMIN_CONNECTIONS = 10

MIN_SERVER_VERSION_NUM = 160000

# Server settings recorded with every run.
RECORDED_SETTINGS = (
    "server_version",
    "max_connections",
    "superuser_reserved_connections",
    "max_pred_locks_per_transaction",
    "max_pred_locks_per_page",
    "max_pred_locks_per_relation",
    "deadlock_timeout",
    "lock_timeout",
    "default_transaction_isolation",
)

# Task 8's trip: ORD->PHL on HAT271, which the customer flew on May 10 and
# books again on a new date for two passengers.
ORIGIN = "ORD"
DESTINATION = "PHL"
TARGET_FLIGHT = "HAT271"
SOURCE_DATE = "2024-05-26"  # task 8's new date; the groups copy its rows
PAST_DATE = "2024-05-10"
PAST_PRICE = 160
TARGET_SEATS = 400
TARGET_PRICE = 174
CERTIFICATE_AMOUNT = 500.0
BUDGET = 500
PAST_CREATED_AT = "2024-05-01T10:00:00"

SHARED_GROUPS = 64
REQUEST_FIXTURES = 160
PRIVATE_GROUPS = REQUEST_FIXTURES
FIRST_GROUP_DATE = dt.date(2024, 6, 1)  # after db.json's last flight date

FIRST_NAMES = (
    "Ava", "Ben", "Chloe", "Daniel", "Emma", "Felix", "Grace", "Hugo",
    "Isla", "Jonah", "Kira", "Liam", "Maya", "Noah", "Olivia", "Pavel",
    "Quinn", "Rosa", "Sami", "Tara",
)
LAST_NAMES = (
    "Adams", "Brooks", "Chen", "Diaz", "Evans",
    "Fischer", "Garcia", "Hughes", "Ito", "Jensen",
)

BOOKING_AUDIT_DDL = """
CREATE TABLE booking_audit (
    request_id VARCHAR(255) PRIMARY KEY,
    booking_id VARCHAR(255) NOT NULL UNIQUE,
    flight_number VARCHAR(255) NOT NULL,
    date VARCHAR(32) NOT NULL,
    seats_before INTEGER NOT NULL,
    seats_after INTEGER NOT NULL,
    passengers INTEGER NOT NULL,
    charge INTEGER NOT NULL,
    arguments TEXT NOT NULL
)
"""


def required_connections(workers: int = MAX_WORKERS) -> int:
    """Two pools of workers + POOL_MARGIN each, plus the admin connections."""

    return 2 * (workers + POOL_MARGIN) + ADMIN_CONNECTIONS


def odbc_config() -> dict[str, Any]:
    """
    connect_db()'s configuration, which must name TASK8_DATABASE: it is
    read once, when premise_bench.odbc_db_connect is first imported.
    """

    from premise_bench.odbc_db_connect import POSTGRES_ODBC_CONFIG

    if POSTGRES_ODBC_CONFIG["database"] != TASK8_DATABASE:
        raise RuntimeError(
            "premise_bench.odbc_db_connect was imported before task8_common, "
            f"with database {POSTGRES_ODBC_CONFIG['database']!r}"
        )
    return POSTGRES_ODBC_CONFIG


def database_url(database: str) -> str:
    """A database on the server connect_db() uses, through psycopg."""

    from premise_bench.task7_dory_common import server_url

    return server_url(database)


def admin_engine() -> sa.Engine:
    return sa.create_engine(
        database_url(odbc_config()["maintenance_database"]),
        isolation_level="AUTOCOMMIT",
    )


# ============================================================
# Environment check
# ============================================================

def check_env() -> tuple[bool, dict[str, Any]]:
    """
    Each check as (name, passed, detail), and the server settings when
    the server could be reached.
    """

    checks: list[dict[str, Any]] = []
    settings: dict[str, Any] = {}

    def check(name: str, test: Callable[[], str]) -> None:
        try:
            checks.append({"check": name, "passed": True, "detail": test()})
        except Exception as e:
            checks.append({
                "check": name,
                "passed": False,
                "detail": f"{type(e).__name__}: {e}",
            })

    def dbos_package() -> str:
        import dbos

        importlib.import_module("dbos._dory_adapter")
        version = importlib.metadata.version("dbos")
        if "+dory" not in version:
            raise RuntimeError(f"dbos {version} is not dory-dbos's")
        return f"dbos {version} from {Path(dbos.__file__).parent.parent.name}"

    def dory_package() -> str:
        import dory

        return f"dory from {Path(dory.__file__).parent.parent.name}"

    def airline_tools() -> str:
        from tau2.domains.airline.tools import AirlineTools

        return AirlineTools.__name__

    def odbc_driver() -> str:
        import pyodbc

        driver = odbc_config()["driver"]
        if driver not in pyodbc.drivers():
            raise RuntimeError(f"driver {driver!r} not in {pyodbc.drivers()}")
        return f"pyodbc {pyodbc.version}, driver {driver!r}"

    check("dbos is dory-dbos's", dbos_package)
    check("dory imports", dory_package)
    check("tau2's airline tools import", airline_tools)
    check("psqlODBC driver installed", odbc_driver)

    def server() -> dict[str, Any]:
        engine = admin_engine()
        try:
            with engine.connect() as conn:
                values = {
                    name: conn.scalar(sa.text(f"SHOW {name}"))
                    for name in RECORDED_SETTINGS
                }
                values["server_version_num"] = int(
                    conn.scalar(sa.text("SHOW server_version_num"))
                )
                values["role"] = conn.scalar(sa.text("SELECT current_user"))
                values["role_can_create_databases"] = bool(conn.scalar(sa.text(
                    "SELECT rolcreatedb OR rolsuper FROM pg_roles "
                    "WHERE rolname = current_user"
                )))
                return values
        finally:
            engine.dispose()

    try:
        settings = server()
    except Exception as e:
        checks.append({
            "check": "PostgreSQL reachable",
            "passed": False,
            "detail": f"{type(e).__name__}: {e}",
        })
    else:
        checks.append({
            "check": "PostgreSQL reachable",
            "passed": True,
            "detail": f"as {settings['role']}",
        })

        def version() -> str:
            if settings["server_version_num"] < MIN_SERVER_VERSION_NUM:
                raise RuntimeError(f"{settings['server_version']} is older than 16")
            return settings["server_version"]

        def create_databases() -> str:
            if not settings["role_can_create_databases"]:
                raise RuntimeError(f"role {settings['role']} cannot create databases")
            return f"role {settings['role']}"

        def connections() -> str:
            usable = int(settings["max_connections"]) - int(
                settings["superuser_reserved_connections"]
            )
            needed = required_connections()
            if usable < needed:
                raise RuntimeError(
                    f"{usable} usable connections, {needed} needed for "
                    f"{MAX_WORKERS} workers"
                )
            return f"{usable} usable, {needed} needed"

        check("PostgreSQL 16 or later", version)
        check("role can create databases", create_databases)
        check("max_connections covers 40 workers", connections)

    return all(c["passed"] for c in checks), {"checks": checks, "settings": settings}


# ============================================================
# Fixtures
# ============================================================

def group_date(group: int) -> str:
    """The flight date of a group: groups 0-63 are shared, 64-223 private."""

    return (FIRST_GROUP_DATE + dt.timedelta(days=group)).isoformat()


def private_group(n: int) -> int:
    """The private group of request fixture n (1-160)."""

    return SHARED_GROUPS + n - 1


def fixture_ids(n: int) -> dict[str, str]:
    """The IDs of request fixture n (1-160); a retry keeps all of them."""

    return {
        "request_id": f"request_{n:04d}",
        "customer_id": f"customer_{n:04d}",
        "historical_reservation_id": f"history_{n:04d}",
        "certificate_id": f"certificate_{n:04d}",
        "credit_card_id": f"credit_card_{n:04d}",
        "new_booking_id": f"booking_{n:04d}",
    }


def customer(n: int) -> dict[str, str]:
    return {
        "first_name": FIRST_NAMES[(n - 1) % len(FIRST_NAMES)],
        "last_name": LAST_NAMES[(n - 1) // len(FIRST_NAMES) % len(LAST_NAMES)],
        "dob": f"{1950 + n % 40}-{n % 12 + 1:02d}-{n % 28 + 1:02d}",
    }


def companion(n: int) -> dict[str, str]:
    return {
        "first_name": FIRST_NAMES[(n + 6) % len(FIRST_NAMES)],
        "last_name": LAST_NAMES[(n + 3) % len(LAST_NAMES)],
        "dob": f"{1990 + n % 15}-{(n + 5) % 12 + 1:02d}-{(n + 9) % 28 + 1:02d}",
    }


def candidate_flights(db: Any) -> list[str]:
    """ORD->PHL's flights in db.json: HAT139, HAT271 and HAT289."""

    flights = sorted(
        number
        for number, flight in db.flights.items()
        if flight.origin == ORIGIN and flight.destination == DESTINATION
    )
    if TARGET_FLIGHT not in flights:
        raise RuntimeError(f"{TARGET_FLIGHT} is not an {ORIGIN}->{DESTINATION} flight")
    return flights


def add_task8_fixtures(conn: sa.Connection, db: Any) -> None:
    """
    On db.json's tables: the indexes the search uses, booking_audit, the
    224 groups and the 160 request fixtures.
    """

    conn.execute(sa.text(
        "CREATE INDEX flights_origin_destination ON flights (origin, destination)"
    ))
    conn.execute(sa.text(
        "CREATE INDEX flight_dates_date_flight ON flight_dates (date, flight_number)"
    ))
    conn.execute(sa.text(BOOKING_AUDIT_DDL))
    conn.execute(sa.text("CREATE TABLE task8_fixture (version INTEGER NOT NULL)"))
    conn.execute(
        sa.text("INSERT INTO task8_fixture VALUES (:version)"),
        {"version": FIXTURE_VERSION},
    )

    # Every group returns the same candidates as task 8's date; only the
    # target's economy inventory and price are set.
    dates = []
    for group in range(SHARED_GROUPS + PRIVATE_GROUPS):
        for number in candidate_flights(db):
            status = db.flights[number].dates[SOURCE_DATE]
            seats = dict(status.available_seats)
            prices = dict(status.prices)
            if number == TARGET_FLIGHT:
                seats["economy"] = TARGET_SEATS
                prices["economy"] = TARGET_PRICE
            dates.append({
                "flight_number": number,
                "date": group_date(group),
                "status": status.status,
                "available_business": seats["business"],
                "available_economy": seats["economy"],
                "available_basic_economy": seats["basic_economy"],
                "price_business": prices["business"],
                "price_economy": prices["economy"],
                "price_basic_economy": prices["basic_economy"],
            })
    conn.execute(sa.text("""
        INSERT INTO flight_dates (
            flight_number, date, status,
            available_business, available_economy, available_basic_economy,
            price_business, price_economy, price_basic_economy
        ) VALUES (
            :flight_number, :date, :status,
            :available_business, :available_economy, :available_basic_economy,
            :price_business, :price_economy, :price_basic_economy
        )
    """), dates)

    target = db.flights[TARGET_FLIGHT]
    users, methods, reservations, flights, passengers, payments = [], [], [], [], [], []
    for n in range(1, REQUEST_FIXTURES + 1):
        ids = fixture_ids(n)
        person = customer(n)
        users.append({
            "user_id": ids["customer_id"],
            "first_name": person["first_name"],
            "last_name": person["last_name"],
            "address1": f"{n} Market Street",
            "city": "Chicago",
            "country": "USA",
            "state": "IL",
            "zip": f"{60600 + n}",
            "email": f"{ids['customer_id']}@example.com",
            "dob": person["dob"],
            "membership": "regular",
        })
        methods.append({
            "user_id": ids["customer_id"],
            "payment_method_id": ids["certificate_id"],
            "source": "certificate",
            "brand": None,
            "last_four": None,
            "amount": CERTIFICATE_AMOUNT,
        })
        methods.append({
            "user_id": ids["customer_id"],
            "payment_method_id": ids["credit_card_id"],
            "source": "credit_card",
            "brand": "visa",
            "last_four": f"{1000 + n}",
            "amount": None,
        })
        reservations.append({
            "reservation_id": ids["historical_reservation_id"],
            "user_id": ids["customer_id"],
        })
        flights.append({
            "reservation_id": ids["historical_reservation_id"],
            "flight_number": TARGET_FLIGHT,
            "origin": target.origin,
            "destination": target.destination,
            "date": PAST_DATE,
            "price": PAST_PRICE,
        })
        passengers.append({
            "reservation_id": ids["historical_reservation_id"],
            **person,
        })
        payments.append({
            "reservation_id": ids["historical_reservation_id"],
            "payment_id": ids["credit_card_id"],
            "amount": PAST_PRICE,
        })

    conn.execute(sa.text("""
        INSERT INTO users (
            user_id, first_name, last_name, address1, address2, city,
            country, state, zip, email, dob, membership
        ) VALUES (
            :user_id, :first_name, :last_name, :address1, NULL, :city,
            :country, :state, :zip, :email, :dob, :membership
        )
    """), users)
    conn.execute(sa.text("""
        INSERT INTO user_payment_methods (
            user_id, payment_method_id, source, brand, last_four, amount
        ) VALUES (
            :user_id, :payment_method_id, :source, :brand, :last_four, :amount
        )
    """), methods)
    conn.execute(sa.text(f"""
        INSERT INTO reservations (
            reservation_id, user_id, origin, destination, flight_type, cabin,
            created_at, total_baggages, nonfree_baggages, insurance, status
        ) VALUES (
            :reservation_id, :user_id, '{ORIGIN}', '{DESTINATION}', 'one_way', 'economy',
            '{PAST_CREATED_AT}', 0, 0, 'no', NULL
        )
    """), reservations)
    conn.execute(sa.text("""
        INSERT INTO reservation_flights (
            reservation_id, flight_index, flight_number, origin, destination, date, price
        ) VALUES (
            :reservation_id, 0, :flight_number, :origin, :destination, :date, :price
        )
    """), flights)
    conn.execute(sa.text("""
        INSERT INTO reservation_passengers (
            reservation_id, passenger_index, first_name, last_name, dob
        ) VALUES (
            :reservation_id, 0, :first_name, :last_name, :dob
        )
    """), passengers)
    conn.execute(sa.text("""
        INSERT INTO reservation_payments (
            reservation_id, payment_index, payment_id, amount
        ) VALUES (
            :reservation_id, 0, :payment_id, :amount
        )
    """), payments)


def database_exists(conn: sa.Connection, name: str) -> bool:
    return bool(conn.scalar(
        sa.text("SELECT 1 FROM pg_database WHERE datname = :name"),
        {"name": name},
    ))


def template_version() -> int | None:
    """The fixture version of the kept template, or None without one."""

    admin = admin_engine()
    try:
        with admin.connect() as conn:
            if not database_exists(conn, TASK8_TEMPLATE):
                return None
    finally:
        admin.dispose()

    engine = sa.create_engine(database_url(TASK8_TEMPLATE))
    try:
        with engine.connect() as conn:
            return conn.scalar(sa.text("SELECT version FROM task8_fixture"))
    except sa.exc.ProgrammingError:
        return None
    finally:
        engine.dispose()


def build_template(force: bool = False) -> bool:
    """
    Build TASK8_TEMPLATE unless one of FIXTURE_VERSION is kept: db.json
    through the colleague's loader (ODBC) into TASK8_DATABASE, the task 8
    fixtures on top, then a copy as the template. No DBOS or Dory has run on
    it. True when it was built.
    """

    from premise_bench.task7_dory_common import prepare_airline_database, source_db

    if not force and template_version() == FIXTURE_VERSION:
        return False

    admin = admin_engine()
    try:
        with admin.connect() as conn:
            conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{TASK8_TEMPLATE}" WITH (FORCE)'))
            conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{TASK8_DATABASE}" WITH (FORCE)'))

        prepare_airline_database()

        engine = sa.create_engine(database_url(TASK8_DATABASE))
        try:
            with engine.begin() as conn:
                add_task8_fixtures(conn, source_db)
        finally:
            engine.dispose()

        with admin.connect() as conn:
            # The closed ODBC session may not have ended on the server yet.
            conn.execute(
                sa.text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :name AND pid <> pg_backend_pid()"
                ),
                {"name": TASK8_DATABASE},
            )
            conn.execute(sa.text(
                f'CREATE DATABASE "{TASK8_TEMPLATE}" TEMPLATE "{TASK8_DATABASE}"'
            ))
    finally:
        admin.dispose()
    return True


def reset_business_database() -> None:
    """TASK8_DATABASE as the template has it. Run it before DBOS or Dory connects."""

    from premise_bench.task7_dory_common import reset_from_template

    if template_version() != FIXTURE_VERSION:
        raise RuntimeError(f"no template of fixture version {FIXTURE_VERSION}: run build-template")
    odbc_config()
    reset_from_template(TASK8_TEMPLATE)


def table_hashes(database: str) -> dict[str, str]:
    """An md5 of each public table's rows, in a fixed order."""

    engine = sa.create_engine(database_url(database))
    try:
        with engine.connect() as conn:
            tables = conn.scalars(sa.text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' ORDER BY table_name"
            )).all()
            return {
                table: conn.scalar(sa.text(
                    f'SELECT md5(coalesce(string_agg(t::text, \'|\' ORDER BY t::text), \'\')) '
                    f'FROM "{table}" t'
                ))
                for table in tables
            }
    finally:
        engine.dispose()


def schemas(database: str) -> list[str]:
    """The non-system schemas of a database."""

    engine = sa.create_engine(database_url(database))
    try:
        with engine.connect() as conn:
            return conn.scalars(sa.text(
                "SELECT schema_name FROM information_schema.schemata "
                "WHERE schema_name NOT IN ('information_schema', 'pg_catalog', 'pg_toast') "
                "AND schema_name NOT LIKE 'pg_temp%' AND schema_name NOT LIKE 'pg_toast_temp%' "
                "ORDER BY schema_name"
            )).all()
    finally:
        engine.dispose()


# ============================================================
# Request deadline
# ============================================================

DEADLINE_SECONDS = 1200.0

_deadline: contextvars.ContextVar[float | None] = contextvars.ContextVar(
    "task8_deadline", default=None
)


class DeadlineExceeded(Exception):
    """The request's deadline has passed. Not a database error, so DBOS does not retry it."""


@contextlib.contextmanager
def request_deadline(seconds: float = DEADLINE_SECONDS) -> Iterator[None]:
    """The deadline of the request the calling thread runs, seconds from now."""

    token = _deadline.set(time.monotonic() + seconds)
    try:
        yield
    finally:
        _deadline.reset(token)


def time_remaining() -> float | None:
    """Seconds left before the request's deadline, or None without one."""

    deadline = _deadline.get()
    return None if deadline is None else deadline - time.monotonic()


def enforce_deadline(session: Any) -> None:
    """
    At the start of each tool transaction of plain and long-ssi (DBOS's
    reruns included): DeadlineExceeded when no time is left, else every
    later statement of the transaction is cancelled (57014) at the
    deadline. Dory enforces its own deadline (deadline_seconds).
    """

    left = time_remaining()
    if left is None:
        return
    if left <= 0:
        raise DeadlineExceeded(f"request deadline passed {-left:.3f} s ago")
    session.execute(sa.text(
        f"SET LOCAL statement_timeout = {max(1, math.ceil(left * 1000))}"
    ))


# ============================================================
# Database tools
# ============================================================

# tau2's clock (AirlineTools._get_datetime): every new reservation's created_at.
FROZEN_NOW = "2024-05-15T15:00:00"

CABINS = ("business", "economy", "basic_economy")


class BookingRejected(ValueError):
    """
    A business rejection (no seats, a bad payment, a booking ID reused with
    other arguments). It is not retried.
    """


def _tools(session: Any) -> Any:
    from premise_bench.task7_dory_common import SessionAirlineTools, source_db

    return SessionAirlineTools(source_db, session)


def get_user_details(session: Any, user_id: str) -> dict[str, Any]:
    """The colleague's _get_user SQL; reservation IDs come sorted."""

    from premise_bench.task7_dory_common import to_json_value

    user = to_json_value(_tools(session).get_user_details(user_id))
    user["reservations"] = sorted(user["reservations"])
    return user


def get_reservation_details(session: Any, reservation_id: str) -> dict[str, Any]:
    """The colleague's _get_reservation SQL (its lists come by index)."""

    from premise_bench.task7_dory_common import to_json_value

    return to_json_value(_tools(session).get_reservation_details(reservation_id))


def search_direct_flight(
    session: Any,
    origin: str,
    destination: str,
    date: str,
) -> list[dict[str, Any]]:
    """The colleague's search SQL, its flights sorted by number."""

    from premise_bench.task7_dory_common import to_json_value

    flights = to_json_value(
        _tools(session).search_direct_flight(origin, destination, date)
    )
    return sorted(flights, key=lambda flight: flight["flight_number"])


def canonical_arguments(args: dict[str, Any]) -> str:
    return json.dumps(args, sort_keys=True, separators=(",", ":"))


def book_reservation(
    session: Any,
    args: dict[str, Any],
    request_id: str,
    booking_id: str,
) -> dict[str, Any]:
    """
    Task 8's booking with tau2's checks, in SQL, on the session's
    transaction, under the request's predetermined booking ID:

    1. a booking ID already in booking_audit returns that reservation when
       the arguments match (no more seats, no other certificate) and is
       rejected otherwise;
    2. the flight must be available, the payment methods the user's, a
       certificate or gift card must cover its charge, and the payments must
       add up to the total (price x passengers, $30 per passenger for
       insurance, $50 per non-free bag);
    3. inventory is decremented by a conditional update, so it never goes
       below zero;
    4. a certificate is consumed whole, a gift card's balance reduced;
    5. the reservation's rows and a booking_audit row are inserted.

    args are book_reservation's: user_id, origin, destination, flight_type,
    cabin, flights [{flight_number, date}], passengers [{first_name,
    last_name, dob}], payment_methods [{payment_id, amount}],
    total_baggages, nonfree_baggages, insurance. Task 8 books one flight.
    """

    def scalar_row(sql: str, **params: Any) -> Any:
        return session.execute(sa.text(sql), params).mappings().first()

    arguments = canonical_arguments(args)
    recorded = scalar_row(
        "SELECT request_id, arguments FROM booking_audit WHERE booking_id = :booking_id",
        booking_id=booking_id,
    )
    if recorded is not None:
        if recorded["request_id"] != request_id or recorded["arguments"] != arguments:
            raise BookingRejected(f"booking ID {booking_id} was used with other arguments")
        return get_reservation_details(session, booking_id)

    cabin = args["cabin"]
    if cabin not in CABINS:
        raise BookingRejected(f"unknown cabin {cabin!r}")
    if len(args["flights"]) != 1:
        raise BookingRejected("task 8 books exactly one flight")
    passengers = args["passengers"]
    if not passengers:
        raise BookingRejected("no passengers")

    flight = args["flights"][0]
    found = scalar_row(
        f"""
        SELECT f.origin, f.destination, fd.status,
               fd.available_{cabin} AS seats, fd.price_{cabin} AS price
        FROM flights f JOIN flight_dates fd ON f.flight_number = fd.flight_number
        WHERE fd.flight_number = :flight_number AND fd.date = :date
        """,
        flight_number=flight["flight_number"],
        date=flight["date"],
    )
    if found is None:
        raise BookingRejected(f"flight {flight['flight_number']} not found on {flight['date']}")
    if found["status"] != "available":
        raise BookingRejected(f"flight {flight['flight_number']} not available on {flight['date']}")
    if found["seats"] is None or found["seats"] < len(passengers):
        raise BookingRejected(f"not enough seats on flight {flight['flight_number']}")

    total = found["price"] * len(passengers)
    if args["insurance"] == "yes":
        total += 30 * len(passengers)
    total += 50 * args["nonfree_baggages"]

    methods = []
    for payment in args["payment_methods"]:
        method = scalar_row(
            "SELECT source, amount FROM user_payment_methods "
            "WHERE user_id = :user_id AND payment_method_id = :payment_id",
            user_id=args["user_id"],
            payment_id=payment["payment_id"],
        )
        if method is None:
            raise BookingRejected(f"payment method {payment['payment_id']} not found")
        if method["source"] in ("certificate", "gift_card") and method["amount"] < payment["amount"]:
            raise BookingRejected(f"not enough balance in payment method {payment['payment_id']}")
        methods.append((payment, method))
    paid = sum(payment["amount"] for payment in args["payment_methods"])
    if paid != total:
        raise BookingRejected(f"payment amount does not add up: total {total}, paid {paid}")

    seats_after = session.execute(
        sa.text(f"""
            UPDATE flight_dates
            SET available_{cabin} = available_{cabin} - :count
            WHERE flight_number = :flight_number AND date = :date
              AND available_{cabin} >= :count
            RETURNING available_{cabin}
        """),
        {
            "count": len(passengers),
            "flight_number": flight["flight_number"],
            "date": flight["date"],
        },
    ).scalar()
    if seats_after is None:
        raise BookingRejected(f"not enough seats on flight {flight['flight_number']}")

    for payment, method in methods:
        if method["source"] == "certificate":
            session.execute(
                sa.text(
                    "DELETE FROM user_payment_methods "
                    "WHERE user_id = :user_id AND payment_method_id = :payment_id"
                ),
                {"user_id": args["user_id"], "payment_id": payment["payment_id"]},
            )
        elif method["source"] == "gift_card":
            session.execute(
                sa.text(
                    "UPDATE user_payment_methods SET amount = amount - :amount "
                    "WHERE user_id = :user_id AND payment_method_id = :payment_id"
                ),
                {
                    "amount": payment["amount"],
                    "user_id": args["user_id"],
                    "payment_id": payment["payment_id"],
                },
            )

    session.execute(
        sa.text("""
            INSERT INTO reservations (
                reservation_id, user_id, origin, destination, flight_type, cabin,
                created_at, total_baggages, nonfree_baggages, insurance, status
            ) VALUES (
                :reservation_id, :user_id, :origin, :destination, :flight_type, :cabin,
                :created_at, :total_baggages, :nonfree_baggages, :insurance, NULL
            )
        """),
        {
            "reservation_id": booking_id,
            "user_id": args["user_id"],
            "origin": args["origin"],
            "destination": args["destination"],
            "flight_type": args["flight_type"],
            "cabin": cabin,
            "created_at": FROZEN_NOW,
            "total_baggages": args["total_baggages"],
            "nonfree_baggages": args["nonfree_baggages"],
            "insurance": args["insurance"],
        },
    )
    session.execute(
        sa.text("""
            INSERT INTO reservation_flights (
                reservation_id, flight_index, flight_number, origin, destination, date, price
            ) VALUES (
                :reservation_id, 0, :flight_number, :origin, :destination, :date, :price
            )
        """),
        {
            "reservation_id": booking_id,
            "flight_number": flight["flight_number"],
            "origin": found["origin"],
            "destination": found["destination"],
            "date": flight["date"],
            "price": found["price"],
        },
    )
    session.execute(
        sa.text("""
            INSERT INTO reservation_passengers (
                reservation_id, passenger_index, first_name, last_name, dob
            ) VALUES (
                :reservation_id, :passenger_index, :first_name, :last_name, :dob
            )
        """),
        [
            {"reservation_id": booking_id, "passenger_index": i, **person}
            for i, person in enumerate(passengers)
        ],
    )
    session.execute(
        sa.text("""
            INSERT INTO reservation_payments (
                reservation_id, payment_index, payment_id, amount
            ) VALUES (
                :reservation_id, :payment_index, :payment_id, :amount
            )
        """),
        [
            {
                "reservation_id": booking_id,
                "payment_index": i,
                "payment_id": payment["payment_id"],
                "amount": payment["amount"],
            }
            for i, payment in enumerate(args["payment_methods"])
        ],
    )
    session.execute(
        sa.text("""
            INSERT INTO booking_audit (
                request_id, booking_id, flight_number, date, seats_before,
                seats_after, passengers, charge, arguments
            ) VALUES (
                :request_id, :booking_id, :flight_number, :date, :seats_before,
                :seats_after, :passengers, :charge, :arguments
            )
        """),
        {
            "request_id": request_id,
            "booking_id": booking_id,
            "flight_number": flight["flight_number"],
            "date": flight["date"],
            "seats_before": seats_after + len(passengers),
            "seats_after": seats_after,
            "passengers": len(passengers),
            "charge": total,
            "arguments": arguments,
        },
    )
    return get_reservation_details(session, booking_id)


# ============================================================
# Manifest
# ============================================================

def zipf_shares(theta: float, groups: int = SHARED_GROUPS) -> list[float]:
    """The share of each shared group under Zipf(theta), group 0 first."""

    weights = [1.0 / (rank ** theta) for rank in range(1, groups + 1)]
    total = sum(weights)
    return [weight / total for weight in weights]


def hotspot_share(h: float, groups: int = SHARED_GROUPS) -> float:
    """Group 0's share under hotspot:h."""

    return h + (1.0 - h) / groups


def parse_policy(policy: str) -> tuple[str, float | None]:
    """'private', 'hotspot:<h>' or 'zipf:<theta>'."""

    kind, _, value = policy.partition(":")
    if kind == "private" and not value:
        return kind, None
    if kind == "hotspot" and value and 0.0 <= float(value) <= 1.0:
        return kind, float(value)
    if kind == "zipf" and value and float(value) >= 0.0:
        return kind, float(value)
    raise ValueError(f"policy {policy!r}: expected private, hotspot:<h> or zipf:<theta>")


def request_text(date: str, person: dict[str, str]) -> str:
    """The customer's request, task 8's instructions on this request's date."""

    day = dt.date.fromisoformat(date)
    past = dt.date.fromisoformat(PAST_DATE)
    return (
        f"Book a one-way flight from {ORIGIN} to {DESTINATION} on "
        f"{day:%B} {day.day}, {day.year}: the exact same flight as my "
        f"{past:%B} {past.day} flight, no other flight. Economy. "
        f"Add {person['first_name']} {person['last_name']}, DOB {person['dob']}. "
        "No bags, no insurance. Pay with exactly one certificate. "
        f"Up to ${BUDGET} in total; if it's more, book only me."
    )


def make_manifest(
    workers: int,
    policy: str,
    seed: int,
    requests_per_worker: int = 4,
) -> dict[str, Any]:
    """
    The requests of one run: worker w's task t is request fixture
    w * requests_per_worker + t + 1, and its group comes from the policy
    and the seed. Every method of a comparison runs the same manifest.
    """

    kind, value = parse_policy(policy)
    count = workers * requests_per_worker
    if not 1 <= count <= REQUEST_FIXTURES:
        raise ValueError(f"{count} requests; the fixtures hold {REQUEST_FIXTURES}")

    rng = random.Random(f"task8:{policy}:{seed}")
    weights = zipf_shares(value) if kind == "zipf" else None
    requests = []
    for worker in range(workers):
        for task in range(requests_per_worker):
            n = worker * requests_per_worker + task + 1
            if kind == "private":
                group = private_group(n)
            elif kind == "hotspot":
                group = 0 if rng.random() < value else rng.randrange(SHARED_GROUPS)
            else:
                group = rng.choices(range(SHARED_GROUPS), weights=weights)[0]
            date = group_date(group)
            person = companion(n)
            requests.append({
                **fixture_ids(n),
                "worker_id": worker,
                "task_number": task,
                "target_group": group,
                "origin": ORIGIN,
                "destination": DESTINATION,
                "date": date,
                "companion": person,
                "budget": BUDGET,
                "request_text": request_text(date, person),
            })

    body = {
        "policy": policy,
        "seed": seed,
        "workers": workers,
        "requests_per_worker": requests_per_worker,
        "fixture_version": FIXTURE_VERSION,
        "requests": requests,
    }
    digest = hashlib.sha256(
        json.dumps(body, sort_keys=True).encode()
    ).hexdigest()
    return {**body, "sha256": digest}


# ============================================================
# Command line
# ============================================================

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    commands = parser.add_subparsers(dest="command", required=True)

    env_parser = commands.add_parser("check-env", help="check the environment")
    env_parser.add_argument(
        "--write",
        type=Path,
        help="write the checks and the server settings to this JSON file",
    )

    template_parser = commands.add_parser("build-template", help="build the fixture template")
    template_parser.add_argument(
        "--force",
        action="store_true",
        help="rebuild even when a template of this fixture version is kept",
    )

    manifest_parser = commands.add_parser("manifest", help="write one run's manifest")
    manifest_parser.add_argument("--workers", type=int, required=True)
    manifest_parser.add_argument("--requests-per-worker", type=int, default=4)
    manifest_parser.add_argument("--policy", required=True)
    manifest_parser.add_argument("--seed", type=int, required=True)
    manifest_parser.add_argument("--write", type=Path, required=True)

    args = parser.parse_args()
    if args.command == "check-env":
        passed, report = check_env()
        for c in report["checks"]:
            print(f"{'PASS' if c['passed'] else 'FAIL'}  {c['check']}: {c['detail']}")
        if args.write is not None:
            args.write.write_text(json.dumps(report, indent=2, default=str))
        sys.exit(0 if passed else 1)
    elif args.command == "build-template":
        built = build_template(force=args.force)
        print(f"{TASK8_TEMPLATE}: {'built' if built else 'kept'} (fixture version {FIXTURE_VERSION})")
    elif args.command == "manifest":
        manifest = make_manifest(
            args.workers, args.policy, args.seed, args.requests_per_worker
        )
        args.write.write_text(json.dumps(manifest, indent=2))
        print(f"{len(manifest['requests'])} requests, sha256 {manifest['sha256']}")


if __name__ == "__main__":
    main()
