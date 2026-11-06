"""
Task 8 on Dory on DBOS (task8_dory: dory and dory-facts): Dory's effective
limits, one worker ending with the same business tables as running the
requests without DBOS, a booking committed after a request's search in
prepare (dory calls the two reasoning steps after the search again,
dory-facts reuses them), a contended run that stays consistent, twenty
runs without a nondeterministic step, and the deadline.

Needs the database connect_db() uses (TAU2_POSTGRES_*), dory-dbos and
dory-core on the path; uses its own database, TASK8_DATABASE
(tau2_task8_test). DBOS is one instance per process and connect_db() reads
its database once, so run this file on its own:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m pytest -q tests/test_task8_dory.py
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
pytest.importorskip("dory")

import sqlalchemy as sa
from sqlalchemy.orm import Session

from premise_bench import task8_common as t8

# d for these tests: four reasoning calls take 0.4 s.
D = 0.1

VARIANTS = ["dory", "dory-facts"]


@pytest.fixture(scope="module")
def dory():
    try:
        t8.odbc_config()
    except RuntimeError as e:
        pytest.skip(str(e))
    t8.build_template()
    t8.reset_business_database()  # task8_dory migrates its datasource on import
    from premise_bench import task8_dory

    return task8_dory


@pytest.fixture(autouse=True)
def fresh_counters(monkeypatch):
    monkeypatch.setattr(t8, "REASONING_SECONDS", D)
    monkeypatch.setattr(t8, "_executions", Counter())
    monkeypatch.setattr(t8, "_tool_attempts", Counter())
    monkeypatch.setattr(t8, "INJECTIONS", {})


def run_id() -> str:
    return f"test-{uuid.uuid4().hex[:8]}"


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


def test_effective_limits(dory):
    outcome = dory.run(t8.make_manifest(1, "private", seed=0, requests_per_worker=1), run_id())
    limits = outcome["launch"]["dory_limits"]

    assert limits["deadline_seconds"] == t8.DEADLINE_SECONDS
    assert limits["max_attempts"] == 1000
    assert limits["max_step_executions"] == 100_000
    assert limits["progress_stall_seconds"] == t8.DEADLINE_SECONDS
    assert limits["max_validations"] is None
    assert limits["max_step_deviations"] is None
    # Kept at Dory's defaults: they bound transactions outside validate.
    assert (limits["outside_v_lock_timeout_ms"], limits["outside_v_statement_timeout_ms"]) == (2000, 10000)


@pytest.mark.parametrize("variant", VARIANTS)
def test_one_worker_ends_as_without_dbos(dory, monkeypatch, variant):
    manifest = t8.make_manifest(1, "private", seed=0)
    run_without_dbos(manifest)
    expected = t8.table_hashes(t8.TASK8_DATABASE)
    monkeypatch.setattr(t8, "_executions", Counter())

    outcome = dory.run(manifest, run_id(), variant=variant)
    records = outcome["records"]

    assert t8.table_hashes(t8.TASK8_DATABASE) == expected
    assert [r["outcome"] for r in records] == ["booked"] * 4
    assert set(outcome["workflows"].values()) == {"SUCCESS"}
    for r in records:
        assert r["reasoning"] == {stage: 1 for stage in t8.STAGES}
        assert (r["dory"]["validates"], r["dory"]["commits"], r["dory"]["repairs"]) == (1, 1, 0)
        assert r["dory"]["reasoning_runs"] == 4
    assert t8.business_check(t8.TASK8_DATABASE, manifest, records) == []
    assert t8.consistency_check(t8.TASK8_DATABASE, records) == []


@pytest.mark.parametrize("variant", VARIANTS)
def test_a_booking_after_the_search(dory, variant):
    """Another booking on the same flight/date commits right after the
    request's search in prepare. Validate finds the search changed (400 ->
    398 seats) and repair runs it again. dory calls confirm_booking and
    final_response again, since their inputs hold the exact seats;
    dory-facts reuses both, since the projection did not change. The two
    calls before the search are never redone, and the committed booking was
    made on the inventory its search saw."""

    manifest = t8.make_manifest(1, "hotspot:1", seed=0, requests_per_worker=1)
    extra = t8.make_manifest(40, "hotspot:1", seed=0)["requests"][39]
    done = []

    def after_search(request_id):
        if not done:
            done.append(book_directly(extra))

    t8.INJECTIONS["after_search"] = after_search
    outcome = dory.run(manifest, run_id(), variant=variant)
    record = outcome["records"][0]

    assert done
    assert record["outcome"] == "booked"
    assert record["search_seats"] == 398
    assert record["dory"]["deviations"] >= 1 and record["dory"]["repairs"] >= 1
    again = 2 if variant == "dory" else 1
    assert record["reasoning"] == {
        "pick_history": 1, "search_params": 1, "confirm_booking": again, "final_response": again,
    }
    if variant == "dory-facts":
        assert record["dory"]["reasoning_reused"] == 2
    assert t8.consistency_check(t8.TASK8_DATABASE, outcome["records"]) == []
    assert t8.business_check(
        t8.TASK8_DATABASE,
        {"requests": manifest["requests"] + [extra]},
        outcome["records"] + [{"request_id": extra["request_id"], "outcome": "booked"}],
    ) == []


@pytest.mark.parametrize("variant", VARIANTS)
def test_fake_model_a_booking_after_the_search(dory, monkeypatch, variant):
    """test_a_booking_after_the_search with the fake model behind the
    compute steps: the same repair (dory calls the two calls after the
    search again, dory-facts reuses them), the model's usage recorded."""

    pytest.importorskip("openai")
    monkeypatch.setattr(t8, "LLM", t8.LLMSettings(backend="fake", model=t8.FAKE_MODEL))
    manifest = t8.make_manifest(1, "hotspot:1", seed=0, requests_per_worker=1)
    extra = t8.make_manifest(40, "hotspot:1", seed=0)["requests"][39]
    done = []

    def after_search(request_id):
        if not done:
            done.append(book_directly(extra))

    t8.INJECTIONS["after_search"] = after_search
    outcome = dory.run(manifest, run_id(), variant=variant)
    record = outcome["records"][0]

    assert done
    assert outcome["llm"] == t8.llm_record() and outcome["llm"]["backend"] == "fake"
    assert record["outcome"] == "booked"
    assert record["search_seats"] == 398
    assert record["dory"]["deviations"] >= 1 and record["dory"]["repairs"] >= 1
    again = 2 if variant == "dory" else 1
    assert record["reasoning"] == {
        "pick_history": 1, "search_params": 1, "confirm_booking": again, "final_response": again,
    }
    assert record["model_usage"]["calls"] == sum(record["reasoning"].values())
    if variant == "dory-facts":
        assert record["dory"]["reasoning_reused"] == 2
    assert t8.consistency_check(t8.TASK8_DATABASE, outcome["records"]) == []
    assert t8.business_check(
        t8.TASK8_DATABASE,
        {"requests": manifest["requests"] + [extra]},
        outcome["records"] + [{"request_id": extra["request_id"], "outcome": "booked"}],
    ) == []


@pytest.mark.parametrize("variant", VARIANTS)
def test_three_calls_a_booking_after_the_search(dory, monkeypatch, variant):
    """The three-call variant: the same booking after the search, and
    repair calls only confirm_booking again (dory) or reuses it
    (dory-facts); there is no final_response call to redo."""

    monkeypatch.setattr(t8, "REASONING_CALLS", 3)
    manifest = t8.make_manifest(1, "hotspot:1", seed=0, requests_per_worker=1)
    extra = t8.make_manifest(40, "hotspot:1", seed=0)["requests"][39]
    done = []

    def after_search(request_id):
        if not done:
            done.append(book_directly(extra))

    t8.INJECTIONS["after_search"] = after_search
    outcome = dory.run(manifest, run_id(), variant=variant)
    record = outcome["records"][0]

    assert done
    assert outcome["reasoning_calls"] == 3
    assert record["outcome"] == "booked"
    assert record["search_seats"] == 398
    assert record["reply"].startswith("Your one-way economy reservation")
    assert record["dory"]["deviations"] >= 1 and record["dory"]["repairs"] >= 1
    again = 2 if variant == "dory" else 1
    assert record["reasoning"] == {
        "pick_history": 1, "search_params": 1, "confirm_booking": again, "final_response": 0,
    }
    if variant == "dory-facts":
        assert record["dory"]["reasoning_reused"] == 1
    assert t8.consistency_check(t8.TASK8_DATABASE, outcome["records"]) == []
    assert t8.business_check(
        t8.TASK8_DATABASE,
        {"requests": manifest["requests"] + [extra]},
        outcome["records"] + [{"request_id": extra["request_id"], "outcome": "booked"}],
    ) == []


@pytest.mark.parametrize("variant", VARIANTS)
def test_a_contended_run_stays_consistent(dory, monkeypatch, variant):
    monkeypatch.setattr(t8, "REASONING_SECONDS", 0.05)
    manifest = t8.make_manifest(4, "hotspot:1", seed=0)
    outcome = dory.run(manifest, run_id(), variant=variant)
    records = outcome["records"]

    assert [r["outcome"] for r in records] == ["booked"] * 16
    assert set(outcome["workflows"].values()) == {"SUCCESS"}
    assert t8.business_check(t8.TASK8_DATABASE, manifest, records) == []
    assert t8.consistency_check(t8.TASK8_DATABASE, records) == []
    for r in records:
        # The calls before the search are never redone.
        assert (r["reasoning"]["pick_history"], r["reasoning"]["search_params"]) == (1, 1)
        if variant == "dory-facts":
            assert r["reasoning"] == {stage: 1 for stage in t8.STAGES}
        else:
            assert r["reasoning"]["confirm_booking"] == r["reasoning"]["final_response"] >= 1


def test_twenty_runs_have_no_nondeterministic_step(dory, monkeypatch):
    monkeypatch.setattr(t8, "REASONING_SECONDS", 0.02)
    manifest = t8.make_manifest(1, "private", seed=0)
    for _ in range(20):
        outcome = dory.run(manifest, run_id())
        assert [r["outcome"] for r in outcome["records"]] == ["booked"] * 4, outcome["records"]
        assert all(r["dory"]["deviations"] == 0 for r in outcome["records"])


@pytest.mark.parametrize("variant", VARIANTS)
def test_the_deadline_ends_requests_cleanly(dory, monkeypatch, variant):
    """With 0.3 s per request and 0.2 s per reasoning call, every request
    reaches its deadline in its second reasoning call: timed_out, nothing
    written, no transaction left open."""

    manifest = t8.make_manifest(1, "private", seed=0)
    monkeypatch.setattr(t8, "REASONING_SECONDS", 0.2)
    outcome = dory.run(manifest, run_id(), deadline=0.3, variant=variant)

    assert [r["outcome"] for r in outcome["records"]] == ["timed_out"] * 4, outcome["records"]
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
