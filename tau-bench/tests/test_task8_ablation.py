"""
The ablation of Dory's optimizations on task 8: its tools (task8_tools,
on toolspec), its install layer (task8_ablation) and its launcher
(task8_ablation_method), with the scripted model.

- without a database: the seat flags and the variants; the lines and a
  configuration's checks; the views (the workflow agent's declared
  entries, the values themselves, so lineage holds); the prompts (one set,
  only confirm_booking's sentence on the search differs by variant); the
  scripted answers (confirm_booking the same for both search shapes) and
  search_params' parsing; install() and uninstall();
- with the database: the tools' outputs against their schemas, the raw
  variant as today's tools and the predicate variant's trace; the body at
  a = 2, 4, 6 and 8 with both agents and both searches (10 calls, the
  search where a says); the consistency check (a seat change that leaves
  2 seats passes with flags, a wrong flag or fare does not); the injected
  writes (once, even from two requests at once) and the business check
  that counts an injected hold;
- through Dory, each agent through the launcher as its own process: the
  main tab's four mechanism pairs at a = 8, one task alone with one
  injected write, with their exact reasoning executions and validates.

The database tests need the server connect_db() uses (TAU2_POSTGRES_*),
the Dory tests dory-dbos and dory-core too; they use their own database,
TASK8_DATABASE (tau2_task8_test). From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core:../toolspec \\
        python -m pytest -q tests/test_task8_ablation.py
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import threading
import uuid
from pathlib import Path

os.environ.setdefault("TASK8_DATABASE", "tau2_task8_test")

import jsonschema
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from premise_bench import task8_ablation as ab
from premise_bench import task8_common as t8
from premise_bench import task8_history as hist
from premise_bench import task8_tools as tools
from premise_bench.task7_dory_common import DoryEvents

TAU_BENCH = Path(__file__).resolve().parents[1]

needs_database = pytest.mark.skipif(
    not os.environ.get("TAU2_POSTGRES_HOST"),
    reason="needs TAU2_POSTGRES_HOST",
)

FLIGHT = {
    "flight_number": "HAT271", "origin": "ORD", "destination": "PHL", "status": "available",
    "scheduled_departure_time_est": "19:00:00", "scheduled_arrival_time_est": "21:00:00", "date": None,
    "available_seats": {"business": 14, "economy": 400, "basic_economy": 20},
    "prices": {"business": 338, "economy": 174, "basic_economy": 83},
}


# ============================================================
# The tools without a database
# ============================================================

def test_the_seat_flags():
    assert tools.flags(0) == {"for_1": False, "for_2": False}
    assert tools.flags(1) == {"for_1": True, "for_2": False}
    assert tools.flags(2) == {"for_1": True, "for_2": True}
    assert tools.flags(400) == {"for_1": True, "for_2": True}
    flight = copy.deepcopy(FLIGHT)
    flight["available_seats"]["basic_economy"] = 1
    reduced = tools.seat_flags(flight)
    assert {k: v for k, v in reduced.items() if k != "seat_flags"} == {
        k: v for k, v in flight.items() if k != "available_seats"}
    assert reduced["seat_flags"] == {
        "business": {"for_1": True, "for_2": True},
        "economy": {"for_1": True, "for_2": True},
        "basic_economy": {"for_1": True, "for_2": False},
    }
    assert tools.seat_flags(flight) == reduced  # applied twice, equal
    jsonschema.validate([reduced], tools.FLAGS_OUTPUT)
    jsonschema.validate([FLIGHT], tools.SEARCH_OUTPUT)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate([FLIGHT], tools.FLAGS_OUTPUT)


def test_the_two_variants_differ_only_in_the_search():
    raw, predicate = tools.VARIANTS["raw"], tools.VARIANTS["predicate"]
    assert raw.names == predicate.names == (
        "get_user_details", "get_reservation_details", "search_direct_flight", "book_reservation")
    for name in raw.names:
        if name == "search_direct_flight":
            assert predicate[name].raw is raw[name] and predicate[name].reduced and not raw[name].reduced
            assert predicate[name].input_schema == raw[name].input_schema
        else:
            assert predicate[name] is raw[name]
    assert [t.read_only for t in raw] == [True, True, True, False]
    with pytest.raises(ValueError, match="tool variant 'flags'"):
        tools.install("flags")


# ============================================================
# The tools on the database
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
def session(database):
    t8.reset_business_database()
    engine = sa.create_engine(t8.database_url(database))
    with Session(engine) as s:
        yield s
        s.rollback()
    engine.dispose()


REQ = t8.make_manifest(1, "private", seed=0)["requests"][0]


def search_args() -> dict:
    return {"origin": REQ["origin"], "destination": REQ["destination"], "date": REQ["date"]}


@needs_database
def test_real_outputs_are_valid_against_the_declared_schemas(session):
    raw = tools.VARIANTS["raw"]
    jsonschema.validate(raw["get_user_details"](session, user_id=REQ["customer_id"]), tools.USER_OUTPUT)
    jsonschema.validate(
        raw["get_reservation_details"](session, reservation_id=REQ["historical_reservation_id"]),
        tools.RESERVATION_OUTPUT,
    )
    found = raw["search_direct_flight"](session, **search_args())
    jsonschema.validate(found, tools.SEARCH_OUTPUT)
    flagged = tools.SEARCH_PREDICATE(session, **search_args())
    jsonschema.validate(flagged, tools.FLAGS_OUTPUT)
    assert flagged == [tools.seat_flags(f) for f in found]
    booking = raw["book_reservation"](
        session, args=hist.booking_args(REQ), request_id=REQ["request_id"], booking_id=REQ["new_booking_id"])
    jsonschema.validate(booking, tools.RESERVATION_OUTPUT)
    jsonschema.validate(hist.booking_args(REQ), tools.BOOKING_ARGS)


def traced_search(session, request_id: str) -> tuple[list, list[dict]]:
    with t8.request_context(request_id):
        found = t8.TOOLS["search_direct_flight"](session, **search_args())
    return found, [e for e in t8.request_trace(request_id) if e["kind"].startswith("tool")]


@needs_database
def test_install_raw_returns_and_traces_what_todays_tools_do(session):
    before, before_trace = traced_search(session, "ablation-today")
    tools.install("raw")
    try:
        assert tools.installed() == "raw"
        after, after_trace = traced_search(session, "ablation-raw")
    finally:
        tools.uninstall()
    assert after == before
    assert [(e["kind"], e["name"], e["digest"]) for e in after_trace] == [
        (e["kind"], e["name"], e["digest"]) for e in before_trace] == [("tool", "search_direct_flight", t8.digest(before))]


@needs_database
def test_the_predicate_variant_keeps_the_step_name_and_traces_the_raw_digest(session):
    today = dict(t8.TOOLS)
    raw = tools.VARIANTS["raw"]["search_direct_flight"](session, **search_args())
    tools.install("predicate")
    try:
        with pytest.raises(RuntimeError, match="already installed: predicate"):
            tools.install("raw")
        flagged, events = traced_search(session, "ablation-predicate-1")
        # A hold of two seats on HAT271 that the flags do not show.
        session.execute(sa.text(
            "UPDATE flight_dates SET available_economy = available_economy - 2 "
            "WHERE flight_number = :f AND date = :d"), {"f": t8.TARGET_FLIGHT, "d": REQ["date"]})
        again, events_again = traced_search(session, "ablation-predicate-2")
    finally:
        tools.uninstall()
    assert t8.TOOLS == today and tools.installed() is None  # today's table again
    assert flagged == again == [tools.seat_flags(f) for f in raw]
    for found, trace in ((flagged, events), (again, events_again)):
        assert [(e["kind"], e["name"]) for e in trace] == [
            ("tool_raw", "search_direct_flight"), ("tool", "search_direct_flight")]
        assert trace[1]["digest"] == trace[0]["digest"] == t8.digest(found)
    assert events[0]["raw_digest"] == t8.digest(raw)
    # The raw result changed, the returned one did not.
    assert events_again[0]["raw_digest"] != events[0]["raw_digest"]
    assert events_again[1]["digest"] == events[1]["digest"]


# ============================================================
# The configuration, the views, the prompts and the answers
# ============================================================

def test_the_lines_and_a_configuration():
    c3 = ab.Configuration.from_dict({"position": 8, "line": "C3"})
    assert c3 == ab.Configuration(8, "lineage", "repair", "predicate") and c3.line == "C3"
    assert ab.Configuration(2, "prefix").line == "C0"
    assert ab.Configuration(4).line == "C1"
    assert ab.Configuration.from_dict({"position": 6, "line": "C2", "early_validation": "observe"}).line == "C2-observe"
    assert ab.Configuration(4, "prefix", "repair").line is None
    assert c3.dory_settings() == {"repair_mode": "lineage", "early_validation": "repair"}
    assert c3.to_dict() == {"position": 8, "repair_mode": "lineage", "early_validation": "repair",
                            "search": "predicate", "line": "C3"}
    assert ab.configuration_from_env({"TASK8_ABLATION": '{"position": 2, "line": "C0"}'}).line == "C0"
    for bad, why in (
        ({"position": 1}, "position 1"), ({"position": 9}, "position 9"),
        ({"position": 8, "repair_mode": "partial"}, "repair_mode 'partial'"),
        ({"position": 8, "early_validation": "on"}, "early_validation 'on'"),
        ({"position": 8, "search": "flags"}, "search 'flags'"),
        ({"position": 8, "line": "C9"}, "line 'C9'"),
        ({"position": 8, "workers": 2}, "unknown ablation settings"),
        ({"line": "C1"}, "needs a position"),
    ):
        with pytest.raises(ValueError, match=why):
            ab.Configuration.from_dict(bad)
    with pytest.raises(ValueError, match="TASK8_ABLATION is not set"):
        ab.configuration_from_env({})


HISTORY = [
    ["request", "the request"], ["user", {"u": 1}], ["pick", {"p": 1}], ["past_1", {"r": 1}],
    ["review_1", {"v": 1}], ["params", {"o": 1}], ["search", [{"s": 1}]], ["past_2", {"r": 2}],
    ["proposal", {"a": 1}], ["booking", {"b": 1}],
]


def test_the_views_select_entries_and_keep_their_values():
    declared = {
        "pick_history": ["request", "user"],
        "review_history": ["request", "user", "pick", "past_1", "review_1", "past_2"],
        "search_params": ["request"],
        "confirm_booking": [k for k, _ in HISTORY],
        "final_response": ["request", "proposal", "booking"],
    }
    values = dict(HISTORY)
    for stage, keys in declared.items():
        seen = ab.declared_view(HISTORY, stage)
        assert [k for k, _ in seen] == keys, stage
        assert all(v is values[k] for k, v in seen)  # the step results themselves: lineage holds
        react = ab.react_view(HISTORY, stage)
        assert [k for k, _ in react] == [k for k, _ in HISTORY]
        assert all(v is values[k] for k, v in react)
    # A review never reads the search, so a changed search leaves it alone.
    assert "search" not in dict(ab.declared_view(HISTORY, "review_history"))


def test_the_prompts_differ_only_in_the_search_sentence():
    raw = ab.stage_prompts(tools.VARIANTS["raw"]["search_direct_flight"])
    predicate = ab.stage_prompts(tools.VARIANTS["predicate"]["search_direct_flight"])
    assert [stage for stage in raw if raw[stage] != predicate[stage]] == ["confirm_booking"]
    assert tools.SEARCH.description in raw["confirm_booking"]
    assert tools.SEARCH_PREDICATE.description in predicate["confirm_booking"]
    assert "available_seats" not in predicate["confirm_booking"] and "seat_flags" in predicate["confirm_booking"]
    assert "flight_number" not in raw["search_params"]
    assert raw["review_history"] == hist.STAGE_PROMPTS["review_history"]
    assert ab.prompt_sha256("raw") != ab.prompt_sha256("predicate")
    assert "the search may come before" in ab.SYSTEM_PROMPT


def flight(number: str, economy: int, price: int = 174) -> dict:
    return {
        "flight_number": number, "origin": "ORD", "destination": "PHL", "status": "available",
        "scheduled_departure_time_est": "19:00:00", "scheduled_arrival_time_est": "21:00:00", "date": None,
        "available_seats": {"business": 9, "economy": economy, "basic_economy": 9},
        "prices": {"business": 338, "economy": price, "basic_economy": 83},
    }


def trip(reservation_id: str, origin: str, destination: str, date: str, number: str) -> dict:
    return {"reservation_id": reservation_id, "flights": [
        {"flight_number": number, "origin": origin, "destination": destination, "date": date, "price": 160}]}


def history_with(search: list[dict]) -> list[list]:
    """A request at a = 8: the search before the reservations, the target trip opened last."""

    companion = {"first_name": "Hugo", "last_name": "Evans", "dob": "1991-07-11"}
    user = {
        "user_id": "customer_0001", "name": {"first_name": "Ava", "last_name": "Adams"}, "dob": "1951-02-02",
        "payment_methods": {"certificate_0001": {"source": "certificate", "id": "certificate_0001", "amount": 500.0}},
        "saved_passengers": [], "reservations": ["r1", "r2", "r3"],
    }
    return [
        ["request", hist.request_text("2024-08-04", companion)], ["user", user], ["pick", {"reservation_id": "r1"}],
        ["params", {"origin": "ORD", "destination": "PHL", "date": "2024-08-04"}], ["search", search],
        ["past_1", trip("r1", "ORD", "PHL", "2024-04-01", "HAT100")],
        ["past_2", trip("r2", "ORD", "LAX", "2024-06-01", "HAT500")],
        ["past_3", trip("r3", "ORD", "PHL", "2024-05-10", "HAT271")],
    ]


@pytest.fixture
def installed_predicate():
    """task 8's decide reads search_facts by name: install points it at the one for both shapes."""

    ab.install(ab.Configuration(8, search="predicate"), environ={})
    yield
    ab.uninstall()


def test_the_scripted_answers_are_the_same_for_both_search_shapes(installed_predicate):
    found = [flight("HAT100", 30, 150), flight("HAT271", 400)]
    raw, flagged = history_with(found), history_with([tools.seat_flags(f) for f in found])
    answer = ab.scripted_answer("confirm_booking", raw)
    assert answer == ab.scripted_answer("confirm_booking", flagged)
    # The most recent opened trip on the route: HAT271, not the earlier HAT100.
    assert answer["action"] == "book" and answer["args"]["flights"] == [{"flight_number": "HAT271", "date": "2024-08-04"}]
    assert answer["args"]["payment_methods"] == [{"payment_id": "certificate_0001", "amount": 348}]
    # One seat left: no booking, from either shape.
    short = [flight("HAT271", 1)]
    assert ab.scripted_answer("confirm_booking", history_with(short)) == ab.scripted_answer(
        "confirm_booking", history_with([tools.seat_flags(f) for f in short]))
    assert ab.scripted_answer("confirm_booking", history_with(short))["action"] == "none"
    assert ab.search_facts(found, "HAT271") == ab.search_facts([tools.seat_flags(f) for f in found], "HAT271") == {
        "flight_number": "HAT271", "price": 174, "seats_for_2": True, "seats_for_1": True}
    assert ab.scripted_answer("search_params", raw[:1]) == {"origin": "ORD", "destination": "PHL", "date": "2024-08-04"}
    assert ab.parse_answer("search_params", '{"origin": "ORD", "destination": "PHL", "date": "2024-08-04", '
                                            '"flight_number": "HAT271"}') == {
        "origin": "ORD", "destination": "PHL", "date": "2024-08-04"}


def test_install_and_uninstall_put_everything_back():
    names = ("task8_body", "SYSTEM_PROMPT", "STAGE_PROMPTS", "PROMPT_SHA256", "scripted_answer", "parse_answer",
             "search_facts", "facts_view", "consistency_check", "business_check", "model_completion",
             "llm_client", "run_on_dbos", "DORY_EXTRA", "INJECTIONS", "STAGES")
    before = {name: getattr(t8, name) for name in names}
    table, patterns = dict(t8.TOOLS), DoryEvents.PATTERNS
    config = ab.install(ab.Configuration(8, "lineage", "repair", "predicate"), environ={})
    try:
        assert ab.installed() == config and hist._installed["history"] == ab.HISTORY
        assert t8.task8_body is ab.ablation_body and t8.facts_view is ab.declared_view
        assert t8.DORY_EXTRA == {"repair_mode": "lineage", "early_validation": "repair"}
        assert t8.PROMPT_SHA256 == ab.prompt_sha256("predicate") and "review_history" in t8.STAGES
        assert tools.installed() == "predicate"
        assert set(ab.DORY_PATTERNS) <= set(DoryEvents.PATTERNS)
        with pytest.raises(RuntimeError, match="already installed"):
            ab.install(ab.Configuration(2), environ={})
    finally:
        ab.uninstall()
    assert {name: getattr(t8, name) for name in names} == before
    assert t8.TOOLS == table and DoryEvents.PATTERNS is patterns
    assert ab.installed() is None and tools.installed() is None and hist._installed["history"] is None
    hist.install(3, environ={})
    try:
        with pytest.raises(RuntimeError, match="K = 3, not 7"):
            ab.install(ab.Configuration(8), environ={})
    finally:
        hist.uninstall()
    with pytest.raises(ValueError, match="injection point 'after_review_7'"):
        ab.injection("after_review_7", "seat_hold")
    with pytest.raises(ValueError, match="injected write 'refund'"):
        ab.injection("after_search", "refund")


# ============================================================
# The body, the checks and the injected writes on the database
# ============================================================

@needs_database
@pytest.mark.parametrize("search", ["raw", "predicate"])
def test_the_body_at_every_position_with_both_agents(database, monkeypatch, search):
    monkeypatch.setattr(t8, "REASONING_SECONDS", 0.0)
    for position in ab.POSITIONS:
        ab.install(ab.Configuration(position, search=search), environ={})
        try:
            manifest = hist.make_manifest(ab.HISTORY, 1, "private", seed=0, requests_per_worker=1)
            t8.prepare_business_database(manifest)
            engine = sa.create_engine(t8.database_url(t8.TASK8_DATABASE))
            try:
                lines = [ab._check_one(engine, manifest["requests"][0], search, position, view) for view in ab.VIEWS]
            finally:
                engine.dispose()
        finally:
            ab.uninstall()
        for line in lines:
            stages = [c["stage"] for c in line["calls"]]
            assert line["outcome"] == "booked", line
            assert len(stages) == 10 and stages.count("review_history") == 6
            assert len(stages) - 1 - stages.index("search_params") == position  # a calls after the search
            seen = line["seen"]
            assert seen["search_price"] == t8.TARGET_PRICE
            assert seen["search_flags"] == {"for_1": True, "for_2": True}
            assert seen["search_seats"] == (t8.TARGET_SEATS if search == "raw" else None)


def booked(req: dict, **seen) -> dict:
    return {"request_id": req["request_id"], "outcome": "booked", **seen}


@needs_database
def test_the_consistency_check(database):
    """Two seats left when the booking reads them: the search's flags (or
    its count) must match what the booking's transaction read, and its fare
    the charge."""

    t8.reset_business_database()
    req = t8.make_manifest(1, "private", seed=0)["requests"][0]
    engine = sa.create_engine(t8.database_url(t8.TASK8_DATABASE))
    try:
        with engine.begin() as conn:
            conn.execute(sa.text("UPDATE flight_dates SET available_economy = 2 WHERE flight_number = :f AND date = :d"),
                         {"f": t8.TARGET_FLIGHT, "d": req["date"]})
    finally:
        engine.dispose()
    hist.book_directly(req)  # seats_before 2, none left after
    two = {"for_1": True, "for_2": True}
    check = lambda **seen: ab.consistency_check(t8.TASK8_DATABASE, [booked(req, **seen)])  # noqa: E731
    # The search saw 400 seats or "seats for 2"; the booking read 2: the flags still match.
    assert check(search_seats=None, search_flags=two, search_price=174) == []
    assert check(search_seats=2, search_flags=two, search_price=174) == []
    assert check(search_seats=400, search_flags=two, search_price=174)[0]["seats_before"] == 2
    assert check(search_seats=None, search_flags={"for_1": True, "for_2": False}, search_price=174)
    assert check(search_seats=None, search_flags=two, search_price=191)[0]["booking_price"] == 174


@needs_database
def test_an_injected_write_happens_once_and_the_audit_counts_a_hold(database):
    manifest = hist.make_manifest(ab.HISTORY, 1, "private", seed=0, requests_per_worker=1)
    req = manifest["requests"][0]
    inject = {"TASK8_ABLATION_INJECT": json.dumps({"point": "after_review_3", "write": "seat_hold"})}
    ab.install(ab.Configuration(8), environ=inject)
    try:
        t8.prepare_business_database(manifest)
        hook = t8.INJECTIONS["after_review_3"]
        threads = [threading.Thread(target=hook, kwargs={"request_id": f"r{i}", "date": req["date"]}) for i in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        hook(request_id="r3", date=req["date"])
        assert [(w["point"], w["write"], w["seats"], w["seats_after"]) for w in ab._installed["injected"]] == [
            ("after_review_3", "seat_hold", 2, t8.TARGET_SEATS - 2)]
        nobody = [{"request_id": req["request_id"], "outcome": "rejected"}]
        assert t8.business_check(t8.TASK8_DATABASE, manifest, nobody) == []
        # Without the injected hold counted, the seat equation fails.
        assert any("seats left" in p for p in ab._installed["saved"]["business_check"](
            t8.TASK8_DATABASE, manifest, nobody))
        assert ab.commit_write("price_change", req["date"])["price_to"] == 191
    finally:
        ab.uninstall()
    assert "after_review_3" not in t8.INJECTIONS


# ============================================================
# The mechanism tests through Dory
# ============================================================

def needs_methods():
    if not os.environ.get("TAU2_POSTGRES_HOST"):
        pytest.skip("needs TAU2_POSTGRES_HOST")
    pytest.importorskip("dbos._dory_adapter", reason="needs dory-dbos")
    pytest.importorskip("dory")


def stages(pick=1, params=1, reviews=6, confirm=1, final=1) -> dict[str, int]:
    return {"pick_history": pick, "review_history": reviews, "search_params": params,
            "confirm_booking": confirm, "final_response": final}


# The main tab's mechanism tests at a = 8 (the search first): one task
# alone, one write injected; per line, its reasoning executions and validates.
MECHANISM = {
    # Selective repair: the fare changes after the search. Prefix rollback
    # calls all 8 after it again; lineage reuses the six reviews.
    "selective repair": ("workflow", "after_search", "price_change", {
        "C0": (stages(reviews=12, confirm=2, final=2), 2),
        "C1": (stages(confirm=2, final=2), 2),
    }),
    # Observation reduction on react: a hold of 2 seats after the search.
    # With seat counts every call after the search runs again; with flags
    # nothing changed.
    "observation reduction, react": ("react", "after_search", "seat_hold", {
        "C1": (stages(reviews=12, confirm=2, final=2), 2),
        "C2": (stages(), 1),
    }),
    # On the workflow agent only confirm_booking reads the seats; its answer
    # does not change, so final_response is reused.
    "observation reduction, workflow": ("workflow", "after_search", "seat_hold", {
        "C1": (stages(confirm=2), 2),
        "C2": (stages(), 1),
    }),
    # Early validation: the fare changes during review 3. Without it V
    # finds the change after the last call; with it the next db step does,
    # and only reviews 1-3 are lost.
    "early validation": ("react", "after_review_3", "price_change", {
        "C2": (stages(reviews=12, confirm=2, final=2), 2),
        "C3": (stages(reviews=9), 1),
    }),
}


@pytest.mark.parametrize(
    "case,line", [(case, line) for case, (_, _, _, lines) in MECHANISM.items() for line in lines],
)
def test_the_mechanism_cases(database, tmp_path, case, line):
    needs_methods()
    agent, point, write, lines = MECHANISM[case]
    executions, validates = lines[line]
    manifest = hist.make_manifest(ab.HISTORY, 1, "private", seed=0, requests_per_worker=1)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest))
    out = tmp_path / "out.json"
    env = {
        **os.environ, "TASK8_REASONING_SECONDS": "0.05", "TASK8_LLM": "scripted",
        "TASK8_ABLATION": json.dumps({"position": 8, "line": line}),
        "TASK8_ABLATION_INJECT": json.dumps({"point": point, "write": write}),
    }
    done = subprocess.run(
        [sys.executable, "-m", "premise_bench.task8_ablation_method", "--method", agent,
         "--manifest", str(path), "--run-id", f"test-{uuid.uuid4().hex[:8]}", "--out", str(out), "--deadline", "300"],
        cwd=TAU_BENCH, env=env, capture_output=True, text=True, timeout=600,
    )
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    result = json.loads(out.read_text())
    record = result["records"][0]
    config = ab.Configuration.from_dict({"position": 8, "line": line})

    assert record["outcome"] == "booked"
    assert record["reasoning"] == executions, record["reasoning"]
    assert record["dory"]["validates"] == validates, record["dory"]
    assert result["ablation"] == {**config.to_dict(), "prompt_sha256": ab.prompt_sha256(config.search)}
    limits = result["launch"]["dory_limits"]
    assert (limits["repair_mode"], limits["early_validation"]) == (config.repair_mode, config.early_validation)
    assert [(w["point"], w["write"]) for w in result["injected"]] == [(point, write)]
    assert result["business_check"] == [] and result["consistency_check"] == []
    early = record["dory"]["early_repairs"]
    assert early == (1 if line == "C3" else 0)
