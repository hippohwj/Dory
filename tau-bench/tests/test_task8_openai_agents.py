"""
Task 8 on the OpenAI Agents SDK (task8_openai_agents): plain, long-ssi and dory,
each request an agent run of five model calls and four tool calls, with the
fake model. The first call only asks for the profile and is not held to d.
The program is written as dory-openai-agents' example is (build, dory_runner).

- one worker's requests end to end: every booking effect, both checks;
- private inventory, 4 workers x 2 requests: every method ends with the
  same business tables;
- a booking committed right after a request's search: plain reruns no model
  call, long-ssi the four before the booking, dory the two after the search;
- a small contended run, 4 workers x 2 requests, h = 1: every request
  completes, the protected methods are consistent and plain is not;
- a row that other transactions write all the time (PostgreSQL): plain and
  dory book, each locking the row at its transaction's beginning;
- capacity, 3 seats and 4 two-passenger requests on group 0: exactly one
  booking per method;
- the deadline ends requests cleanly;
- the first call's own least time (TASK8_LOOKUP_SECONDS);
- dory-c2a and dory-c2, views and handles (@observed): every request
  booked; a booking right after the search costs neither a repair; a fare
  changed there costs c2a the two calls after the search and c2 nothing,
  its charge and reply being V's fare; plain and long-ssi calling the same
  tools, and plain's handle keeping its own transaction's fare;
- the runner (task8_openai_agents_compare): a small matrix, every run valid.

The methods run in this process (no DBOS, so several can). On PostgreSQL
they need the database connect_db() uses (TAU2_POSTGRES_*); with
TASK8_DATABASE_URL naming a SQL Server they run there instead. Either way
they use a database of their own, TASK8_DATABASE (tau2_task8_agents_test),
and its template, which they build the first time. On SQL Server's locks a
booking cannot commit while a long transaction has read its row, so that
case is left out there. From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-dbos:../dory-core:../toolspec \\
        python -m pytest -q tests/test_task8_openai_agents.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ.setdefault("TASK8_DATABASE", "tau2_task8_agents_test")

import pytest

MSSQL = (os.environ.get("TASK8_DATABASE_URL") or "").startswith("mssql")
if not MSSQL and not os.environ.get("TAU2_POSTGRES_HOST"):
    pytest.skip("needs TAU2_POSTGRES_HOST, or a SQL Server in TASK8_DATABASE_URL", allow_module_level=True)
pytest.importorskip("agents", reason="needs openai-agents")
pytest.importorskip("dory_openai_agents", reason="needs dory-openai-agents")

import sqlalchemy as sa
from sqlalchemy.orm import Session

from premise_bench import task8_common as t8

TAU_BENCH = Path(__file__).resolve().parents[1]
PROTECTED = ("long-ssi", "dory")

# d for these tests: a request's four reasoning calls take 0.4 s.
D = 0.1


@pytest.fixture(scope="module")
def agents():
    if not MSSQL:
        try:
            t8.odbc_config()
        except RuntimeError as e:
            pytest.skip(str(e))
    t8.build_template()
    from premise_bench import task8_openai_agents

    return task8_openai_agents


@pytest.fixture(autouse=True)
def fresh_counters(monkeypatch):
    monkeypatch.setattr(t8, "REASONING_SECONDS", D)
    monkeypatch.setattr(t8, "_executions", Counter())
    monkeypatch.setattr(t8, "_tool_attempts", Counter())
    monkeypatch.setattr(t8, "INJECTIONS", {})


VARIANTS = ("plain", "long-ssi", "dory")


def run_id() -> str:
    return f"test-{uuid.uuid4().hex[:8]}"


def once_each(agents) -> dict[str, int]:
    return {stage: 1 for stage in agents.STAGES}


def book_directly(req: dict) -> None:
    """Request req's booking, committed in a transaction of its own (no
    agent), on a thread of its own: it stands for another process, and the
    tests call it from a hook of the request's run, where a Dory run takes
    no database session."""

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

    def book() -> None:
        engine = sa.create_engine(t8.database_url(t8.TASK8_DATABASE))
        try:
            with Session(engine) as session, session.begin():
                session.connection(execution_options={"isolation_level": "SERIALIZABLE"})
                t8.book_reservation(session, args, req["request_id"], req["new_booking_id"])
        finally:
            engine.dispose()

    with ThreadPoolExecutor(max_workers=1) as other:
        other.submit(book).result()


@pytest.mark.parametrize("variant", VARIANTS)
def test_one_worker_books_every_request(agents, variant):
    manifest = t8.make_manifest(1, "private", seed=0, requests_per_worker=2)
    outcome = agents.run(manifest, run_id(), variant=variant)
    records = outcome["records"]

    assert outcome["framework"] == "openai-agents" and outcome["method"] == variant
    assert [r["outcome"] for r in records] == ["booked"] * 2, records
    assert set(outcome["workflows"].values()) == {"SUCCESS"}
    assert outcome["system_database"] == {"expected": 2, "found": 2, "missing": [], "unexpected": []}
    for r in records:
        assert r["reasoning"] == once_each(agents)  # five model calls
        assert r["model_usage"]["calls"] == 5
        assert r["latency"] >= 4 * D
        # The first call only chooses the tool: it is not held to d, the four after it are.
        seconds = {e["stage"]: e["seconds"] for e in r["trace"] if e["kind"] == "reason"}
        assert all(seconds[stage] >= D for stage in t8.STAGES), seconds
        assert seconds["lookup_user"] < min(seconds[stage] for stage in t8.STAGES), seconds
        assert r["search_seats"] == t8.TARGET_SEATS and len(r["booking"]["passengers"]) == 2
        assert r["reply"].startswith("Your one-way economy reservation")
        tools = {tool: r["tool_attempts"][tool] for tool in t8.TOOLS}
        if variant == "dory":
            # Once outside V, once in V, and once more for each db tool after it:
            # each of them follows a model call, so early validation reads
            # everything before it again.
            assert tools == {
                "get_user_details": 5,
                "get_reservation_details": 4,
                "search_direct_flight": 3,
                "book_reservation": 2,
            }
            assert (r["dory"]["validates"], r["dory"]["repairs"], r["dory"]["reasoning_runs"]) == (1, 0, 5)
            assert r["dory"]["status"] == "SUCCESS"
        else:
            assert tools == {tool: 1 for tool in t8.TOOLS}
        if variant == "long-ssi":
            assert r["tool_attempts"]["attempt"] == 1
    assert t8.business_check(t8.TASK8_DATABASE, manifest, records) == []
    assert t8.consistency_check(t8.TASK8_DATABASE, records) == []


@pytest.mark.parametrize("variant", ("plain", "dory"))
def test_a_request_whose_model_asks_for_no_tool(agents, monkeypatch, variant):
    """A model may answer at once (a real one sometimes does). With Dory
    such a request is a workflow too: its one model call is the only step."""
    monkeypatch.setattr(agents, "fake_answer", lambda request: "I cannot help with that.")
    manifest = t8.make_manifest(1, "private", seed=0, requests_per_worker=1)
    outcome = agents.run(manifest, run_id(), variant=variant)
    [record] = outcome["records"]

    assert record["outcome"] == "agent_error" and record["reply"] == "I cannot help with that."
    assert not any(record["tool_attempts"].values())
    assert set(outcome["workflows"].values()) == {"SUCCESS"}
    assert outcome["system_database"] == {"expected": 1, "found": 1, "missing": [], "unexpected": []}


def test_private_inventory_ends_with_the_same_tables(agents, monkeypatch):
    monkeypatch.setattr(t8, "REASONING_SECONDS", 0.05)
    manifest = t8.make_manifest(4, "private", seed=0, requests_per_worker=2)
    hashes = {}
    for variant in VARIANTS:
        outcome = agents.run(manifest, run_id(), variant=variant)
        records = outcome["records"]
        assert Counter(r["outcome"] for r in records) == {"booked": 8}, (variant, records)
        assert t8.business_check(t8.TASK8_DATABASE, manifest, records) == [], variant
        assert t8.consistency_check(t8.TASK8_DATABASE, records) == [], variant
        hashes[variant] = t8.table_hashes(t8.TASK8_DATABASE)

    first = hashes["plain"]
    assert "booking_audit" in first and "reservations" in first
    for variant, tables in hashes.items():
        assert tables == first, (variant, {t for t in tables if tables[t] != first.get(t)})


@pytest.mark.parametrize("variant", VARIANTS)
def test_a_booking_after_the_search(agents, variant):
    """Another booking on the same flight/date commits right after the
    request's search. plain books from the 398 seats left, on a search
    that saw 400, and reruns nothing. long-ssi's booking meets the
    serialization failure, and the whole run starts again: the four model
    calls before the booking. Dory finds the search changed before the
    booking (early validation), and repair runs it again, and with it
    confirm_booking, whose input holds the exact seats. The reply is
    written once."""

    if MSSQL and variant == "long-ssi":
        pytest.skip("under SQL Server's locks the other booking waits for the long transaction")
    manifest = t8.make_manifest(1, "hotspot:1", seed=0, requests_per_worker=1)
    extra = t8.make_manifest(40, "hotspot:1", seed=0)["requests"][39]
    done = []

    def after_search(request_id):
        if not done:
            done.append(book_directly(extra))

    t8.INJECTIONS["after_search"] = after_search
    outcome = agents.run(manifest, run_id(), variant=variant)
    record = outcome["records"][0]

    assert done
    assert record["outcome"] == "booked", record
    once = once_each(agents)
    if variant == "plain":
        assert record["reasoning"] == once
        assert record["search_seats"] == 400
        assert len(t8.consistency_check(t8.TASK8_DATABASE, outcome["records"])) == 1
    else:
        assert record["search_seats"] == 398
        assert t8.consistency_check(t8.TASK8_DATABASE, outcome["records"]) == []
    if variant == "long-ssi":
        assert record["tool_attempts"]["attempt"] == 2
        assert record["reasoning"] == {**{stage: 2 for stage in agents.STAGES}, "final_response": 1}
        assert record["serialization_failures"]["total"] == 1
    if variant == "dory":
        assert record["dory"]["repairs"] >= 1
        assert record["reasoning"] == {**once, "confirm_booking": 2}
    assert t8.business_check(
        t8.TASK8_DATABASE,
        {"requests": manifest["requests"] + [extra]},
        outcome["records"] + [{"request_id": extra["request_id"], "outcome": "booked"}],
    ) == []


@pytest.mark.parametrize("variant", VARIANTS)
def test_a_contended_run(agents, monkeypatch, variant):
    monkeypatch.setattr(t8, "REASONING_SECONDS", 0.2)
    manifest = t8.make_manifest(4, "hotspot:1", seed=0, requests_per_worker=2)
    assert {r["target_group"] for r in manifest["requests"]} == {0}
    outcome = agents.run(manifest, run_id(), variant=variant)
    records = outcome["records"]

    assert Counter(r["outcome"] for r in records) == {"booked": 8}, records
    assert set(outcome["workflows"].values()) == {"SUCCESS"}
    assert t8.business_check(t8.TASK8_DATABASE, manifest, records) == []
    inconsistent = t8.consistency_check(t8.TASK8_DATABASE, records)
    if variant == "plain":
        # The first four requests search 400 seats together, and three of
        # them book after another's booking: their searches are stale.
        assert len(inconsistent) >= 1
        assert all(r["reasoning"] == once_each(agents) for r in records)
    else:
        assert inconsistent == []
    if variant == "long-ssi" and not MSSQL:
        assert any(r["tool_attempts"]["attempt"] > 1 for r in records)
    if variant == "dory":
        for r in records:
            # The calls before the search are never redone.
            first = [r["reasoning"][s] for s in ("lookup_user", "pick_history", "search_params")]
            assert first == [1, 1, 1], r["reasoning"]
            # A run that finds the search changed at the booking ends there, before the reply.
            assert r["reasoning"]["confirm_booking"] >= r["reasoning"]["final_response"] >= 1


@pytest.mark.skipif(MSSQL, reason="SQL Server's transactions need no lock of their own here")
@pytest.mark.parametrize("variant", ("plain", "dory"))
def test_a_row_that_other_transactions_write_all_the_time(agents, variant):
    """Short transactions change a column of the request's row that no
    request reads, one after another. The booking locks the row at the
    beginning of its transaction, plain's own and Dory's, so
    it books; without that Dory's transactions, which run the calls before
    the booking first, find the row changed every time."""

    manifest = t8.make_manifest(1, "private", seed=0, requests_per_worker=1)
    [request] = manifest["requests"]
    done = threading.Event()

    def write() -> int:
        engine = sa.create_engine(t8.database_url(t8.TASK8_DATABASE), isolation_level="SERIALIZABLE")
        writes = 0
        statement = sa.text(
            "UPDATE flight_dates SET estimated_departure_time_est = :v WHERE flight_number = :f AND date = :d"
        )
        try:
            while not done.is_set():
                try:
                    with engine.begin() as conn:
                        conn.execute(statement, {"v": str(writes), "f": t8.TARGET_FLIGHT, "d": request["date"]})
                    writes += 1
                except sa.exc.DBAPIError:  # a conflict, or the database is not there yet
                    pass
                done.wait(0.001)
        finally:
            engine.dispose()
        return writes

    with ThreadPoolExecutor(max_workers=1) as other:
        writer = other.submit(write)
        try:
            outcome = agents.run(manifest, run_id(), deadline=20, variant=variant)
        finally:
            done.set()
        assert writer.result() > 100
    assert [r["outcome"] for r in outcome["records"]] == ["booked"], outcome["records"]
    assert outcome["records"][0]["reasoning"] == once_each(agents)
    assert t8.business_check(t8.TASK8_DATABASE, manifest, outcome["records"]) == []
    assert t8.consistency_check(t8.TASK8_DATABASE, outcome["records"]) == []


@pytest.mark.parametrize("variant", VARIANTS)
def test_capacity(agents, monkeypatch, variant):
    """3 seats, 4 requests for two passengers each on group 0's date."""

    monkeypatch.setattr(t8, "REASONING_SECONDS", 0.2)
    manifest = t8.make_manifest(4, "hotspot:1", seed=0, requests_per_worker=1, seats=3)
    date = t8.group_date(0)
    assert {r["date"] for r in manifest["requests"]} == {date}
    at_confirm = f"not enough seats on {t8.TARGET_FLIGHT} on {date}"  # the model declined
    at_booking = f"not enough seats on flight {t8.TARGET_FLIGHT}"     # book_reservation refused

    outcome = agents.run(manifest, run_id(), variant=variant)
    records = outcome["records"]
    assert Counter(r["outcome"] for r in records) == {"booked": 1, "rejected": 3}, records
    assert t8.business_check(t8.TASK8_DATABASE, manifest, records) == []
    booked = next(r for r in records if r["outcome"] == "booked")
    assert booked["search_seats"] == 3 and len(booked["booking"]["passengers"]) == 2
    for r in records:
        if r["outcome"] != "rejected":
            continue
        assert r["reply"], r
        assert at_confirm in r["detail"] or r["detail"] == at_booking, r["detail"]
        if variant in PROTECTED and not (MSSQL and variant == "long-ssi"):
            # The decision was made on the inventory left after the booking.
            assert at_confirm in r["detail"] and r["search_seats"] == 1, r
    if variant in PROTECTED:
        assert t8.consistency_check(t8.TASK8_DATABASE, records) == []


@pytest.mark.parametrize("variant", VARIANTS)
def test_the_deadline_ends_requests_cleanly(agents, monkeypatch, variant):
    """With 0.3 s per request and 0.2 s per reasoning call, every request
    reaches its deadline in its second reasoning call: timed_out, nothing
    written, no transaction left open."""

    manifest = t8.make_manifest(1, "private", seed=0, requests_per_worker=2)
    monkeypatch.setattr(t8, "REASONING_SECONDS", 0.2)
    outcome = agents.run(manifest, run_id(), deadline=0.3, variant=variant)

    assert [r["outcome"] for r in outcome["records"]] == ["timed_out"] * 2, outcome["records"]
    # Dory's workflow is cancelled at the request's deadline, or ends at its own.
    ended = {"CANCELLED", "ERROR"} if variant == "dory" else {"ERROR"}
    assert set(outcome["workflows"].values()) <= ended
    assert outcome["system_database"]["missing"] == outcome["system_database"]["unexpected"] == []
    assert t8.business_check(t8.TASK8_DATABASE, manifest, outcome["records"]) == []
    if MSSQL:
        return
    engine = t8.admin_engine()
    try:
        with engine.connect() as conn:
            open_transactions = conn.execute(
                sa.text(
                    "SELECT backend_type, state, clock_timestamp() - xact_start AS age, query "
                    "FROM pg_stat_activity WHERE datname = :name AND xact_start IS NOT NULL "
                ),
                {"name": t8.TASK8_DATABASE},
            ).all()
    finally:
        engine.dispose()
    # Not autovacuum's: the server's own workers have transactions there too.
    assert [t for t in open_transactions if t.backend_type == "client backend"] == [], open_transactions


@pytest.mark.parametrize("variant", ("plain", "dory"))
def test_the_first_call_has_a_least_time_of_its_own(agents, monkeypatch, variant):
    """TASK8_LOOKUP_SECONDS: the least time of the call that asks for the profile."""
    monkeypatch.setattr(t8, "REASONING_SECONDS", 0.05)
    monkeypatch.setattr(agents, "LOOKUP_SECONDS", 0.5)
    manifest = t8.make_manifest(1, "private", seed=0, requests_per_worker=1)
    outcome = agents.run(manifest, run_id(), variant=variant)
    (record,) = outcome["records"]

    assert record["outcome"] == "booked", record
    assert outcome["lookup_seconds"] == 0.5
    seconds = {e["stage"]: e["seconds"] for e in record["trace"] if e["kind"] == "reason"}
    assert seconds["lookup_user"] >= 0.5 and record["latency"] >= 0.5 + 4 * 0.05, seconds


@pytest.mark.parametrize("variant", ("plain", "dory"))
def test_a_model_error_is_tried_again(agents, monkeypatch, variant):
    """The model answers one call with 503: the call is made again a second
    later, counted once, and the request books. That call lasts the second
    (more than d), the other four d each."""

    class FailingOnce(agents.Models):
        def __init__(self, workers=0):
            super().__init__(workers)
            self.server.fail_next(1, status=503)

    monkeypatch.setattr(agents, "Models", FailingOnce)
    manifest = t8.make_manifest(1, "private", seed=0, requests_per_worker=1)
    outcome = agents.run(manifest, run_id(), variant=variant)
    (record,) = outcome["records"]

    assert record["outcome"] == "booked", record
    assert record["reasoning"] == once_each(agents)
    assert (record["model_usage"]["retries"], record["model_usage"]["errors"]) == (1, 0)
    assert record["latency"] >= 1 + 4 * D


def test_the_workers_first_calls_all_reach_the_model(agents, monkeypatch):
    """48 workers call the model in the same moment, each on a connection
    of its own: the fake server takes them all, so none fails or waits to
    try again."""

    monkeypatch.setattr(t8, "REASONING_SECONDS", 0.05)
    manifest = t8.make_manifest(t8.MAX_WORKERS, "private", seed=0, requests_per_worker=1)
    outcome = agents.run(manifest, run_id(), variant="plain")
    records = outcome["records"]

    assert [r["outcome"] for r in records] == ["booked"] * t8.MAX_WORKERS, [
        r for r in records if r["outcome"] != "booked"
    ]
    assert sum(r["model_usage"]["retries"] for r in records) == 0


def test_the_runner_runs_a_small_matrix(agents, tmp_path):
    """task8_openai_agents_compare, as it is run: each method in a process of its own, every run valid."""

    output = tmp_path / "out"
    done = subprocess.run(
        [sys.executable, "-m", "premise_bench.task8_openai_agents_compare", "run",
         "--workers", "2", "--policies", "hotspot:1", "--reasoning-seconds", "0.05",
         "--requests-per-worker", "1", "--seeds", "0", "--output", str(output)],
        cwd=TAU_BENCH,
        env={**os.environ, "TASK8_DATABASE": t8.TASK8_DATABASE},
        capture_output=True,
        text=True,
        timeout=900,
    )
    assert done.returncode == 0, f"{done.stdout}\n{done.stderr}"
    runs = [json.loads(line) for line in (output / "runs.jsonl").read_text().splitlines()]
    assert sorted(run["method"] for run in runs) == sorted(agents.VARIANTS)
    for run in runs:
        assert run["valid"], (run["method"], run["problems"])
        assert run["llm"] == "fake"
        assert run["outcomes"] == {"booked": 2}
    requests = [json.loads(line) for line in (output / "requests.jsonl").read_text().splitlines()]
    assert len(requests) == 2 * len(agents.VARIANTS)
    assert (output / "summary.md").exists() and (output / "sweep.csv").exists()


# ============================================================
# dory-c2a and dory-c2: views and handles (@observed)
# ============================================================

OBSERVED_VARIANTS = ("dory-c2a", "dory-c2")
C2_FACTS = {
    "flight_number": t8.TARGET_FLIGHT, "seats_for_2": True, "seats_for_1": True, "two_fares_fit": True,
    "fare": {"$ref": f"fare_3_{t8.TARGET_FLIGHT}"},
}
# What dory-c2a's search reads: the fare and the two seat facts.
FACTS = {"flight_number": t8.TARGET_FLIGHT, "price": t8.TARGET_PRICE, "seats_for_2": True, "seats_for_1": True}


def change_fare(date: str, step: int) -> None:
    """The target flight's economy fare on date moved by step, committed in
    a transaction of its own on a thread of its own (as book_directly)."""

    def change() -> None:
        engine = sa.create_engine(t8.database_url(t8.TASK8_DATABASE))
        try:
            with engine.begin() as conn:
                conn.execute(
                    sa.text(
                        "UPDATE flight_dates SET price_economy = price_economy + :step "
                        "WHERE flight_number = :flight AND date = :date"
                    ),
                    {"step": step, "flight": t8.TARGET_FLIGHT, "date": date},
                )
        finally:
            engine.dispose()

    with ThreadPoolExecutor(max_workers=1) as other:
        other.submit(change).result()


def read_facts(variant: str, price: int = t8.TARGET_PRICE) -> dict:
    """What the search's call reads: c2a the fare and the two seat facts, c2 the three conditions and the handle."""
    return {**FACTS, "price": price} if variant == "dory-c2a" else C2_FACTS


@pytest.mark.parametrize("variant", OBSERVED_VARIANTS)
def test_views_and_handles_book_every_request(agents, variant):
    manifest = t8.make_manifest(1, "private", seed=0, requests_per_worker=2)
    outcome = agents.run(manifest, run_id(), variant=variant)
    records = outcome["records"]

    assert outcome["observing"] == variant.removeprefix("dory-")
    assert [r["outcome"] for r in records] == ["booked"] * 2, records
    for r in records:
        assert r["reasoning"] == once_each(agents)
        assert r["search_facts"] == read_facts(variant)
        assert len(r["booking"]["passengers"]) == 2
        assert f"was charged ${2 * t8.TARGET_PRICE}." in r["reply"], r["reply"]
        assert (r["dory"]["validates"], r["dory"]["repairs"]) == (1, 0)
    assert t8.business_check(t8.TASK8_DATABASE, manifest, records) == []
    assert agents.consistency_check(t8.TASK8_DATABASE, records) == []


@pytest.mark.parametrize("variant", OBSERVED_VARIANTS)
def test_a_booking_after_the_search_costs_views_nothing(agents, variant):
    """Another booking takes 2 seats right after the search: what the
    search's call read stays as it was, and one validate commits."""

    manifest = t8.make_manifest(1, "hotspot:1", seed=0, requests_per_worker=1)
    extra = t8.make_manifest(40, "hotspot:1", seed=0)["requests"][39]
    done = []

    def after_search(request_id):
        if not done:
            done.append(book_directly(extra))

    t8.INJECTIONS["after_search"] = after_search
    outcome = agents.run(manifest, run_id(), variant=variant)
    record = outcome["records"][0]

    assert done
    assert record["outcome"] == "booked", record
    assert record["reasoning"] == once_each(agents)
    assert record["search_facts"] == read_facts(variant)
    assert (record["dory"]["validates"], record["dory"]["deviations"], record["dory"]["repairs"]) == (1, 0, 0)
    assert agents.consistency_check(t8.TASK8_DATABASE, outcome["records"]) == []
    assert t8.business_check(
        t8.TASK8_DATABASE,
        {"requests": manifest["requests"] + [extra]},
        outcome["records"] + [{"request_id": extra["request_id"], "outcome": "booked"}],
    ) == []


@pytest.mark.parametrize("variant", OBSERVED_VARIANTS)
def test_a_fare_change_after_the_search(agents, variant):
    """The fare goes from $174 to $180 right after the search; two fares
    still fit the budget. c2a read the fare: Dory finds it changed before
    the booking, and repair makes confirm_booking again. c2 read only the
    conditions, which still hold: one validate commits, the charge (an
    expression on the fare's handle) is V's $360, and so is the reply."""

    manifest = t8.make_manifest(1, "hotspot:1", seed=0, requests_per_worker=1)
    req = manifest["requests"][0]
    done = []

    def after_search(request_id):
        if not done:
            done.append(change_fare(req["date"], 6))

    t8.INJECTIONS["after_search"] = after_search
    outcome = agents.run(manifest, run_id(), variant=variant)
    record = outcome["records"][0]

    assert done
    assert record["outcome"] == "booked", record
    if variant == "dory-c2a":
        assert record["dory"]["repairs"] >= 1
        assert record["reasoning"] == {**once_each(agents), "confirm_booking": 2}
        assert record["search_facts"] == read_facts(variant, t8.TARGET_PRICE + 6)
    else:
        assert (record["dory"]["validates"], record["dory"]["deviations"], record["dory"]["repairs"]) == (1, 0, 0)
        assert record["reasoning"] == once_each(agents)
        assert record["search_facts"] == C2_FACTS
    assert record["booking"]["payment_history"][0]["amount"] == 2 * (t8.TARGET_PRICE + 6)
    assert f"was charged ${2 * (t8.TARGET_PRICE + 6)}." in record["reply"], record["reply"]
    assert agents.consistency_check(t8.TASK8_DATABASE, outcome["records"]) == []
    assert t8.business_check(t8.TASK8_DATABASE, manifest, outcome["records"]) == []


@pytest.mark.parametrize("observing", ("c2a", "c2"))
@pytest.mark.parametrize("variant", ("plain", "long-ssi"))
def test_the_baselines_call_the_same_tools(agents, variant, observing):
    """plain and long-ssi run the declared tools too: the handles live in
    a request environment of toolspec's (one for each attempt of
    long-ssi), and the reply is filled in from it."""

    manifest = t8.make_manifest(1, "private", seed=0, requests_per_worker=1)
    outcome = agents.run(manifest, run_id(), variant=variant, observing=observing)
    [record] = outcome["records"]

    assert outcome["observing"] == observing
    assert record["outcome"] == "booked", record
    assert record["reasoning"] == once_each(agents)
    assert record["search_facts"] == read_facts(f"dory-{observing}")
    assert f"was charged ${2 * t8.TARGET_PRICE}." in record["reply"], record["reply"]
    assert t8.business_check(t8.TASK8_DATABASE, manifest, outcome["records"]) == []
    assert agents.consistency_check(t8.TASK8_DATABASE, outcome["records"]) == []


@pytest.mark.parametrize("variant", ("plain", "long-ssi"))
def test_a_fare_change_with_handles_but_no_dory(agents, variant):
    """c2's calls, the fare changed right after the search. plain's handle
    holds the fare its search's transaction read ($174), so the booking
    pays $348 for a $180 fare and is rejected, as plain's raw calls are;
    the model reads only that it did not book, and its reply is the
    record's detail. long-ssi's booking meets the serialization failure, and the attempt
    again reads $180 into a new environment, so it pays $360."""

    if MSSQL and variant == "long-ssi":
        pytest.skip("under SQL Server's locks the fare change waits for the long transaction")
    manifest = t8.make_manifest(1, "hotspot:1", seed=0, requests_per_worker=1)
    req = manifest["requests"][0]
    done = []

    def after_search(request_id):
        if not done:
            done.append(change_fare(req["date"], 6))

    t8.INJECTIONS["after_search"] = after_search
    outcome = agents.run(manifest, run_id(), variant=variant, observing="c2")
    record = outcome["records"][0]

    assert done
    if variant == "plain":
        assert record["outcome"] == "rejected", record
        assert record["detail"] == record["reply"] == "Sorry, I could not book this trip.", record
    else:
        assert record["outcome"] == "booked", record
        assert record["tool_attempts"]["attempt"] == 2
        assert record["booking"]["payment_history"][0]["amount"] == 2 * (t8.TARGET_PRICE + 6)
        assert f"was charged ${2 * (t8.TARGET_PRICE + 6)}." in record["reply"]
    assert t8.business_check(t8.TASK8_DATABASE, manifest, outcome["records"]) == []
