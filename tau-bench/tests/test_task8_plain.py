"""
Task 8 on plain DBOS (task8_isos): one worker's requests end to end, two
runs that each execute, a booking committed between a request's search
and its booking, two bookings at once, and the deadline.

Needs the database connect_db() uses (TAU2_POSTGRES_*) and dory-dbos on
the path; uses its own database, TASK8_DATABASE (tau2_task8_test). DBOS is
one instance per process and connect_db() reads its database once, so run
this file on its own:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m pytest -q tests/test_task8_plain.py
"""

from __future__ import annotations

import os
import threading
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

# d for these tests: four reasoning calls take 0.8 s.
D = 0.2


@pytest.fixture(scope="module")
def plain():
    try:
        t8.odbc_config()
    except RuntimeError as e:
        pytest.skip(str(e))
    t8.build_template()
    t8.reset_business_database()  # task8_isos migrates its datasource on import
    from premise_bench import task8_isos

    return task8_isos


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


def once_each() -> dict[str, int]:
    return {stage: 1 for stage in t8.STAGES}


def book_directly(req: dict) -> None:
    """Request req's booking, committed in a transaction of its own (no DBOS)."""

    ids = t8.fixture_ids(int(req["request_id"].split("_")[1]))
    person, companion = t8.customer(int(ids["customer_id"].split("_")[1])), req["companion"]
    args = {
        "user_id": ids["customer_id"],
        "origin": t8.ORIGIN,
        "destination": t8.DESTINATION,
        "flight_type": "one_way",
        "cabin": "economy",
        "flights": [{"flight_number": t8.TARGET_FLIGHT, "date": req["date"]}],
        "passengers": [person, companion],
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


def test_one_worker_books_every_request(plain):
    manifest = t8.make_manifest(1, "private", seed=0)
    outcome = plain.run(manifest, run_id())
    records = outcome["records"]

    assert [r["outcome"] for r in records] == ["booked"] * 4
    assert set(outcome["workflows"].values()) == {"SUCCESS"}
    for r in records:
        assert r["reasoning"] == once_each()
        assert r["tool_attempts"] == {tool: 1 for tool in t8.TOOLS}
        assert r["latency"] >= 4 * D
    assert t8.business_check(t8.TASK8_DATABASE, manifest, records) == []
    assert t8.consistency_check(t8.TASK8_DATABASE, records) == []


def test_three_calls_one_worker_books_every_request(plain, monkeypatch):
    """The three-call variant: three reasoning calls, no final_response, a reply all the same."""

    monkeypatch.setattr(t8, "REASONING_CALLS", 3)
    manifest = t8.make_manifest(1, "private", seed=0)
    outcome = plain.run(manifest, run_id())
    records = outcome["records"]

    assert outcome["reasoning_calls"] == 3
    assert [r["outcome"] for r in records] == ["booked"] * 4
    assert set(outcome["workflows"].values()) == {"SUCCESS"}
    for r in records:
        assert r["reasoning"] == {**once_each(), "final_response": 0}
        assert r["reply"].startswith("Your one-way economy reservation")
        assert r["latency"] >= 3 * D
    assert t8.business_check(t8.TASK8_DATABASE, manifest, records) == []
    assert t8.consistency_check(t8.TASK8_DATABASE, records) == []


def test_fake_model_books_every_request(plain, monkeypatch):
    """The fake model (dory.FakeLLMServer through the openai client): the
    same bookings, each call at least d, the model and its usage recorded."""

    pytest.importorskip("openai")
    monkeypatch.setattr(t8, "LLM", t8.LLMSettings(backend="fake", model=t8.FAKE_MODEL))
    manifest = t8.make_manifest(1, "private", seed=0)
    outcome = plain.run(manifest, run_id())
    records = outcome["records"]

    assert outcome["llm"] == t8.llm_record() and outcome["llm"]["backend"] == "fake"
    assert [r["outcome"] for r in records] == ["booked"] * 4
    assert set(outcome["workflows"].values()) == {"SUCCESS"}
    for r in records:
        assert r["reasoning"] == once_each()
        assert r["reply"].startswith("Your one-way economy reservation")
        assert r["model_usage"]["calls"] == 4 and r["model_usage"]["prompt_tokens"] > 0
        assert r["model_usage"]["retries"] == r["model_usage"]["errors"] == 0
        assert r["latency"] >= 4 * D
    assert t8.business_check(t8.TASK8_DATABASE, manifest, records) == []
    assert t8.consistency_check(t8.TASK8_DATABASE, records) == []


def test_two_runs_each_execute(plain):
    """A fresh system database and run-scoped workflow IDs: the second run
    of the same manifest runs every request again, nothing is replayed."""

    manifest = t8.make_manifest(1, "private", seed=0)
    first = plain.run(manifest, run_id())
    second = plain.run(manifest, run_id())

    assert first["run_id"] != second["run_id"]
    for outcome in (first, second):
        assert [r["outcome"] for r in outcome["records"]] == ["booked"] * 4
        assert all(r["latency"] >= 4 * D for r in outcome["records"])
    assert t8.business_check(t8.TASK8_DATABASE, manifest, second["records"]) == []
    # Counted over both runs: every reasoning call ran once in each.
    assert all(r["reasoning"] == {stage: 2 for stage in t8.STAGES} for r in second["records"])


def test_a_booking_between_search_and_booking(plain):
    """Another booking on the same flight/date commits right after request
    1's search: plain books from 398 seats after deciding on 400, without
    rerunning any reasoning, and only the consistency check sees it."""

    manifest = t8.make_manifest(1, "hotspot:1", seed=0)
    extra = t8.make_manifest(40, "hotspot:1", seed=0)["requests"][39]
    assert {r["target_group"] for r in manifest["requests"]} == {extra["target_group"]} == {0}
    done = []

    def after_search(request_id):
        if request_id == "request_0001" and not done:
            done.append(book_directly(extra))

    t8.INJECTIONS["after_search"] = after_search
    outcome = plain.run(manifest, run_id())
    records = by_request(outcome)

    assert done
    assert records["request_0001"]["outcome"] == "booked"
    assert records["request_0001"]["reasoning"] == once_each()
    assert records["request_0001"]["tool_attempts"]["book_reservation"] == 1
    assert t8.consistency_check(t8.TASK8_DATABASE, outcome["records"]) == [
        {"request_id": "request_0001", "search_seats": 400, "seats_before": 398},
    ]
    assert t8.business_check(
        t8.TASK8_DATABASE,
        {"requests": manifest["requests"] + [extra]},
        outcome["records"] + [{"request_id": extra["request_id"], "outcome": "booked"}],
    ) == []


def test_two_bookings_at_once_rerun_only_the_booking(plain):
    """Requests 1 and 5 (one per worker, same flight/date) both take their
    snapshot before either books: DBOS reruns a booking transaction that
    failed with 40001, and no reasoning call runs again."""

    manifest = t8.make_manifest(2, "hotspot:1", seed=0)
    barrier = threading.Barrier(2)
    waited = set()

    def booking_snapshot(request_id, session):
        if request_id in ("request_0001", "request_0005") and request_id not in waited:
            waited.add(request_id)
            barrier.wait(timeout=30)

    t8.INJECTIONS["booking_snapshot"] = booking_snapshot
    outcome = plain.run(manifest, run_id())
    records = by_request(outcome)

    assert waited == {"request_0001", "request_0005"}
    assert [r["outcome"] for r in outcome["records"]] == ["booked"] * 8
    pair = [records["request_0001"], records["request_0005"]]
    assert max(r["tool_attempts"]["book_reservation"] for r in pair) >= 2
    for r in pair:
        assert r["reasoning"] == once_each()
        assert {t: n for t, n in r["tool_attempts"].items() if t != "book_reservation"} == {
            "get_user_details": 1, "get_reservation_details": 1, "search_direct_flight": 1,
        }
    rerun = [r["request_id"] for r in pair if r["tool_attempts"]["book_reservation"] >= 2]
    flagged = {m["request_id"] for m in t8.consistency_check(t8.TASK8_DATABASE, outcome["records"])}
    assert set(rerun) <= flagged
    assert t8.business_check(t8.TASK8_DATABASE, manifest, outcome["records"]) == []


def test_the_deadline_ends_requests_cleanly(plain):
    """With 0.3 s per request and 0.2 s per reasoning call, every request
    times out in its second reasoning call: nothing is written and no
    transaction is left open."""

    manifest = t8.make_manifest(1, "private", seed=0)
    outcome = plain.run(manifest, run_id(), deadline=0.3)

    assert [r["outcome"] for r in outcome["records"]] == ["timed_out"] * 4
    assert set(outcome["workflows"].values()) == {"ERROR"}
    assert t8.business_check(t8.TASK8_DATABASE, manifest, outcome["records"]) == []
    engine = t8.admin_engine()
    try:
        with engine.connect() as conn:
            open_transactions = conn.scalar(
                sa.text(
                    "SELECT count(*) FROM pg_stat_activity "
                    "WHERE datname = :name AND xact_start IS NOT NULL"
                ),
                {"name": t8.TASK8_DATABASE},
            )
    finally:
        engine.dispose()
    assert open_transactions == 0
