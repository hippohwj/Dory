"""
Task 8 on SQL Server (premise_bench/task8_mssql.py): the template and its
restore, the tools' SQL, the request deadline, and each protected method
booking every request with the business database and DBOS's system database
both on SQL Server.

Set TASK8_DATABASE_URL to the server's SQLAlchemy URL
(mssql+pyodbc://USER:PASSWORD@HOST:PORT/master?driver=ODBC+Driver+18+for+SQL+Server&...);
without it these are skipped, and with it the PostgreSQL tests of the other
files are (they need TAU2_POSTGRES_HOST). The tests use the database
tau2_task8_test (TASK8_DATABASE) and its template on that server, which they
build the first time (about half a minute).

With TASK8_MSSQL_TABLES=memory the same tests run on memory-optimized
tables, SQL Server's optimistic protocol, in tau2_task8_test_occ; with
TASK8_MSSQL_UPDATE_LOCKS=1, on disk-based tables whose seat rows are read
under update locks, in tau2_task8_test_ulock.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

MEMORY = os.environ.get("TASK8_MSSQL_TABLES") == "memory"
UPDATE_LOCKS = os.environ.get("TASK8_MSSQL_UPDATE_LOCKS") == "1"
os.environ.setdefault(
    "TASK8_DATABASE",
    "tau2_task8_test_occ" if MEMORY else "tau2_task8_test_ulock" if UPDATE_LOCKS else "tau2_task8_test",
)

pytestmark = pytest.mark.skipif(
    not (os.environ.get("TASK8_DATABASE_URL") or "").startswith("mssql"),
    reason="TASK8_DATABASE_URL does not name a SQL Server",
)


@pytest.fixture(scope="module")
def t8() -> Any:
    from premise_bench import task8_common

    assert task8_common.MSSQL
    task8_common.build_template()
    return task8_common


@pytest.fixture
def session(t8: Any) -> Any:
    """A session on the business database as the template has it, rolled back afterwards."""

    import sqlalchemy as sa
    from sqlalchemy.orm import Session

    t8.reset_business_database()
    engine = sa.create_engine(t8.database_url(t8.TASK8_DATABASE))
    with Session(engine) as s:
        try:
            yield s
        finally:
            s.rollback()
    engine.dispose()


def count(session: Any, table: str) -> int:
    import sqlalchemy as sa

    return int(session.execute(sa.text(f"SELECT COUNT(*) FROM {table}")).scalar_one())


def test_the_template_holds_db_json_and_the_fixtures(t8: Any, session: Any) -> None:
    import sqlalchemy as sa

    from premise_bench import task8_mssql
    from premise_bench.task7_dory_common import source_db

    assert t8.template_version() == t8.FIXTURE_VERSION
    assert t8.build_template() is False  # kept
    groups = t8.SHARED_GROUPS + t8.PRIVATE_GROUPS
    assert count(session, "users") == len(source_db.users) + t8.REQUEST_FIXTURES
    assert count(session, "flights") == len(source_db.flights)
    assert count(session, "flight_dates") == sum(
        len(flight.dates) for flight in source_db.flights.values()
    ) + groups * len(t8.candidate_flights(source_db))
    assert count(session, "reservations") == len(source_db.reservations) + t8.REQUEST_FIXTURES
    assert count(session, "booking_audit") == 0
    # Every string column is NVARCHAR, the type the driver sends a str as.
    narrow = session.execute(sa.text(
        "SELECT TABLE_NAME, COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS"
        " WHERE TABLE_SCHEMA = 'dbo' AND DATA_TYPE IN ('varchar', 'char', 'text')"
    )).all()
    assert narrow == []
    assert t8.schemas(t8.TASK8_TEMPLATE) == ["dbo"]
    # With TASK8_MSSQL_TABLES=memory each table is behind a view of its name
    # that asks for SERIALIZABLE; with TASK8_MSSQL_UPDATE_LOCKS=1 the seat
    # rows are behind a view that reads under update locks.
    views = session.execute(sa.text(
        "SELECT v.name, m.definition FROM sys.views v JOIN sys.sql_modules m ON m.object_id = v.object_id"
    )).all()
    if UPDATE_LOCKS:
        assert [name for name, _ in views] == ["flight_dates"]
        assert "FROM dbo.flight_dates_rows WITH (UPDLOCK)" in views[0][1]
    else:
        assert len(views) == (10 if MEMORY else 0)
        assert all(f"FROM dbo.{name}_m WITH (SERIALIZABLE)" in definition for name, definition in views)
    # The run's database is the template, and comes back to it. The count
    # through an update-lock view left this session holding locks on the seat
    # rows; table_hashes reads them on another connection.
    session.rollback()
    before = t8.table_hashes(t8.TASK8_DATABASE)
    assert before == t8.table_hashes(t8.TASK8_TEMPLATE)
    session.execute(sa.text("UPDATE flight_dates SET available_economy = 1 WHERE flight_number = :f"), {"f": t8.TARGET_FLIGHT})
    session.commit()
    assert t8.table_hashes(t8.TASK8_DATABASE) != before
    session.close()
    t8.reset_business_database()
    assert t8.table_hashes(t8.TASK8_DATABASE) == before
    options = task8_mssql.server_settings(t8.TASK8_DATABASE)["business_database"]
    assert options["change_tracking"] is False  # only the Dory methods' runs turn it on
    # Memory-optimized: db.json's nine tables and booking_audit.
    assert options["memory_optimized_tables"] == (10 if MEMORY else 0)
    assert options["seat_rows_under_update_locks"] is UPDATE_LOCKS


def test_the_read_tools_and_a_seat_change(t8: Any, session: Any) -> None:
    import sqlalchemy as sa

    ids = t8.fixture_ids(1)
    user = t8.get_user_details(session, ids["customer_id"])
    assert user["reservations"] == [ids["historical_reservation_id"]]
    assert set(user["payment_methods"]) == {ids["certificate_id"], ids["credit_card_id"]}
    reservation = t8.get_reservation_details(session, ids["historical_reservation_id"])
    assert reservation["flights"][0]["flight_number"] == t8.TARGET_FLIGHT
    date = t8.group_date(0)
    found = t8.search_direct_flight(session, t8.ORIGIN, t8.DESTINATION, date)
    target = [f for f in found if f["flight_number"] == t8.TARGET_FLIGHT]
    assert len(target) == 1 and target[0]["available_seats"]["economy"] == t8.TARGET_SEATS
    # The booking's conditional decrement returns the new value (OUTPUT), or no row.
    decrement = sa.text(
        "UPDATE flight_dates SET available_economy = available_economy - :count"
        " OUTPUT inserted.available_economy"
        " WHERE flight_number = :f AND date = :d AND available_economy >= :count"
    )
    assert session.execute(decrement, {"count": 2, "f": t8.TARGET_FLIGHT, "d": date}).scalar() == t8.TARGET_SEATS - 2
    assert session.execute(decrement, {"count": t8.TARGET_SEATS, "f": t8.TARGET_FLIGHT, "d": date}).scalar() is None


def test_the_deadline_cancels_a_statement(t8: Any, session: Any) -> None:
    import sqlalchemy as sa

    with t8.request_deadline(1.2):
        t8.enforce_deadline(session)
        started = time.monotonic()
        with pytest.raises(sa.exc.DBAPIError) as cancelled:
            session.execute(sa.text("WAITFOR DELAY '00:00:06'"))
    assert time.monotonic() - started < 4  # the driver counts whole seconds, rounded up
    assert t8.sqlstate(cancelled.value) == "57014"
    assert t8.deadline_detail(cancelled.value) is not None
    session.rollback()
    with t8.request_deadline(0.0):
        with pytest.raises(t8.DeadlineExceeded):
            t8.enforce_deadline(session)
    t8.enforce_deadline(session)  # no deadline: no timeout left on the connection
    assert session.connection().connection.dbapi_connection.timeout == 0


@pytest.mark.parametrize(
    "module, variant, method",
    [
        ("task8_dbos_cc", None, "long-ssi"),
        ("task8_dory", "dory", "dory"),
        ("task8_dory", "dory-facts", "dory-facts"),
    ],
)
def test_a_method_books_every_request(t8: Any, tmp_path: Path, module: str, variant: str | None, method: str) -> None:
    """Two workers, two requests each, on one flight: a run of the method in
    its own process, as task8_compare runs it."""

    manifest = t8.make_manifest(2, "hotspot:1", 0, 2)
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    out = tmp_path / "result.json"
    command = [
        sys.executable, "-m", f"premise_bench.{module}", "--manifest", str(tmp_path / "manifest.json"),
        "--run-id", f"mssql-{os.getpid()}", "--out", str(out), "--deadline", "300",
    ]
    if variant is not None:
        command += ["--variant", variant]
    ran = subprocess.run(
        command, env={**os.environ, "TASK8_REASONING_SECONDS": "0.2"}, capture_output=True, text=True, timeout=600
    )
    assert ran.returncode == 0, ran.stderr[-3000:]
    result = json.loads(out.read_text())
    assert result["method"] == method
    assert [r["outcome"] for r in result["records"]] == ["booked"] * 4
    assert result["business_check"] == [] and result["consistency_check"] == []
    assert set(result["workflows"].values()) == {"SUCCESS"}
    assert result["system_database"]["found"] == result["system_database"]["expected"] == 4
    assert result["server"]["server"] == "SQL Server"
    # Change Tracking, which Dory's progress rule reads, is on for the Dory
    # methods only, and not with memory-optimized tables, which it does not see.
    tracked = result["server"]["business_database"]["change_tracking"]
    assert tracked is (method != "long-ssi" and not MEMORY)
    if method != "long-ssi":
        limits = result["launch"]["dory_limits"]
        # A transaction outside V gives up a lock wait early there (task8_dory.py),
        # and then waits before it tries again, as long as Dory does by default.
        assert limits["outside_v_lock_timeout_ms"] == 200
        assert limits["outside_v_lock_backoff_seconds"] == 0.2
        assert limits["outside_v_lock_backoff_max_seconds"] == 4.0
        # Without Change Tracking Dory counts; the counts are set out of the way.
        assert limits["max_validations"] == (1_000_000 if MEMORY else None)
    codes = {e["sqlstate"] for r in result["records"] for e in r["trace"] if e["kind"] == "db_error"}
    # SQL Server's errors under the codes task 8 counts: deadlocks and lock
    # timeouts under locks, the engine's checks (40001) on memory-optimized tables.
    assert codes <= ({"40001", "57014"} if MEMORY else {"40P01", "55P03", "57014"}), codes
