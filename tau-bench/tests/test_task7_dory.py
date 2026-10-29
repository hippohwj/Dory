"""The two Dory versions of task 7 on PostgreSQL, task7_dory (dory-dbos)
and task7_langgraph (dory-langgraph): one candidate's workflow at a time,
with no interference, then with a change committed during one of its
reasoning pauses.

Needs the database connect_db() uses (TAU2_POSTGRES_*, through psqlODBC)
and dory-core; each version is skipped without dory-dbos or dory-langgraph
on the path. The tests use their own database, TASK7_TEST_DATABASE
(tau2_airline_dory_test), copied for each version from a template that is
materialized from db.json once and kept.

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-langgraph:../dory-core \\
        python -m pytest -q tests/test_task7_dory.py
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

if not os.environ.get("TAU2_POSTGRES_HOST"):
    pytest.skip("needs TAU2_POSTGRES_HOST", allow_module_level=True)

pytest.importorskip("pyodbc")
pytest.importorskip("dory")

import sqlalchemy as sa

DATABASE = os.environ.get("TASK7_TEST_DATABASE", "tau2_airline_dory_test")
TEMPLATE = f"{DATABASE}_template"


@pytest.fixture(scope="module")
def common(tmp_path_factory):
    os.environ["TAU2_POSTGRES_DATABASE"] = DATABASE
    os.environ["DBOS_SYSTEM_DATABASE_URL"] = (
        f"sqlite:///{tmp_path_factory.mktemp('dbos')}/system.sqlite"
    )
    os.environ["TASK7_REASONING_SECONDS"] = "0.3"
    os.environ.pop("TASK7_DORY_DATABASE_URL", None)

    from premise_bench.odbc_db_connect import POSTGRES_ODBC_CONFIG

    if POSTGRES_ODBC_CONFIG["database"] != DATABASE:
        pytest.skip("odbc_db_connect was imported before the test set its database")

    from premise_bench import task7_dory_common

    return task7_dory_common


@pytest.fixture(scope="module", params=["dbos", "langgraph"])
def task7(request, common):
    """One version: run(workflow_id, candidate) on a fresh database."""
    from premise_bench.odbc_db_connect import POSTGRES_ODBC_CONFIG

    if request.param == "dbos":
        pytest.importorskip("dbos._dory_adapter", reason="needs dory-dbos, not the official dbos")
        reset_database(POSTGRES_ODBC_CONFIG)
        from dbos import DBOS

        from premise_bench import task7_dory

        DBOS.launch()
        yield SimpleNamespace(name="dbos", run=task7_dory.run, events=common.count_dory_events())
        DBOS.destroy(destroy_registry=True)
    else:
        pytest.importorskip("dory_langgraph")
        reset_database(POSTGRES_ODBC_CONFIG)
        from premise_bench import task7_langgraph

        runtime, graph = task7_langgraph.start()
        yield SimpleNamespace(
            name="langgraph",
            run=lambda workflow_id, candidate: task7_langgraph.run_candidate(graph, workflow_id, candidate),
            events=common.count_dory_events(),
        )
        runtime.destroy()


def reset_database(config) -> None:
    """The test database as db.json has it: a copy of the template, which
    is materialized the first time (that is slow on a distant server)."""
    url = sa.URL.create(
        "postgresql+psycopg",
        username=config["user"] or None,
        password=config["password"] or None,
        host=config["server"],
        port=config["port"],
        database=config["maintenance_database"],
    )
    engine = sa.create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            has_template = conn.scalar(
                sa.text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": TEMPLATE},
            )
            conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{DATABASE}" WITH (FORCE)'))
            if not has_template:
                from tau2.domains.airline.data_model import FlightDB
                from tau2.utils.utils import DATA_DIR

                from premise_bench.db_connect import materialize_airline_db

                db = FlightDB.load(DATA_DIR / "tau2" / "domains" / "airline" / "db.json")
                materialize_airline_db(db).close()
                # The closed ODBC session may not have ended on the server yet.
                conn.execute(
                    sa.text(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = :name AND pid <> pg_backend_pid()"
                    ),
                    {"name": DATABASE},
                )
                conn.execute(sa.text(f'CREATE DATABASE "{TEMPLATE}" TEMPLATE "{DATABASE}"'))
                conn.execute(sa.text(f'DROP DATABASE "{DATABASE}" WITH (FORCE)'))
            conn.execute(sa.text(f'CREATE DATABASE "{DATABASE}" TEMPLATE "{TEMPLATE}"'))
    finally:
        engine.dispose()


@pytest.fixture(scope="module")
def candidates(common, task7):
    found = common.load_update_candidates(5)
    assert len(found) == 5
    return found


@pytest.fixture
def business(common, task7):
    engine = sa.create_engine(common.DORY_DATABASE_URL, isolation_level="AUTOCOMMIT")
    yield engine
    engine.dispose()


def reservations(business, reservation_ids):
    with business.connect() as conn:
        rows = conn.execute(
            sa.text(
                "SELECT reservation_id, cabin, status FROM reservations "
                "WHERE reservation_id = ANY(:ids)"
            ),
            {"ids": list(reservation_ids)},
        ).all()
    return {row.reservation_id: (row.cabin, row.status) for row in rows}


def run(task7, candidate):
    workflow_id = f"test-task7-{task7.name}-{candidate['user_id']}"
    try:
        result = task7.run(workflow_id, candidate)
    except Exception as exc:
        result = exc
    return result, task7.events.of(workflow_id)


def during_reasoning(monkeypatch, common, stage_number, change):
    """Commit change() while the workflow's stage_number-th reasoning
    pause runs (1: request, 2: upgrade, 3: second upgrade)."""
    calls = []
    pause = common.sleep

    def sleep(seconds):
        calls.append(seconds)
        if len(calls) == stage_number:
            change()
        pause(seconds)

    monkeypatch.setattr(common, "sleep", sleep)
    return calls


def test_no_interference(common, task7, candidates, business):
    from tau2.domains.airline.tools import AirlineTools

    candidate = candidates[0]
    first, second = candidate["reservation_ids"]
    tools = AirlineTools(common.source_db)  # the SQL through ODBC, for comparison
    try:
        expected = common.to_json_value(tools.get_reservation_details(first))
    finally:
        tools.conn.close()

    result, counts = run(task7, candidate)

    assert not isinstance(result, Exception), result
    assert result["before"][first] == expected
    assert result["after"][first]["cabin"] == "business"
    assert reservations(business, [first, second]) == {
        first: ("business", "cancelled"),
        second: ("business", "cancelled"),
    }
    assert counts["validates"] == 1 and counts["commits"] == 1
    assert counts["deviations"] == 0 and counts["repairs"] == 0
    assert counts["reasoning_runs"] == 3


def test_baggage_change_is_repaired_and_reasoning_reused(common, task7, candidates, business, monkeypatch):
    """A change outside the decision's facts during the upgrade pause:
    validate finds the first read changed, repair reads and upgrades again
    and reuses both reasoning steps after the read, and the workflow commits."""
    candidate = candidates[1]
    first, second = candidate["reservation_ids"]

    def change():
        with business.connect() as conn:
            conn.execute(
                sa.text(
                    "UPDATE reservations SET total_baggages = total_baggages + 1 "
                    "WHERE reservation_id = :id"
                ),
                {"id": first},
            )

    during_reasoning(monkeypatch, common, 2, change)
    result, counts = run(task7, candidate)

    assert not isinstance(result, Exception), result
    assert reservations(business, [first, second]) == {
        first: ("business", "cancelled"),
        second: ("business", "cancelled"),
    }
    assert counts["deviations"] >= 1 and counts["repairs"] >= 1
    assert counts["reasoning_runs"] == 3
    assert counts["reasoning_reused"] == 2
    assert counts["commits"] == 1


def test_seats_gone_after_the_first_upgrade_leaves_nothing(common, task7, candidates, business, monkeypatch):
    """No business seats left on the first reservation's flight after its
    upgrade was prepared: the upgrade fails when validate replays it, and
    none of the workflow's writes stay (task7_isos would keep the first
    upgrade)."""
    candidate = candidates[2]
    first, second = candidate["reservation_ids"]
    with business.connect() as conn:
        flight = conn.execute(
            sa.text(
                "SELECT flight_number, date FROM reservation_flights "
                "WHERE reservation_id = :id ORDER BY flight_index LIMIT 1"
            ),
            {"id": first},
        ).one()

    def change():
        with business.connect() as conn:
            conn.execute(
                sa.text(
                    "UPDATE flight_dates SET available_business = 0 "
                    "WHERE flight_number = :number AND date = :date"
                ),
                {"number": flight.flight_number, "date": flight.date},
            )

    during_reasoning(monkeypatch, common, 3, change)
    result, counts = run(task7, candidate)

    assert isinstance(result, Exception)
    assert "BUSINESS_ERROR" in str(result)
    assert "Not enough seats" in str(result.detail)
    assert reservations(business, [first, second]) == {
        first: ("economy", None),
        second: ("economy", None),
    }
    assert counts["deviations"] >= 1
