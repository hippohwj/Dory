"""
Experiment 2(c)'s task family (task8_history), its launcher
(task8_openai_agents_history_method) and its runner (task8_history_compare):

- without a database: the manifests (K = 1 is task 8's, sha256
  included), the other reservations, the scripted answers and the
  review's parsing, a request of K = 3 on canned tools (task 8's booking
  and reply in K + 3 calls), install() and uninstall() (K = 1 leaves task
  8's body and prompts; nothing stays changed after uninstall), the
  fake model answering review_history, and cached prompt tokens recorded
  per call;
- with the database: the other reservations inserted per manifest, read
  back by the tools through the hash indexes, checked by business_check,
  and the family's model check on the fake model;
- each method through the launcher, as its own process, with one booking
  committed right after the search: long-ssi calls everything before the
  booking again, dory the call after the search, dory-c2 and
  plain nothing;
- the runner on a small matrix with the fake model: every run valid and
  marked with its K, model calls and the summary by K, and --resume.

The database tests need the server connect_db() uses (TAU2_POSTGRES_*),
the method and runner tests dory-openai-agents and dory-core on PYTHONPATH too;
they use their own database, TASK8_DATABASE (tau2_task8_test). From
tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m pytest -q tests/test_task8_history.py
"""

from __future__ import annotations

import csv
import gzip
import json
import os
import subprocess
import sys
import types
import uuid
from collections import Counter
from pathlib import Path

os.environ.setdefault("TASK8_DATABASE", "tau2_task8_test")

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from premise_bench import task8_common as t8
from premise_bench import task8_history as hist

TAU_BENCH = Path(__file__).resolve().parents[1]

needs_database = pytest.mark.skipif(
    not os.environ.get("TAU2_POSTGRES_HOST"),
    reason="needs TAU2_POSTGRES_HOST",
)


# ============================================================
# Manifests and the other reservations
# ============================================================

def test_k1_is_task8s_manifest():
    assert hist.make_manifest(1, 16, "hotspot:0.9", 0, 3) == t8.make_manifest(16, "hotspot:0.9", 0, 3)


def test_a_family_manifest_changes_only_the_request_text():
    task8 = t8.make_manifest(4, "hotspot:0.9", 0, 3)
    family = hist.make_manifest(3, 4, "hotspot:0.9", 0, 3)

    assert family["history"] == 3 and hist.manifest_history(family) == 3 and hist.manifest_history(task8) == 1
    assert family["sha256"] != task8["sha256"]
    assert family == hist.make_manifest(3, 4, "hotspot:0.9", 0, 3)
    for old, new in zip(task8["requests"], family["requests"]):
        assert {k: v for k, v in old.items() if k != "request_text"} == {k: v for k, v in new.items() if k != "request_text"}
        text = new["request_text"]
        assert "most recent flight from ORD to PHL" in text
        assert t8.requested_date(text) == new["date"]
        assert t8.requested_companion(text) == new["companion"]
        assert t8.requested_budget(text) == t8.BUDGET
        assert hist.requested_route(text) == (t8.ORIGIN, t8.DESTINATION)
    for bad in (0, hist.MAX_HISTORY + 1):
        with pytest.raises(ValueError):
            hist.make_manifest(bad, 4, "private", 0)


ROUTE_FLIGHTS = ["HAT139", "HAT271", "HAT289"]
OTHERS = [("HAT020", "ORD", "DTW"), ("HAT049", "ORD", "DEN"), ("HAT093", "ORD", "ATL")]


def details(row: dict) -> dict:
    """get_reservation_details' answer for a row of other_reservations()."""

    return {
        "reservation_id": row["reservation_id"],
        "user_id": row["user_id"],
        "origin": row["origin"],
        "destination": row["destination"],
        "flight_type": "one_way",
        "cabin": "economy",
        "flights": [{"flight_number": row["flight_number"], "origin": row["origin"],
                     "destination": row["destination"], "date": row["date"], "price": row["price"]}],
        "passengers": [{k: row[k] for k in ("first_name", "last_name", "dob")}],
        "payment_history": [{"payment_id": row["payment_id"], "amount": row["price"]}],
        "created_at": row["created_at"],
        "total_baggages": 0,
        "nonfree_baggages": 0,
        "insurance": "no",
        "status": None,
    }


def target(n: int = 1) -> dict:
    """Request fixture n's earlier trip, history_<n>, as the tools return it."""

    ids = t8.fixture_ids(n)
    person = t8.customer(n)
    return details({
        "reservation_id": ids["historical_reservation_id"], "user_id": ids["customer_id"],
        "origin": t8.ORIGIN, "destination": t8.DESTINATION, "created_at": t8.PAST_CREATED_AT,
        "flight_number": t8.TARGET_FLIGHT, "date": t8.PAST_DATE, "price": t8.PAST_PRICE,
        **person, "payment_id": ids["credit_card_id"],
    })


def test_the_other_reservations_need_route_and_date_read():
    rows = hist.other_reservations(1, 7, ROUTE_FLIGHTS, OTHERS)

    assert [r["reservation_id"] for r in rows] == [f"history_0001_{i:02d}" for i in range(2, 8)]
    assert sorted(["history_0001", *(r["reservation_id"] for r in rows)])[0] == "history_0001"
    on_route = [r for r in rows if (r["origin"], r["destination"]) == (t8.ORIGIN, t8.DESTINATION)]
    elsewhere = [r for r in rows if r not in on_route]
    assert len(on_route) == 3 and len(elsewhere) == 3
    assert all(r["date"] < t8.PAST_DATE for r in on_route)
    assert all(t8.PAST_DATE < r["date"] < t8.group_date(0) for r in elsewhere)
    assert all(r["user_id"] == "customer_0001" and r["payment_id"] == "credit_card_0001" for r in rows)
    # The most recent trip on the route is the target, though trips elsewhere are later.
    reservations = [target(), *map(details, rows)]
    assert hist.most_recent_on_route(reservations, (t8.ORIGIN, t8.DESTINATION))["reservation_id"] == "history_0001"
    assert hist.other_reservations(1, 1, ROUTE_FLIGHTS, OTHERS) == []


# ============================================================
# Answers and the body, without a database
# ============================================================

def family_seen(history: int = 3) -> dict:
    """What the tools return for request 1 of a K-reservation family, and the search."""

    req = hist.make_manifest(history, 40, "private", seed=0)["requests"][0]
    others = hist.other_reservations(1, history, ROUTE_FLIGHTS, OTHERS)
    person = t8.customer(1)
    user = {
        "user_id": "customer_0001",
        "name": {"first_name": person["first_name"], "last_name": person["last_name"]},
        "dob": person["dob"],
        "payment_methods": {
            "certificate_0001": {"source": "certificate", "id": "certificate_0001", "amount": 500.0},
            "credit_card_0001": {"source": "credit_card", "id": "credit_card_0001", "brand": "visa", "last_four": "1001"},
        },
        "reservations": ["history_0001", *(r["reservation_id"] for r in others)],
    }
    search = [
        {"flight_number": "HAT139", "available_seats": {"business": 7, "economy": 1, "basic_economy": 7},
         "prices": {"business": 395, "economy": 114, "basic_economy": 65}},
        {"flight_number": t8.TARGET_FLIGHT, "available_seats": {"business": 14, "economy": 400, "basic_economy": 20},
         "prices": {"business": 338, "economy": t8.TARGET_PRICE, "basic_economy": 83}},
    ]
    return {"req": req, "user": user, "reservations": {r["reservation_id"]: r for r in
            [target(), *map(details, others)]}, "search": search}


def canned_db(seen: dict) -> tuple:
    calls = []

    def db(name, **args):
        calls.append((name, args.get("reservation_id")))
        if name == "get_user_details":
            return seen["user"]
        if name == "get_reservation_details":
            return seen["reservations"][args["reservation_id"]]
        if name == "search_direct_flight":
            return seen["search"]
        proposal = args["args"]
        return {
            "reservation_id": args["booking_id"],
            "flights": [{**proposal["flights"][0], "origin": t8.ORIGIN, "destination": t8.DESTINATION,
                         "price": t8.TARGET_PRICE}],
            "passengers": proposal["passengers"],
            "payment_history": proposal["payment_methods"],
        }

    return db, calls


@pytest.fixture
def scripted(monkeypatch):
    monkeypatch.setattr(t8, "REASONING_SECONDS", 0.0)
    monkeypatch.setattr(t8, "_executions", Counter())
    monkeypatch.setattr(t8, "LLM", t8.LLMSettings())


def test_review_answers_the_candidate_and_the_next(scripted):
    seen = family_seen(3)
    ids = seen["user"]["reservations"]
    history = [["request", seen["req"]["request_text"]], ["user", seen["user"]], ["pick", {"reservation_id": ids[0]}]]
    answers = []
    for i, rid in enumerate(ids, start=1):
        history.append([f"past_{i}", seen["reservations"][rid]])
        if i < len(ids):
            answers.append(hist.scripted_answer("review_history", history))
            history.append([f"review_{i}", answers[-1]])

    assert answers == [
        {"candidate_reservation_id": "history_0001", "next_reservation_id": ids[1]},
        {"candidate_reservation_id": "history_0001", "next_reservation_id": ids[2]},
    ]
    assert hist.scripted_answer("pick_history", history[:3]) == {"reservation_id": "history_0001"}
    # search_params takes the target trip's flight, whatever came later elsewhere.
    params = hist.scripted_answer("search_params", history)
    assert params == {"origin": t8.ORIGIN, "destination": t8.DESTINATION, "date": seen["req"]["date"],
                      "flight_number": t8.TARGET_FLIGHT}
    # Without past_1 the answers are task 8's.
    task8 = [["request", seen["req"]["request_text"]], ["user", seen["user"]]]
    assert hist.scripted_answer("pick_history", task8) == t8.scripted_answer("pick_history", task8)


def test_the_review_answer_is_parsed_to_its_keys():
    parse = hist.parse_answer
    review = {"candidate_reservation_id": "history_0001", "next_reservation_id": "history_0001_02"}

    assert parse("review_history", json.dumps({**review, "why": "the only ORD->PHL"})) == review
    assert parse("review_history", '{"candidate_reservation_id": null}') == dict.fromkeys(hist.REVIEW_KEYS)
    assert parse("review_history", "history_0001") == {"unparsed": "history_0001"}
    assert parse("search_params", '{"origin": "ORD"}') == t8.parse_answer("search_params", '{"origin": "ORD"}')


@pytest.mark.parametrize("view", [t8.full_view, t8.facts_view])
def test_a_k3_request_books_what_task8_books(scripted, view):
    seen = family_seen(3)
    req = seen["req"]
    with hist.installed(3):
        db, calls = canned_db(seen)
        with t8.request_context(req["request_id"]):
            result = t8.task8_body(req, db, t8.reasoning_call, view)
        executions = t8.reasoning_executions(req["request_id"])
    task8_req = t8.make_manifest(40, "private", seed=0)["requests"][0]
    task8_seen = {**seen, "user": {**seen["user"], "reservations": ["history_0001"]}}
    with t8.request_context("task8"):
        expected = t8.task8_body(task8_req, canned_db(task8_seen)[0], t8.reasoning_call, view)

    assert result["outcome"] == "booked"
    assert result["booking"] == expected["booking"] and result["reply"] == expected["reply"]
    assert executions == {"pick_history": 1, "review_history": 2, "search_params": 1,
                          "confirm_booking": 1, "final_response": 1}
    assert calls == [
        ("get_user_details", None),
        *(("get_reservation_details", rid) for rid in seen["user"]["reservations"]),
        ("search_direct_flight", None),
        ("book_reservation", None),
    ]


def test_a_wrong_review_ends_the_request_before_it_books(scripted):
    seen = family_seen(3)

    def reason(stage, history):
        if stage == "review_history":
            return {"candidate_reservation_id": "history_0001_02", "next_reservation_id": "history_0001_02"}
        return t8.reasoning_call(stage, history)

    with hist.installed(3):
        db, calls = canned_db(seen)
        with t8.request_context(seen["req"]["request_id"]):
            result = t8.task8_body(seen["req"], db, reason)

    assert result["outcome"] == "agent_error" and result["detail"].startswith("review_history")
    assert ("book_reservation", None) not in calls


# ============================================================
# install()
# ============================================================

PATCHED = ("task8_body", "STAGES", "SYSTEM_PROMPT", "STAGE_PROMPTS", "PROMPT_SHA256", "scripted_answer",
           "parse_answer", "prepare_business_database", "business_check", "model_completion",
           "llm_client", "INJECTIONS")


def test_install_changes_task8_only_while_installed():
    before = {name: getattr(t8, name) for name in PATCHED}
    # Importing the family changed nothing.
    assert all(before[name] is hist._TASK8[name] for name in hist._TASK8)

    with hist.installed(3):
        assert t8.task8_body is hist.history_body and t8.STAGES == hist.STAGES
        assert t8.PROMPT_SHA256 == hist.PROMPT_SHA256 != hist._TASK8["PROMPT_SHA256"]
        assert "review_history" in t8.STAGE_PROMPTS
        assert 'not on any earlier reservation' in t8.STAGE_PROMPTS["confirm_booking"]
        with pytest.raises(RuntimeError, match="already installed"):
            hist.install(5)
    assert all(getattr(t8, name) is before[name] for name in PATCHED)

    # K = 1 is task 8: its body, prompts and fixtures; the model call records more.
    with hist.installed(1):
        for name in ("task8_body", "STAGES", "SYSTEM_PROMPT", "STAGE_PROMPTS", "PROMPT_SHA256",
                     "scripted_answer", "parse_answer", "prepare_business_database", "business_check"):
            assert getattr(t8, name) is before[name], name
        assert t8.model_completion is hist.model_completion
    assert hist.prompt_sha256(1) == t8.PROMPT_SHA256 and hist.prompt_sha256(7) == hist.PROMPT_SHA256
    assert all(getattr(t8, name) is before[name] for name in PATCHED)


def test_install_reads_k_and_the_test_seam_from_the_environment():
    req = t8.make_manifest(40, "hotspot:1", seed=0)["requests"][39]
    hist.install(environ={"TASK8_HISTORY": "5", "TASK8_HISTORY_BOOK_AFTER_SEARCH": json.dumps(req)})
    try:
        assert hist._installed["history"] == 5
        assert "after_search" in t8.INJECTIONS
    finally:
        hist.uninstall()
    assert "after_search" not in t8.INJECTIONS
    with pytest.raises(ValueError):
        hist.install(environ={"TASK8_HISTORY": "0"})
    assert hist._installed["history"] is None


def test_a_manifest_of_another_k_is_refused():
    with hist.installed(3):
        with pytest.raises(ValueError, match="history 1, the family is installed with 3"):
            t8.prepare_business_database(t8.make_manifest(1, "private", 0, 1))


def test_cached_prompt_tokens_are_recorded_per_call(monkeypatch):
    def response(cached):
        details = None if cached is None else types.SimpleNamespace(cached_tokens=cached)
        return types.SimpleNamespace(usage=types.SimpleNamespace(prompt_tokens_details=details))

    replies = iter([response(1024), response(None)])
    client = types.SimpleNamespace(chat=types.SimpleNamespace(
        completions=types.SimpleNamespace(create=lambda **body: next(replies))
    ))

    def completion(stage, history, usage):
        t8.llm_client(None).chat.completions.create(model="m")
        usage["prompt_tokens"] = 2048
        return "{}"

    monkeypatch.setitem(hist._TASK8, "llm_client", lambda settings=None: client)
    monkeypatch.setitem(hist._TASK8, "model_completion", completion)
    with hist.installed(1):
        first, second = {}, {}
        t8.model_completion("pick_history", [], first)
        t8.model_completion("pick_history", [], second)

    assert first == {"prompt_tokens": 2048, "cached_tokens": 1024}
    assert second == {"prompt_tokens": 2048}


@pytest.fixture
def fake_llm(monkeypatch):
    pytest.importorskip("openai")
    pytest.importorskip("dory")
    monkeypatch.setattr(t8, "LLM", t8.LLMSettings(backend="fake", model=t8.FAKE_MODEL))
    monkeypatch.setattr(t8, "REASONING_SECONDS", 0.0)
    monkeypatch.setattr(t8, "_executions", Counter())


def test_the_fake_model_answers_review_history(fake_llm):
    seen = family_seen(3)
    t8._trace.pop(seen["req"]["request_id"], None)
    with hist.installed(3):
        db, _ = canned_db(seen)
        with t8.request_context(seen["req"]["request_id"]):
            result = t8.task8_body(seen["req"], db, t8.reasoning_call)
        events = t8.request_trace(seen["req"]["request_id"])
    sent = [json.loads(r.last("user"))["stage"] for r in t8._fake_servers[0].requests[-6:]]

    assert result["outcome"] == "booked"
    assert sent == ["pick_history", "review_history", "review_history", "search_params",
                    "confirm_booking", "final_response"]
    assert [e["stage"] for e in events if e["kind"] == "reason"] == sent
    system = t8._fake_servers[0].requests[-5].body["messages"][0]["content"]
    assert "Stage review_history" in system and '"past_1"' in system


# ============================================================
# The database
# ============================================================

@pytest.fixture(scope="module")
def database():
    if not os.environ.get("TAU2_POSTGRES_HOST"):
        pytest.skip("needs TAU2_POSTGRES_HOST")
    try:
        t8.odbc_config()
    except RuntimeError as e:
        pytest.skip(str(e))
    t8.build_template()
    return t8.TASK8_DATABASE


@pytest.fixture
def engine(database):
    engine = sa.create_engine(t8.database_url(database))
    yield engine
    engine.dispose()


@needs_database
def test_the_other_reservations_are_inserted_and_read_back(engine):
    manifest = hist.make_manifest(7, 2, "private", seed=0, requests_per_worker=1)
    with hist.installed(7):
        t8.prepare_business_database(manifest)
        with Session(engine) as session:
            for req in manifest["requests"]:
                n = hist.fixture_number(req)
                user = t8.TOOLS["get_user_details"](session, user_id=req["customer_id"])
                rows = hist.other_reservations(n, 7, ROUTE_FLIGHTS, hist.other_routes(session.connection()))
                assert user["reservations"] == [f"history_{n:04d}", *(r["reservation_id"] for r in rows)]
                for row in rows:
                    assert t8.TOOLS["get_reservation_details"](session, reservation_id=row["reservation_id"]) == details(row)
            assert hist.route_flights(session.connection()) == ROUTE_FLIGHTS
        assert t8.business_check(t8.TASK8_DATABASE, manifest, []) == []

        changed = f"history_{hist.fixture_number(manifest['requests'][0]):04d}_04"
        with engine.begin() as conn:
            conn.execute(sa.text("UPDATE reservation_flights SET price = price + 1 WHERE reservation_id = :id"),
                         {"id": changed})
        assert t8.business_check(t8.TASK8_DATABASE, manifest, []) == [f"other reservation {changed} changed"]
    t8.reset_business_database()


@needs_database
def test_the_lookups_use_the_hash_indexes(engine):
    manifest = hist.make_manifest(7, 16, "hotspot:0.9", seed=0, requests_per_worker=3)
    with hist.installed(7):
        t8.prepare_business_database(manifest)

    def plan(conn, sql: str) -> str:
        return "\n".join(conn.scalars(sa.text(f"EXPLAIN (COSTS OFF) {sql}")).all())

    with engine.connect() as conn:
        assert "reservations_user_id" in plan(
            conn, "SELECT reservation_id FROM reservations WHERE user_id = 'customer_0001' ORDER BY reservation_id"
        )
        for table, columns, order in (
            ("reservation_flights", "flight_number, origin, destination, date, price", "flight_index"),
            ("reservation_passengers", "first_name, last_name, dob", "passenger_index"),
            ("reservation_payments", "payment_id, amount", "payment_index"),
        ):
            sql = f"SELECT {columns} FROM {table} WHERE reservation_id = 'history_0001_05' ORDER BY {order}"
            assert f"{table}_reservation_id_hash" in plan(conn, sql), plan(conn, sql)
        assert "Seq Scan" not in plan(conn, "SELECT * FROM reservations WHERE reservation_id = 'history_0001_05'")
    t8.reset_business_database()


@needs_database
def test_the_model_check_on_the_fake_model(fake_llm, database):
    lines = hist.model_check(3, requests=2)

    assert [(l["view"], l["outcome"]) for l in lines] == [("full", "booked")] * 2 + [("facts", "booked")] * 2
    assert all(l["model_usage"]["calls"] == 6 for l in lines)
    assert set(hist.stage_times(lines)) == set(hist.STAGES)
    # Rolled back: nothing was booked.
    engine = sa.create_engine(t8.database_url(t8.TASK8_DATABASE))
    try:
        with engine.connect() as conn:
            assert conn.scalar(sa.text("SELECT count(*) FROM booking_audit")) == 0
    finally:
        engine.dispose()
    t8.reset_business_database()


# ============================================================
# The methods through the launcher, as the runner runs them
# ============================================================

def needs_methods():
    if not os.environ.get("TAU2_POSTGRES_HOST"):
        pytest.skip("needs TAU2_POSTGRES_HOST")
    pytest.importorskip("dory_openai_agents", reason="needs dory-openai-agents")


def executions(before: int, confirm: int, final: int) -> dict[str, int]:
    """Each stage's executions: the ones before the search `before` times each, then confirm_booking, final_response."""

    first = ("lookup_user", "pick_history", "review_history_1", "review_history_2", "search_params")
    return {**{stage: before for stage in first}, "confirm_booking": confirm, "final_response": final}


AFTER_SEARCH = {
    # every call before the booking twice: the first attempt failed at it
    "long-ssi": executions(2, 2, 1),
    # the call after the search again: early validation finds the change before the booking
    "dory": executions(1, 2, 1),
    # nothing again: what its model read of the search did not change
    "dory-c2": executions(1, 1, 1),
    # no concurrency control: nothing again
    "plain": executions(1, 1, 1),
}


@pytest.mark.parametrize("method", list(AFTER_SEARCH))
def test_a_booking_after_the_search(database, tmp_path, method):
    needs_methods()
    manifest = hist.make_manifest(3, 1, "hotspot:1", seed=0, requests_per_worker=1)
    extra = t8.make_manifest(40, "hotspot:1", seed=0)["requests"][39]
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest))
    out = tmp_path / "out.json"
    env = {
        **os.environ, "TASK8_HISTORY": "3", "TASK8_REASONING_SECONDS": "0.05", "TASK8_LLM": "scripted",
        "TASK8_HISTORY_BOOK_AFTER_SEARCH": json.dumps(extra),
    }
    done = subprocess.run(
        [sys.executable, "-m", "premise_bench.task8_openai_agents_history_method", "--variant", method,
         "--manifest", str(path), "--run-id", f"test-{uuid.uuid4().hex[:8]}", "--out", str(out),
         "--deadline", "300"],
        cwd=TAU_BENCH, env=env, capture_output=True, text=True, timeout=600,
    )
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    result = json.loads(out.read_text())
    record = result["records"][0]
    req = manifest["requests"][0]

    assert result["history"] == 3
    assert record["outcome"] == "booked"
    assert record["reasoning"] == AFTER_SEARCH[method]
    # The extra booking's two seats are the only business problem.
    assert result["business_check"] == [
        f"{t8.TARGET_FLIGHT} on {req['date']}: {t8.TARGET_SEATS - 4} seats left, "
        f"expected {t8.TARGET_SEATS} - 2"
    ]
    if method == "plain":
        assert result["consistency_check"][0]["search_seats"] == t8.TARGET_SEATS
    else:
        assert result["consistency_check"] == []
        if method == "dory-c2":  # what its call read of the search
            assert record["search_facts"]["seats_for_2"] is True
        else:
            assert record["search_seats"] == t8.TARGET_SEATS - 2


# ============================================================
# The runner
# ============================================================

def runner(output: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "premise_bench.task8_history_compare", "run",
         "--histories", "1,3", "--workers", "2", "--policies", "hotspot:1", "--reasoning-seconds", "0.05",
         "--seeds", "0", "--requests-per-worker", "2", "--llm", "fake", "--deadline", "300",
         "--methods", "plain,long-ssi,dory,dory-c2",
         "--output", str(output), *extra],
        cwd=TAU_BENCH, env={**os.environ, "TASK8_LLM": "scripted"}, capture_output=True, text=True, timeout=1800,
    )


def lines(path: Path) -> list[dict]:
    return [json.loads(text) for text in path.read_text().splitlines()]


@pytest.fixture(scope="module")
def output(tmp_path_factory, database):
    needs_methods()
    out = tmp_path_factory.mktemp("history") / "run"
    done = runner(out)
    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-4000:]
    return out


def test_every_run_is_valid_and_marked_with_its_k(output):
    runs = lines(output / "runs.jsonl")

    assert len(runs) == 8
    assert all(r["valid"] for r in runs), [r["problems"] for r in runs if not r["valid"]]
    assert {(r["method"], r["history"], r["calls_per_task"], r["config"]) for r in runs} == {
        (m, k, k + 3, f"w2-h1-d0.05-k{k}-fake") for m in ("plain", "long-ssi", "dory", "dory-c2") for k in (1, 3)
    }
    config = json.loads((output / "config.json").read_text())
    assert config["histories"] == [1, 3]
    assert config["prompt_sha256"] == {"1": hist.prompt_sha256(1), "3": hist.prompt_sha256(3)}
    manifests = {p.name: json.loads(p.read_text()) for p in (output / "manifests").iterdir()}
    assert manifests["w2-h1-d0.05-k1-fake-s0.json"] == t8.make_manifest(2, "hotspot:1", 0, 2)
    assert manifests["w2-h1-d0.05-k3-fake-s0.json"]["history"] == 3


def test_requests_and_model_calls_carry_k(output):
    requests = lines(output / "requests.jsonl")
    calls = lines(output / "model_calls.jsonl")

    assert len(requests) == 8 * 4 and {r["history"] for r in requests} == {1, 3}
    by_k = {k: Counter(c["stage"] for c in calls if c["history"] == k) for k in (1, 3)}
    assert not any(stage.startswith("review_history") for stage in by_k[1])
    assert by_k[3]["review_history_1"] >= 4 * 4 and by_k[3]["review_history_2"] >= 4 * 4
    for r in requests:
        if r["method"] in ("plain", "dory-c2"):
            assert sum(r["reasoning"].values()) == r["history"] + 3 + 1  # lookup_user, which N does not count


def test_the_summary_is_by_k(output):
    with open(output / "sweep.csv") as file:
        rows = list(csv.DictReader(file))
    summary = (output / "summary.md").read_text()

    assert [(r["method"], r["history"]) for r in rows] == [
        (m, str(k)) for k in (1, 3) for m in ("plain", "long-ssi", "dory-c2", "dory")
    ]
    assert all(r["valid_runs"] == "1" for r in rows)
    assert "| K | N |" in summary and "Invalid runs" not in summary


def test_resume_runs_nothing_again(output):
    before = (output / "runs.jsonl").read_text()
    done = runner(output, "--resume")

    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    assert (output / "runs.jsonl").read_text() == before
    assert "seed 0 (" not in done.stdout
