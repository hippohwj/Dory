"""Views and handles in the tools of a Dory run (@observed, inspect).

A tool that declares its result (@observed, under @db_step) takes observe
and bind beside its own parameters, and handles ({"$ref": ...},
{"$expr": ...}) in place of values; the model reads only what it asks for.
Dory's trace holds what the model read, so a change that leaves it as it
was costs no model call, and V passes the handles' own values on.

Each Dory case makes one change that commits between speculate and V (from
the fake model, as test_runner.py's do), on PostgreSQL and on SQL Server.
The first tests need no database: the tool's schema, and the SDK's own
Runner with a request environment of toolspec's.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable, Optional

import pytest
import toolspec
from agents import Agent, RunContextWrapper, Runner, function_tool
from agents.tool import default_tool_error_function
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

import dory
from conftest import Business, Events, FakeModel, Runners, tool_results
from dory import DataCallError
from dory_openai_agents import db_step
from dory_openai_agents.observed import inspect, observed

FLIGHTS = {
    "type": "array",
    "key": "flight_number",
    "items": {
        "type": "object",
        "properties": {
            "flight_number": {"type": "string"},
            "price": {"type": "integer"},
            "seats": {"type": "integer", "volatile": True},
        },
    },
}
BOOKING = {
    "type": "object",
    "properties": {
        "booking_id": {"type": "string"},
        "charged": {"type": "number", "volatile": True},
        "error": {"type": "string"},
    },
}
ORDER = {"type": "object", "properties": {"order_id": {"type": "integer", "volatile": True}}}
CREATED = {"type": "object", "properties": {"created": {"type": "boolean"}}}


def call(name: str, arguments: dict[str, Any]) -> dory.ChatReply:
    return dory.ChatReply(tool_calls=(dory.ToolCallReply(name, arguments),))


# --- the schema and the SDK's own Runner ------------------------------------------


@function_tool
@db_step
@observed(FLIGHTS, read_only=True)
def offline_search(date: str, flight_number: Optional[str] = None) -> str:
    """The flights on a date, or only the one with that flight number."""
    rows = [
        {"flight_number": "HAT271", "price": 174, "seats": 9},
        {"flight_number": "HAT001", "price": 99, "seats": 1},
    ]
    return json.dumps([row for row in rows if flight_number in (None, row["flight_number"])])


@function_tool
@db_step
@observed(BOOKING)
def offline_book(request: RunContextWrapper[dict[str, Any]], flight_number: str, amount: float) -> str:
    """Book a flight."""
    request.context.setdefault("paid", []).append(amount)
    return json.dumps({"booking_id": "B1", "charged": amount})


def test_the_schema_takes_handles_and_the_two_parameters() -> None:
    schema = offline_book.params_json_schema
    assert set(schema["properties"]) == {"flight_number", "amount", "observe", "bind"}
    assert set(schema["required"]) == set(schema["properties"])  # strict: every one, nullable
    kinds = schema["properties"]["amount"]["anyOf"]
    assert {"type": "number"} in kinds
    assert {"$ref": "#/$defs/Ref"} in kinds and {"$ref": "#/$defs/Expr"} in kinds
    assert schema["$defs"]["Ref"]["required"] == ["$ref"]
    assert "Returns {booking_id, charged (volatile), error}." in offline_book.description
    assert "keyed by flight_number" in offline_search.description


def test_observed_takes_a_synchronous_function_only() -> None:
    async def tool() -> str:
        return "{}"

    with pytest.raises(TypeError):
        observed(ORDER)(tool)


def test_the_sdk_s_runner_with_a_request_environment(fake_model: Callable[..., FakeModel]) -> None:
    """Without Dory the handles live in toolspec's request environment:
    the same calls work, and the reply is filled in by toolspec.render."""

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return call("offline_search", {
                "date": "2024-06-01",
                "flight_number": "HAT271",
                "observe": [{"name": "two_fit", "expr": "price * 2 <= 500"},
                            {"name": "seats_for_2", "expr": "seats >= 2"}],
                "bind": [{"name": "fare", "path": "price"}],
            })
        if len(results) == 1:
            return call("offline_book", {
                "flight_number": "HAT271", "amount": {"$expr": "fare_1_HAT271 * 2"},
                "observe": [{"name": "ok", "expr": "error == null"}],
            })
        if len(results) == 2:
            return call("inspect", {"observe": [{"name": "cheap", "expr": "fare_1_HAT271 < 200"}]})
        return "Charged ${{fare_1_HAT271 * 2}}."

    fake = fake_model(script)
    agent = Agent(name="a", instructions="Book.", model=fake.model, tools=[offline_search, offline_book, inspect])
    context: dict[str, Any] = {}
    with toolspec.request_environment() as env:
        result = Runner.run_sync(agent, "go", context=context)
    sent = tool_results(fake.server.requests[-1])
    assert json.loads(sent[0]) == [
        {"flight_number": "HAT271", "two_fit": True, "seats_for_2": True, "fare": {"$ref": "fare_1_HAT271"}}
    ]
    assert json.loads(sent[1]) == {"ok": True} and json.loads(sent[2]) == {"cheap": True}
    assert context["paid"] == [348.0]
    assert toolspec.render(result.final_output, env.values) == "Charged $348."

    # Outside any environment observe works, bind is refused.
    fake = fake_model(lambda request: call("offline_search", {
        "date": "2024-06-01", "bind": [{"name": "fare", "path": "price"}],
    }) if not tool_results(request) else tool_results(request)[0])
    agent = Agent(name="a", instructions="Book.", model=fake.model, tools=[offline_search])
    assert "handles need an environment" in Runner.run_sync(agent, "go").final_output


# --- an application on the business database ----------------------------------------


@dataclass
class Shop:
    """Flights, bookings and orders, and the tools on them."""

    business: Business
    flights: str
    bookings: str
    counters: str
    orders: str
    tools: dict[str, Any]

    def agent(self, model: Any, *names: str) -> Agent[Any]:
        return Agent(name="shop", instructions="Serve the customer.", model=model,
                     tools=[self.tools[n] for n in names])

    def change(self, sql: str) -> None:
        """Another transaction's change, committed now."""
        with self.business.engine.begin() as conn:
            conn.exec_driver_sql(sql.format(flights=self.flights, counters=self.counters))

    def rows(self, sql: str) -> list[tuple[Any, ...]]:
        with self.business.engine.connect() as conn:
            return [tuple(r) for r in conn.exec_driver_sql(sql.format(bookings=self.bookings, orders=self.orders))]


def shop(business: Business) -> Shop:
    flights = business.create("flights", "flight_number {key} PRIMARY KEY, price INT NOT NULL, seats INT NOT NULL")
    bookings = business.create("bookings", "booking_id {key} PRIMARY KEY, passengers INT NOT NULL, charged INT NOT NULL")
    counters = business.create("counters", "name {key} PRIMARY KEY, n INT NOT NULL")
    orders = business.create("orders", "order_id INT PRIMARY KEY, note {key}")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {flights} VALUES ('HAT271', 174, 9), ('HAT001', 99, 50)")
        conn.exec_driver_sql(f"INSERT INTO {counters} VALUES ('order', 0)")
    sessions = sessionmaker(business.engine)

    @function_tool
    @db_step
    @observed(FLIGHTS, read_only=True)
    def search(date: str, flight_number: Optional[str] = None) -> str:
        """The flights on a date, with their fares and free seats; with a
        flight number, only that flight."""
        sql = f"SELECT flight_number, price, seats FROM {flights}"
        given = {} if flight_number is None else {"f": flight_number}
        if given:
            sql += " WHERE flight_number = :f"
        with sessions.begin() as session:
            rows = session.execute(text(sql + " ORDER BY flight_number"), given).all()
        return json.dumps([{"flight_number": f, "price": p, "seats": s} for f, p, s in rows])

    @function_tool
    @db_step
    @observed(BOOKING)
    def book(request: RunContextWrapper[dict[str, Any]], flight_number: str, passengers: int, amount: float) -> str:
        """Book seats, paying the fare times the passengers."""
        with sessions.begin() as session:
            price, seats = session.execute(
                text(f"SELECT price, seats FROM {flights} WHERE flight_number = :f"), {"f": flight_number}
            ).one()
            if amount != price * passengers:
                return json.dumps({"error": f"${amount:g} is not the fare for {passengers}"})
            if seats < passengers:
                return json.dumps({"error": "not enough seats"})
            session.execute(text(f"UPDATE {flights} SET seats = seats - :p WHERE flight_number = :f"),
                            {"p": passengers, "f": flight_number})
            session.execute(text(f"INSERT INTO {bookings} VALUES (:b, :p, :c)"),
                            {"b": request.context["booking_id"], "p": passengers, "c": int(amount)})
        return json.dumps({"booking_id": request.context["booking_id"], "charged": amount})

    @function_tool
    @db_step
    @observed(ORDER)
    def next_order() -> str:
        """A new order ID."""
        with sessions.begin() as session:
            session.execute(text(f"UPDATE {counters} SET n = n + 1 WHERE name = 'order'"))
            n = session.execute(text(f"SELECT n FROM {counters} WHERE name = 'order'")).scalar_one()
        return json.dumps({"order_id": int(n)})

    @function_tool
    @db_step
    @observed(CREATED)
    def create_order(order_id: int, note: str) -> str:
        """Create the order."""
        with sessions.begin() as session:
            session.execute(text(f"INSERT INTO {orders} VALUES (:o, :n)"), {"o": order_id, "n": note})
        return json.dumps({"created": True})

    @function_tool
    @db_step
    @observed({"type": "object", "properties": {"value": {"type": "integer"}, "items": {"type": "integer"}}})
    def lookup(key: str) -> str:
        """A value and how many items it has."""
        with sessions.begin() as session:
            n = session.execute(text(f"SELECT n FROM {counters} WHERE name = 'order'")).scalar_one()
        return json.dumps({"value": int(n) + 5, "items": 0})

    tools = {t.name: t for t in (search, book, next_order, create_order, lookup)}
    tools["inspect"] = inspect
    return Shop(business, flights, bookings, counters, orders, tools)


SEARCH_HAT271 = {"date": "2024-06-01", "flight_number": "HAT271"}
OK = [{"name": "ok", "expr": "error == null"}]


def committed_once(events: Events) -> bool:
    """The run's one validate committed: no request changed, no repair."""
    [wid] = events.workflows()
    lines = events.of(wid)
    return (
        not any(x.startswith(("VALIDATE request changed ", "REPAIR ")) for x in lines)
        and sum(1 for x in lines if x.endswith("VALIDATE commit")) == 1
        and any(x.startswith("committed in attempt") for x in lines)
    )


def test_observe_hides_a_moving_seat_count(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    app = shop(business)
    changed: list[bool] = []

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return call("search", {**SEARCH_HAT271, "observe": [{"name": "seats_for_2", "expr": "seats >= 2"}]})
        if not changed:  # another booking takes 2 seats
            changed.append(True)
            app.change("UPDATE {flights} SET seats = seats - 2 WHERE flight_number = 'HAT271'")
        return f"seen {results[0]}"

    fake = fake_model(script)
    result = dory_runner().run_sync(app.agent(fake.model, "search"), "Seats for two?")
    assert result.final_output == 'seen [{"flight_number": "HAT271", "seats_for_2": true}]'
    assert len(fake.server.requests) == 2
    assert committed_once(events), events.lines


def test_observe_keeps_a_premise(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    app = shop(business)
    changed: list[bool] = []

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return call("search", {**SEARCH_HAT271, "observe": [{"name": "fare", "expr": "price"}]})
        if not changed:
            changed.append(True)
            app.change("UPDATE {flights} SET price = 180 WHERE flight_number = 'HAT271'")
        return f"fare {json.loads(results[0])[0]['fare']}"

    fake = fake_model(script)
    result = dory_runner().run_sync(app.agent(fake.model, "search"), "The fare?")
    assert result.final_output == "fare 180"
    assert len(fake.server.requests) == 3  # the model asked again after the search
    [wid] = events.workflows()
    assert any("VALIDATE changed " in x and ":search" in x for x in events.of(wid)), events.of(wid)


def order_script(app: Shop, changed: list[bool], *, observe: list[dict[str, str]] | None = None) -> Callable[..., Any]:
    """next_order (its ID bound), create_order with the handle, a reply
    naming the ID; another order ID is taken once, after next_order."""

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return call("next_order", {"observe": observe or [], "bind": [{"name": "order_id", "path": None}]})
        if not changed:
            changed.append(True)
            app.change("UPDATE {counters} SET n = n + 1 WHERE name = 'order'")
        if len(results) == 1:
            ref = json.loads(results[0])["order_id"]["$ref"]
            return call("create_order", {"order_id": {"$ref": ref}, "note": "x"})
        return "Order {{order_id_1}} created."

    return script


def test_a_handle_passes_v_s_value_on(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    app = shop(business)
    fake = fake_model(order_script(app, []))
    agent = app.agent(fake.model, "next_order", "create_order")
    result = dory_runner().run_sync(agent, "An order.", workflow_id="order-1")
    # Speculate read ID 1; another order took 1 before V, so V's ID is 2.
    assert result.final_output == "Order 2 created."
    assert app.rows("SELECT order_id FROM {orders}") == [(2,)]
    assert len(fake.server.requests) == 3
    assert committed_once(events), events.lines
    again = dory_runner().run_sync(agent, "An order.", workflow_id="order-1")
    assert again.final_output == "Order 2 created." and len(fake.server.requests) == 3


def test_an_argument_computed_from_a_handle(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    app = shop(business)
    changed: list[bool] = []

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return call("search", {
                **SEARCH_HAT271,
                "observe": [{"name": "two_fit", "expr": "price * 2 <= 500"},
                            {"name": "seats_for_2", "expr": "seats >= 2"}],
                "bind": [{"name": "fare", "path": "price"}],
            })
        if not changed:  # the fare moves; two still fit
            changed.append(True)
            app.change("UPDATE {flights} SET price = 180 WHERE flight_number = 'HAT271'")
        if len(results) == 1:
            return call("book", {"flight_number": "HAT271", "passengers": 2,
                                 "amount": {"$expr": "fare_1_HAT271 * 2"}, "observe": OK})
        return "Charged ${{fare_1_HAT271 * 2}}."

    fake = fake_model(script)
    result = dory_runner().run_sync(app.agent(fake.model, "search", "book"), "Two seats.",
                                    context={"booking_id": "B1"})
    assert result.final_output == "Charged $360."
    assert app.rows("SELECT booking_id, passengers, charged FROM {bookings}") == [("B1", 2, 360)]
    assert len(fake.server.requests) == 3
    assert committed_once(events), events.lines


def test_a_bound_value_that_is_also_observed(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """The ID crosses the threshold the model read: early validation finds it
    before the order is created, and the model is asked again."""

    app = shop(business)
    fake = fake_model(order_script(app, [], observe=[{"name": "big", "expr": "order_id >= 2"}]))
    result = dory_runner().run_sync(app.agent(fake.model, "next_order", "create_order"), "An order.")
    assert result.final_output == "Order 2 created."
    assert len(fake.server.requests) == 4  # two before the change, the one after next_order again, the reply
    [wid] = events.workflows()
    assert any("early miss " in x and ":next_order" in x for x in events.of(wid)), events.of(wid)


def test_inspect_is_a_read_like_any_other(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    app = shop(business)
    changed: list[bool] = []

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return call("next_order", {"observe": [], "bind": [{"name": "order_id", "path": None}]})
        if len(results) == 1:
            return call("inspect", {"observe": [{"name": "big", "expr": "order_id_1 >= 2"}]})
        if not changed:
            changed.append(True)
            app.change("UPDATE {counters} SET n = n + 1 WHERE name = 'order'")
        return f"big: {json.loads(results[1])['big']}"

    fake = fake_model(script)
    result = dory_runner().run_sync(app.agent(fake.model, "next_order", "inspect"), "Big?")
    assert result.final_output == "big: True"
    assert len(fake.server.requests) == 4
    [wid] = events.workflows()
    assert any("VALIDATE changed " in x and ":inspect" in x for x in events.of(wid)), events.of(wid)


def test_a_failed_step_leaves_no_handle(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    """lookup binds its value, then its observe fails on the data: a tool
    that may write fails, and its handle is dropped with it. The model gets
    the SDK's fixed message for a tool that raised, which hides the error
    (toolspec's own tests check the error's text)."""

    app = shop(business)

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return call("lookup", {"key": "k", "observe": [{"name": "per_item", "expr": "value / items"}],
                                   "bind": [{"name": "value", "path": None}]})
        if len(results) == 1:
            return call("inspect", {"observe": [{"name": "v", "expr": "value_1"}]})
        return " | ".join(results)

    fake = fake_model(script)
    result = dory_runner().run_sync(app.agent(fake.model, "lookup", "inspect"), "Look.")
    failed, inspected = result.final_output.split(" | ")
    assert failed == default_tool_error_function(None, Exception())  # type: ignore[arg-type]
    assert json.loads(inspected) == {"error": "inspect: no handle value_1; the handles are none"}


def test_a_volatile_field_is_hidden_without_observe(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    app = shop(business)

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return call("search", {**SEARCH_HAT271, "observe": None})
        if len(results) == 1:
            return call("search", {**SEARCH_HAT271, "observe": [{"name": "seats", "expr": "seats"}]})
        return " | ".join(results)

    fake = fake_model(script)
    result = dory_runner().run_sync(app.agent(fake.model, "search"), "Seats?")
    whole, observed = result.final_output.split(" | ")
    assert json.loads(whole) == [{"flight_number": "HAT271", "price": 174, "seats": toolspec.VOLATILE_NOTE}]
    assert json.loads(observed) == [{"flight_number": "HAT271", "seats": 9}]


def reply_script(app: Shop, replies: Callable[[dory.ChatRequest], str]) -> Callable[[dory.ChatRequest], Any]:
    """Search with the fare bound, book one seat paying the fare's handle,
    then the replies' answer."""

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return call("search", {**SEARCH_HAT271, "observe": [], "bind": [{"name": "fare", "path": "price"}]})
        if len(results) == 1:
            return call("book", {"flight_number": "HAT271", "passengers": 1,
                                 "amount": {"$ref": "fare_1_HAT271"}, "observe": OK})
        return replies(request)

    return script


def asked_again(request: dory.ChatRequest) -> bool:
    return "Your reply was not sent" in request.last("system")


def test_a_reply_naming_an_unknown_handle_is_written_again(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """A final reply whose {{...}} names a handle the tools did not return
    goes back to the model with what is wrong, before the run commits; the
    reply it writes then is the one exported, and the run commits once."""
    app = shop(business)
    fake = fake_model(reply_script(
        app, lambda request: "Charged ${{fare_1_HAT271}}." if asked_again(request) else "Charged ${{fare_9_HAT271}}."
    ))
    result = dory_runner().run_sync(
        app.agent(fake.model, "search", "book"), "One seat.", context={"booking_id": "B1"}
    )
    assert result.final_output == "Charged $174."
    assert app.rows("SELECT booking_id, charged FROM {bookings}") == [("B1", 174)]
    assert committed_once(events), events.lines
    assert len(fake.server.requests) == 4
    told = fake.server.requests[-1].last("system")
    assert "{{fare_9_HAT271}}: no handle fare_9_HAT271; the handles are fare_1_HAT271" in told
    # Only the reply the model ended with joins the conversation.
    assert "fare_9_HAT271" not in json.dumps([item.to_input_item() for item in result.new_items], default=str)


def test_a_reply_that_stays_wrong_does_not_commit(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    """A model that names an unknown handle again each time is asked twice
    more; then its reply stands, rendering it in V fails, and so does the
    run: nothing commits."""
    app = shop(business)
    fake = fake_model(reply_script(app, lambda request: "Charged ${{fare_9_HAT271}}."))
    with pytest.raises(DataCallError, match="fare_9_HAT271"):
        dory_runner().run_sync(app.agent(fake.model, "search", "book"), "One seat.", context={"booking_id": "B1"})
    assert app.rows("SELECT booking_id FROM {bookings}") == []
    assert len(fake.server.requests) == 2 + 3


def test_every_expression_gives_the_same_value_each_time(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The steps run several times (speculate, each later step's transaction,
    V): each expression of the run is evaluated more than once, always to
    the same value on the same row."""

    import toolspec._observed as observing

    values: dict[tuple[str, str], list[str]] = {}
    evaluate = observing.evaluate

    def recorded(node: Any, scope: Any) -> Any:
        value = evaluate(node, scope)
        row = repr(scope.this) if scope.has_row else ""
        values.setdefault((repr(node), row), []).append(repr(value))
        return value

    monkeypatch.setattr(observing, "evaluate", recorded)
    app = shop(business)

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return call("search", {
                **SEARCH_HAT271,
                "observe": [{"name": "two_fit", "expr": "price * 2 <= 500"},
                            {"name": "seats_for_2", "expr": "seats >= 2"}],
                "bind": [{"name": "fare", "path": "price"}],
            })
        if len(results) == 1:
            return call("book", {"flight_number": "HAT271", "passengers": 2,
                                 "amount": {"$expr": "fare_1_HAT271 * 2"}, "observe": OK})
        return "Charged ${{fare_1_HAT271 * 2}}."

    fake = fake_model(script)
    result = dory_runner().run_sync(app.agent(fake.model, "search", "book"), "Two seats.",
                                    context={"booking_id": "B1"})
    assert result.final_output == "Charged $348."
    assert len(values) >= 3  # the search's observe, the payment's expression
    assert all(len(seen) >= 2 and len(set(seen)) == 1 for seen in values.values()), values
