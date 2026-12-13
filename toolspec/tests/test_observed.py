"""Views and handles without a database: the expression language
(_expression.py) and a declared result (_observed.py) with a request
environment, as a tool runs without Dory."""

from __future__ import annotations

import decimal
import json

import pytest

import toolspec
from toolspec._expression import (
    MAX_DEPTH,
    MAX_LENGTH,
    Scope,
    Values,
    check,
    equal,
    evaluate,
    parse,
    parse_path,
    plain,
    text_of,
)

ROW = {
    "type": "object",
    "properties": {
        "flight_number": {"type": "string"},
        "prices": {"type": "object", "properties": {"economy": {"type": "integer"}}},
        "available_seats": {"type": "object", "volatile": True, "properties": {"economy": {"type": "integer"}}},
        "legs": {"type": "array", "items": {"type": "object", "properties": {"minutes": {"type": "integer"}}}},
    },
}
FLIGHTS = {"type": "array", "key": "flight_number", "items": ROW}
FOUND = [
    {"flight_number": "HAT271", "prices": {"economy": 174}, "available_seats": {"economy": 9},
     "legs": [{"minutes": 90}, {"minutes": 40}]},
    {"flight_number": "HAT001", "prices": {"economy": 99}, "available_seats": {"economy": 1}, "legs": []},
]


def value(text: str, this=None, handles=None):
    held = handles or {}
    return plain(evaluate(parse(text), Values(held.__getitem__, this) if this is not None else Values(held.__getitem__)))


# --- the language --------------------------------------------------------------------


def test_arithmetic_is_decimal() -> None:
    assert value("0.1 + 0.2 == 0.3", {}) is True
    assert value("174.5 * 2", {}) == 349
    assert value("7 % 3", {}) == 1 and value("-2 * 3", {}) == -6
    assert value("prices.economy * 2 <= 500", FOUND[0]) is True
    assert text_of(evaluate(parse("174 * 2"), Values(dict().__getitem__))) == "348"


def test_equality_keeps_kinds_apart() -> None:
    assert equal(decimal.Decimal(1), 1.0) and not equal(True, 1)
    assert value("1 == 1.0", {}) is True and value("true == 1", {}) is False
    assert value("'a' != 'b'", {}) is True and value("null == null", {}) is True


def test_choice_in_logic_and_tests() -> None:
    row = {"error": "no seats"}
    assert value("'error' in this ? error : null", row) == "no seats"
    assert value("'error' in this ? error : null", {"ok": 1}) is None  # the other branch is not evaluated
    assert value("'HAT271' in ['HAT271', 'HAT001']", {}) is True
    assert value("legs.all(l, l.minutes < 100)", FOUND[0]) is True
    assert value("legs.exists(l, l.minutes > 60)", FOUND[0]) is True
    assert value("legs.exists(l, l.minutes > 60)", FOUND[1]) is False
    assert value("false && (1 / 0 == 1)", {}) is False  # short-circuit


def test_errors_on_the_data() -> None:
    for text, row in (("1 / 0", {}), ("5 % 0", {}), ("legs[5].minutes", FOUND[0]), ("'a' * 2", {})):
        with pytest.raises(toolspec.EvaluationError):
            value(text, row)


def test_what_the_parser_refuses() -> None:
    for text in ("1 < 2 < 3", "a +", "import os", "x[", "'open", "a = 1"):
        with pytest.raises(toolspec.ExpressionError):
            parse(text)
    with pytest.raises(toolspec.ExpressionError):
        parse("1 + " * (MAX_LENGTH // 4) + "1")
    with pytest.raises(toolspec.ExpressionError):
        parse("(" * (MAX_DEPTH + 1) + "1" + ")" * (MAX_DEPTH + 1))
    with pytest.raises(toolspec.ExpressionError):
        parse("!" * (MAX_DEPTH + 1) + "true")
    assert parse_path("prices.economy") == ("prices", "economy") and parse_path("this") == ()


def test_the_static_check_follows_the_schema_and_the_volatile_mark() -> None:
    scope = Scope.of_row(ROW, {})
    assert check(parse("prices.economy * 2 <= 500"), scope).volatile is None
    assert check(parse("available_seats.economy"), scope).volatile == "available_seats"
    assert check(parse("available_seats.economy + 1"), scope).volatile == "available_seats"  # arithmetic keeps it
    assert check(parse("available_seats.economy >= 2"), scope).volatile is None  # a comparison drops it
    with pytest.raises(toolspec.ExpressionError, match="no field price"):
        check(parse("price"), scope)
    assert check(parse("fare_3_HAT271 * 2"), Scope(handles={"fare_3_HAT271": None})).volatile is None
    assert check(parse("seats_3_HAT271"), Scope(handles={"seats_3_HAT271": "available_seats"})).volatile


# --- a declared result -----------------------------------------------------------------


SEARCH = toolspec.Observed("search_direct_flight", FLIGHTS, read_only=True)


def search(**given):
    return SEARCH.run(lambda **_: json.dumps(FOUND), {"date": "2024-06-01"}, text=True, **given)


def test_without_observe_the_result_comes_whole_but_for_volatile_fields() -> None:
    [first, _] = json.loads(search())
    assert first["available_seats"] == toolspec.VOLATILE_NOTE and first["prices"] == {"economy": 174}


def test_where_and_observe() -> None:
    got = json.loads(search(where="flight_number == 'HAT271'", observe=[
        {"name": "fare", "expr": "prices.economy"},
        {"name": "seats_for_2", "expr": "available_seats.economy >= 2"},
    ]))
    assert got == [{"flight_number": "HAT271", "fare": 174, "seats_for_2": True}]
    assert json.loads(search(observe=[]))[1] == {"flight_number": "HAT001"}


def test_calls_refused_before_the_tool_runs() -> None:
    ran = []

    def tool(**_):
        ran.append(True)
        return json.dumps(FOUND)

    for given, message in (
        ({"observe": [{"name": "s", "expr": "available_seats.economy"}]}, "available_seats is volatile"),
        ({"observe": [{"name": "p", "expr": "price.economy"}]}, "no field price"),
        ({"bind": [{"name": "fare", "path": "prices.economy"}]}, "handles need an environment"),
        ({"observe": [{"name": "a b", "expr": "1"}]}, "a b"),
    ):
        got = json.loads(SEARCH.run(tool, {}, text=True, **given))
        assert message in got["error"], got
    assert not ran


def test_a_tool_that_writes_fails_on_an_expression_that_fails() -> None:
    book = toolspec.Observed("book", {"type": "object", "properties": {"items": {"type": "array"}}})
    with pytest.raises(toolspec.ObservationError):
        book.run(lambda **_: {"items": []}, {}, observe=[{"name": "first", "expr": "items[0]"}])
    assert "error" in SEARCH.run(lambda **_: FOUND, {}, observe=[{"name": "x", "expr": "legs[3].minutes"}])


def test_a_single_value_is_this() -> None:
    total = toolspec.Observed("read_refund_total", {"type": "integer"}, read_only=True)
    assert total.run(lambda **_: 10000, {}, observe=[{"name": "fits", "expr": "this + 40000 <= 50000"}]) == {
        "fits": True
    }
    assert "use this" in total.run(lambda **_: 10000, {}, observe=[{"name": "x", "expr": "amount"}])["error"]


def test_describe() -> None:
    assert SEARCH.describe().startswith("Returns rows keyed by flight_number: {flight_number, prices: {economy}")
    assert "available_seats (volatile)" in SEARCH.describe()
    assert toolspec.Observed("n", {"type": "integer"}).describe() == "Returns an integer."


# --- handles in a request environment ----------------------------------------------------


def test_handles_bound_resolved_and_inspected() -> None:
    with toolspec.request_environment() as env:
        with env.step() as step:
            [row] = json.loads(search(where="flight_number == 'HAT271'", observe=[],
                                      bind=[{"name": "fare", "path": "prices.economy"},
                                            {"name": "seats", "path": "available_seats.economy"}], env=step))
        assert row == {"flight_number": "HAT271", "fare": {"$ref": "fare_1_HAT271"},
                       "seats": {"$ref": "seats_1_HAT271"}}
        with env.step() as step:
            assert SEARCH.resolve({"$expr": "fare_1_HAT271 * 2"}, step) == 348
            assert SEARCH.resolve([{"amount": {"$ref": "fare_1_HAT271"}}], step) == [{"amount": 174}]
            with pytest.raises(toolspec.ToolInputError, match="no handle fare_9; the handles are fare_1_HAT271"):
                SEARCH.resolve({"$ref": "fare_9"}, step)
            assert toolspec.inspect_handles([{"name": "two", "expr": "seats_1_HAT271 >= 2"}], step) == {"two": True}
            assert "volatile" in toolspec.inspect_handles([{"name": "n", "expr": "seats_1_HAT271"}], step)["error"]
        assert toolspec.render("Charged ${{fare_1_HAT271 * 2}}.", env.values) == "Charged $348."
        with pytest.raises(toolspec.RenderError):
            toolspec.render("{{nope_1}}", env.values)
    assert toolspec.render("No handles: {{x}}", {}) == "No handles: {{x}}"


def test_a_step_that_fails_publishes_nothing_and_values_are_copies() -> None:
    with toolspec.request_environment() as env:
        with pytest.raises(RuntimeError):
            with env.step() as step:
                step.bind("x_1", toolspec._observed.stored([1], None))
                assert step.bound("x_1")["value"] == [1]
                raise RuntimeError
        assert dict(env.values) == {}
        with env.step() as step:
            assert step.step_number() == 2  # the failed call counts
            kept = [1]
            step.bind("y_2", toolspec._observed.stored(kept, None))
            kept.append(2)
        assert toolspec.handle_value(env.values["y_2"]) == [1]


def test_a_reply_is_checked_against_the_handles_the_model_was_shown() -> None:
    """reply_problem names what render would fail on before the values are
    there: an unknown handle or an expression that does not parse; the
    handles shown are the {"$ref"} of the tools' results."""
    shown = toolspec.handle_refs(json.dumps([
        {"flight_number": "HAT271", "fare": {"$ref": "fare_1_HAT271"}},
        {"flight_number": "HAT001", "fare": {"$ref": "fare_1_HAT001"}, "note": {"$ref": 3}},
    ]))
    assert shown == {"fare_1_HAT271", "fare_1_HAT001"}
    assert toolspec.handle_refs("not JSON") == set() and toolspec.handle_refs({"$ref": "x_1", "y": 1}) == set()
    assert toolspec.reply_problem("Charged ${{fare_1_HAT271 * 2}}.", shown) is None
    assert toolspec.reply_problem("No handles here.", shown) is None
    assert toolspec.reply_problem("Charged ${{fare_9_HAT271}}.", shown) == (
        "{{fare_9_HAT271}}: no handle fare_9_HAT271; the handles are fare_1_HAT001, fare_1_HAT271"
    )
    assert toolspec.reply_problem("{{fare_1_HAT271 x 2}}", shown).startswith("{{fare_1_HAT271 x 2}}: unexpected 'x'")
