"""
Dory on task 7 on PostgreSQL, task7_langgraph (dory-langgraph): one
candidate's workflow at a time, with no interference, then with a change
committed during one of its reasoning pauses.

Needs the database connect_db() uses (TAU2_POSTGRES_*, through psqlODBC)
and dory-core; skipped without dory-langgraph on the path. The tests use
their own database, TASK7_TEST_DATABASE (tau2_airline_dory_test), copied
from a template that is materialized from db.json once and kept.

    PYTHONPATH=src:external/tau2-bench/src:../dory-langgraph:../dory-core:../toolspec \\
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
def common():
    os.environ["TAU2_POSTGRES_DATABASE"] = DATABASE
    os.environ["TASK7_REASONING_SECONDS"] = "0.3"
    os.environ.pop("TASK7_DORY_DATABASE_URL", None)

    from premise_bench.odbc_db_connect import POSTGRES_ODBC_CONFIG

    if POSTGRES_ODBC_CONFIG["database"] != DATABASE:
        pytest.skip("odbc_db_connect was imported before the test set its database")

    from premise_bench import task7_dory_common

    return task7_dory_common


@pytest.fixture(scope="module")
def task7(common):
    """run(workflow_id, candidate) on a fresh database."""
    pytest.importorskip("dory_langgraph")
    common.reset_from_template(TEMPLATE)
    from premise_bench import task7_langgraph

    runtime, graph = task7_langgraph.start()
    yield SimpleNamespace(
        name="langgraph",
        run=lambda workflow_id, candidate: task7_langgraph.run_candidate(graph, workflow_id, candidate),
        events=common.count_dory_events(),
    )
    runtime.close()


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


def test_a_baggage_change_costs_no_reasoning(common, task7, candidates, business, monkeypatch):
    """A change outside the decision's facts during the upgrade pause: no
    reasoning request has it, so V commits on the current data with the
    recorded reasoning, and nothing is repaired."""
    candidate = candidates[1]
    first, second = candidate["reservation_ids"]
    with business.connect() as conn:
        before = conn.execute(
            sa.text("SELECT total_baggages FROM reservations WHERE reservation_id = :id"), {"id": first}
        ).scalar_one()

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
    with business.connect() as conn:
        bags = conn.execute(
            sa.text("SELECT total_baggages FROM reservations WHERE reservation_id = :id"), {"id": first}
        ).scalar_one()
    assert bags == before + 1  # the other's change stays
    assert counts["deviations"] == 0
    assert counts["reasoning_runs"] == 3
    assert counts["commits"] == 1


def test_seats_gone_after_the_first_upgrade_leaves_nothing(common, task7, candidates, business, monkeypatch):
    """No business seats left on the first reservation's flight after its
    upgrade ran outside V: the upgrade fails when it runs again, and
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
    assert "Not enough seats" in str(result)
    assert reservations(business, [first, second]) == {
        first: ("economy", None),
        second: ("economy", None),
    }
    assert counts["commits"] == 0
