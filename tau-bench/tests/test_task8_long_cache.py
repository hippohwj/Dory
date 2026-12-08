"""
The long transaction with a prompt cache and dory-facts' facts
(premise_bench.task8_prompt_cache, task8_long_cache,
task8_long_cache_compare): long-ssi-facts.

Without a database:

- a prompt answered before is answered from the cache, as a copy, without
  a call; another prompt is a call;
- on the facts a changed seat count leaves the prompt as it was, until the
  fare changes or two seats are no longer free (on the whole history it
  would not);
- the hits and misses of each request by stage, a hit in the request's
  trace, and clear();
- the runner's methods: long-ssi-facts added to hybrid-ol's runner and to
  the protected methods in this process only, started with --hybrid-ol.

With a database, PostgreSQL (TAU2_POSTGRES_*) or, with TASK8_DATABASE_URL
naming one, SQL Server, in a database of their own (TASK8_DATABASE,
tau2_task8_long_cache_test) whose template they build the first time:

- one worker's requests: every prompt a miss, one attempt each, every
  booking consistent;
- a booking committed right after a request's search: DBOS runs the whole
  attempt again and the model is asked nothing again (the three calls
  before the booking are hits); not on SQL Server's lock-based tables,
  where the other booking waits for the long transaction's lock;
- the method through hybrid-ol's runner, in a process of its own: the run
  valid.

From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m pytest -q tests/test_task8_long_cache.py
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import uuid
from collections import Counter
from pathlib import Path

MSSQL = (os.environ.get("TASK8_DATABASE_URL") or "").startswith("mssql")
MEMORY = MSSQL and os.environ.get("TASK8_MSSQL_TABLES") == "memory"
UPDATE_LOCKS = MSSQL and os.environ.get("TASK8_MSSQL_UPDATE_LOCKS") == "1"
os.environ.setdefault(
    "TASK8_DATABASE",
    "tau2_task8_long_cache_test" + ("_occ" if MEMORY else "_ulock" if UPDATE_LOCKS else ""),
)

import pytest

from premise_bench import task8_common as t8
from premise_bench import task8_compare as compare
from premise_bench import task8_hybrid_ol_compare as ol_compare
from premise_bench import task8_long_cache_compare as cache_compare
from premise_bench.task8_prompt_cache import PromptCache, prompt_key

TAU_BENCH = Path(__file__).resolve().parents[1]
needs_database = pytest.mark.skipif(
    not (MSSQL or os.environ.get("TAU2_POSTGRES_HOST")),
    reason="needs TAU2_POSTGRES_HOST, or a SQL Server in TASK8_DATABASE_URL",
)


# ============================================================
# The cache
# ============================================================

def history(seats: int = 400, price: int = t8.TARGET_PRICE) -> list[list]:
    """A request's history up to its search, as task8_body builds it, with the target's seats and fare."""

    return [
        ["request", "Book the flight on May 26, 2024: ..."],
        ["user", {"user_id": "u1", "reservations": ["R1"]}],
        ["pick", {"reservation_id": "R1"}],
        ["past", {"reservation_id": "R1", "flights": [{"flight_number": t8.TARGET_FLIGHT}]}],
        ["params", {"origin": "ORD", "destination": "PHL", "date": "2024-05-26",
                    "flight_number": t8.TARGET_FLIGHT}],
        ["search", [
            {"flight_number": "HAT001", "available_seats": {"economy": 5}, "prices": {"economy": 99}},
            {"flight_number": t8.TARGET_FLIGHT, "available_seats": {"economy": seats},
             "prices": {"economy": price}},
        ]],
    ]


class Model:
    """A stand-in for task8_common.reasoning_call that counts its calls."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def __call__(self, stage: str, inputs: list[list]) -> dict:
        self.calls.append(stage)
        return {"action": "book", "args": {"passengers": [{"first_name": "A"}]}}


def ask(cache: PromptCache, model: Model, inputs: list[list], stage: str = "confirm_booking") -> dict:
    return cache.reason("request_0001", stage, t8.facts_view(inputs), model)


def test_a_prompt_answered_before_is_a_hit():
    cache, model = PromptCache(), Model()
    first = ask(cache, model, history())
    again = ask(cache, model, history())

    assert model.calls == ["confirm_booking"]
    assert again == first and again is not first
    again["args"]["passengers"].append({"first_name": "B"})  # the kept answer is not changed
    assert ask(cache, model, history()) == first
    assert len(cache) == 1
    # Another stage with the same inputs is another prompt.
    ask(cache, model, history(), stage="final_response")
    assert model.calls == ["confirm_booking", "final_response"]


def test_on_the_facts_a_seat_count_leaves_the_prompt_as_it_was():
    cache, model = PromptCache(), Model()
    for seats in (400, 398, 2):
        ask(cache, model, history(seats=seats))
    assert model.calls == ["confirm_booking"]  # two seats free each time
    ask(cache, model, history(seats=1))  # no longer two
    ask(cache, model, history(price=t8.TARGET_PRICE + 1))  # another fare
    assert model.calls == ["confirm_booking"] * 3
    # On the whole history the seat count is in the prompt.
    whole = [prompt_key("confirm_booking", t8.full_view(history(seats=s))) for s in (400, 398)]
    assert whole[0] != whole[1]


def test_hits_and_misses_by_request_and_stage():
    cache, model = PromptCache(), Model()
    one, two = f"request-{uuid.uuid4().hex[:8]}", f"request-{uuid.uuid4().hex[:8]}"
    with t8.request_context(one):
        cache.reason(one, "pick_history", history()[:2], model)
        cache.reason(one, "pick_history", history()[:2], model)
        events = t8.request_trace(one)
    cache.reason(two, "pick_history", history()[:2], model)

    zero = {stage: 0 for stage in t8.STAGES}
    assert cache.counts(one) == {"hits": {**zero, "pick_history": 1}, "misses": {**zero, "pick_history": 1}}
    # Answers are kept by prompt, not by request.
    assert cache.counts(two) == {"hits": {**zero, "pick_history": 1}, "misses": zero}
    assert [e["kind"] for e in events] == ["prompt_cache_hit"] and events[0]["stage"] == "pick_history"
    cache.clear()
    assert len(cache) == 0 and cache.counts(one)["hits"] == zero


def test_the_key_holds_the_reasoning_version(monkeypatch):
    inputs = history()
    scripted = prompt_key("confirm_booking", inputs)
    monkeypatch.setattr(t8, "LLM", t8.LLMSettings(backend="fake", model=t8.FAKE_MODEL))
    assert prompt_key("confirm_booking", inputs) != scripted


# ============================================================
# The runner's methods
# ============================================================

def test_the_runner_gets_the_method_in_this_process(monkeypatch):
    monkeypatch.setattr(ol_compare, "METHODS", dict(ol_compare.METHODS))
    monkeypatch.setattr(compare, "PROTECTED", compare.PROTECTED)
    before = dict(ol_compare.METHODS)

    cache_compare.install()
    cache_compare.install()

    assert ol_compare.METHODS == {**before, "long-ssi-facts": ("premise_bench.task8_long_cache", ["--hybrid-ol"])}
    assert compare.PROTECTED.count("long-ssi-facts") == 1
    assert set(compare.PROTECTED) == {"long-ssi", "dory", "dory-facts", "long-ssi-facts"}


def test_the_runner_names_the_method():
    """The runner does not import task8_long_cache (it migrates the database), so the name is kept twice."""

    source = (TAU_BENCH / "src" / "premise_bench" / "task8_long_cache.py").read_text()
    method = next(
        node.value for node in ast.parse(source).body
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == "METHOD"
    )
    assert ast.literal_eval(method) == cache_compare.NAME


# ============================================================
# With a database
# ============================================================

D = 0.1  # four reasoning calls take 0.4 s


@pytest.fixture(scope="module")
def method():
    if not (MSSQL or os.environ.get("TAU2_POSTGRES_HOST")):
        pytest.skip("needs TAU2_POSTGRES_HOST, or a SQL Server in TASK8_DATABASE_URL")
    pytest.importorskip("dbos._dory_adapter", reason="needs dory-dbos")
    if not MSSQL:
        try:
            t8.odbc_config()
        except RuntimeError as e:
            pytest.skip(str(e))
    t8.build_template()
    t8.reset_business_database()  # task8_dbos_cc migrates its datasource on import
    from premise_bench import task8_long_cache

    return task8_long_cache


@pytest.fixture
def fresh_counters(monkeypatch):
    monkeypatch.setattr(t8, "REASONING_SECONDS", D)
    monkeypatch.setattr(t8, "_executions", Counter())
    monkeypatch.setattr(t8, "_tool_attempts", Counter())
    monkeypatch.setattr(t8, "INJECTIONS", {})


def run_id() -> str:
    return f"test-{uuid.uuid4().hex[:8]}"


def book_directly(req: dict) -> None:
    """Request req's booking, committed in a transaction of its own (no DBOS)."""

    import sqlalchemy as sa
    from sqlalchemy.orm import Session

    from premise_bench import task8_dbos_cc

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
            session.connection(execution_options={"isolation_level": task8_dbos_cc.ISOLATION})
            t8.book_reservation(session, args, req["request_id"], req["new_booking_id"])
    finally:
        engine.dispose()


@needs_database
def test_one_worker_books_with_every_prompt_a_miss(method, fresh_counters):
    manifest = t8.make_manifest(1, "private", seed=0)
    outcome = method.run(manifest, run_id())
    records = outcome["records"]

    assert outcome["method"] == "long-ssi-facts"
    assert outcome["prompt_cache"] == {"prompts": 16}
    assert [r["outcome"] for r in records] == ["booked"] * 4
    assert set(outcome["workflows"].values()) == {"SUCCESS"}
    for r in records:
        assert r["tool_attempts"] == {"attempt": 1, **{tool: 1 for tool in t8.TOOLS}}
        assert r["reasoning"] == {stage: 1 for stage in t8.STAGES}
        assert r["prompt_cache"] == {
            "hits": {stage: 0 for stage in t8.STAGES}, "misses": {stage: 1 for stage in t8.STAGES},
        }
    assert t8.business_check(t8.TASK8_DATABASE, manifest, records) == []
    assert t8.consistency_check(t8.TASK8_DATABASE, records) == []


@needs_database
@pytest.mark.skipif(MSSQL and not MEMORY, reason="on lock-based tables the other booking waits for the long transaction")
def test_a_booking_after_the_search_reruns_the_attempt_from_the_cache(method, fresh_counters):
    """Another booking on the same flight and date commits right after request 1's search: its booking
    fails with a serialization failure before the final response, and DBOS runs the whole attempt again.
    The seat count its search sees went from 400 to 398, which the facts do not show, so the three calls
    before the booking are hits and the model is asked only the final response."""

    manifest = t8.make_manifest(1, "hotspot:1", seed=0)
    extra = t8.make_manifest(40, "hotspot:1", seed=0)["requests"][39]
    done = []

    def after_search(request_id):
        if request_id == "request_0001" and not done:
            done.append(book_directly(extra))

    t8.INJECTIONS["after_search"] = after_search
    outcome = method.run(manifest, run_id())
    first = {r["request_id"]: r for r in outcome["records"]}["request_0001"]

    assert done
    assert first["outcome"] == "booked"
    assert first["tool_attempts"] == {"attempt": 2, **{tool: 2 for tool in t8.TOOLS}}
    assert first["reasoning"] == {stage: 1 for stage in t8.STAGES}
    assert first["prompt_cache"]["hits"] == {
        "pick_history": 1, "search_params": 1, "confirm_booking": 1, "final_response": 0,
    }
    assert first["search_seats"] == 398
    assert first["serialization_failures"]["total"] == 1
    assert t8.consistency_check(t8.TASK8_DATABASE, outcome["records"]) == []
    assert t8.business_check(
        t8.TASK8_DATABASE,
        {"requests": manifest["requests"] + [extra]},
        outcome["records"] + [{"request_id": extra["request_id"], "outcome": "booked"}],
    ) == []


@needs_database
def test_the_method_through_hybrid_ols_runner(method, tmp_path):
    out = tmp_path / "facts"
    done = subprocess.run(
        [sys.executable, "-m", "premise_bench.task8_long_cache_compare", "run",
         "--workers", "2", "--requests-per-worker", "2", "--policies", "hotspot:1", "--reasoning-seconds", "0.2",
         "--seeds", "0", "--deadline", "120", "--arrival-rate", "5", "--oltp-streams", "2", "--oltp-think", "0.5",
         "--warmup", "0", "--methods", "long-ssi-facts", "--output", str(out)],
        cwd=TAU_BENCH,
        env={**os.environ, "TASK8_DATABASE": t8.TASK8_DATABASE},
        capture_output=True,
        text=True,
        timeout=1800,
    )
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    (run,) = [json.loads(text) for text in (out / "runs.jsonl").read_text().splitlines()]
    assert run["method"] == "long-ssi-facts"
    assert run["valid"] and run["problems"] == [], run["problems"]
