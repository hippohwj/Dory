"""
Task 8 as one long SERIALIZABLE transaction on DBOS (task8_dbos_cc,
long-ssi): one worker ends with the same business tables as running the
requests without DBOS, a booking committed after a request's search makes
the whole attempt run again, a contended run stays consistent, and the
deadline cancels a statement blocked on a lock.

Needs the database connect_db() uses (TAU2_POSTGRES_*) and dory-dbos on
the path; uses its own database, TASK8_DATABASE (tau2_task8_test). DBOS is
one instance per process and connect_db() reads its database once, so run
this file on its own:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m pytest -q tests/test_task8_ssi.py
"""

from __future__ import annotations

import os
import uuid
from collections import Counter

os.environ.setdefault("TASK8_DATABASE", "tau2_task8_test")

import pytest

if not os.environ.get("TAU2_POSTGRES_HOST"):
    pytest.skip("needs TAU2_POSTGRES_HOST", allow_module_level=True)
pytest.importorskip("dbos._dory_adapter", reason="needs dory-dbos")

import sqlalchemy as sa
from sqlalchemy.orm import Session

from premise_bench import task8_common as t8

# d for these tests: four reasoning calls take 0.4 s.
D = 0.1


@pytest.fixture(scope="module")
def ssi():
    try:
        t8.odbc_config()
    except RuntimeError as e:
        pytest.skip(str(e))
    t8.build_template()
    t8.reset_business_database()  # task8_dbos_cc migrates its datasource on import
    from premise_bench import task8_dbos_cc

    return task8_dbos_cc


@pytest.fixture(autouse=True)
def fresh_counters(monkeypatch):
    monkeypatch.setattr(t8, "REASONING_SECONDS", D)
    monkeypatch.setattr(t8, "_executions", Counter())
    monkeypatch.setattr(t8, "_tool_attempts", Counter())
    monkeypatch.setattr(t8, "INJECTIONS", {})


def run_id() -> str:
    return f"test-{uuid.uuid4().hex[:8]}"


def by_request(outcome: dict) -> dict[str, dict]:
    return {r["request_id"]: r for r in outcome["records"]}


def book_directly(req: dict) -> None:
    """Request req's booking, committed in a transaction of its own (no DBOS)."""

    n = int(req["request_id"].split("_")[1])
    ids = t8.fixture_ids(n)
    args = {
        "user_id": ids["customer_id"],
        "origin": t8.ORIGIN,
        "destination": t8.DESTINATION,
        "flight_type": "one_way",
        "cabin": "economy",
        "flights": [{"flight_number": t8.TARGET_FLIGHT, "date": req["date"]}],
        "passengers": [t8.customer(n), req["companion"]],
        "payment_methods": [{"payment_id": ids["certificate_id"], "amount": 2 * t8.TARGET_PRICE}],
        "total_baggages": 0,
        "nonfree_baggages": 0,
        "insurance": "no",
    }
    engine = sa.create_engine(t8.database_url(t8.TASK8_DATABASE))
    try:
        with Session(engine) as session, session.begin():
            session.connection(execution_options={"isolation_level": "SERIALIZABLE"})
            t8.book_reservation(session, args, req["request_id"], req["new_booking_id"])
    finally:
        engine.dispose()


def run_without_dbos(manifest: dict) -> None:
    """The manifest's requests one after another, each tool call committed on its own."""

    t8.reset_business_database()
    engine = sa.create_engine(t8.database_url(t8.TASK8_DATABASE))

    def db(name, **args):
        with Session(engine) as session, session.begin():
            session.connection(execution_options={"isolation_level": "SERIALIZABLE"})
            return t8.TOOLS[name](session, **args)

    try:
        for req in manifest["requests"]:
            with t8.request_context(req["request_id"]):
                assert t8.task8_body(req, db, t8.reasoning_call)["outcome"] == "booked"
    finally:
        engine.dispose()


def test_one_worker_ends_as_without_dbos(ssi):
    manifest = t8.make_manifest(1, "private", seed=0)
    run_without_dbos(manifest)
    expected = t8.table_hashes(t8.TASK8_DATABASE)

    outcome = ssi.run(manifest, run_id())
    records = outcome["records"]

    assert t8.table_hashes(t8.TASK8_DATABASE) == expected
    assert [r["outcome"] for r in records] == ["booked"] * 4
    assert set(outcome["workflows"].values()) == {"SUCCESS"}
    for r in records:
        assert r["tool_attempts"] == {"attempt": 1, **{tool: 1 for tool in t8.TOOLS}}
        # Once in this run (the run without DBOS counted its own).
        assert r["reasoning"] == {stage: 2 for stage in t8.STAGES}
    assert t8.business_check(t8.TASK8_DATABASE, manifest, records) == []
    assert t8.consistency_check(t8.TASK8_DATABASE, records) == []


def test_fake_model_in_the_long_transaction(ssi, monkeypatch):
    """The fake model's calls inside the one transaction: the same bookings, one attempt each."""

    pytest.importorskip("openai")
    monkeypatch.setattr(t8, "LLM", t8.LLMSettings(backend="fake", model=t8.FAKE_MODEL))
    manifest = t8.make_manifest(1, "private", seed=0)
    outcome = ssi.run(manifest, run_id())
    records = outcome["records"]

    assert outcome["llm"] == t8.llm_record() and outcome["llm"]["backend"] == "fake"
    assert [r["outcome"] for r in records] == ["booked"] * 4
    assert set(outcome["workflows"].values()) == {"SUCCESS"}
    for r in records:
        assert r["tool_attempts"] == {"attempt": 1, **{tool: 1 for tool in t8.TOOLS}}
        assert r["reasoning"] == {stage: 1 for stage in t8.STAGES}
        assert r["model_usage"]["calls"] == 4 and r["model_usage"]["completion_tokens"] > 0
    assert t8.business_check(t8.TASK8_DATABASE, manifest, records) == []
    assert t8.consistency_check(t8.TASK8_DATABASE, records) == []


def test_a_booking_after_the_search_reruns_the_whole_attempt(ssi):
    """Another booking on the same flight/date commits right after request
    1's search: its booking fails with 40001 before the final response, DBOS
    reruns the whole attempt with a fresh history (the three reasoning calls
    before the booking run again), and the booking it commits was made on
    the inventory its search saw."""

    manifest = t8.make_manifest(1, "hotspot:1", seed=0)
    extra = t8.make_manifest(40, "hotspot:1", seed=0)["requests"][39]
    done = []

    def after_search(request_id):
        if request_id == "request_0001" and not done:
            done.append(book_directly(extra))

    t8.INJECTIONS["after_search"] = after_search
    outcome = ssi.run(manifest, run_id())
    first = by_request(outcome)["request_0001"]

    assert done
    assert first["outcome"] == "booked"
    assert first["tool_attempts"] == {"attempt": 2, **{tool: 2 for tool in t8.TOOLS}}
    assert first["reasoning"] == {
        "pick_history": 2, "search_params": 2, "confirm_booking": 2, "final_response": 1,
    }
    assert first["search_seats"] == 398
    assert t8.consistency_check(t8.TASK8_DATABASE, outcome["records"]) == []
    assert t8.business_check(
        t8.TASK8_DATABASE,
        {"requests": manifest["requests"] + [extra]},
        outcome["records"] + [{"request_id": extra["request_id"], "outcome": "booked"}],
    ) == []


def test_three_calls_a_booking_after_the_search_reruns_the_attempt(ssi, monkeypatch):
    """The three-call variant: the attempt that fails at the booking ran the
    same three calls as in task 8; the one that commits ends right after
    its booking, with no final_response call."""

    monkeypatch.setattr(t8, "REASONING_CALLS", 3)
    manifest = t8.make_manifest(1, "hotspot:1", seed=0)
    extra = t8.make_manifest(40, "hotspot:1", seed=0)["requests"][39]
    done = []

    def after_search(request_id):
        if request_id == "request_0001" and not done:
            done.append(book_directly(extra))

    t8.INJECTIONS["after_search"] = after_search
    outcome = ssi.run(manifest, run_id())
    records = by_request(outcome)
    first = records["request_0001"]

    assert done
    assert outcome["reasoning_calls"] == 3
    assert first["outcome"] == "booked"
    assert first["tool_attempts"] == {"attempt": 2, **{tool: 2 for tool in t8.TOOLS}}
    assert first["reasoning"] == {
        "pick_history": 2, "search_params": 2, "confirm_booking": 2, "final_response": 0,
    }
    assert first["search_seats"] == 398
    assert all(r["reasoning"]["final_response"] == 0 for r in records.values())
    assert t8.consistency_check(t8.TASK8_DATABASE, outcome["records"]) == []
    assert t8.business_check(
        t8.TASK8_DATABASE,
        {"requests": manifest["requests"] + [extra]},
        outcome["records"] + [{"request_id": extra["request_id"], "outcome": "booked"}],
    ) == []


def test_a_contended_run_stays_consistent(ssi, monkeypatch):
    monkeypatch.setattr(t8, "REASONING_SECONDS", 0.05)
    manifest = t8.make_manifest(4, "hotspot:1", seed=0)
    outcome = ssi.run(manifest, run_id())
    records = outcome["records"]

    assert [r["outcome"] for r in records] == ["booked"] * 16
    assert set(outcome["workflows"].values()) == {"SUCCESS"}
    assert t8.business_check(t8.TASK8_DATABASE, manifest, records) == []
    assert t8.consistency_check(t8.TASK8_DATABASE, records) == []
    for r in records:
        # Every attempt runs the three calls before the booking; an attempt
        # that fails at the booking never reaches the final response.
        attempts = r["tool_attempts"]["attempt"]
        assert {s: n for s, n in r["reasoning"].items() if s != "final_response"} == {
            "pick_history": attempts, "search_params": attempts, "confirm_booking": attempts,
        }
        assert 1 <= r["reasoning"]["final_response"] <= attempts


def test_the_deadline_cancels_a_blocked_statement(ssi):
    """The booking blocks on a row lock another transaction holds: at the
    deadline the statement is cancelled (57014), the attempt rolls back, DBOS
    does not rerun it, and no transaction of the request is left open."""

    manifest = t8.make_manifest(1, "hotspot:1", seed=0, requests_per_worker=1)
    req = manifest["requests"][0]
    engine = sa.create_engine(t8.database_url(t8.TASK8_DATABASE))
    holder = None

    def after_search(request_id):
        nonlocal holder
        if holder is None:
            holder = engine.connect()
            holder.begin()
            holder.execute(
                sa.text(
                    "UPDATE flight_dates SET available_economy = available_economy "
                    "WHERE flight_number = :f AND date = :d"
                ),
                {"f": t8.TARGET_FLIGHT, "d": req["date"]},
            )

    t8.INJECTIONS["after_search"] = after_search
    try:
        outcome = ssi.run(manifest, run_id(), deadline=1.0)
        record = outcome["records"][0]

        assert record["outcome"] == "timed_out"
        assert "statement cancelled at the deadline" in record["detail"]
        assert record["tool_attempts"]["attempt"] == 1
        assert 0.9 < record["latency"] < 2.5
        open_transactions = holder.execute(
            sa.text(
                "SELECT count(*) FROM pg_stat_activity "
                "WHERE datname = :name AND xact_start IS NOT NULL AND pid <> pg_backend_pid()"
            ),
            {"name": t8.TASK8_DATABASE},
        ).scalar()
        assert open_transactions == 0
    finally:
        if holder is not None:
            holder.rollback()
            holder.close()
        engine.dispose()

    assert t8.business_check(t8.TASK8_DATABASE, manifest, outcome["records"]) == []
