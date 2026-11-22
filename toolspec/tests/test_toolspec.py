"""toolspec without a database: derive, schemas, determinism, hooks, a
procedure tool, variants and check_observation. The tools run on a fake
session, a dict of rows."""

from __future__ import annotations

import copy

import jsonschema
import pytest

from toolspec import ToolSpec, Variant, add_listener, check_observation, derive, digest

FLIGHTS = [
    {"flight_number": "HAT271", "origin": "ORD", "destination": "PHL", "status": "available",
     "scheduled_departure_time_est": "19:00:00", "prices": {"economy": 174},
     "available_seats": {"economy": 400, "business": 2, "basic_economy": 0}},
    {"flight_number": "HAT272", "origin": "ORD", "destination": "PHL", "status": "available",
     "scheduled_departure_time_est": "21:00:00", "prices": {"economy": 190},
     "available_seats": {"economy": 1, "business": 0, "basic_economy": 7}},
]

SEATS = {"type": "object", "additionalProperties": {"type": "integer"}}
FLAGS = {
    "type": "object",
    "additionalProperties": {
        "type": "object",
        "properties": {"for_1": {"type": "boolean"}, "for_2": {"type": "boolean"}},
        "required": ["for_1", "for_2"],
        "additionalProperties": False,
    },
}


def flight_schema(seats_key: str, seats_schema: dict) -> dict:
    return {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {"flight_number": {"type": "string"}, "prices": {"type": "object"}, seats_key: seats_schema},
            "required": ["flight_number", "prices", seats_key],
            "not": {"required": ["available_seats" if seats_key == "seat_flags" else "seat_flags"]},
        },
    }


def search_fn(session: dict, origin: str, destination: str) -> list[dict]:
    session["reads"] = session.get("reads", 0) + 1
    return [f for f in copy.deepcopy(session["flights"]) if (f["origin"], f["destination"]) == (origin, destination)]


SEARCH = ToolSpec(
    name="search_direct_flight",
    description="Search direct flights between two airports.",
    input_schema={"type": "object", "properties": {"origin": {"type": "string"}, "destination": {"type": "string"}}},
    fn=search_fn,
    output_schema=flight_schema("available_seats", SEATS),
    read_only=True,
)


def flags(count: int) -> dict:
    return {"for_1": count >= 1, "for_2": count >= 2}


def seat_flags(flight: dict) -> dict:
    rest = {k: v for k, v in flight.items() if k != "available_seats"}
    return {**rest, "seat_flags": {cabin: flags(n) for cabin, n in flight["available_seats"].items()}}


SEARCH_PREDICATE = derive(SEARCH, each_item=seat_flags, output_schema=flight_schema("seat_flags", FLAGS))


def session() -> dict:
    return {"flights": copy.deepcopy(FLIGHTS)}


def test_derive_keeps_the_name_and_every_field_its_projection_keeps():
    raw = SEARCH(session(), origin="ORD", destination="PHL")
    found = SEARCH_PREDICATE(session(), origin="ORD", destination="PHL")
    assert (SEARCH_PREDICATE.name, SEARCH_PREDICATE.input_schema, SEARCH_PREDICATE.read_only) == (
        SEARCH.name, SEARCH.input_schema, SEARCH.read_only)
    assert SEARCH_PREDICATE.raw is SEARCH and SEARCH_PREDICATE.reduced and not SEARCH.reduced
    assert len(found) == len(raw) == 2
    for before, after in zip(raw, found):
        assert {k: v for k, v in after.items() if k != "seat_flags"} == {
            k: v for k, v in before.items() if k != "available_seats"}
        assert after["seat_flags"]["economy"] == flags(before["available_seats"]["economy"])
    assert found[1]["seat_flags"]["economy"] == {"for_1": True, "for_2": False}
    # The raw tool is unchanged.
    assert SEARCH.project is None and "available_seats" in SEARCH(session(), origin="ORD", destination="PHL")[0]


def test_derive_takes_one_projection_and_composes_them():
    with pytest.raises(ValueError, match="not both and not neither"):
        derive(SEARCH, output_schema={})
    with pytest.raises(ValueError, match="not both and not neither"):
        derive(SEARCH, seat_flags, each_item=seat_flags, output_schema={})
    numbers = derive(SEARCH, lambda flights: [f["flight_number"] for f in flights],
                     output_schema={"type": "array"}, description="The flight numbers only.")
    assert numbers(session(), origin="ORD", destination="PHL") == ["HAT271", "HAT272"]
    assert numbers.description == "The flight numbers only."
    count = derive(numbers, len, output_schema={"type": "integer"})
    assert count(session(), origin="ORD", destination="PHL") == 2  # numbers' projection first


def test_outputs_validate_against_the_declared_schemas():
    jsonschema.validate(SEARCH(session(), origin="ORD", destination="PHL"), SEARCH.output_schema)
    jsonschema.validate(SEARCH_PREDICATE(session(), origin="ORD", destination="PHL"), SEARCH_PREDICATE.output_schema)
    # The schemas tell the two shapes apart.
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(SEARCH(session(), origin="ORD", destination="PHL"), SEARCH_PREDICATE.output_schema)


def test_a_projection_applied_twice_gives_equal_results():
    first = SEARCH_PREDICATE(session(), origin="ORD", destination="PHL")
    again = SEARCH_PREDICATE(session(), origin="ORD", destination="PHL")
    assert first == again and digest(first) == digest(again)


def test_hooks_record_the_raw_and_the_returned_digests():
    calls = []
    remove = add_listener(calls.append)
    try:
        s = session()
        SEARCH(s, origin="ORD", destination="PHL")
        SEARCH_PREDICATE(s, origin="ORD", destination="PHL")
        s["flights"][0]["available_seats"]["economy"] = 398  # a change the predicate does not show
        SEARCH_PREDICATE(s, origin="ORD", destination="PHL")
    finally:
        remove()
    SEARCH(session(), origin="ORD", destination="PHL")  # no listener any more
    assert [c.name for c in calls] == ["search_direct_flight"] * 3
    assert calls[0].args == {"origin": "ORD", "destination": "PHL"}
    assert not calls[0].reduced and calls[1].reduced
    # The raw result changed and the returned one did not.
    assert calls[1].raw_digest != calls[2].raw_digest
    assert calls[1].returned_digest == calls[2].returned_digest


def test_a_procedure_runs_its_tools_on_its_session_and_returns_only_its_result():
    """allocate then insert, one tool: the ID it allocates stays inside."""

    def allocate_fn(s: dict) -> int:
        s["next_id"] += 1
        return s["next_id"] - 1

    def insert_fn(s: dict, order_id: int, item: str) -> None:
        s["orders"][order_id] = item

    allocate = ToolSpec("allocate_id", "The next order ID.", {"type": "object"}, allocate_fn)
    insert = ToolSpec("insert_order", "Insert an order.", {"type": "object"}, insert_fn)

    def place_fn(s: dict, item: str) -> dict:
        order_id = allocate(s)  # a fresh local each execution
        insert(s, order_id=order_id, item=item)
        return {"item": item, "status": "placed"}

    place = ToolSpec("place_order", "Allocate an order ID and insert the order.",
                     {"type": "object", "properties": {"item": {"type": "string"}}}, place_fn,
                     output_schema={"type": "object", "properties": {"item": {}, "status": {}}})
    calls = []
    remove = add_listener(calls.append)
    try:
        first = {"next_id": 7, "orders": {}}
        assert place(first, item="tea") == {"item": "tea", "status": "placed"}
        second = {"next_id": 8, "orders": {}}  # another allocation came first
        assert place(second, item="tea") == {"item": "tea", "status": "placed"}  # the same result
    finally:
        remove()
    assert first["orders"] == {7: "tea"} and second["orders"] == {8: "tea"}  # computed again
    assert [c.name for c in calls] == ["allocate_id", "insert_order", "place_order"] * 2
    assert calls[2].returned_digest == calls[5].returned_digest
    assert calls[0].returned_digest != calls[3].returned_digest


def test_a_variant_has_one_tool_per_name():
    raw = Variant("raw", (SEARCH,))
    predicate = Variant("predicate", (SEARCH_PREDICATE,))
    assert raw.names == predicate.names == ("search_direct_flight",)
    assert predicate["search_direct_flight"] is SEARCH_PREDICATE
    with pytest.raises(KeyError, match="no tool 'book'"):
        raw["book"]
    with pytest.raises(ValueError, match="more than one tool named search_direct_flight"):
        Variant("both", (SEARCH, SEARCH_PREDICATE))
    table = predicate.table(lambda spec: lambda **args: spec(session(), **args))
    assert table["search_direct_flight"](origin="ORD", destination="PHL")[0]["seat_flags"]["economy"]["for_2"]


def test_check_observation_compares_with_the_projection_of_the_raw_value():
    assert check_observation(flags, 2, {"for_1": True, "for_2": True})
    assert not check_observation(flags, 1, {"for_1": True, "for_2": True})
    found = SEARCH(session(), origin="ORD", destination="PHL")
    assert check_observation(SEARCH_PREDICATE, found, SEARCH_PREDICATE(session(), origin="ORD", destination="PHL"))
    assert check_observation(SEARCH, found, found)
    assert not check_observation(SEARCH, found, found[:1])
