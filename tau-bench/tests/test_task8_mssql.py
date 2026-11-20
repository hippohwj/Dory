"""
Task 8 on SQL Server (premise_bench/task8_mssql.py): the template and its
restore, the tools' SQL, the request deadline, each protected method
booking every request with the business database and DBOS's system database
both on SQL Server, and b_oltp there: its three transactions, a conflict
with another transaction retried, and the long transaction's run with
b_oltp beside it.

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
import threading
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


# ============================================================
# b_oltp
# ============================================================

@pytest.fixture
def oltp(t8: Any) -> Any:
    """b_oltp's engine on the business database as the template has it, a workload on two private dates, and its helpers."""

    import sqlalchemy as sa

    from premise_bench import b_oltp
    from premise_bench import task8_b_oltp as tb

    t8.reset_business_database()
    engine = tb.engine(4)
    manifest = t8.make_manifest(2, "private", seed=0, requests_per_worker=2)
    workload = tb.Task8Workload(manifest)
    with engine.connect() as conn:
        workload.prepare(conn)

    class Helpers:
        date = manifest["requests"][0]["date"]

        def row(self) -> dict[str, Any]:
            with engine.connect() as conn:
                return dict(conn.execute(
                    sa.text("SELECT * FROM flight_dates WHERE flight_number = :f AND date = :d"),
                    {"f": t8.TARGET_FLIGHT, "d": self.date},
                ).mappings().one())

        def transaction(self, kind: str, **params: Any) -> tuple[Any, int, list[str | None]]:
            with engine.connect() as conn:
                return b_oltp.transaction(
                    conn, lambda c: workload.execute(c, kind, self.date, params), code_of=tb.CODE_OF
                )

        def run(self, kind: str, **params: Any) -> Any:
            outcome, retries, codes = self.transaction(kind, **params)
            assert outcome is not None and retries == 0, codes
            if outcome.outcome == "committed":
                workload.committed(kind, self.date, outcome)
            return outcome

    helpers = Helpers()
    helpers.engine, helpers.workload, helpers.tb = engine, workload, tb  # type: ignore[attr-defined]
    yield helpers
    engine.dispose()


def test_b_oltp_transactions(t8: Any, oltp: Any) -> None:
    """The three transactions' T-SQL (OUTPUT, the update lock, IN) do what PostgreSQL's do."""

    import sqlalchemy as sa

    w, date, before = oltp.workload, oltp.date, oltp.row()
    assert w.ladders[date] == [157, 174, 191, 209, 235] and w.schedule == ("19:00:00", "21:00:00")
    seats = before["available_economy"]

    assert oltp.run("seat_hold", direction="hold").fields == {"direction": "hold", "seats_after": seats - 2}
    assert oltp.row()["available_economy"] == seats - 2 and w.held[date] == 2
    assert oltp.run("seat_hold", direction="release").fields == {"direction": "release", "seats_after": seats}
    assert oltp.row()["available_economy"] == seats and w.held[date] == 0

    assert oltp.run("price_change", direction="up").fields == {"price_from": 174, "price_to": 191}
    assert oltp.run("price_change", direction="down").fields == {"price_from": 191, "price_to": 174}
    assert oltp.run("price_change", direction="down").fields == {"price_from": 174, "price_to": 157}
    assert oltp.run("price_change", direction="down").fields == {"price_from": 157, "price_to": 174}

    outcome = oltp.run("ops_retime", delay_minutes=35)
    assert outcome.fields == {"departure": f"{date}T19:35:00", "arrival": f"{date}T21:35:00"}
    after = oltp.row()
    assert {k for k in before if before[k] != after[k]} == {
        "estimated_departure_time_est", "estimated_arrival_time_est",
    }

    # With fewer than two seats a hold changes nothing and is skipped.
    with oltp.engine.begin() as conn:
        conn.execute(
            sa.text("UPDATE flight_dates SET available_economy = 1 WHERE flight_number = :f AND date = :d"),
            {"f": t8.TARGET_FLIGHT, "d": date},
        )
    skipped = oltp.run("seat_hold", direction="hold")
    assert (skipped.outcome, skipped.fields) == ("skipped", {"direction": "hold"})
    assert oltp.row()["available_economy"] == 1 and w.held[date] == 0


def test_b_oltp_retries_a_conflict(t8: Any, oltp: Any) -> None:
    """price_change against another transaction on its row, in each mode's
    own way: a conflict on memory-optimized tables (40001) and a deadlock
    under locks (40P01) are retried; with the seat rows read under update
    locks price_change waits at its read and meets no error."""

    import sqlalchemy as sa

    from premise_bench import b_oltp

    w, date, tb = oltp.workload, oltp.date, oltp.tb
    where = {"f": t8.TARGET_FLIGHT, "d": date}
    hold = sa.text(
        "UPDATE flight_dates SET available_economy = available_economy - 2 WHERE flight_number = :f AND date = :d"
    )
    seats = oltp.row()["available_economy"]

    if MEMORY:
        # The other transaction commits its change after price_change's began:
        # price_change's update of the row fails at once, and its second try commits.
        tries = []

        def work(conn: Any) -> Any:
            tries.append(1)
            if len(tries) == 1:
                conn.execute(sa.text("SELECT price_economy FROM flight_dates WHERE flight_number = :f AND date = :d"), where).all()
                with oltp.engine.begin() as other:
                    other.execute(hold, where)
            return w.execute(conn, "price_change", date, {"direction": "up"})

        with oltp.engine.connect() as conn:
            outcome, retries, codes = b_oltp.transaction(conn, work, code_of=tb.CODE_OF)
        assert (outcome.outcome, retries, codes) == ("committed", 1, ["40001"])
    else:
        # The other transaction has read the row and then changes it, while
        # price_change is between its own read and its update.
        other = oltp.engine.connect()
        other.begin()
        other.exec_driver_sql("SET DEADLOCK_PRIORITY HIGH")
        other.execute(sa.text("SELECT available_economy FROM flight_dates WHERE flight_number = :f AND date = :d"), where).all()
        done: dict[str, Any] = {}
        thread = threading.Thread(target=lambda: done.update(result=oltp.transaction("price_change", direction="up")))
        thread.start()
        time.sleep(1.0)
        assert thread.is_alive()  # waiting for the other transaction's lock
        try:
            other.execute(hold, where)
            other.commit()
        finally:
            other.close()
        thread.join(30)
        assert not thread.is_alive()
        outcome, retries, codes = done["result"]
        # Under update locks the second reader waits at its read: no deadlock.
        assert (outcome.outcome, retries, codes) == (("committed", 0, []) if UPDATE_LOCKS else ("committed", 1, ["40P01"]))

    row = oltp.row()
    assert (row["price_economy"], row["available_economy"]) == (191, seats - 2)


def test_the_long_transaction_runs_with_b_oltp(t8: Any, tmp_path: Path) -> None:
    """Four workers, two requests each, hotspot:0.9, with four b_oltp
    threads beside them: the run of task8_dbos_cc in its own process, as
    task8_compare runs it with --b-oltp-ratio 1."""

    manifest = t8.make_manifest(4, "hotspot:0.9", 0, 2)
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    out = tmp_path / "result.json"
    spec = {"threads": 4, "think": 2.0, "mix": {"seat_hold": 34, "price_change": 33, "ops_retime": 33}}
    ran = subprocess.run(
        [
            sys.executable, "-m", "premise_bench.task8_dbos_cc", "--manifest", str(tmp_path / "manifest.json"),
            "--run-id", f"mssql-oltp-{os.getpid()}", "--out", str(out), "--deadline", "120",
            "--b-oltp", json.dumps(spec),
        ],
        env={**os.environ, "TASK8_REASONING_SECONDS": "0.2"}, capture_output=True, text=True, timeout=900,
    )
    assert ran.returncode == 0, ran.stderr[-3000:]
    result = json.loads(out.read_text())
    outcomes = [r["outcome"] for r in result["records"]]
    assert set(outcomes) <= {"booked", "timed_out"} and outcomes.count("booked") >= 4, outcomes
    assert result["business_check"] == [] and result["consistency_check"] == []
    assert result["b_oltp_check"] == []
    oltp = result["b_oltp"]
    assert oltp["committed"] >= 8 and set(oltp["outcomes"]) == {"seat_hold", "price_change", "ops_retime"}
    # Whatever b_oltp met and retried is filed under the codes it retries on.
    assert set(oltp["sqlstates"]) <= ({"40001"} if MEMORY else {"40P01"}), oltp["sqlstates"]
    assert oltp["failed"] <= oltp["transactions"] // 4, (oltp["failed"], oltp["transactions"])
