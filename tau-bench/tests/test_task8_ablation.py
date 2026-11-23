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

import argparse
import copy
import csv
import json
import os
import shutil
import statistics
import subprocess
import sys
import threading
import uuid
from collections import Counter
from pathlib import Path

os.environ.setdefault("TASK8_DATABASE", "tau2_task8_test")

import jsonschema
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from premise_bench import task8_ablation as ab
from premise_bench import task8_ablation_compare as rc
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
    # B7: the trip is the last review's candidate, and the check starts with it.
    for prompts in (raw, predicate):
        assert "the last review" in prompts["confirm_booking"] and "candidate_reservation_id" in prompts["confirm_booking"]
        assert prompts["confirm_booking"].count('{"check": {"reservation": ') == 1
        assert "with the latest date among those" not in prompts["confirm_booking"]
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


def test_the_last_review_names_the_trip_the_scripted_answer_books():
    """
    B7's fix has confirm_booking take the trip from the last review. In every
    request's layout the target trip (past_1) is the most recent on the route
    both among the six reservations reviewed and among all seven: the one
    opened after the last review is on another route.
    """

    on_route = ["HAT139", "HAT271", "HAT289"]
    others = [("HAT500", "ORD", "LAX"), ("HAT600", "PHL", "ORD"), ("HAT700", "ORD", "SFO")]
    route = (t8.ORIGIN, t8.DESTINATION)
    for n in range(1, 97):
        target = {"reservation_id": t8.fixture_ids(n)["historical_reservation_id"], "flights": [
            {"flight_number": "HAT271", "origin": t8.ORIGIN, "destination": t8.DESTINATION, "date": t8.PAST_DATE}]}
        opened = [target] + [
            {"reservation_id": r["reservation_id"], "flights": [
                {k: r[k] for k in ("flight_number", "origin", "destination", "date")}]}
            for r in hist.other_reservations(n, ab.HISTORY, on_route, others)
        ]
        assert len(opened) == ab.HISTORY
        assert (opened[-1]["flights"][0]["origin"], opened[-1]["flights"][0]["destination"]) != route
        assert hist.most_recent_on_route(opened[:-1], route) is target
        assert hist.most_recent_on_route(opened, route) is target
        assert sorted(r["reservation_id"] for r in opened)[0] == target["reservation_id"]


@needs_database
def test_confirm_booking_sees_the_trip_in_the_last_review_and_an_error_keeps_the_text(database, monkeypatch):
    """
    Through the body with the workflow view: the last review confirm_booking
    sees names the trip it should book, and when the model's answer
    disagrees, the request's detail has the text it wrote (the check too).
    """

    monkeypatch.setattr(t8, "REASONING_SECONDS", 0.0)
    text = ('{"check": {"reservation": "history_0001_02", "flight": "HAT139", "seats": {"for_1": true, '
            '"for_2": false}}, "action": "none", "reason": "not enough seats on HAT139"}')
    results, seen = [], []
    ab.install(ab.Configuration(8, search="predicate"), environ={})
    try:
        monkeypatch.setitem(ab._installed["saved"], "model_completion", lambda stage, history, usage: text)
        manifest = hist.make_manifest(ab.HISTORY, 4, "private", seed=0, requests_per_worker=1)
        t8.prepare_business_database(manifest)
        engine = sa.create_engine(t8.database_url(t8.TASK8_DATABASE))
        try:
            with Session(engine) as session:
                def db(tool: str, **args):
                    return t8.TOOLS[tool](session, **args)

                def reason(stage: str, inputs: list[list]) -> dict:
                    if stage != "confirm_booking":
                        return ab.scripted_answer(stage, inputs)
                    seen.append(dict(inputs))
                    return ab.parse_answer(stage, ab.model_completion(stage, inputs, {}))

                for req in manifest["requests"]:
                    with t8.request_deadline(), t8.request_context(req["request_id"]):
                        results.append(ab.ablation_body(req, db, reason, ab.VIEWS["workflow"]))
                session.rollback()
        finally:
            engine.dispose()
    finally:
        ab.uninstall()
    assert len(results) == len(seen) == 4
    for result, inputs in zip(results, seen):
        last = max((k for k in inputs if k.startswith("review_")), key=lambda k: int(k.split("_")[1]))
        assert last == "review_6" and "past_7" in inputs
        trip = ab.target_trip(inputs)
        assert inputs[last]["candidate_reservation_id"] == trip["reservation_id"] == inputs["past_1"]["reservation_id"]
        assert trip["flights"][0]["flight_number"] == "HAT271"
        assert result["outcome"] == "agent_error"
        assert result["detail"].startswith("confirm_booking answered {'action': 'none'")
        assert result["detail"].endswith(f"; the model wrote {text!r}")
    assert ab.written_by_model("request_0001", "confirm_booking") == ""  # uninstall forgets the texts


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


# The main tab's mechanism table, as the runner holds it (rc.MECHANISM).
MECHANISM = {case["case"]: case for case in rc.MECHANISM}


@pytest.mark.parametrize(
    "case,line", [(case["case"], line) for case in rc.MECHANISM for line in case["lines"]],
)
def test_the_mechanism_cases(database, tmp_path, case, line):
    needs_methods()
    agent, (point, write) = MECHANISM[case]["agent"], MECHANISM[case]["injection"]
    executions, validates = MECHANISM[case]["lines"][line]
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
    # The window: from the search V validated (after the early repair's, with C3) to V's commit.
    window = record["window"]
    assert window is not None and 0 < window["seconds"] < record["latency"] and not window["search_missed"]
    assert record["dory"]["reasoning_first_runs"] + record["dory"]["reasoning_reruns"] == sum(executions.values())


# ============================================================
# The runner: stages, keys, order and environment
# ============================================================

def stage_runs(name: str) -> list[tuple[rc.Cell, int]]:
    return rc.plan(rc.STAGES[name]["cells"])


def test_the_stages_are_the_designs():
    sizes = {name: len(stage_runs(name)) for name in rc.STAGES}
    assert sizes == {
        "ablation-sweep": 32, "ablation-repeats-ev": 58, "ablation-repeats-large": 12,
        "ablation-control-private": 26, "ablation-control-ladder": 16, "ablation-control-3a": 6,
        "ablation-mechanism": 24, "ablation-pilot": 6,
    }
    assert sum(n for name, n in sizes.items() if name != "ablation-pilot") == 174
    sweep = {(c.agent, c.line, c.position) for c, _ in stage_runs("ablation-sweep")}
    assert sweep == {(agent, line, a) for agent in ("react", "workflow") for line in ("C0", "C1", "C2", "C3")
                     for a in (2, 4, 6, 8)}  # ReAct C1 at a = 6 and 8 too (step 13)
    # The diagnostic run goes with 3 ReAct pairs at a = 6 and 8, on their manifests.
    observe = [(c.agent, c.position, s) for c, s in stage_runs("ablation-repeats-ev") if c.line == rc.OBSERVE]
    assert sorted(observe) == [("react", a, s) for a in (6, 8) for s in (1, 2, 3)]
    pairs = Counter((c.agent, c.position, s) for c, s in stage_runs("ablation-repeats-ev") if c.line != rc.OBSERVE)
    assert set(pairs.values()) == {2}
    assert len([k for k in pairs if k[0] == "react"]) == 18 and len([k for k in pairs if k[0] == "workflow"]) == 8
    for name, stage in rc.STAGES.items():
        condition = stage["condition"]
        if name == "ablation-mechanism":
            assert (condition.workers, condition.requests_per_worker, condition.policy) == (1, 1, "private")
            assert condition.b_oltp() is None and all(c.injection for c in stage["cells"])
        else:
            assert (condition.workers, condition.requests_per_worker) == (16, 2), name
            assert not any(c.injection for c in stage["cells"])
    assert rc.STAGES["ablation-sweep"]["condition"].b_oltp() == {
        "ratio": 1.0, "threads": 16, "think": 28.0, "mix": dict(rc.DEFAULT_MIX), "price": "fine"}
    assert "price" not in rc.STAGES["ablation-control-ladder"]["condition"].b_oltp()
    assert rc.STAGES["ablation-control-3a"]["condition"].think == 15.0
    assert rc.STAGES["ablation-control-private"]["condition"].b_oltp() is None


def test_the_keys():
    sweep, private = rc.STAGES["ablation-sweep"]["condition"], rc.STAGES["ablation-control-private"]["condition"]
    ladder = rc.STAGES["ablation-control-ladder"]["condition"]
    mechanism = rc.STAGES["ablation-mechanism"]["condition"]
    assert rc.run_key(sweep, rc.Cell("react", "C2", 8, (0,)), 0.0, "real") == "w16-h0.9-d0-r1-k28-pf-a8-C2-real"
    assert rc.run_key(private, rc.Cell("workflow", rc.OBSERVE, 8, (0,)), 0.0, "real") == "w16-priv-d0-a8-C2-observe-real"
    assert rc.run_key(ladder, rc.Cell("react", "C3", 8, (0,)), 0.0, "real") == "w16-h0.9-d0-r1-k28-a8-C3-real"
    cell = rc.Cell("react", "C3", 8, (0,), ("after_review_3", "price_change"))
    assert rc.run_key(mechanism, cell, 0.0, "real") == "w1-priv-d0-a8-C3-xr3-fare-real"
    assert rc.run_key(sweep, rc.Cell("react", "C0", 2, (0,)), 0.05, "scripted") == "w16-h0.9-d0.05-r1-k28-pf-a2-C0"
    # Every run of every stage has a key of its own beside its agent (a key, as task 8's, leaves the agent out).
    for name, stage in rc.STAGES.items():
        keys = [(c.agent, rc.run_key(stage["condition"], c, 0.0, "real"), s) for c, s in rc.plan(stage["cells"])]
        assert len(keys) == len(set(keys)), name


def test_the_runs_on_a_manifest_go_back_to_back_alternating():
    order = [(c.agent, c.position, c.line, s) for c, s in stage_runs("ablation-pilot")]
    assert order == [
        ("react", 8, "C2", 0), ("react", 8, "C3", 0), ("react", 8, rc.OBSERVE, 0), ("workflow", 8, "C1", 0),
        ("react", 8, "C3", 1), ("react", 8, "C2", 1),
    ]
    sweep = [(c.agent, c.position, c.line) for c, _ in stage_runs("ablation-sweep")]
    assert sweep[:4] == [("react", 2, line) for line in ("C0", "C1", "C2", "C3")]
    assert sweep[12:17] == [("react", 8, line) for line in ("C0", "C1", "C2", "C3")] + [("workflow", 2, "C0")]
    seeds = [s for _, s in stage_runs("ablation-repeats-ev")]
    assert seeds == sorted(seeds)  # the first pairs at a = 8 come first, so they can set the count


def narrowed(**given) -> argparse.Namespace:
    fields = {"stage": "ablation-repeats-ev", "agents": None, "lines": None, "positions": None, "seeds": None,
              "workers": None, "requests_per_worker": None, "b_oltp_think": None}
    return argparse.Namespace(**{**fields, **given})


def test_a_stage_narrows():
    chosen = rc.chosen_cells(narrowed(seeds="1,2,3,4"))
    assert {c.seeds for c in chosen} == {(1, 2, 3, 4), (1, 2, 3)}
    assert len(rc.plan(chosen)) == 4 * 2 * 2 * 2 + 3 * 2
    with pytest.raises(SystemExit, match="nothing of ablation-repeats-ev"):
        rc.chosen_cells(narrowed(agents="workflow", seeds="9"))
    with pytest.raises(SystemExit, match="--lines: 'C4'"):
        rc.chosen_cells(narrowed(lines="C4"))
    with pytest.raises(SystemExit, match="--positions: 3"):
        rc.chosen_cells(narrowed(positions="3"))
    condition = rc.chosen_condition(narrowed(workers=2, requests_per_worker=1, b_oltp_think=2.0))
    assert (condition.workers, condition.requests_per_worker, condition.think, condition.price) == (2, 1, 2.0, "fine")
    with pytest.raises(SystemExit, match="runs without b_oltp"):
        rc.chosen_condition(narrowed(stage="ablation-control-private", b_oltp_think=2.0))


def test_a_runs_environment():
    env = rc.run_environment({"TASK8_LLM": "real"}, rc.Cell("react", rc.OBSERVE, 6, (1,)))
    assert env["TASK8_HISTORY"] == "7" and env["TASK8_LLM"] == "real"
    assert env["TASK8_ABLATION_INJECT"] == ""  # a variable left in the shell injects nothing
    config = ab.configuration_from_env(env)
    assert config == rc.configuration(6, rc.OBSERVE) and config.line == "C2-observe"
    assert config.dory_settings() == {"repair_mode": "lineage", "early_validation": "observe"}
    cell = rc.Cell("workflow", "C0", 8, (0,), ("after_search", "price_change"))
    env = rc.run_environment({}, cell)
    assert json.loads(env["TASK8_ABLATION_INJECT"]) == {"point": "after_search", "write": "price_change"}
    assert ab.configuration_from_env(env) == ab.Configuration(8, "prefix")
    assert rc.expected_mechanism("react", "C3", ("after_review_3", "price_change"))[1:] == (
        {"pick_history": 1, "review_history": 9, "search_params": 1, "confirm_booking": 1, "final_response": 1}, 1)
    assert rc.expected_mechanism("react", "C3", None) is None


def test_the_cap_on_calls():
    sweep = rc.STAGES["ablation-sweep"]["condition"]
    assert rc.DEADLINE == 300.0 and rc.calls_per_task(300) == 698 and rc.calls_per_task(100) == 233
    assert rc.capped(0, sweep, None, 300) is None
    assert rc.capped(0, sweep, 32 * 698, 300) is None  # 32 tasks x 698 calls fit exactly
    assert rc.capped(1, sweep, 32 * 698, 300) == (
        "--max-calls 22336: 1 calls made, and the next run could make 22336 "
        "(32 tasks x 698, a 300 s deadline over 0.43 s a call)")
    assert rc.capped(1, sweep, 32 * 698, 299.5) is None  # a shorter deadline, a smaller bound
    assert rc.capped(7664, sweep, 30000, 300) is None and rc.capped(7665, sweep, 30000, 300)
    trace = [{"kind": "reason", "retries": 0}, {"kind": "reason", "retries": 2}, {"kind": "tool"}]
    assert rc.calls_made({"records": [{"trace": trace}, {"trace": trace[:1]}]}) == 5
    assert rc.calls_made(None) == 0
    records = [{"outcome": "booked"}, {"outcome": "agent_error"}, {"outcome": "timed_out"}, {"outcome": "agent_error"}]
    assert rc.agent_errors({"records": records}) == 2 and rc.agent_errors(None) == 0


def test_the_stop_on_agent_errors():
    rate = rc.AGENT_ERROR_RATE
    assert rc.erring([], rate) is None
    assert rc.erring([(2, 100)], rate) is None  # fewer than 3 never stop
    assert rc.erring([(1, 1500), (1, 1500), (1, 3000)], rate) is None  # 3 in 6,000: 1 in 2,000, not more
    assert rc.erring([(1, 1500), (1, 1500), (1, 2999)], rate) == (
        "3 agent errors in 5999 LLM calls of the last 3 runs, more than 0.0005 of them "
        "(see the requests' detail; --resume with a higher --agent-error-rate goes on)")
    pilot = [(2, 1300), (1, 1170), (1, 760), (0, 1000), (2, 1030), (2, 1500)]
    assert rc.erring(pilot, rate)  # the pilot before B7's fix
    # Only the last 4 runs count. The sweep's ReAct runs in order (C0, C1, C2, C3 at a = 2, 4, 6, 8, the
    # event model's calls): 8 errors in its C2 and C3 at a = 8 stop it, as 8 > 12,989 / 2,000 in the window ...
    sweep = [(0, 1403), (0, 1403), (0, 356), (0, 342), (1, 3139), (0, 3139), (0, 470), (0, 393),
             (1, 4457), (0, 4457), (0, 658), (0, 558), (0, 5325), (0, 5325), (4, 1477), (4, 862)]
    assert rc.erring(sweep, rate) and rc.erring(sweep[:-1], rate) is None
    assert 10 < rate * sum(c for _, c in sweep)  # ... where the whole stage (33,764 calls, 10 errors) would not
    # ... and errors long past do not stop the runs after them.
    assert rc.erring([(5, 1000), (0, 1000), (0, 1000), (0, 1000), (0, 1000)], rate) is None
    assert rc.erring([(50, 60)], 1.0) is None  # --agent-error-rate 1 never stops


def test_the_stop_after_a_broken_run():
    line = {"agent": "react", "config": "w16-h0.9-d0-r1-k28-pf-a8-C0-real", "seed": 0, "valid": True, "problems": []}
    calls = [{"kind": "reason", "retries": 1 if i < 5 else 0} for i in range(100)] + [{"kind": "tool"}]
    assert rc.retried_share({"records": [{"trace": calls}]}) == 0.05 and rc.retried_share(None) == 0.0
    assert rc.broken(line, {"records": [{"trace": calls}]}) is None  # 5% retried: not more than 5%
    calls[5]["retries"] = 3
    assert rc.broken(line, {"records": [{"trace": calls}]}) == (
        "react w16-h0.9-d0-r1-k28-pf-a8-C0-real seed 0 retried 6.0% of its LLM calls, more than 5%")
    invalid = {**line, "valid": False, "problems": ["2 inconsistent bookings", "b_oltp_check failed"]}
    assert rc.broken(invalid, None) == (
        "react w16-h0.9-d0-r1-k28-pf-a8-C0-real seed 0 is not valid: 2 inconsistent bookings; b_oltp_check failed")


# ============================================================
# The runner: windows, run lines and pairs, without a database
# ============================================================

def test_the_window_of_the_committing_v():
    # A repair that claimed the search: the window starts at the earlier run's observation.
    events = [("run", 0.0), ("search", 1.0), ("run", 4.0), ("commit", 9.0)]
    assert ab.window(events) == {"search_at": 1.0, "commit_at": 9.0, "seconds": 8.0, "search_missed": False}
    # V failed at COMMIT once, then committed; the search ran again in between.
    events = [("run", 0.0), ("search", 1.0), ("commit", 3.0), ("run", 3.5), ("search", 4.0), ("commit", 6.0)]
    assert ab.window(events)["search_at"] == 4.0
    # An early miss counts only in the run whose V committed.
    assert ab.window([("run", 0), ("search", 1), ("search_miss", 2), ("commit", 5)])["search_missed"] is True
    assert ab.window([("run", 0), ("search", 1), ("search_miss", 2), ("run", 3), ("commit", 5)])["search_missed"] is False
    assert ab.window([("run", 0.0), ("search", 1.0)]) is None
    assert ab.window([("run", 0.0), ("commit", 1.0)]) is None


def fare(row: str, end: float, price_from: int, price_to: int, outcome: str = "committed") -> dict:
    return {"kind": "price_change", "row": row, "end": end, "outcome": outcome,
            "price_from": price_from, "price_to": price_to}


def test_the_writes_inside_a_window():
    record = {"window": {"search_at": 10.0, "commit_at": 20.0, "seconds": 10.0, "search_missed": False}}
    events = [
        fare("2024-08-04", 9.0, 170, 174),                      # before the search
        fare("2024-08-04", 12.0, 174, 177),
        fare("2024-08-05", 13.0, 160, 161),                     # another row
        fare("2024-08-04", 14.0, 177, 180, outcome="failed"),   # not committed
        fare("2024-08-04", 18.0, 177, 174),
        fare("2024-08-04", 21.0, 174, 176),                     # after V's commit
        {"kind": "seat_hold", "row": "2024-08-04", "end": 15.0, "outcome": "committed"},
        {"kind": "ops_retime", "row": "2024-08-04", "end": 16.0, "outcome": "committed"},
    ]
    assert rc.window_fields(record, "2024-08-04", events) == {
        "window_seconds": 10.0, "search_missed": False, "window_fare_changes": 2,
        "window_fare_returned": True, "window_seat_holds": 1,
    }
    assert rc.window_fields(record, "2024-08-04", events[:2])["window_fare_returned"] is False
    assert rc.window_fields(record, "2024-08-04", [])["window_fare_returned"] is False
    without = rc.window_fields(record, "2024-08-04", None)  # no b_oltp
    assert without["window_seconds"] == 10.0 and without["window_fare_changes"] is None
    assert rc.window_fields({}, "2024-08-04", events)["window_seconds"] is None
    manifest = {"requests": [{"date": "2024-08-04"}] * 3 + [{"date": "2024-08-05"}]}
    assert rc.hot_row(manifest) == "2024-08-04"
    assert rc.hot_fare_rate(events, manifest, 30.0) == round(4 / 30, 6)


def ran_result(cell: rc.Cell, manifest: dict, **changes) -> dict:
    """A method's output that passes every check of a run line."""

    config = rc.configuration(cell.position, cell.line)
    records = [
        {"request_id": req["request_id"], "outcome": "booked", "latency": 30.0, "pool_waits": {"seconds": 0.0}}
        for req in manifest["requests"]
    ]
    result = {
        "records": records, "history": ab.HISTORY, "manifest_sha256": manifest["sha256"],
        "system_database": {"missing": [], "unexpected": [], "found": 1, "expected": 1},
        "workflows": {r["request_id"]: "SUCCESS" for r in records}, "business_check": [],
        "consistency_check": [], "batch_seconds": 60.0, "pools": {},
        "launch": {"dory_limits": config.dory_settings()},
        "ablation": {**config.to_dict(), "prompt_sha256": ab.prompt_sha256(config.search)},
        "injected": [{"point": cell.injection[0], "write": cell.injection[1]}] if cell.injection else [],
    }
    for name, value in changes.items():
        result[name] = value
    return result


def test_a_run_lines_checks(tmp_path):
    condition = rc.STAGES["ablation-control-private"]["condition"]
    cell = rc.Cell("react", "C3", 8, (0,))
    manifest = hist.make_manifest(ab.HISTORY, 2, "private", seed=0, requests_per_worker=1)

    def line(**changes):
        ran = {"exit_code": 0, "process_seconds": 61.0, "result": ran_result(cell, manifest, **changes)}
        return rc.run_line("ablation-control-private", cell, 0, "KEY", condition, 0.0, "RUN", manifest, ran, None,
                           tmp_path)

    good = line()
    assert good["valid"], good["problems"]
    assert (good["method"], good["agent"], good["line"], good["position"], good["config"]) == (
        "react", "react", "C3", 8, "KEY")
    assert good["condition"] == "w16-priv-d0" and good["history"] == 7 and good["injection"] is None
    # Agent errors and timed-out tasks are outcomes, not reasons.
    records = ran_result(cell, manifest)["records"]
    records[0]["outcome"], records[1]["outcome"] = "agent_error", "timed_out"
    assert line(records=records)["valid"]
    assert line(history=1)["problems"] == ["the run had history 1, not 7"]
    assert "is not" in line(ablation={**ran_result(cell, manifest)["ablation"], "search": "raw"})["problems"][0]
    assert line(launch={"dory_limits": {"repair_mode": "lineage", "early_validation": "off"}})["problems"] == [
        "Dory ran with early_validation 'off', not 'repair'"]
    assert line(consistency_check=[{"request_id": "request_0001"}])["problems"] == ["1 inconsistent bookings"]
    assert line(injected=[{"point": "after_search", "write": "seat_hold"}])["problems"] == [
        "injected [('after_search', 'seat_hold')], not []"]
    records = ran_result(cell, manifest)["records"]
    records[0]["outcome"] = "failed"
    assert line(records=records)["problems"] == ["1 failed"]


def summary_run(agent, line, position, seed, run_id, valid=True, condition="w16-h0.9-d0-r1-k28-pf") -> dict:
    return {"method": agent, "agent": agent, "line": line, "position": position, "seed": seed, "run_id": run_id,
            "condition": condition, "valid": valid, "injection": None, "llm": "real", "llm_model": "gpt-4o"}


def summary_request(run: dict, latency: float, executions: int, outcome: str = "booked") -> dict:
    return {"method": run["method"], "run_id": run["run_id"], "latency": latency, "outcome": outcome,
            "reasoning": {"review_history": executions}}


def test_the_pairs():
    runs = [
        summary_run("react", "C2", 8, 0, "a"), summary_run("react", "C3", 8, 0, "b"),
        summary_run("react", "C2", 8, 1, "c"), summary_run("react", "C3", 8, 1, "d"),
        summary_run("react", "C2", 8, 2, "e"), summary_run("react", "C3", 8, 2, "f", valid=False),
        summary_run("react", "C0", 6, 0, "g"), summary_run("react", "C2", 6, 0, "h"),
        summary_run("workflow", "C0", 6, 0, "i"), summary_run("workflow", "C1", 6, 0, "j"),
        summary_run("workflow", "C2", 6, 0, "k"),
    ]
    latency = {"a": 60, "b": 50, "c": 70, "d": 56, "e": 80, "f": 10, "g": 90, "h": 60, "i": 40, "j": 30, "k": 28}
    requests = [summary_request(run, latency[run["run_id"]], 10) for run in runs]
    requests.append(summary_request(runs[1], 30, 8, outcome="timed_out"))  # b: 50 and 30, booked 50
    rows = {(r["agent"], r["position"], r["step"], r["metric"]): r for r in rc.pairs(runs, requests)}
    c2c3 = rows[("react", 8, "C2 -> C3", "latency_all_mean_s")]
    assert (c2c3["pairs"], c2c3["seeds"]) == (2, "0,1")  # seed 2's C3 is not valid
    assert (c2c3["mean_first"], c2c3["mean_second"], c2c3["mean_difference"]) == (65, 48, -17)
    assert c2c3["sd_difference"] == round(statistics.stdev([-20, -14]), 2)
    assert rows[("react", 8, "C2 -> C3", "latency_booked_mean_s")]["mean_second"] == 53
    assert rows[("react", 8, "C2 -> C3", "llm_executions_per_task")]["mean_second"] == 9.5
    proxy = rows[("react", 6, "C0 -> C2", "latency_all_mean_s")]
    assert proxy["note"] == "C0 stands for C1 (not run)" and proxy["mean_difference"] == -30
    # Where C1 ran, its two steps are reported and the C0 -> C2 shortcut is not.
    assert ("workflow", 6, "C0 -> C1", "latency_all_mean_s") in rows
    assert ("workflow", 6, "C1 -> C2", "latency_all_mean_s") in rows
    assert ("workflow", 6, "C0 -> C2", "latency_all_mean_s") not in rows


# ============================================================
# The runner through Dory
# ============================================================

def run_runner(*args: str, timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "premise_bench.task8_ablation_compare", *args],
        cwd=TAU_BENCH, env=os.environ.copy(), capture_output=True, text=True, timeout=timeout,
    )


def jsonl(path: Path) -> list[dict]:
    return [json.loads(text) for text in path.read_text().splitlines()]


SMALL = ("--stage", "ablation-repeats-ev", "--agents", "react", "--lines", "C2,C3", "--positions", "8", "--workers", "2",
         "--requests-per-worker", "1", "--reasoning-seconds", "0.05", "--b-oltp-think", "2", "--llm", "fake",
         "--deadline", "300")


def test_a_small_stage_on_the_fake_model(database, tmp_path):
    """ReAct C2 against C3 at a = 8 on 2 workers, the sweep's condition: valid runs, keys, pairing, resume, summaries."""

    needs_methods()
    out = tmp_path / "run"
    done = run_runner("run", *SMALL, "--seeds", "1,2", "--output", str(out))
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    runs = jsonl(out / "runs.jsonl")
    assert all(r["valid"] for r in runs), [r["problems"] for r in runs]
    assert [(r["line"], r["seed"]) for r in runs] == [("C3", 1), ("C2", 1), ("C2", 2), ("C3", 2)]
    assert {r["config"] for r in runs} == {"w2-h0.9-d0.05-r1-k2-pf-a8-C2-fake", "w2-h0.9-d0.05-r1-k2-pf-a8-C3-fake"}
    for seed in (1, 2):
        assert len({r["manifest_sha256"] for r in runs if r["seed"] == seed}) == 1  # a pair shares its manifest
    assert runs[0]["manifest_sha256"] != runs[2]["manifest_sha256"]
    for r in runs:
        assert (r["agent"], r["position"], r["history"], r["llm"]) == ("react", 8, 7, "fake")
        assert r["b_oltp"] == {"ratio": 1.0, "threads": 2, "think": 2.0, "mix": dict(rc.DEFAULT_MIX), "price": "fine"}
        assert r["hot_fare_changes_per_s"] is not None and r["injected"] == []
    config = json.loads((out / "config.json").read_text())
    assert config["llm"]["prompt_sha256"] == t8.PROMPT_SHA256  # the runner's own; each run shows its search's
    assert config["order"][0] == "react w2-h0.9-d0.05-r1-k2-pf-a8-C3-fake-s1"
    requests = jsonl(out / "requests.jsonl")
    assert len(requests) == 8 and {r["line"] for r in requests} == {"C2", "C3"}
    for r in requests:
        assert r["outcome"] == "booked" and r["position"] == 8, (r["outcome"], r.get("detail"), r.get("dory"))
        assert r["window_seconds"] > 0 and r["window_fare_changes"] is not None, (r["window_seconds"], r.get("dory"))
    calls = jsonl(out / "model_calls.jsonl")
    assert len(calls) >= 80 and all(c["rate_limited"] == 0 for c in calls)
    pairs = {(p["step"], p["metric"]): p for p in csv.DictReader(open(out / "pairs.csv"))}
    assert pairs[("C2 -> C3", "latency_all_mean_s")]["pairs"] == "2", pairs
    assert len(list(csv.DictReader(open(out / "sweep.csv")))) == 2
    summary = (out / "summary.md").read_text()
    assert "Steps of the stack" in summary and "Invalid runs" not in summary

    # Resume keeps the four runs and adds seed 3's pair.
    done = run_runner("run", *SMALL, "--seeds", "1,2,3", "--output", str(out), "--resume")
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    again = jsonl(out / "runs.jsonl")
    assert again[:4] == runs
    assert [(r["line"], r["seed"]) for r in again[4:]] == [("C3", 3), ("C2", 3)], done.stdout[-3000:]
    assert all(r["valid"] for r in again), [r["problems"] for r in again]
    refused = run_runner("run", *SMALL[:-4], "--llm", "scripted", "--deadline", "300", "--output", str(out), "--resume")
    assert refused.returncode != 0 and "was run with llm" in refused.stderr, refused.stderr[-2000:]
    # The cap counts the kept runs' calls: the next run (2 tasks x 698 calls at 300 s) cannot start one call short.
    made = sum(1 for _ in open(out / "model_calls.jsonl"))
    capped = run_runner("run", *SMALL, "--seeds", "1,2,3,4", "--output", str(out), "--resume",
                        "--max-calls", str(made + 1395))
    assert capped.returncode != 0, capped.stdout[-2000:]
    assert f"--max-calls {made + 1395}: {made} calls made, and the next run could make 1396" in capped.stderr
    assert jsonl(out / "runs.jsonl") == again

    # summarize reproduces the run's summaries, also from runs/ alone.
    copy_dir = tmp_path / "copy"
    shutil.copytree(out, copy_dir)
    (copy_dir / "requests.jsonl").unlink()
    for source in (out, copy_dir):
        target = tmp_path / f"summary-{source.name}"
        done = run_runner("summarize", str(source), "--output", str(target))
        assert done.returncode == 0, done.stderr[-3000:]
        for name in ("summary.md", "sweep.csv", "pairs.csv"):
            assert (target / name).read_bytes() == (out / name).read_bytes(), (source.name, name)


def test_the_mechanism_stage_through_the_runner(database, tmp_path):
    """The early-validation pair and ReAct C2's seat hold, scripted: the summary finds the main tab's counts."""

    needs_methods()
    out = tmp_path / "mechanism"
    done = run_runner(
        "run", "--stage", "ablation-mechanism", "--agents", "react", "--lines", "C2,C3", "--seeds", "0",
        "--llm", "scripted", "--reasoning-seconds", "0.05", "--deadline", "300", "--output", str(out),
    )
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    runs = jsonl(out / "runs.jsonl")
    assert [(r["line"], r["injection"]) for r in runs] == [
        ("C2", {"point": "after_search", "write": "seat_hold"}),
        ("C2", {"point": "after_review_3", "write": "price_change"}),
        ("C3", {"point": "after_review_3", "write": "price_change"}),
    ]
    assert all(r["valid"] for r in runs), [r["problems"] for r in runs]
    assert [r["config"] for r in runs] == ["w1-priv-d0.05-a8-C2-xs-hold", "w1-priv-d0.05-a8-C2-xr3-fare",
                                           "w1-priv-d0.05-a8-C3-xr3-fare"]
    summary = (out / "summary.md").read_text()
    table = [l for l in summary.splitlines() if l.startswith("| observation reduction") or l.startswith("| early")]
    assert len(table) == 3 and all("| yes |" in l for l in table), table
    assert "| early validation | react | C3 | 0 | booked | 13 / 13 | 1 / 1 | yes |" in summary
    assert not (out / "pairs.csv").read_text().strip().splitlines()[1:]  # mechanism runs are not paired


# ============================================================
# The figure
# ============================================================

def test_the_figure(tmp_path):
    """
    The figure script on a made-up sweep.csv: every agent's C0 to C3 at
    a = 2-8 (ReAct C1 too, as step 13 runs it), no C2-observe, no injected
    write, only the sweep's condition.
    """

    pytest.importorskip("matplotlib")
    sweep = tmp_path / "sweep"
    control = tmp_path / "control"
    sweep.mkdir()
    control.mkdir()
    fields = ["condition", "injection", "agent", "line", "position", "latency_all_mean_s", "reasoning_per_request",
              "timed_out"]
    rows = [
        {"condition": "w16-h0.9-d0-r1-k28-pf", "injection": "", "agent": agent, "line": line, "position": a,
         "latency_all_mean_s": 10.0 * (i + 1) * a, "reasoning_per_request": 10 + a,
         "timed_out": 5 if line == "C0" and a >= 6 else 0}  # C0's points where tasks timed out are drawn hollow
        for agent in ("react", "workflow") for i, line in enumerate(("C0", "C1", "C2", "C3", "C2-observe"))
        for a in (2, 4, 6, 8)
    ]
    rows.append({**rows[0], "injection": "after_search/price_change"})
    rows.append({**rows[0], "condition": "w16-h0.9-d0-r1-k28-a8"})
    with open(sweep / "sweep.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    with open(control / "sweep.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerow({**rows[0], "condition": "w16-priv-d0", "line": "C2", "position": 8,
                         "latency_all_mean_s": 14.5})
    figures = tmp_path / "figures"
    script = TAU_BENCH / "plots" / "task8" / "plot_task8_ablation.py"
    done = subprocess.run(
        [sys.executable, str(script), "--results", str(sweep), "--control", str(control), "--out", str(figures)],
        capture_output=True, text=True, timeout=300,
    )
    assert done.returncode == 0, done.stderr[-3000:]
    for agent in ("react", "workflow"):
        for kind in ("latency", "llm-calls"):
            for suffix in ("pdf", "png"):
                assert (figures / f"task8-ablation-{agent}-{kind}.{suffix}").stat().st_size > 0
    drawn = list(csv.DictReader(open(figures / "task8-ablation.csv")))
    assert len(drawn) == 2 * 4 * 4
    assert {(r["agent"], r["line"], r["a"]) for r in drawn if r["line"] == "C1" and r["agent"] == "react"} == {
        ("react", "C1", str(a)) for a in (2, 4, 6, 8)}
    assert not [r for r in drawn if r["line"] == "C2-observe"]
    assert [r["latency_all_mean_s"] for r in drawn if (r["agent"], r["line"], r["a"]) == ("react", "C0", "2")] == ["20.0"]
    assert [r["timed_out"] for r in drawn if (r["agent"], r["line"]) == ("react", "C0")] == ["0", "0", "5", "5"]
    missing = subprocess.run(
        [sys.executable, str(script), "--results", str(sweep), "--condition", "w16-h0.5-d0", "--out", str(figures)],
        capture_output=True, text=True, timeout=300,
    )
    assert missing.returncode != 0 and "no row at w16-h0.5-d0" in missing.stderr
