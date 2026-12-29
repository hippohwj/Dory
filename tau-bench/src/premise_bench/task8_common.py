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
  and allow enough connections for MAX_WORKERS (48) workers.
- The fixtures: db.json loaded by the colleague's loader, then 224
  flight/date groups (ORD->PHL's three flights cloned onto new dates; 64
  shared, 160 private) and 160 request fixtures (customer, past
  reservation on HAT271, $500 certificate), then the physical design
  (PHYSICAL_DESIGN: indexes and row layout chosen so that SSI's predicate
  locks do not make unrelated requests conflict), saved as a template
  database before any DBOS or Dory launch, so it holds no execution
  records.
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
- The workflow: task8_body, the same eight steps for every method (four
  tool calls, four reasoning calls), and the reasoning call
  (reasoning_call): it answers from its inputs alone, the accumulated
  history, and takes at least REASONING_SECONDS (TASK8_REASONING_SECONDS);
  facts_view is dory-facts' projection of the search. REASONING_CALLS
  (TASK8_REASONING_CALLS, 4 by default) set to 3 gives the three-call
  variant, without the final_response call.
- The model behind the reasoning calls (LLM, from TASK8_LLM and the other
  TASK8_LLM_* variables): scripted (the default, every result so far:
  sleep d, then the scripted answer, in the process), fake (the prompts
  below over the OpenAI chat completions API to dory.FakeLLMServer in the
  method process, which answers each with the scripted answer) or real
  (the same prompts to any OpenAI-compatible model). task8_body checks
  every answer but final_response's against the scripted one (agrees): a
  model that answers otherwise ends the request as agent_error, before it
  books anything. model-check runs requests through the configured model
  without DBOS, every booking rolled back.
- The checks: business_check (the bookings are valid) and
  consistency_check (each booking was made on the inventory its search
  saw).
- Runs: a fresh DBOS system database per run, and run_workers, the
  worker harness every method uses (a start barrier, each worker's
  requests in sequence, the request deadline, one record per request).
  INJECTIONS is a test seam: a hook for after_search or booking_snapshot
  runs there, and nothing does in a measured run.
- b_oltp (task8_b_oltp on the b_oltp framework): a method's --b-oltp
  SPEC runs short OLTP transactions on the agents' HAT271 rows beside the
  workers (run_workers' b_oltp); the records then carry search_price,
  business_check counts the seats seat_hold holds, and the output adds
  b_oltp's summary and b_oltp_check. Without it nothing of b_oltp runs.

The business database is TASK8_DATABASE (tau2_task8); its template is
<TASK8_DATABASE>_template. From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m premise_bench.task8_common check-env [--write FILE]
    ... python -m premise_bench.task8_common build-template [--force]
    ... python -m premise_bench.task8_common manifest --workers 40 \\
        --policy hotspot:0.9 --seed 0 --write manifest.json
    TASK8_LLM=real TASK8_LLM_MODEL=... TASK8_LLM_BASE_URL=... TASK8_LLM_API_KEY=... \\
        ... python -m premise_bench.task8_common model-check --requests 4

The model's settings (read when this module is imported; LLMSettings):

    TASK8_LLM               scripted (default), fake or real
    TASK8_LLM_MODEL         the model's name (real: required; fake: task8-fake)
    TASK8_LLM_BASE_URL      real: the API's base URL (unset: the openai client's default)
    TASK8_LLM_API_KEY       real: the API key (unset: OPENAI_API_KEY)
    TASK8_LLM_TEMPERATURE   0 by default; none leaves it out of the request
    TASK8_LLM_JSON_MODE     1 by default: response_format json_object; 0 leaves it out
    TASK8_LLM_EXTRA_BODY    a JSON object merged into each request (max_tokens, ...)
    TASK8_LLM_TIMEOUT       seconds per HTTP request, 120 by default
    TASK8_LLM_MAX_RETRIES   retries after a connection error, 429 or 5xx, 3 by default

A run records them (llm_record) without the base URL and the key.
"""

from __future__ import annotations

import argparse
import contextlib
import contextvars
import dataclasses
import datetime as dt
import functools
import gzip
import hashlib
import importlib
import importlib.metadata
import json
import math
import os
import random
import re
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Iterator

import sqlalchemy as sa


# ============================================================
# Configuration
# ============================================================

# TASK8_MSSQL_TABLES=memory, on SQL Server only, keeps the tables in memory,
# where SQL Server runs transactions under its optimistic protocol instead of
# locks (task8_mssql.py). That is a database of its own, so the disk-based one
# and its template stay as they are.
MSSQL_MEMORY = os.environ.get("TASK8_MSSQL_TABLES", "disk") == "memory"
# TASK8_MSSQL_UPDATE_LOCKS=1, on SQL Server's disk-based tables, has the seat
# rows read under update locks (task8_mssql.py); a database of its own too.
MSSQL_UPDATE_LOCKS = os.environ.get("TASK8_MSSQL_UPDATE_LOCKS", "0") == "1"

TASK8_DATABASE = os.environ.get(
    "TASK8_DATABASE",
    "tau2_task8_occ" if MSSQL_MEMORY else "tau2_task8_ulock" if MSSQL_UPDATE_LOCKS else "tau2_task8",
)
TASK8_TEMPLATE = f"{TASK8_DATABASE}_template"

# The database server. Unset: PostgreSQL, the server connect_db() uses
# (TAU2_POSTGRES_*), as ever. A SQL Server URL (mssql+pyodbc://...) runs
# task 8 on that SQL Server instead: the databases have the same names
# there, and task8_mssql.py holds what differs, which the functions below
# branch to on MSSQL.
SERVER_URL = os.environ.get("TASK8_DATABASE_URL") or None
MSSQL = SERVER_URL is not None and SERVER_URL.startswith("mssql")
if SERVER_URL is not None and not MSSQL:
    raise RuntimeError(
        "TASK8_DATABASE_URL names a server that is not a SQL Server; "
        "PostgreSQL is configured through TAU2_POSTGRES_*"
    )
if os.environ.get("TASK8_MSSQL_TABLES", "disk") not in ("disk", "memory") or (MSSQL_MEMORY and not MSSQL):
    raise RuntimeError(
        "TASK8_MSSQL_TABLES is disk or memory, and memory only with a SQL Server in TASK8_DATABASE_URL"
    )
if os.environ.get("TASK8_MSSQL_UPDATE_LOCKS", "0") not in ("0", "1") or (
    MSSQL_UPDATE_LOCKS and (not MSSQL or MSSQL_MEMORY)
):
    raise RuntimeError(
        "TASK8_MSSQL_UPDATE_LOCKS is 0 or 1, and 1 only with a SQL Server's disk-based tables"
    )

# connect_db() and the colleague's loader read their database from this
# variable when premise_bench.odbc_db_connect is first imported, which
# this module does only inside functions.
os.environ["TAU2_POSTGRES_DATABASE"] = TASK8_DATABASE

# Raised when the fixtures change, so that build_template() rebuilds a kept
# template. 2: PHYSICAL_DESIGN (version 1 had only the two search indexes).
# 3: PHYSICAL_DESIGN's hash index on booking_audit.booking_id. 4: a hash index
# on reservations.reservation_id, and HASH_BUCKETS buckets in every hash index
# (version 3 had 64). 5: hash indexes on reservation_flights,
# reservation_passengers and reservation_payments by reservation_id.
FIXTURE_VERSION = 5

# The largest number of concurrent workers the design runs. TASK8_MAX_WORKERS
# raises it (Section 7's arrival rates above 128 a minute, which keep more
# requests in flight); the pools and the connections needed follow it.
MAX_WORKERS = int(os.environ.get("TASK8_MAX_WORKERS", "48"))

# Each pool a run opens (Dory's or the datasource's business pool, and
# DBOS's system database pool) gets a connection per worker plus this many.
POOL_MARGIN = 5

# Connections for psql, the audit and the template reset.
ADMIN_CONNECTIONS = 10

# Every pool of every run: a connection per worker at the largest run plus
# the margin, so no request waits for a pooled connection.
POOL_SIZE = MAX_WORKERS + POOL_MARGIN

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
# The request fixtures. TASK8_REQUEST_FIXTURES gives more (Section 7's arrival
# rates above 128 a minute), in a database and template of their own
# (TASK8_DATABASE), so the standard template is never rebuilt with them.
REQUEST_FIXTURES = int(os.environ.get("TASK8_REQUEST_FIXTURES", "160"))
if REQUEST_FIXTURES != 160 and TASK8_DATABASE in ("tau2_task8", "tau2_task8_occ", "tau2_task8_ulock"):
    raise RuntimeError("TASK8_REQUEST_FIXTURES other than 160 needs a TASK8_DATABASE of its own")
# Enough economy seats on a date for every fixture to book two (400 with the
# standard 160), so the hot date never runs out.
TARGET_SEATS = max(400, 2 * REQUEST_FIXTURES + 80)
TARGET_PRICE = 174
CERTIFICATE_AMOUNT = 500.0
BUDGET = 500
PAST_CREATED_AT = "2024-05-01T10:00:00"

SHARED_GROUPS = 64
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

# The physical design, applied after the rows are in: every business
# transaction is SERIALIZABLE (SSI), whose predicate locks cover a whole
# table after a sequential scan and a whole page in a btree index or after
# more than max_pred_locks_per_page (2) row locks on one heap page. With
# db.json's schema alone, unrelated requests conflicted through three such
# locks (seen in long-ssi at 40 workers: 98% of its 40001s retried to the
# same results). Tables, columns, constraints and rows stay as they are.
# Every hash index gets at least HASH_BUCKETS buckets. A booking's insert
# into a bucket page conflicts with every transaction holding a read lock
# on that page, and in long-ssi about twice the workers hold such locks at
# once (a committed transaction's locks stay while the transactions that
# overlapped it run). Among 80 holders, another one reads a given bucket
# about 7% of the time with 1024 buckets, and 70% with 64.
HASH_BUCKETS = 1024
# Entries per bucket before a hash index splits one, at fillfactor 10.
HASH_BUCKET_ENTRIES = 40
PHYSICAL_DESIGN = (
    # get_user_details looks reservations up by user_id (equality; its
    # ORDER BY sorts a few rows). Unindexed, that is a sequential scan, a
    # lock on the whole table, and every booking inserts into it. A hash
    # index locks one bucket page, where a btree would put the 160
    # adjacent customer IDs on two leaf pages.
    "CREATE INDEX reservations_user_id ON reservations USING hash (user_id) "
    "WITH (fillfactor = 10)",
    # A booking inserts its reservation, then its flights, passengers and
    # payments, whose foreign keys look the new reservation ID up in
    # reservations (a read that takes predicate locks too). Through the
    # primary key that is the leaf page all 160 booking IDs go to, which
    # every booking inserts into; a hash index takes the lookup instead
    # (the planner prefers it, analyzed or not).
    "CREATE INDEX reservations_reservation_id_hash ON reservations "
    "USING hash (reservation_id) WITH (fillfactor = 10)",
    # Every booking updates a flight_dates row. Free space on each page
    # keeps the update HOT, so it adds no index entries for readers' index
    # page locks to conflict with.
    "ALTER TABLE flight_dates SET (fillfactor = 30)",
    # Ordered by (flight_number, date), a date's three flights sit on three
    # pages, so a search locks three rows; inserted together they shared a
    # page with the rows of about 28 other dates, and the third row lock
    # became a lock on that page.
    "CLUSTER flight_dates USING flight_dates_pkey",
    # Every booking looks its booking ID up in booking_audit (the
    # idempotency check), then inserts it. The table starts empty, and its
    # unique btree on booking_id is one leaf page, so every booking's
    # insert conflicted with every other's lookup. A hash index takes the
    # lookup instead (a bucket page each), and the btree, which nobody then
    # reads, holds no predicate locks. The heap must keep its pages
    # (vacuum_truncate) through VACUUM_AFTER_FIXTURES: with none, the
    # lookup would plan a sequential scan, a lock on the whole table.
    # Analyzed, the planner prefers the btree, so autovacuum, whose ANALYZE
    # ran during runs, is off for this table.
    "ALTER TABLE booking_audit SET (autovacuum_enabled = false, vacuum_truncate = false)",
    "CREATE INDEX booking_audit_booking_id_hash ON booking_audit USING hash (booking_id) "
    "WITH (fillfactor = 10)",
    # get_reservation_details reads a reservation's flights, passengers and
    # payments by reservation_id. Through each table's btree primary key
    # (reservation_id, index) that is the leaf page the 160 history_* IDs
    # share with the new booking_* IDs, and every booking inserts into it:
    # at d = 5 s and 48 workers up to 83 long-ssi transactions held a read
    # lock on that one page, and on private inventory 232 attempts failed
    # with nothing they read changed (fixture version 4). A hash index each
    # takes the lookup (a bucket page), and the primary keys, read by
    # nobody, hold no predicate locks. The planner prefers the hash indexes
    # only with statistics (unanalyzed, it guesses about 20 rows per
    # reservation and takes the btree), so VACUUM_AFTER_FIXTURES analyzes
    # these three tables; a run's database copies the template's statistics.
    "CREATE INDEX reservation_flights_reservation_id_hash ON reservation_flights "
    "USING hash (reservation_id) WITH (fillfactor = 10)",
    "CREATE INDEX reservation_passengers_reservation_id_hash ON reservation_passengers "
    "USING hash (reservation_id) WITH (fillfactor = 10)",
    "CREATE INDEX reservation_payments_reservation_id_hash ON reservation_payments "
    "USING hash (reservation_id) WITH (fillfactor = 10)",
    # CREATE INDEX sizes a hash index for the rows the table holds (64
    # buckets for reservations, 2 for the empty booking_audit). Rows
    # inserted and rolled back split each into HASH_BUCKETS or more; the
    # buckets stay, and VACUUM_AFTER_FIXTURES removes the rows. The
    # reservations rows take existing user IDs (a foreign key); the rows of
    # its three child tables belong to those reservations, and a flight row
    # names an existing flight (foreign keys too).
    "SAVEPOINT presize_hash_indexes",
    "INSERT INTO reservations (reservation_id, user_id, origin, destination, "
    "flight_type, cabin, created_at, total_baggages, nonfree_baggages, insurance) "
    "SELECT 'presize_' || i, users.ids[1 + i % cardinality(users.ids)], "
    "'', '', '', '', '', 0, 0, '' "
    "FROM (SELECT array_agg(user_id ORDER BY user_id) AS ids FROM users) AS users, "
    f"generate_series(1, {HASH_BUCKETS * HASH_BUCKET_ENTRIES}) AS i",
    "INSERT INTO booking_audit (request_id, booking_id, flight_number, date, "
    "seats_before, seats_after, passengers, charge, arguments) "
    "SELECT 'presize_' || i, 'presize_' || i, '', '', 0, 0, 0, 0, '' "
    f"FROM generate_series(1, {HASH_BUCKETS * HASH_BUCKET_ENTRIES}) AS i",
    "INSERT INTO reservation_flights (reservation_id, flight_index, flight_number, "
    "origin, destination, date, price) "
    "SELECT 'presize_' || i, 0, (SELECT min(flight_number) FROM flights), '', '', '', 0 "
    f"FROM generate_series(1, {HASH_BUCKETS * HASH_BUCKET_ENTRIES}) AS i",
    "INSERT INTO reservation_passengers (reservation_id, passenger_index, first_name, "
    "last_name, dob) "
    "SELECT 'presize_' || i, 0, '', '', '' "
    f"FROM generate_series(1, {HASH_BUCKETS * HASH_BUCKET_ENTRIES}) AS i",
    "INSERT INTO reservation_payments (reservation_id, payment_index, payment_id, amount) "
    "SELECT 'presize_' || i, 0, '', 0 "
    f"FROM generate_series(1, {HASH_BUCKETS * HASH_BUCKET_ENTRIES}) AS i",
    "ROLLBACK TO SAVEPOINT presize_hash_indexes",
)
# Run in autocommit after the fixtures commit (VACUUM cannot run in a
# transaction).
VACUUM_AFTER_FIXTURES = (
    "VACUUM reservations", "VACUUM booking_audit", "VACUUM ANALYZE reservation_flights",
    "VACUUM ANALYZE reservation_passengers", "VACUUM ANALYZE reservation_payments",
)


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
    """A database on the server connect_db() uses, through psycopg; on SQL Server, on that server."""

    if MSSQL:
        from premise_bench import task8_mssql

        return task8_mssql.database_url(database)
    from premise_bench.task7_dory_common import server_url

    return server_url(database)


def admin_engine() -> sa.Engine:
    if MSSQL:
        from premise_bench import task8_mssql

        return task8_mssql.admin_engine()
    return sa.create_engine(
        database_url(odbc_config()["maintenance_database"]),
        isolation_level="AUTOCOMMIT",
    )


_ANY = re.compile(r"= ANY\(:(\w+)\)")


def list_sql(sql: str) -> sa.TextClause:
    """
    sa.text(sql) for a statement that compares with a list parameter,
    `column = ANY(:name)`. SQL Server has no arrays: there the same
    statement with `column IN (...)`.
    """

    if not MSSQL:
        return sa.text(sql)
    return sa.text(_ANY.sub(r"IN :\1", sql)).bindparams(
        *(sa.bindparam(name, expanding=True) for name in _ANY.findall(sql))
    )


# ============================================================
# Environment check
# ============================================================

def check_env() -> tuple[bool, dict[str, Any]]:
    """
    Each check as (name, passed, detail), and the server settings when
    the server could be reached.
    """

    if MSSQL:
        from premise_bench import task8_mssql

        return task8_mssql.check_env(MAX_WORKERS, required_connections())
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
        check(f"max_connections covers {MAX_WORKERS} workers", connections)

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
    224 groups and the 160 request fixtures, then PHYSICAL_DESIGN.
    """

    conn.execute(sa.text(
        "CREATE INDEX flights_origin_destination ON flights (origin, destination)"
    ))
    conn.execute(sa.text(
        "CREATE INDEX flight_dates_date_flight ON flight_dates (date, flight_number)"
    ))
    booking_audit, physical_design = BOOKING_AUDIT_DDL, PHYSICAL_DESIGN
    if MSSQL:
        from premise_bench import task8_mssql

        booking_audit, physical_design = task8_mssql.BOOKING_AUDIT_DDL, task8_mssql.PHYSICAL_DESIGN
    conn.execute(sa.text(booking_audit))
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

    for statement in physical_design:
        conn.execute(sa.text(statement))


def database_exists(conn: sa.Connection, name: str) -> bool:
    return bool(conn.scalar(
        sa.text("SELECT 1 FROM pg_database WHERE datname = :name"),
        {"name": name},
    ))


def template_version() -> int | None:
    """The fixture version of the kept template, or None without one."""

    if MSSQL:
        from premise_bench import task8_mssql

        return task8_mssql.template_version(TASK8_TEMPLATE)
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

    if MSSQL:
        from premise_bench import task8_mssql

        # There the template is a backup of the built database (task8_mssql.py).
        return task8_mssql.build_template(
            TASK8_DATABASE, TASK8_TEMPLATE, FIXTURE_VERSION, add_task8_fixtures, force
        )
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
            with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                for statement in VACUUM_AFTER_FIXTURES:
                    conn.execute(sa.text(statement))
        finally:
            engine.dispose()

        with admin.connect() as conn:
            # The closed ODBC session may not have ended on the server yet.
            # Client sessions only: autovacuum workers may not be terminated
            # by this role, and CREATE DATABASE stops them itself.
            conn.execute(
                sa.text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :name AND pid <> pg_backend_pid() "
                    "AND backend_type = 'client backend'"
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

    if MSSQL:
        from premise_bench import task8_mssql

        task8_mssql.reset_business_database(TASK8_DATABASE, TASK8_TEMPLATE, FIXTURE_VERSION)
        return
    from premise_bench.task7_dory_common import reset_from_template

    if template_version() != FIXTURE_VERSION:
        raise RuntimeError(f"no template of fixture version {FIXTURE_VERSION}: run build-template")
    odbc_config()
    reset_from_template(TASK8_TEMPLATE)


def initial_seats(manifest: dict[str, Any]) -> int:
    """The economy seats each requested HAT271 date starts with in a run of this manifest."""

    return manifest.get("seats", TARGET_SEATS)

_lakebase_history = None
def prepare_business_database(manifest: dict[str, Any]) -> None:
    """
    reset_business_database, then the manifest's starting inventory: a
    manifest with seats (the capacity test) starts every requested HAT271
    date with that many economy seats instead of TARGET_SEATS.
    """

    global _lakebase_history

    reset_business_database()

    lakebase = os.getenv("TASK8_LAKEBASE") == "1"

    if not lakebase and "seats" not in manifest:
        return

    engine = sa.create_engine(database_url(TASK8_DATABASE))

    try:
        with engine.begin() as conn:

            if lakebase:
                ids = [
                    r["historical_reservation_id"]
                    for r in manifest["requests"]
                ]
                _lakebase_history = _history_rows(conn, ids)

            if "seats" not in manifest:
                return
            conn.execute(
                list_sql(
                    "UPDATE flight_dates SET available_economy = :seats "
                    "WHERE flight_number = :flight AND date = ANY(:dates)"
                ),
                {
                    "seats": manifest["seats"],
                    "flight": TARGET_FLIGHT,
                    "dates": sorted({r["date"] for r in manifest["requests"]}),
                },
            )
    finally:
        engine.dispose()


def table_hashes(database: str) -> dict[str, str]:
    """An md5 of each public table's rows, in a fixed order."""

    if MSSQL:
        from premise_bench import task8_mssql

        return task8_mssql.table_hashes(database)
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

    if MSSQL:
        from premise_bench import task8_mssql

        return task8_mssql.schemas(database)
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
    if MSSQL:
        from premise_bench import task8_mssql

        if left is not None and left <= 0:
            raise DeadlineExceeded(f"request deadline passed {-left:.3f} s ago")
        # The driver's query timeout, which stays on the pooled connection:
        # set for every transaction, also to none.
        task8_mssql.set_statement_timeout(session, left)
        return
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
    flight_number: str | None = None,
) -> list[dict[str, Any]]:
    """
    The colleague's search SQL, its flights sorted by number. With a
    flight number the same query has one condition more and returns only
    that flight, so that it reads only that flight's rows.
    """

    from premise_bench.task7_dory_common import to_json_value

    tools = _tools(session)
    if flight_number is not None:
        tools.conn = _OneFlight(tools.conn, flight_number)
    flights = to_json_value(tools.search_direct_flight(origin, destination, date))
    return sorted(flights, key=lambda flight: flight["flight_number"])


class _OneFlight:
    """The tools' connection, its search query asking for one flight only
    (the colleague's query ends with its conditions)."""

    def __init__(self, conn: Any, flight_number: str) -> None:
        self._conn = conn
        self._flight_number = flight_number

    def cursor(self, dictionary: bool = False) -> Any:
        cursor = self._conn.cursor(dictionary=dictionary)
        execute = cursor.execute
        flight_number = self._flight_number

        def one_flight(query: str, params: Any = ()) -> None:
            if "FROM flights AS f" not in query:
                raise AssertionError("_OneFlight serves the search query only")
            execute(query + " AND f.flight_number = %s", (*params, flight_number))

        cursor.execute = one_flight
        return cursor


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
    inject("booking_snapshot", session=session)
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
        # SQL Server returns the new value with OUTPUT, before WHERE.
        sa.text(f"""
            UPDATE flight_dates
            SET available_{cabin} = available_{cabin} - :count
            OUTPUT inserted.available_{cabin}
            WHERE flight_number = :flight_number AND date = :date
              AND available_{cabin} >= :count
        """) if MSSQL else sa.text(f"""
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
    trace(
        "seats",
        flight=flight["flight_number"],
        date=flight["date"],
        before=seats_after + len(passengers),
        after=seats_after,
    )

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


def digest(value: Any) -> str:
    """A short digest of a JSON value, to tell whether two executions returned the same."""

    return hashlib.sha256(
        json.dumps(value, sort_keys=True, default=str).encode()
    ).hexdigest()[:16]


def _traced(name: str, tool: Callable[..., Any]) -> Callable[..., Any]:
    """
    The tool, leaving one trace event per execution: when it started, the
    time inside its statements (lock waits included, the commit not), and
    a digest of what it returned or the error it raised.
    """

    @functools.wraps(tool)
    def call(*args: Any, **kwargs: Any) -> Any:
        token = _current_tool.set(name)
        started = time.monotonic()
        try:
            result = tool(*args, **kwargs)
        except BaseException as e:
            trace(
                "tool", name=name, start=_since_release(started),
                seconds=round(time.monotonic() - started, 6),
                error=sqlstate(e) or type(e).__name__,
            )
            raise
        finally:
            _current_tool.reset(token)
        trace(
            "tool", name=name, start=_since_release(started),
            seconds=round(time.monotonic() - started, 6), digest=digest(result),
        )
        return result

    return call


TOOLS: dict[str, Callable[..., Any]] = {
    name: _traced(name, tool)
    for name, tool in {
        "get_user_details": get_user_details,
        "get_reservation_details": get_reservation_details,
        "search_direct_flight": search_direct_flight,
        "book_reservation": book_reservation,
    }.items()
}


# ============================================================
# Reasoning
# ============================================================

# d: how long each reasoning call takes.
REASONING_SECONDS = float(os.environ.get("TASK8_REASONING_SECONDS", "1"))

STAGES = ("pick_history", "search_params", "confirm_booking", "final_response")

# How many reasoning calls a request makes: 4, task 8 as designed, or 3, the
# three-call variant (TASK8_REASONING_CALLS=3), which has no final_response
# call: the request ends after the booking and its reply is written by code
# from the history, the text final_response would give.
REASONING_CALLS = int(os.environ.get("TASK8_REASONING_CALLS", "4"))
CALL_COUNTS = (3, 4)
if REASONING_CALLS not in CALL_COUNTS:
    raise ValueError(f"TASK8_REASONING_CALLS={REASONING_CALLS}; task 8 makes 3 or 4 reasoning calls")

# What answers the reasoning calls: the scripted answer in the process, the
# fake model server (dory.FakeLLMServer) or a real model, both over the
# OpenAI chat completions API with the prompts below.
LLM_BACKENDS = ("scripted", "fake", "real")
FAKE_MODEL = "task8-fake"


@dataclasses.dataclass(frozen=True)
class LLMSettings:
    """The model behind the reasoning calls; llm_settings() reads it from TASK8_LLM_*."""

    backend: str = "scripted"
    model: str | None = None
    base_url: str | None = None
    api_key: str | None = dataclasses.field(default=None, repr=False)
    temperature: float | None = 0.0
    json_mode: bool = True
    extra_body: str = "{}"  # a JSON object, as text so that the settings stay hashable
    timeout: float = 120.0
    max_retries: int = 3


def llm_settings(environ: Any = os.environ) -> LLMSettings:
    """The TASK8_LLM_* variables as LLMSettings; ValueError on a bad one."""

    def number(name: str, default: str) -> float | None:
        text = environ.get(name, default).strip()
        return None if text.lower() in ("", "none") else float(text)

    backend = environ.get("TASK8_LLM", "scripted")
    if backend not in LLM_BACKENDS:
        raise ValueError(f"TASK8_LLM={backend!r}; expected one of {', '.join(LLM_BACKENDS)}")
    model = environ.get("TASK8_LLM_MODEL") or None
    if backend == "real" and model is None:
        raise ValueError("TASK8_LLM=real needs TASK8_LLM_MODEL")
    extra = json.loads(environ.get("TASK8_LLM_EXTRA_BODY") or "{}")
    if not isinstance(extra, dict):
        raise ValueError("TASK8_LLM_EXTRA_BODY must be a JSON object")
    flag = environ.get("TASK8_LLM_JSON_MODE", "1").strip().lower()
    if flag not in ("0", "1", "false", "true", "no", "yes"):
        raise ValueError(f"TASK8_LLM_JSON_MODE={flag!r}; expected 1 or 0")
    timeout = number("TASK8_LLM_TIMEOUT", "120")
    retries = int(environ.get("TASK8_LLM_MAX_RETRIES", "3"))
    if timeout is None or timeout <= 0 or retries < 0:
        raise ValueError("TASK8_LLM_TIMEOUT must be positive and TASK8_LLM_MAX_RETRIES at least 0")
    return LLMSettings(
        backend=backend,
        model=model if backend == "real" else (model or FAKE_MODEL) if backend == "fake" else None,
        base_url=(environ.get("TASK8_LLM_BASE_URL") or None) if backend == "real" else None,
        api_key=(environ.get("TASK8_LLM_API_KEY") or environ.get("OPENAI_API_KEY") or None)
        if backend == "real" else None,
        temperature=number("TASK8_LLM_TEMPERATURE", "0"),
        json_mode=flag in ("1", "true", "yes"),
        extra_body=json.dumps(extra, sort_keys=True),
        timeout=timeout,
        max_retries=retries,
    )


LLM = llm_settings()

_current_request: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "task8_request", default=None
)
_current_tool: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "task8_tool", default=None
)
_executions: Counter[tuple[str, str]] = Counter()
_executions_lock = threading.Lock()

# Each request's trace: what its execution did, in order (see trace()).
_trace: dict[str, list[dict[str, Any]]] = {}
# When run_workers released its workers; trace times count from it.
_release: list[float | None] = [None]


def _since_release(moment: float | None = None) -> float | None:
    origin = _release[0]
    if origin is None:
        return None
    return round((time.monotonic() if moment is None else moment) - origin, 6)


def trace(kind: str, **fields: Any) -> None:
    """
    One event of the calling thread's request, with its time since the
    release. Kinds: tool (each tool execution), seats (the booking's seats
    before and after), reason (each reasoning execution), attempt (each
    long-ssi attempt), db_error (every database error with a SQLSTATE, at a
    statement or at COMMIT), pool_wait (a checkout from an exhausted pool).
    """

    request_id = _current_request.get()
    if request_id is None:
        return
    event = {"kind": kind, "t": _since_release(), **fields}
    with _executions_lock:
        _trace.setdefault(request_id, []).append(event)


def request_trace(request_id: str) -> list[dict[str, Any]]:
    with _executions_lock:
        return list(_trace.get(request_id, []))


@contextlib.contextmanager
def request_context(request_id: str) -> Iterator[None]:
    """The request whose reasoning executions the calling thread counts."""

    token = _current_request.set(request_id)
    try:
        yield
    finally:
        _current_request.reset(token)


def count_execution(stage: str) -> None:
    request_id = _current_request.get()
    if request_id is not None:
        with _executions_lock:
            _executions[(request_id, stage)] += 1


_tool_attempts: Counter[tuple[str, str]] = Counter()


def count_tool_attempt(tool: str) -> None:
    """One more transaction attempt of a tool call (DBOS's reruns included)."""

    request_id = _current_request.get()
    if request_id is not None:
        with _executions_lock:
            _tool_attempts[(request_id, tool)] += 1
    if tool not in TOOLS:  # long-ssi's whole attempts; the tools trace themselves
        trace(tool)


def tool_attempts(request_id: str) -> dict[str, int]:
    """Each tool's transaction attempts, and any other count a method keeps (long-ssi's whole attempts)."""

    with _executions_lock:
        counted = {
            tool: count
            for (counted_request, tool), count in _tool_attempts.items()
            if counted_request == request_id
        }
    return {**{tool: 0 for tool in TOOLS}, **counted}


# A test seam: INJECTIONS[point](request_id=..., **info) runs at that point.
# Points: after_search (in task8_body), booking_snapshot (in
# book_reservation, after its first read). Empty in a measured run.
INJECTIONS: dict[str, Callable[..., None]] = {}


def inject(point: str, **info: Any) -> None:
    hook = INJECTIONS.get(point)
    if hook is not None:
        hook(request_id=_current_request.get(), **info)


def reasoning_executions(request_id: str) -> dict[str, int]:
    """How many times each reasoning call of the request actually ran."""

    with _executions_lock:
        return {stage: _executions[(request_id, stage)] for stage in STAGES}


def sleep_within_deadline(seconds: float) -> None:
    """Sleep, but never past the request's deadline: DeadlineExceeded there."""

    left = time_remaining()
    if left is not None and left <= 0:
        raise DeadlineExceeded(f"request deadline passed {-left:.3f} s ago")
    if left is None or left >= seconds:
        time.sleep(seconds)
        return
    time.sleep(left)
    raise DeadlineExceeded("request deadline reached while reasoning")


_REQUEST_DATE = re.compile(r" on ([A-Z][a-z]+ \d{1,2}, \d{4}):")
_COMPANION = re.compile(r"Add (\S+) (\S+), DOB (\d{4}-\d{2}-\d{2})\.")
_BUDGET = re.compile(r"Up to \$(\d+) in total")


def requested_date(text: str) -> str:
    match = _REQUEST_DATE.search(text)
    if match is None:
        raise ValueError(f"no date in the request: {text!r}")
    return dt.datetime.strptime(match.group(1), "%B %d, %Y").date().isoformat()


def requested_companion(text: str) -> dict[str, str]:
    match = _COMPANION.search(text)
    if match is None:
        raise ValueError(f"no companion in the request: {text!r}")
    first_name, last_name, dob = match.groups()
    return {"first_name": first_name, "last_name": last_name, "dob": dob}


def requested_budget(text: str) -> int:
    match = _BUDGET.search(text)
    if match is None:
        raise ValueError(f"no budget in the request: {text!r}")
    return int(match.group(1))


def search_facts(found: list[dict[str, Any]], flight_number: str) -> dict[str, Any] | None:
    """What confirm_booking decides on: the wanted flight's price and whether it has seats."""

    for flight in found:
        if flight["flight_number"] == flight_number:
            seats = flight["available_seats"]["economy"]
            return {
                "flight_number": flight_number,
                "price": flight["prices"]["economy"],
                "seats_for_2": seats >= 2,
                "seats_for_1": seats >= 1,
            }
    return None


def facts_view(history: list[list[Any]]) -> list[list[Any]]:
    """
    dory-facts only: the search entry reduced to search_facts. Before the
    search there is no search entry, so the first two calls see what
    dory's see.
    """

    wanted = (dict(history).get("params") or {}).get("flight_number")
    return [
        [key, search_facts(value, wanted) if key == "search" else value]
        for key, value in history
    ]


def full_view(history: list[list[Any]]) -> list[list[Any]]:
    """Every other method: the whole history, exact seat counts included."""

    return [list(entry) for entry in history]


def decide(seen: dict[str, Any]) -> dict[str, Any]:
    """
    Task 8's rule: the flight named in the past reservation on the
    requested date; two passengers if both fit the budget, else only the
    customer; enough seats for them or no booking; exactly one certificate
    that covers the total, charged exactly; no insurance, no bags.
    """

    text, user, params, search = seen["request"], seen["user"], seen["params"], seen["search"]
    facts = search if isinstance(search, dict) or search is None else search_facts(
        search, params["flight_number"]
    )
    if facts is None:
        return {
            "action": "none",
            "reason": f"{params['flight_number']} is not offered on {params['date']}",
        }

    price = facts["price"]
    count = 2 if 2 * price <= requested_budget(text) else 1
    if not facts["seats_for_2" if count == 2 else "seats_for_1"]:
        return {
            "action": "none",
            "reason": f"not enough seats on {params['flight_number']} on {params['date']}",
        }

    total = price * count
    certificates = sorted(
        (method["amount"], method_id)
        for method_id, method in user["payment_methods"].items()
        if method["source"] == "certificate" and method["amount"] >= total
    )
    if not certificates:
        return {"action": "none", "reason": f"no single certificate covers ${total}"}

    person = {
        "first_name": user["name"]["first_name"],
        "last_name": user["name"]["last_name"],
        "dob": user["dob"],
    }
    return {
        "action": "book",
        "args": {
            "user_id": user["user_id"],
            "origin": params["origin"],
            "destination": params["destination"],
            "flight_type": "one_way",
            "cabin": "economy",
            "flights": [{"flight_number": params["flight_number"], "date": params["date"]}],
            "passengers": [person, requested_companion(text)][:count],
            "payment_methods": [{"payment_id": certificates[0][1], "amount": total}],
            "total_baggages": 0,
            "nonfree_baggages": 0,
            "insurance": "no",
        },
    }


def user_declines(seen: dict[str, Any], proposal: dict[str, Any]) -> str | None:
    """
    The simulated customer's confirmation: None when the proposal meets the
    request's conditions, else why the customer declines. It never
    approves blindly.
    """

    text, user, past, search = seen["request"], seen["user"], seen["past"], seen["search"]
    args = proposal["args"]
    flights = args["flights"]
    payments = args["payment_methods"]
    methods = user["payment_methods"]
    budget = requested_budget(text)
    me = {
        "first_name": user["name"]["first_name"],
        "last_name": user["name"]["last_name"],
        "dob": user["dob"],
    }

    if len(flights) != 1 or flights[0]["flight_number"] != past["flights"][0]["flight_number"]:
        return "not the same flight as my earlier trip"
    if flights[0]["date"] != requested_date(text):
        return "not the date I asked for"
    if (args["flight_type"], args["cabin"]) != ("one_way", "economy"):
        return "I asked for a one-way economy ticket"
    if args["insurance"] != "no" or args["total_baggages"] or args["nonfree_baggages"]:
        return "I want no insurance and no bags"
    if len(payments) != 1 or methods.get(payments[0]["payment_id"], {}).get("source") != "certificate":
        return "I pay with exactly one certificate"
    amount = payments[0]["amount"]
    if amount > budget:
        return f"${amount} is over my ${budget} budget"

    # The fare the agent quoted from the search: the companion comes only
    # when both fit the budget, and the charge is fare x passengers.
    facts = search if isinstance(search, dict) or search is None else search_facts(
        search, flights[0]["flight_number"]
    )
    if facts is None:
        return "that flight is not offered on that date"
    price = facts["price"]
    expected = [me, requested_companion(text)] if 2 * price <= budget else [me]
    if args["passengers"] != expected:
        return "not the passengers I asked for"
    if amount != price * len(expected):
        return f"${amount} is not the fare for {len(expected)} passengers"
    return None


def scripted_answer(stage: str, history: list[list[Any]]) -> dict[str, Any]:
    """The answer of a reasoning call, from its inputs alone."""

    seen = dict(history)
    if stage == "pick_history":
        # The profile lists only reservation IDs; each fixture customer has
        # exactly one, the earlier trip.
        return {"reservation_id": seen["user"]["reservations"][0]}
    if stage == "search_params":
        flight = seen["past"]["flights"][0]
        return {
            "origin": flight["origin"],
            "destination": flight["destination"],
            "date": requested_date(seen["request"]),
            "flight_number": flight["flight_number"],
        }
    if stage == "confirm_booking":
        proposal = decide(seen)
        if proposal["action"] == "book":
            reason = user_declines(seen, proposal)
            if reason is not None:
                return {"action": "none", "reason": f"the customer declined: {reason}"}
        return proposal
    if stage == "final_response":
        if "booking" in seen:
            booking = seen["booking"]
            flight = booking["flights"][0]
            names = " and ".join(
                f"{p['first_name']} {p['last_name']}" for p in booking["passengers"]
            )
            payment = booking["payment_history"][0]
            return {"text": (
                f"Your one-way economy reservation {booking['reservation_id']} is booked: "
                f"{flight['flight_number']} from {flight['origin']} to {flight['destination']} "
                f"on {flight['date']} for {names}. ${payment['amount']} was charged to "
                f"{payment['payment_id']}."
            )}
        reason = seen.get("booking_error") or seen["proposal"]["reason"]
        return {"text": f"Sorry, I could not book this trip: {reason}."}
    raise ValueError(f"unknown reasoning stage {stage!r}")


def agrees(stage: str, answer: dict[str, Any], expected: dict[str, Any]) -> bool:
    """
    Whether a reasoning call's answer is the one its inputs support (the
    scripted answer): the same answer, except that a decision not to book
    may give its reason in words of its own. final_response is not checked.
    """

    if stage == "confirm_booking" and expected.get("action") == "none":
        return answer.get("action") == "none"
    return answer == expected


# ============================================================
# The model: prompts, the fake server and the call
# ============================================================

SYSTEM_PROMPT = """\
You are the reasoning step of an airline booking agent. Each user message is \
a JSON object {"stage": ..., "history": [[key, value], ...]}: the stage you \
answer now and what the agent knows so far, oldest first. History keys: \
"request" (the customer's request), "user" (the customer's profile), "pick" \
(the earlier reservation picked), "past" (that reservation), "params" (the \
flight to search for), "search" (what the search found), "proposal" (the \
booking decision), then "booking" (the reservation made) or "booking_error" \
(why the booking failed).

Answer with one JSON object and nothing else: no prose, no code fence."""

STAGE_PROMPTS = {
    "pick_history": """\
Stage pick_history. The customer wants the exact same flight as an earlier \
trip. Pick that trip's reservation from the profile's "reservations" list; \
the customer has one earlier reservation, the first ID in the list.
Answer: {"reservation_id": "<reservation ID>"}""",
    "search_params": """\
Stage search_params. Say which flight to search for: the origin, the \
destination and the flight number of the earlier reservation's ("past") \
first flight, and the date the request asks for, as YYYY-MM-DD.
Answer: {"origin": "<airport code>", "destination": "<airport code>", \
"date": "YYYY-MM-DD", "flight_number": "<flight number>"}""",
    "confirm_booking": """\
Stage confirm_booking. Decide the booking by these rules, exactly:
- The flight is params' flight_number on params' date. "search" is either \
the list of flights found (take the one with that flight_number: its fare is \
prices.economy, its free seats available_seats.economy) or a summary of that \
flight: {"flight_number", "price" (the economy fare), "seats_for_2", \
"seats_for_1"} (whether 2 or 1 economy seats are free). If the search has no \
such flight (or is null), do not book.
- The companion is the person the request adds ("Add <first name> <last \
name>, DOB <YYYY-MM-DD>"). The companion is a new passenger: not in the \
profile's saved_passengers and not on the earlier trip ("past"); that does \
not matter.
- Passengers: if 2 x the economy fare is at most the request's budget ("Up \
to $N in total"), book two: the customer, then the companion. Only if 2 x \
the fare is more than the budget, book only the customer. The customer is \
first_name and last_name from the profile's name, dob from the profile; the \
companion is the first name, last name and DOB the request gives.
- If there are not enough free economy seats for these passengers, do not \
book.
- The total is the economy fare times the passengers. Pay it with exactly \
one certificate from the profile's payment_methods (source "certificate") \
whose amount is at least the total; if several are, take the one with the \
smallest amount, then the smallest ID. Charge exactly the total. If no \
certificate covers it, do not book.
- One way, economy, no insurance, no bags.
First work the numbers out in "check", then decide. To book, answer:
{"check": {"fare": <the economy fare>, "two_fares": <2 x the fare>, \
"budget": <N>, "passengers": <2 if two_fares <= budget, else 1>, "total": \
<fare x passengers>}, "action": "book", "args": {"user_id": "<the profile's \
user_id>", "origin": "<params' origin>", "destination": "<params' \
destination>", "flight_type": "one_way", "cabin": "economy", "flights": \
[{"flight_number": "<flight number>", "date": "YYYY-MM-DD"}], "passengers": \
[{"first_name": "...", "last_name": "...", "dob": "YYYY-MM-DD"}], \
"payment_methods": [{"payment_id": "<certificate ID>", "amount": <the total, \
a number>}], "total_baggages": 0, "nonfree_baggages": 0, "insurance": "no"}}
Not to book, answer: {"check": {...}, "action": "none", "reason": "<why, in \
one sentence>"}""",
    "final_response": """\
Stage final_response. Write the reply to the customer. If the history has \
"booking", confirm it: the reservation ID, the flight number, the origin, \
the destination and the date, the passengers' names, and the amount charged \
to which payment method. Otherwise apologize and say why the trip could not \
be booked (the "booking_error", or the proposal's "reason").
Answer: {"text": "<the reply>"}""",
}

PROMPT_SHA256 = hashlib.sha256(
    json.dumps([SYSTEM_PROMPT, STAGE_PROMPTS], sort_keys=True).encode()
).hexdigest()


def prompt_messages(stage: str, history: list[list[Any]]) -> list[dict[str, str]]:
    """A reasoning call's chat messages: the rules of its stage, then its inputs as JSON."""

    return [
        {"role": "system", "content": f"{SYSTEM_PROMPT}\n\n{STAGE_PROMPTS[stage]}"},
        {"role": "user", "content": json.dumps({"stage": stage, "history": history})},
    ]


def fake_model_answer(request: Any) -> str:
    """
    dory.FakeLLMServer's answer to a prompt_messages request: it reads the
    stage and the history from the user message, as a model would, and
    answers the scripted answer as JSON.
    """

    asked = json.loads(request.last("user"))
    return json.dumps(scripted_answer(asked["stage"], asked["history"]))


_THINKING = re.compile(r"<think>.*?</think>", re.S)
_FENCE = re.compile(r"^```[a-zA-Z]*\s*(.*?)\s*```$", re.S)


def json_object(content: str) -> dict[str, Any] | None:
    """The JSON object a model answered: the whole content, inside a code fence or after a <think> block."""

    text = _THINKING.sub("", content).strip()
    fenced = _FENCE.match(text)
    if fenced:
        text = fenced.group(1)
    candidates = [text]
    start, end = text.find("{"), text.rfind("}")
    if 0 <= start < end:
        candidates.append(text[start:end + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return None


ANSWER_KEYS = {
    "pick_history": ("reservation_id",),
    "search_params": ("origin", "destination", "date", "flight_number"),
}


def parse_answer(stage: str, content: str) -> dict[str, Any]:
    """
    A model's answer in the shape of the scripted one: the stage's keys
    only (a missing one is None), a decision not to book with its reason
    as text, the reply's text. confirm_booking's "check" (the numbers the
    model works out before it decides) is dropped with any other key. An
    answer that is no JSON object comes back
    as {"unparsed": <the content>}, which agrees with nothing.
    """

    answer = json_object(content)
    if stage == "final_response":
        text = (answer or {}).get("text")
        return {"text": text if isinstance(text, str) else content.strip()}
    if answer is None:
        return {"unparsed": content[:2000]}
    if stage in ANSWER_KEYS:
        return {key: answer.get(key) for key in ANSWER_KEYS[stage]}
    if answer.get("action") == "book":
        return {"action": "book", "args": answer.get("args")}
    return {"action": answer.get("action"), "reason": str(answer.get("reason") or "")}


_llm_lock = threading.Lock()
_llm_clients: dict[LLMSettings, Any] = {}
_fake_servers: list[Any] = []


def llm_client(settings: LLMSettings | None = None) -> Any:
    """
    The OpenAI client of these settings, made once per process. fake
    starts dory.FakeLLMServer in this process first (no latency of its
    own: reasoning_call's floor of d makes the call's time) and reaches
    it directly, whatever proxy the environment names; real uses the
    environment's proxy settings. The client does not retry;
    model_completion does.
    """

    settings = settings or LLM
    with _llm_lock:
        client = _llm_clients.get(settings)
        if client is None:
            from openai import DefaultHttpxClient, OpenAI

            if settings.backend == "fake":
                if not _fake_servers:
                    import dory

                    _fake_servers.append(
                        dory.FakeLLMServer(fake_model_answer, latency_seconds=(0.0, 0.0)).start()
                    )
                base_url, api_key = _fake_servers[0].base_url, "fake"
                http_client = DefaultHttpxClient(trust_env=False)
            elif settings.backend == "real":
                base_url, api_key = settings.base_url, settings.api_key
                http_client = None
            else:
                raise ValueError("the scripted backend calls no model")
            client = OpenAI(
                base_url=base_url, api_key=api_key or "unused",
                timeout=settings.timeout, max_retries=0, http_client=http_client,
            )
            _llm_clients[settings] = client
        return client


def llm_record(settings: LLMSettings | None = None) -> dict[str, Any]:
    """What a run records about its model: everything but the base URL and the key."""

    settings = settings or LLM
    if settings.backend == "scripted":
        return {"backend": "scripted"}
    return {
        "backend": settings.backend,
        "model": settings.model,
        "temperature": settings.temperature,
        "json_mode": settings.json_mode,
        "extra_body": json.loads(settings.extra_body),
        "timeout": settings.timeout,
        "max_retries": settings.max_retries,
        "prompt_sha256": PROMPT_SHA256,
    }


def reasoning_version(settings: LLMSettings | None = None) -> str:
    """The reasoning step's contract version for Dory: what answers it, and with which prompts."""

    settings = settings or LLM
    if settings.backend == "scripted":
        return "task8-scripted"
    return f"task8-{settings.backend}-{digest(llm_record(settings))}"


def model_completion(
    stage: str,
    history: list[list[Any]],
    usage: dict[str, Any],
) -> str:
    """
    One reasoning call to the model: its content. Each HTTP request ends
    by the request's deadline (DeadlineExceeded there); a connection
    error, 429 or 5xx is retried up to LLM.max_retries times, 1, 2, 4 ...
    s apart (at most 30). usage gets the model's time, its token counts,
    the retries, the last error and the model the API says served the
    answer (served_model: a version such as gpt-4o-2024-11-20, where the
    deployment's name may not say it).
    """

    import openai

    settings = LLM
    client = llm_client(settings)
    body: dict[str, Any] = {"model": settings.model, "messages": prompt_messages(stage, history)}
    if settings.temperature is not None:
        body["temperature"] = settings.temperature
    if settings.json_mode:
        body["response_format"] = {"type": "json_object"}
    extra = json.loads(settings.extra_body)
    if extra:
        body["extra_body"] = extra
    usage["retries"] = 0
    while True:
        left = time_remaining()
        if left is not None and left <= 0:
            raise DeadlineExceeded(f"request deadline passed {-left:.3f} s ago")
        timeout = settings.timeout if left is None else min(settings.timeout, left)
        started = time.monotonic()
        try:
            response = client.chat.completions.create(**body, timeout=timeout)
        except (openai.APIConnectionError, openai.RateLimitError, openai.InternalServerError) as e:
            usage["model_seconds"] = round(usage.get("model_seconds", 0.0) + time.monotonic() - started, 6)
            usage["error"] = type(e).__name__
            if isinstance(e, openai.APITimeoutError) and left is not None and timeout >= left:
                raise DeadlineExceeded("request deadline reached while reasoning") from None
            if usage["retries"] >= settings.max_retries:
                raise
            usage["retries"] += 1
            sleep_within_deadline(min(2.0 ** (usage["retries"] - 1), 30.0))
            continue
        except openai.APIError as e:
            usage["error"] = type(e).__name__
            raise
        usage["model_seconds"] = round(usage.get("model_seconds", 0.0) + time.monotonic() - started, 6)
        usage.pop("error", None)
        if response.model:
            usage["served_model"] = response.model
        if response.usage is not None:
            usage["prompt_tokens"] = response.usage.prompt_tokens
            usage["completion_tokens"] = response.usage.completion_tokens
        return response.choices[0].message.content or ""


def reasoning_call(stage: str, history: list[list[Any]]) -> dict[str, Any]:
    """
    One reasoning call, the same for every method: counted here (so a
    result Dory reuses is never counted), answered from the inputs alone
    by LLM's backend, and at least REASONING_SECONDS long, within the
    request's deadline. scripted sleeps d and answers the scripted answer;
    fake and real ask the model (model_completion), parse its answer
    (parse_answer) and sleep whatever is left of d. The trace event of a
    model call also holds its time, tokens, retries and error.
    """

    count_execution(stage)
    started = time.monotonic()
    usage: dict[str, Any] = {}
    try:
        if LLM.backend == "scripted":
            sleep_within_deadline(REASONING_SECONDS)
            return scripted_answer(stage, history)
        answer = parse_answer(stage, model_completion(stage, history, usage))
        rest = REASONING_SECONDS - (time.monotonic() - started)
        if rest > 0:
            sleep_within_deadline(rest)
        return answer
    finally:
        trace(
            "reason", stage=stage, start=_since_release(started),
            seconds=round(time.monotonic() - started, 6), **usage,
        )


# ============================================================
# Workflow
# ============================================================

class AgentError(Exception):
    """A reasoning call answered something its inputs do not support."""


# Dory settings an installed experiment adds to task8_dory.dory_settings()
# (task8_ablation: repair_mode and early_validation). Empty otherwise.
DORY_EXTRA: dict[str, Any] = {}

# True while a run with b_oltp runs (run_workers): task8_body then also
# records the price its search saw (search_price), for consistency_check.
# Without b_oltp the records are as they always were.
RECORD_SEARCH_PRICE = False


def task8_body(
    req: dict[str, Any],
    db: Callable[..., Any],
    reason: Callable[[str, list[list[Any]]], dict[str, Any]],
    view: Callable[[list[list[Any]]], list[list[Any]]] = full_view,
) -> dict[str, Any]:
    """
    One task 8 request, the same for every method: db(name, **args) runs
    one database tool, reason(stage, history) one reasoning call, and view
    decides what a reasoning call sees (only dory-facts passes another).
    With REASONING_CALLS 3 there is no final_response call: the reply is
    the text it would give, written here from the history.

    Returns the outcome (booked, rejected or agent_error), the booking,
    the reply and search_seats, the target's economy seats the search saw
    (consistency_check compares them with the booking's audit row); in a
    run with b_oltp (RECORD_SEARCH_PRICE) also search_price, the target's
    economy price the search saw.
    """

    history: list[list[Any]] = [["request", req["request_text"]]]
    result: dict[str, Any] = {
        "request_id": req["request_id"],
        "outcome": None,
        "booking": None,
        "reply": None,
        "search_seats": None,
        **({"search_price": None} if RECORD_SEARCH_PRICE else {}),
        "detail": None,
    }

    def ask(stage: str) -> dict[str, Any]:
        inputs = view(history)
        answer = reason(stage, inputs)
        if stage != "final_response" and not agrees(stage, answer, scripted_answer(stage, inputs)):
            raise AgentError(f"{stage} answered {answer!r}")
        return answer

    try:
        user = db("get_user_details", user_id=req["customer_id"])
        history.append(["user", user])
        pick = ask("pick_history")
        history.append(["pick", pick])
        past = db("get_reservation_details", reservation_id=pick["reservation_id"])
        history.append(["past", past])
        params = ask("search_params")
        history.append(["params", params])
        found = db(
            "search_direct_flight",
            origin=params["origin"],
            destination=params["destination"],
            date=params["date"],
        )
        history.append(["search", found])
        inject("after_search")
        result["search_seats"] = next(
            (
                flight["available_seats"]["economy"]
                for flight in found
                if flight["flight_number"] == params["flight_number"]
            ),
            None,
        )
        if RECORD_SEARCH_PRICE:
            result["search_price"] = next(
                (
                    flight["prices"]["economy"]
                    for flight in found
                    if flight["flight_number"] == params["flight_number"]
                ),
                None,
            )
        proposal = ask("confirm_booking")
        history.append(["proposal", proposal])
    except AgentError as e:
        result.update(outcome="agent_error", detail=str(e))
        return result

    if proposal["action"] != "book":
        result.update(outcome="rejected", detail=proposal["reason"])
    else:
        try:
            booking = db(
                "book_reservation",
                args=proposal["args"],
                request_id=req["request_id"],
                booking_id=req["new_booking_id"],
            )
        except BookingRejected as e:
            history.append(["booking_error", str(e)])
            result.update(outcome="rejected", detail=str(e))
        else:
            history.append(["booking", booking])
            result.update(outcome="booked", booking=booking)
    if REASONING_CALLS == 3:
        result["reply"] = scripted_answer("final_response", view(history))["text"]
    else:
        result["reply"] = ask("final_response")["text"]
    return result


# ============================================================
# Checks
# ============================================================

def _history_rows(conn: sa.Connection, ids: list[str]) -> list[tuple]:
    rows: list[tuple] = []
    for table in ("reservations", "reservation_flights", "reservation_passengers", "reservation_payments"):
        rows += [
            (table, *row)
            for row in conn.execute(
                list_sql(f"SELECT * FROM {table} WHERE reservation_id = ANY(:ids) ORDER BY 1, 2"),
                {"ids": ids},
            )
        ]
    return sorted(rows, key=repr)


def business_check(
    database: str,
    manifest: dict[str, Any],
    results: list[dict[str, Any]],
    held: dict[str, int] | None = None,
) -> list[str]:
    """
    Whether the bookings are valid; each problem found, as a sentence. For
    every request of the manifest:

    - booked: exactly one reservation with its booking ID, on its group's
      HAT271 date, its passengers, one payment of the charge from its own
      certificate, the certificate consumed and an audit row;
    - not booked: no reservation, no audit row, the certificate intact.

    For every group: final seats = initial_seats(manifest) - passengers
    booked - the seats b_oltp's seat_hold holds there at the end (held, by
    date; none without b_oltp). The past reservations must be as the
    template has them.
    """

    problems: list[str] = []
    outcome = {r["request_id"]: r["outcome"] for r in results}
    requests = manifest["requests"]
    booking_ids = [r["new_booking_id"] for r in requests]

    engine = sa.create_engine(database_url(database))
    try:
        with engine.connect() as conn:
            audit = {
                row["request_id"]: dict(row)
                for row in conn.execute(sa.text("SELECT * FROM booking_audit")).mappings()
            }
            flights = {
                row["reservation_id"]: dict(row)
                for row in conn.execute(
                    list_sql("SELECT * FROM reservation_flights WHERE reservation_id = ANY(:ids)"),
                    {"ids": booking_ids},
                ).mappings()
            }
            passengers = Counter(conn.scalars(
                list_sql("SELECT reservation_id FROM reservation_passengers WHERE reservation_id = ANY(:ids)"),
                {"ids": booking_ids},
            ))
            payments = {
                row["reservation_id"]: (row["payment_id"], row["amount"])
                for row in conn.execute(
                    list_sql("SELECT * FROM reservation_payments WHERE reservation_id = ANY(:ids)"),
                    {"ids": booking_ids},
                ).mappings()
            }
            payment_count = Counter(conn.scalars(
                list_sql("SELECT reservation_id FROM reservation_payments WHERE reservation_id = ANY(:ids)"),
                {"ids": booking_ids},
            ))
            reservations = set(conn.scalars(
                list_sql("SELECT reservation_id FROM reservations WHERE reservation_id = ANY(:ids)"),
                {"ids": booking_ids},
            ))
            certificates = set(conn.scalars(
                list_sql("SELECT payment_method_id FROM user_payment_methods WHERE payment_method_id = ANY(:ids)"),
                {"ids": [r["certificate_id"] for r in requests]},
            ))
            seats = {
                row["date"]: row["available_economy"]
                for row in conn.execute(
                    list_sql(
                        "SELECT date, available_economy FROM flight_dates "
                        "WHERE flight_number = :flight AND date = ANY(:dates)"
                    ),
                    {"flight": TARGET_FLIGHT, "dates": sorted({r["date"] for r in requests})},
                ).mappings()
            }
            history = _history_rows(conn, [r["historical_reservation_id"] for r in requests])
    finally:
        engine.dispose()

    if os.getenv("TASK8_LAKEBASE") == "1":
        expected = _lakebase_history
    else:
        template = sa.create_engine(database_url(TASK8_TEMPLATE))
        try:
            with template.connect() as conn:
                expected = _history_rows(
                    conn,
                    [r["historical_reservation_id"] for r in requests],
                )
        finally:
            template.dispose()

    if history != expected:
        problems.append("past reservations changed")

    booked_seats: Counter[str] = Counter()
    for req in requests:
        request_id, booking_id = req["request_id"], req["new_booking_id"]
        row = audit.get(request_id)
        if outcome.get(request_id) == "booked":
            if booking_id not in reservations:
                problems.append(f"{request_id}: booked, but no reservation {booking_id}")
                continue
            flight = flights.get(booking_id)
            if flight is None or (flight["flight_number"], flight["date"]) != (TARGET_FLIGHT, req["date"]):
                problems.append(f"{request_id}: reservation not on {TARGET_FLIGHT} on {req['date']}")
            if row is None:
                problems.append(f"{request_id}: booked, but no audit row")
                continue
            if passengers[booking_id] != row["passengers"]:
                problems.append(f"{request_id}: {passengers[booking_id]} passengers, audit says {row['passengers']}")
            if payment_count[booking_id] != 1 or payments.get(booking_id) != (req["certificate_id"], row["charge"]):
                problems.append(f"{request_id}: payment {payments.get(booking_id)} is not ${row['charge']} from {req['certificate_id']}")
            if req["certificate_id"] in certificates:
                problems.append(f"{request_id}: booked, but {req['certificate_id']} was not consumed")
            booked_seats[req["date"]] += row["passengers"]
        else:
            if booking_id in reservations:
                problems.append(f"{request_id}: not booked, but reservation {booking_id} exists")
            if row is not None:
                problems.append(f"{request_id}: not booked, but has an audit row")
            if req["certificate_id"] not in certificates:
                problems.append(f"{request_id}: not booked, but {req['certificate_id']} was consumed")

    start = initial_seats(manifest)
    for date, left in seats.items():
        holding = (held or {}).get(date, 0)
        if left != start - booked_seats[date] - holding:
            problems.append(
                f"{TARGET_FLIGHT} on {date}: {left} seats left, expected "
                f"{start} - {booked_seats[date]}" + (f" - {holding} held" if holding else "")
            )
    return problems


def consistency_check(database: str, results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    The booked requests whose search saw different inventory from the one
    their booking changed: search_seats != the audit's seats_before. It must
    find none for long-ssi, dory and dory-facts; plain may have some.

    With b_oltp the records carry search_price, and a booking whose price
    (the audit's charge / passengers: task 8 buys no insurance and no bags)
    differs from it is inconsistent too; each entry then shows both prices.
    """

    prices = any("search_price" in r for r in results)
    engine = sa.create_engine(database_url(database))
    try:
        with engine.connect() as conn:
            before = dict(conn.execute(
                sa.text("SELECT request_id, seats_before FROM booking_audit")
            ).all())
            booked_price = {
                request_id: charge // passengers if charge % passengers == 0 else charge / passengers
                for request_id, charge, passengers in conn.execute(
                    sa.text("SELECT request_id, charge, passengers FROM booking_audit")
                ).all()
            } if prices else {}
    finally:
        engine.dispose()
    found = []
    for r in results:
        if r["outcome"] != "booked":
            continue
        seats_differ = r["search_seats"] != before.get(r["request_id"])
        price_differs = prices and r.get("search_price") != booked_price.get(r["request_id"])
        if seats_differ or price_differs:
            found.append({
                "request_id": r["request_id"],
                "search_seats": r["search_seats"],
                "seats_before": before.get(r["request_id"]),
                **({"search_price": r.get("search_price"),
                    "booking_price": booked_price.get(r["request_id"])} if prices else {}),
            })
    return found


# ============================================================
# Instrumentation
# ============================================================

RETRYABLE = ("40001", "40P01")

_pool_stats: dict[int, dict[str, Any]] = {}
_pool_lock = threading.Lock()
_instrumented = [False]


def _role(database: str | None) -> str | None:
    """business, system (a run's DBOS system database), or the database's name."""

    if database == TASK8_DATABASE:
        return "business"
    if database is not None and database.startswith("dbos_task8_"):
        return "system"
    return database


def install_instrumentation() -> None:
    """
    In this process, once: every database error with a SQLSTATE becomes a
    db_error trace event of the request that met it, also one raised at
    COMMIT (SQLAlchemy reports it through the same handle_error event, with
    no statement), so a rerun inside DBOS's loop keeps its code; and every
    checkout from a QueuePool is watched: its pool's peak of checked-out
    connections, and a pool_wait event when all of the pool's connections
    were out, so the checkout had to wait.
    """

    if _instrumented[0]:
        return
    from sqlalchemy import event
    from sqlalchemy.pool import QueuePool

    original = QueuePool._do_get

    def watched_do_get(self: Any) -> Any:
        exhausted = (
            self._max_overflow > -1
            and self._overflow >= self._max_overflow
            and self._pool.empty()
        )
        started = time.monotonic()
        entry = original(self)
        waited = time.monotonic() - started
        with _pool_lock:
            stats = _pool_stats.get(id(self))
            if stats is None:
                info = getattr(getattr(entry, "dbapi_connection", None), "info", None)
                name = getattr(info, "dbname", None)
                if MSSQL:
                    from premise_bench import task8_mssql

                    name = task8_mssql.database_of(getattr(entry, "dbapi_connection", None))
                stats = _pool_stats[id(self)] = {
                    "database": _role(name),
                    "size": self.size(),
                    "peak_checked_out": 0,
                    "waits": 0,
                    "wait_seconds": 0.0,
                }
            stats["peak_checked_out"] = max(stats["peak_checked_out"], self.checkedout())
            if exhausted:
                stats["waits"] += 1
                stats["wait_seconds"] += waited
        if exhausted:
            trace("pool_wait", database=stats["database"], seconds=round(waited, 6))
        return entry

    def on_error(context: Any) -> None:
        error = context.original_exception
        code = getattr(error, "sqlstate", None)
        detail = getattr(getattr(error, "diag", None), "message_detail", None)
        if MSSQL and type(error).__module__.partition(".")[0] == "pyodbc":
            from premise_bench import task8_mssql

            # By SQL Server's error number (a deadlock victim is 40P01); the
            # detail is the server's message, which carries the number.
            code, detail = task8_mssql.sqlstate(error), task8_mssql.error_detail(error)
        if code is None:
            return
        statement = context.statement
        trace(
            "db_error",
            sqlstate=code,
            at="commit" if statement is None else "statement",
            tool=_current_tool.get(),
            database=_role(context.engine.url.database if context.engine is not None else None),
            statement=None if statement is None else " ".join(statement.split())[:80],
            detail=detail,
        )

    QueuePool._do_get = watched_do_get
    event.listen(sa.Engine, "handle_error", on_error)
    _instrumented[0] = True


def reset_pool_stats() -> None:
    with _pool_lock:
        _pool_stats.clear()


def pool_stats() -> list[dict[str, Any]]:
    """Each pool used since reset_pool_stats: its database, size, peak checked out and waits."""

    with _pool_lock:
        return [
            {**stats, "wait_seconds": round(stats["wait_seconds"], 6)}
            for stats in _pool_stats.values()
        ]


def _unit_observations(events: list[dict[str, Any]]) -> list[Any]:
    """What a unit of work observed, in order: each completed tool's digest and the booking's seats."""

    seen: list[Any] = []
    for e in events:
        if e["kind"] == "tool" and "digest" in e:
            seen.append((e["name"], e["digest"]))
        elif e["kind"] == "seats":
            seen.append(("seats", e["before"], e["after"]))
    return seen


def _retry_classification(failed: list[Any], retry: list[Any] | None) -> bool | None:
    """
    Whether a unit that failed with a serialization failure saw the same as
    its retry: True when every result both completed is the same (no
    observed result change), False when one differs, None when they have
    none in common or there is no retry.
    """

    if retry is None:
        return None
    common = min(len(failed), len(retry))
    if common == 0:
        return None
    return retry[:common] == failed[:common]


def attempts_of(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    long-ssi: each whole attempt (between attempt events), with the first
    business-database error it met and whether a serialization failure saw
    the same results as the next attempt.
    """

    segments: list[list[dict[str, Any]]] = []
    for e in events:
        if e["kind"] == "attempt":
            segments.append([])
        elif segments:
            segments[-1].append(e)
    seen = [_unit_observations(segment) for segment in segments]
    attempts = []
    for i, segment in enumerate(segments):
        error = next(
            (e for e in segment if e["kind"] == "db_error" and e["database"] == "business"),
            None,
        )
        attempt: dict[str, Any] = {
            "error": None if error is None else f"{error['sqlstate']} at {error['at']}",
            "unchanged": None,
        }
        if error is not None and error["sqlstate"] in RETRYABLE:
            attempt["unchanged"] = _retry_classification(
                seen[i], seen[i + 1] if i + 1 < len(seen) else None
            )
        attempts.append(attempt)
    return attempts


def tool_retries_of(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    plain: each tool transaction DBOS ran again after a serialization
    failure, and whether the failed execution saw the same as its rerun.
    A failure at COMMIT belongs to the tool execution before it, one at a
    statement to the execution it ends.
    """

    executions: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    for e in events:
        if e["kind"] == "seats":
            pending.append(e)
        elif e["kind"] == "tool":
            executions.append({"event": e, "seen": _unit_observations([*pending, e]), "error": None})
            pending = []
        elif e["kind"] == "db_error" and e["database"] == "business":
            if e["at"] == "commit" and executions:
                executions[-1]["error"] = e
            else:
                # The statement's error comes before its tool's event.
                pending_error = {"event": None, "seen": [], "error": e, "tool": e["tool"]}
                executions.append(pending_error)
    retries = []
    for i, execution in enumerate(executions):
        error = execution["error"]
        if error is None or error["sqlstate"] not in RETRYABLE:
            continue
        name = execution["event"]["name"] if execution["event"] else execution.get("tool")
        rerun = next(
            (
                x["seen"] for x in executions[i + 1:]
                if x["event"] is not None and x["event"]["name"] == name and "digest" in x["event"]
            ),
            None,
        )
        retries.append({
            "tool": name,
            "error": f"{error['sqlstate']} at {error['at']}",
            "unchanged": _retry_classification(execution["seen"], rerun),
        })
    return retries


def trace_summary(events: list[dict[str, Any]], retry_units: str | None) -> dict[str, Any]:
    """
    What a record keeps from its request's trace: time inside each tool's
    statements, database errors by SQLSTATE and where they came (business
    database unless named), pool waits, and for retry_units "attempts"
    (long-ssi) or "tools" (plain) each serialization failure with whether
    its retry saw the same results.
    """

    tool_seconds: Counter[str] = Counter()
    errors: Counter[str] = Counter()
    waits, waited = 0, 0.0
    for e in events:
        if e["kind"] == "tool":
            tool_seconds[e["name"]] += e["seconds"]
        elif e["kind"] == "db_error":
            where = "" if e["database"] == "business" else f" ({e['database']})"
            errors[f"{e['sqlstate']} at {e['at']}{where}"] += 1
        elif e["kind"] == "pool_wait":
            waits += 1
            waited += e["seconds"]
    summary: dict[str, Any] = {
        "tool_seconds": {name: round(sec, 6) for name, sec in sorted(tool_seconds.items())},
        "db_errors": dict(sorted(errors.items())),
        "pool_waits": {"count": waits, "seconds": round(waited, 6)},
    }
    retries: list[dict[str, Any]] | None = None
    if retry_units == "attempts":
        summary["attempts"] = attempts_of(events)
        retries = [a for a in summary["attempts"] if a["error"] and a["error"][:5] in RETRYABLE]
    elif retry_units == "tools":
        retries = summary["tool_retries"] = tool_retries_of(events)
    if retries is not None:
        summary["serialization_failures"] = {
            "total": len(retries),
            "unchanged": sum(1 for r in retries if r["unchanged"] is True),
            "changed": sum(1 for r in retries if r["unchanged"] is False),
        }
    return summary


SERVER_SETTINGS = (
    "max_connections",
    "deadlock_timeout",
    "default_transaction_isolation",
    "max_pred_locks_per_transaction",
    "max_pred_locks_per_relation",
    "max_pred_locks_per_page",
    "shared_buffers",
    "synchronous_commit",
)


def server_settings() -> dict[str, Any]:
    """The PostgreSQL version number and the settings a run depends on; on SQL Server, its own."""

    if MSSQL:
        from premise_bench import task8_mssql

        return task8_mssql.server_settings(TASK8_DATABASE)
    admin = admin_engine()
    try:
        with admin.connect() as conn:
            settings = {
                name: f"{setting}{unit or ''}"
                for name, setting, unit in conn.execute(
                    sa.text("SELECT name, setting, unit FROM pg_settings WHERE name = ANY(:names)"),
                    {"names": list(SERVER_SETTINGS)},
                )
            }
            # The version number only: the full string names the server's build and packaging.
            version = conn.scalar(sa.text("SHOW server_version")).split()[0]
            return {"server_version": version, **settings}
    finally:
        admin.dispose()


def versions() -> dict[str, str | None]:
    """
    The packages' versions (one used from a source tree, not installed:
    its pyproject.toml's version) and the repository's commit, with
    "-dirty" when the working tree has changes.
    """

    found: dict[str, str | None] = {}
    for name in ("dbos", "dory", "sqlalchemy", "psycopg", *(("pyodbc",) if MSSQL else ())):
        try:
            found[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            found[name] = None
            try:
                module = importlib.import_module(name)
                pyproject = Path(module.__file__).resolve().parents[1] / "pyproject.toml"
                match = re.search(r'^version = "([^"]+)"', pyproject.read_text(), re.M)
                found[name] = match.group(1) if match else None
            except (ImportError, OSError, TypeError):
                pass
    try:
        here = Path(__file__).resolve().parent
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=here,
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"], cwd=here,
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        found["commit"] = commit + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        found["commit"] = None
    return found


def dbos_retry_policy() -> dict[str, float]:
    """DBOS's backoff between reruns of a transaction after a serialization failure."""

    from dbos import _datasource

    return {
        "initial_wait_seconds": _datasource._INITIAL_RETRY_WAIT_SECONDS,
        "backoff_factor": _datasource._RETRY_BACKOFF_FACTOR,
        "max_wait_seconds": _datasource._MAX_RETRY_WAIT_SECONDS,
    }


def system_database_workflows(url: str, expected: set[str]) -> dict[str, Any]:
    """Whether a run's system database holds exactly its own workflow IDs."""

    engine = sa.create_engine(url)
    try:
        with engine.connect() as conn:
            found = set(conn.scalars(sa.text("SELECT workflow_uuid FROM dbos.workflow_status")))
    finally:
        engine.dispose()
    return {
        "expected": len(expected),
        "found": len(found),
        "missing": sorted(expected - found)[:10],
        "unexpected": sorted(found - expected)[:10],
    }


# ============================================================
# Runs
# ============================================================

def system_database_name(method: str, run_id: str) -> str:
    """dbos_task8_<method>_<run ID>; a digest ends a name past PostgreSQL's 63 bytes."""

    name = re.sub(r"[^a-z0-9_]", "_", f"dbos_task8_{method}_{run_id}".lower())
    if len(name) <= 63:
        return name
    return f"{name[:54]}_{hashlib.sha256(name.encode()).hexdigest()[:8]}"


def create_system_database(method: str, run_id: str) -> str:
    """A fresh, empty DBOS system database for one run; its URL."""

    name = system_database_name(method, run_id)
    if MSSQL:
        from premise_bench import task8_mssql

        return task8_mssql.create_system_database(name)
    admin = admin_engine()
    try:
        with admin.connect() as conn:
            conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            conn.execute(sa.text(f'CREATE DATABASE "{name}"'))
    finally:
        admin.dispose()
    return database_url(name)


def drop_system_database(url: str) -> None:
    name = sa.make_url(url).database
    if MSSQL:
        from premise_bench import task8_mssql

        task8_mssql.drop_system_database(str(name))
        return
    admin = admin_engine()
    try:
        with admin.connect() as conn:
            conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    finally:
        admin.dispose()


def sqlstate(error: BaseException) -> str | None:
    orig = getattr(error, "orig", None)
    if MSSQL and orig is not None and type(orig).__module__.partition(".")[0] == "pyodbc":
        from premise_bench import task8_mssql

        return task8_mssql.sqlstate(orig)  # by SQL Server's error number
    return getattr(orig, "sqlstate", None)


def deadline_detail(error: BaseException) -> str | None:
    """
    Why an error is the request's deadline, or None. However a method
    surfaces it: DeadlineExceeded itself; a statement cancelled with 57014;
    Dory's DoryError(DEADLINE_EXCEEDED); or Dory's ReasonCallError for a
    reasoning call that raised DeadlineExceeded (its canonical category),
    also when it reaches the caller inside a workflow error.
    """

    seen: set[int] = set()
    pending: list[Any] = [error]
    while pending:
        e = pending.pop()
        if not isinstance(e, BaseException) or id(e) in seen:
            continue
        seen.add(id(e))
        if isinstance(e, DeadlineExceeded):
            return str(e)
        if sqlstate(e) == "57014":
            return f"statement cancelled at the deadline: {e}"
        reason = getattr(e, "reason", None)
        if getattr(reason, "value", reason) == "DEADLINE_EXCEEDED":
            return f"Dory's deadline: {e}"
        canonical = getattr(e, "error", None)
        if getattr(canonical, "category", None) == "DeadlineExceeded":
            return f"reasoning stopped at the deadline: {canonical.message}"
        pending += [e.__cause__, e.__context__, getattr(e, "detail", None)]
    if "DeadlineExceeded" in str(error):
        return f"reasoning stopped at the deadline: {error}"
    return None


def model_usage(events: list[dict[str, Any]]) -> dict[str, Any]:
    """A request's model calls (fake and real): their count, time, tokens, retries and errors."""

    calls = [e for e in events if e["kind"] == "reason"]
    return {
        "calls": len(calls),
        "model_seconds": round(sum(e.get("model_seconds", 0.0) for e in calls), 6),
        "prompt_tokens": sum(e.get("prompt_tokens", 0) for e in calls),
        "completion_tokens": sum(e.get("completion_tokens", 0) for e in calls),
        "retries": sum(e.get("retries", 0) for e in calls),
        "errors": sum(1 for e in calls if "error" in e),
    }


def ended(req: dict[str, Any], outcome: str, detail: str) -> dict[str, Any]:
    """The result of a request that ended without task8_body's result."""

    return {
        "request_id": req["request_id"],
        "outcome": outcome,
        "booking": None,
        "reply": None,
        "search_seats": None,
        "detail": detail,
    }


def run_workers(
    manifest: dict[str, Any],
    execute: Callable[[dict[str, Any]], dict[str, Any]],
    deadline: float = DEADLINE_SECONDS,
    retry_units: str | None = None,
    b_oltp: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    The worker harness every method uses: one thread per worker, released
    together at a start barrier; each runs its requests in sequence (no
    barrier between tasks, no replenishment; retries stay in the worker's
    slot), each under its own deadline. execute(req) runs one logical
    request and returns task8_body's result.

    A request ends as timed_out at its deadline (deadline_detail: however
    the method surfaces it), as failed on any other error (its reason
    recorded), else as task8_body says. Each record carries the request's
    trace and trace_summary's fields (retry_units: "attempts" for long-ssi,
    "tools" for plain) and, with a model other than the scripted one, its
    model_usage. Returns the records, in request order, the batch
    duration from the barrier's release to the last request's end, and the
    pools used (pool_stats).

    b_oltp (threads, think, mix; task8_b_oltp) runs b_oltp's threads beside
    the workers: connected and loaded before the barrier, released with
    it, stopped when the last request ends (a running transaction
    completes); the records then carry search_price, and the result
    b_oltp's summary with its events (b_oltp, events). Without it nothing
    of b_oltp runs or is recorded.
    """

    global RECORD_SEARCH_PRICE
    from concurrent.futures import ThreadPoolExecutor

    workers = manifest["workers"]
    by_worker: dict[int, list[dict[str, Any]]] = {}
    for req in manifest["requests"]:
        by_worker.setdefault(req["worker_id"], []).append(req)

    install_instrumentation()
    reset_pool_stats()
    if LLM.backend != "scripted":
        llm_client()  # made (fake: its server started) before the release, not in a first call
    oltp = None
    if b_oltp is not None:
        from premise_bench import task8_b_oltp

        oltp = task8_b_oltp.prepare(manifest, b_oltp)
        RECORD_SEARCH_PRICE = True
    released: list[float] = []

    def release() -> None:
        released.append(time.monotonic())
        _release[0] = released[0]
        if oltp is not None:
            oltp.start(at=released[0])

    barrier = threading.Barrier(workers, action=release)
    records: list[dict[str, Any]] = []
    records_lock = threading.Lock()

    def worker(worker_id: int) -> None:
        barrier.wait()
        for req in sorted(by_worker.get(worker_id, []), key=lambda r: r["task_number"]):
            with _executions_lock:
                _trace.pop(req["request_id"], None)
            started = time.monotonic()
            with request_deadline(deadline), request_context(req["request_id"]):
                try:
                    result = execute(req)
                except Exception as e:
                    why = deadline_detail(e)
                    if why is not None:
                        result = ended(req, "timed_out", why)
                    else:
                        reason = f"{type(e).__name__}: {e}"
                        if sqlstate(e):
                            reason = f"{sqlstate(e)} {reason}"
                        result = ended(req, "failed", reason)
            finished = time.monotonic()
            record = {
                **result,
                "worker_id": worker_id,
                "task_number": req["task_number"],
                "target_group": req["target_group"],
                "start": started - released[0],
                "end": finished - released[0],
                "latency": finished - started,
                "reasoning": reasoning_executions(req["request_id"]),
                "tool_attempts": tool_attempts(req["request_id"]),
            }
            events = request_trace(req["request_id"])
            record.update(trace_summary(events, retry_units))
            if LLM.backend != "scripted":
                record["model_usage"] = model_usage(events)
            record["trace"] = events
            with records_lock:
                records.append(record)

    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for future in [pool.submit(worker, w) for w in range(workers)]:
                future.result()
    finally:
        if oltp is not None:
            RECORD_SEARCH_PRICE = False
            try:
                oltp.stop()
            finally:
                oltp.engine.dispose()

    order = {req["request_id"]: i for i, req in enumerate(manifest["requests"])}
    records.sort(key=lambda r: order[r["request_id"]])
    outcome = {
        "records": records,
        "batch_seconds": max((r["end"] for r in records), default=0.0),
        "pools": pool_stats(),
    }
    if oltp is not None:
        from premise_bench import task8_b_oltp

        outcome["b_oltp"] = {**task8_b_oltp.summary(oltp, REASONING_SECONDS), "events": oltp.events}
    return outcome


def run_on_dbos(
    method: str,
    datasource: Any,
    manifest: dict[str, Any],
    run_id: str,
    execute: Callable[[dict[str, Any]], dict[str, Any]],
    workflow_id: Callable[[dict[str, Any]], str],
    deadline: float = DEADLINE_SECONDS,
    dbos_config: dict[str, Any] | None = None,
    on_launch: Callable[[], dict[str, Any] | None] | None = None,
    record_extra: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    retry_units: str | None = None,
    b_oltp: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    One run of a method on DBOS in this process: reset the business
    database (prepare_business_database: the template, and the manifest's
    starting seats if it has any), migrate the datasource's tables on it, launch DBOS on a fresh
    system database (dbos_config adds Dory's settings for the Dory methods),
    run the manifest in run_workers (with b_oltp beside it when given),
    then destroy DBOS and drop the system
    database. The business database is left as the run ended, for
    business_check and consistency_check.

    on_launch runs right after DBOS.launch() and may return what the run
    should record (the Dory methods: the runtime's effective limits);
    record_extra(req) adds fields to that request's record after the run
    (the Dory methods: Dory's event counts). Returns run_workers' records,
    batch duration and pools, each workflow's DBOS status, whether the
    system database held exactly the run's workflow IDs, and the run's
    facts: server settings, versions, DBOS's retry policy, the reasoning
    delay, the model (llm_record, unless scripted) and the deadline.
    """

    from dbos import DBOS

    prepare_business_database(manifest)
    datasource.engine.dispose()
    datasource.run_migrations()
    system_url = create_system_database(method, run_id)
    try:
        DBOS(config={
            "name": f"task8-{method}",
            "system_database_url": system_url,
            "sys_db_pool_size": POOL_SIZE,
            "log_level": os.environ.get("DBOS_LOG_LEVEL", "WARNING"),
            **(dbos_config or {}),
        })
        DBOS.launch()
        try:
            launched = on_launch() if on_launch is not None else None
            outcome = run_workers(manifest, execute, deadline, retry_units, b_oltp=b_oltp)
            if launched:
                outcome["launch"] = launched
            outcome["workflows"] = {}
            requests = {req["request_id"]: req for req in manifest["requests"]}
            for req in manifest["requests"]:
                status = DBOS.get_workflow_status(workflow_id(req))
                outcome["workflows"][req["request_id"]] = None if status is None else status.status
            if record_extra is not None:
                for record in outcome["records"]:
                    record.update(record_extra(requests[record["request_id"]]))
        finally:
            DBOS.destroy()
            datasource.engine.dispose()
        outcome["system_database"] = system_database_workflows(
            system_url, {workflow_id(req) for req in manifest["requests"]}
        )
    finally:
        drop_system_database(system_url)
    return {
        "method": method,
        "run_id": run_id,
        "manifest_sha256": manifest.get("sha256"),
        "reasoning_seconds": REASONING_SECONDS,
        # Only the three-call variant records its call count.
        **({"reasoning_calls": REASONING_CALLS} if REASONING_CALLS != 4 else {}),
        # Only a model other than the scripted one is recorded.
        **({"llm": llm_record()} if LLM.backend != "scripted" else {}),
        "deadline_seconds": deadline,
        "server": server_settings(),
        "versions": versions(),
        "dbos_retry": dbos_retry_policy(),
        **outcome,
    }


def method_cli(
    method: str,
    run: Callable[..., dict[str, Any]],
    description: str,
    variants: tuple[str, ...] = (),
) -> None:
    """
    A method module's command line: run a manifest, write the records and
    both checks. With variants (task8_dory: dory, dory-facts), --variant
    picks one and is passed to run as variant=.

    --b-oltp SPEC (a JSON object: threads, think, mix) runs b_oltp beside
    the workers (run(..., b_oltp=SPEC)): the output then holds b_oltp's
    summary (b_oltp) and b_oltp_check, business_check counts the seats
    seat_hold holds, and each transaction is a line of
    <out's name>.b_oltp_events.jsonl.gz beside the output. Without it the
    output is as it always was.
    """

    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--deadline", type=float, default=DEADLINE_SECONDS)
    parser.add_argument("--b-oltp", type=json.loads, metavar="SPEC",
                        help='b_oltp beside the workers, e.g. {"threads": 8, "think": 1.7, "mix": {...}}')
    if variants:
        parser.add_argument("--variant", choices=variants, default=variants[0])
    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text())
    extra = {"b_oltp": args.b_oltp} if args.b_oltp is not None else {}
    if variants:
        method = args.variant
        result = run(manifest, args.run_id, args.deadline, variant=args.variant, **extra)
    else:
        result = run(manifest, args.run_id, args.deadline, **extra)
    oltp = result.get("b_oltp")
    held = None
    if oltp is not None:
        from premise_bench import task8_b_oltp

        events = oltp.pop("events")
        with gzip.open(args.out.with_name(f"{args.out.stem}.b_oltp_events.jsonl.gz"), "wt") as file:
            for event in events:
                file.write(json.dumps(event) + "\n")
        held = task8_b_oltp.held(oltp)
    result["business_check"] = business_check(TASK8_DATABASE, manifest, result["records"], held=held)
    result["consistency_check"] = consistency_check(TASK8_DATABASE, result["records"])
    if oltp is not None:
        result["b_oltp_check"] = task8_b_oltp.check(TASK8_DATABASE, manifest, oltp)
    args.out.write_text(json.dumps(result, indent=2, default=str))
    outcomes = Counter(r["outcome"] for r in result["records"])
    print(
        f"{method} {args.run_id}: {len(result['records'])} requests "
        f"({', '.join(f'{o} {n}' for o, n in sorted(outcomes.items()))}), "
        f"batch {result['batch_seconds']:.2f} s, business problems "
        f"{len(result['business_check'])}, inconsistent {len(result['consistency_check'])}"
        + (
            f"; b_oltp {oltp['transactions']} transactions ({oltp['tpm']:.0f} tpm, "
            f"{oltp['failed']} failed, {oltp['skipped']} skipped), hottest row's lambda d "
            f"{(oltp.get('hottest') or {}).get('lambda_d')}, b_oltp problems {len(result['b_oltp_check'])}"
            if oltp is not None else ""
        )
    )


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
    seats: int | None = None,
) -> dict[str, Any]:
    """
    The requests of one run: worker w's task t is request fixture
    w * requests_per_worker + t + 1, and its group comes from the policy
    and the seed. Every method of a comparison runs the same manifest.
    seats (the capacity test only) starts every requested HAT271 date with
    that many economy seats; without it the manifest has no seats key and
    the dates keep TARGET_SEATS.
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
    if seats is not None:
        if seats < 0:
            raise ValueError(f"{seats} seats")
        body["seats"] = seats
    digest = hashlib.sha256(
        json.dumps(body, sort_keys=True).encode()
    ).hexdigest()
    return {**body, "sha256": digest}


# ============================================================
# Model check
# ============================================================

VIEWS = {"full": full_view, "facts": facts_view}


def model_check(requests: int = 4, views: tuple[str, ...] = tuple(VIEWS)) -> list[dict[str, Any]]:
    """
    The configured model (LLM) on the first requests of a private
    manifest, one at a time and without DBOS, in each view (full: what
    plain, long-ssi and dory's calls see; facts: dory-facts'). Each
    request's tool calls run in one SERIALIZABLE transaction that is rolled
    back, so the business database (reset from the template first) is
    unchanged. One line per request and view: its outcome (an agent_error
    names the answer that disagreed), its time, its model usage and reply.
    """

    from sqlalchemy.orm import Session

    reset_business_database()
    manifest = make_manifest(requests, "private", seed=0, requests_per_worker=1)
    engine = sa.create_engine(database_url(TASK8_DATABASE))
    lines = []
    try:
        for name in views:
            for req in manifest["requests"]:
                with _executions_lock:
                    _trace.pop(req["request_id"], None)
                started = time.monotonic()
                with Session(engine) as session:
                    session.connection(execution_options={"isolation_level": "SERIALIZABLE"})

                    def db(tool: str, **args: Any) -> Any:
                        return TOOLS[tool](session, **args)

                    with request_deadline(), request_context(req["request_id"]):
                        try:
                            result = task8_body(req, db, reasoning_call, VIEWS[name])
                        except Exception as e:
                            why = deadline_detail(e)
                            result = ended(req, "timed_out", why) if why else ended(
                                req, "failed", f"{type(e).__name__}: {e}"
                            )
                    session.rollback()
                events = request_trace(req["request_id"])
                lines.append({
                    "view": name,
                    "request_id": req["request_id"],
                    "outcome": result["outcome"],
                    "detail": result["detail"],
                    "seconds": round(time.monotonic() - started, 3),
                    "model_usage": model_usage(events),
                    "reply": result["reply"],
                })
    finally:
        engine.dispose()
    return lines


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
    manifest_parser.add_argument(
        "--seats",
        type=int,
        help="start every requested HAT271 date with this many economy seats (the capacity test)",
    )
    manifest_parser.add_argument("--write", type=Path, required=True)

    check_parser = commands.add_parser(
        "model-check",
        help="run requests through the configured model (TASK8_LLM_*), without DBOS, rolled back",
    )
    check_parser.add_argument("--requests", type=int, default=4, help="requests per view (default 4)")
    check_parser.add_argument("--views", default=",".join(VIEWS), help="comma-separated: full, facts")
    check_parser.add_argument("--write", type=Path, help="write the lines to this JSON file")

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
            args.workers, args.policy, args.seed, args.requests_per_worker, args.seats
        )
        args.write.write_text(json.dumps(manifest, indent=2))
        print(f"{len(manifest['requests'])} requests, sha256 {manifest['sha256']}")
    elif args.command == "model-check":
        if LLM.backend == "scripted":
            raise SystemExit("TASK8_LLM is scripted, which calls no model: set TASK8_LLM=fake or real")
        views = tuple(args.views.split(","))
        unknown = set(views) - set(VIEWS)
        if unknown:
            raise SystemExit(f"unknown views: {', '.join(sorted(unknown))}")
        record = llm_record()
        print(f"{record['backend']} model {record['model']}, prompts {PROMPT_SHA256[:12]}", flush=True)
        lines = model_check(args.requests, views)
        for line in lines:
            usage = line["model_usage"]
            print(
                f"{line['view']:5} {line['request_id']}: {line['outcome']}, {line['seconds']:.2f} s, "
                f"{usage['calls']} calls, model {usage['model_seconds']:.2f} s, tokens "
                f"{usage['prompt_tokens']} + {usage['completion_tokens']}, retries {usage['retries']}"
                + (f"; {line['detail']}" if line["outcome"] != "booked" else "")
            )
        booked = sum(1 for line in lines if line["outcome"] == "booked")
        print(f"{booked} of {len(lines)} booked as task 8 expects")
        if args.write is not None:
            args.write.write_text(json.dumps({"llm": record, "lines": lines}, indent=2))
        sys.exit(0 if booked == len(lines) else 1)

# ============================================================
# Lakebase Task 8 prototype
# ============================================================

if os.getenv("TASK8_LAKEBASE") == "1":

    from uuid import uuid4
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[3] / ".env")

    if MSSQL:
        raise RuntimeError("Unset TASK8_DATABASE_URL")

    parent_url = sa.make_url(
        os.environ["NEON_DATABASE_URL"]
    ).set(drivername="postgresql+psycopg")

    if (
        not parent_url.host
        or "-pooler" in parent_url.host
        or not os.environ.get("NEON_PROJECT_ID")
    ):
        raise RuntimeError("Use the direct Lakebase URL")

    # Enable Lakebase speculation.
    DORY_EXTRA.update(
        neon_project_id=os.environ["NEON_PROJECT_ID"],
        engine_kwargs={},
        early_validation="off",
    )

    def admin_engine():
        return sa.create_engine(
            parent_url,
            isolation_level="AUTOCOMMIT",
        )

    def database_url(database):
        return parent_url.set(
            database=database
        ).render_as_string(hide_password=False)

    # The fixtures are loaded directly into a fresh Lakebase DB.
    def build_template(force=False):
        return False

    # ========================================================
    # Test Read Your Writes and isolation
    # ========================================================

    def check_ryw(engine):

        from dory import Dory, sql_session

        d = Dory(engine, **DORY_EXTRA)

        seen = []

        read = sa.text("SELECT v FROM ryw_test")

        def parent():
            with engine.connect() as conn:
                return conn.scalar(read)

        def workflow(_):

            def write():
                return sql_session().execute(
                    sa.text("UPDATE ryw_test SET v=v-20")
                ).rowcount

            # Data call 1: write 100 -> 80.
            d.data_call({}, write)

            # Data call 2: read the previous write.
            v = d.data_call(
                {},
                lambda: sql_session().scalar(read),
            )

            def reason():
                # Independently inspect the parent.
                seen.append((v, parent()))
                return v

            return d.reason_call({"v": v}, reason)

        try:
            with engine.begin() as conn:
                conn.exec_driver_sql(
                    "CREATE TABLE ryw_test (v int)"
                )
                conn.exec_driver_sql(
                    "INSERT INTO ryw_test VALUES (100)"
                )

            try:
                result = d.run(None, workflow)
                final = parent()

                print(
                    "[RYW]", seen,
                    "result", result,
                    "parent", final,
                    flush=True,
                )

                assert seen == [(80, 100)]
                assert result == 80
                assert final == 80

                print("[RYW] PASS!", flush=True)

            finally:
                with engine.begin() as conn:
                    conn.exec_driver_sql(
                        "DROP TABLE ryw_test"
                    )
        finally:
            d.close()

    # ========================================================
    # Initialize Task 8 on Lakebase
    # ========================================================

    def reset_business_database():

        global TASK8_DATABASE

        from premise_bench import airline_to_odbc as loader
        from premise_bench.task7_dory_common import source_db
        from types import SimpleNamespace

        # Reuse existing airline data loading functions.
        batches = {}

        def collect(sql, row):
            batches.setdefault(
                sql.replace("?", "%s"), []
            ).append(row)

        cursor = SimpleNamespace(
            execute=collect,
            close=lambda: None,
        )

        local = SimpleNamespace(cursor=lambda: cursor)

        for insert in (
            loader._insert_users,
            loader._insert_flights,
            loader._insert_reservations,
        ):
            insert(local, source_db)

        # Create a fresh database without dropping existing DBs.
        TASK8_DATABASE = "dory_t8_" + uuid4().hex[:12]

        print(
            "[Task8] Lakebase DB",
            TASK8_DATABASE,
            flush=True,
        )

        admin = admin_engine()

        try:
            with admin.connect() as conn:
                conn.exec_driver_sql(
                    f'CREATE DATABASE "{TASK8_DATABASE}"'
                )
        finally:
            admin.dispose()

        engine = sa.create_engine(
            database_url(TASK8_DATABASE)
        )

        try:
            print("[Task8] Loading fixtures", flush=True)

            with engine.begin() as conn:

                for sql in loader.SCHEMA_STATEMENTS:
                    conn.exec_driver_sql(sql)

                for sql, rows in batches.items():
                    conn.exec_driver_sql(sql, rows)

                add_task8_fixtures(conn, source_db)

            with engine.connect().execution_options(
                isolation_level="AUTOCOMMIT"
            ) as conn:

                for sql in VACUUM_AFTER_FIXTURES:
                    conn.exec_driver_sql(sql)

            # Optional Read Your Writes test.
            if os.getenv("TASK8_RYW") == "1":
                check_ryw(engine)

        finally:
            engine.dispose()

        print("[Task8] Fixtures ready", flush=True)

        # Trace where the booking write actually executes.
        @sa.event.listens_for(
            sa.Engine,
            "after_cursor_execute",
        )
        def audit(conn, cursor, sql, params, context, many):

            if sql.strip().lower().startswith(
                "insert into booking_audit"
            ):
                side = (
                    "parent"
                    if conn.engine.url.host == parent_url.host
                    else "child"
                )

                print(
                    "[booking_audit]",
                    side,
                    flush=True,
                )
if __name__ == "__main__":
    main()
