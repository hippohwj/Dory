"""
The ablation of Dory's optimizations on task 8: its tools (task8_tools,
on toolspec).

- without a database: the seat flags for 0, 1, 2 and 400 free seats, every
  other field of a flight kept, the projection applied twice giving equal
  results, and the two variants (the same tool names; only the search
  differs);
- with the database: the tools' real outputs, the booking's included,
  valid against their declared schemas; install() of the raw variant
  returning and tracing what today's tools do; the predicate variant
  keeping the search's step name and its "tool" trace event, with a
  "tool_raw" event beside it that shows the seats changed while the flags
  did not; uninstall() putting today's table back.

The database tests need the server connect_db() uses (TAU2_POSTGRES_*)
and use their own database, TASK8_DATABASE (tau2_task8_test). From
tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core:../toolspec \\
        python -m pytest -q tests/test_task8_ablation.py
"""

from __future__ import annotations

import copy
import os

os.environ.setdefault("TASK8_DATABASE", "tau2_task8_test")

import jsonschema
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from premise_bench import task8_common as t8
from premise_bench import task8_history as hist
from premise_bench import task8_tools as tools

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
