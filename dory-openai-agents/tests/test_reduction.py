"""@db_step(predicate=, bind=): observation reduction declared with the tool (the
paper's Sections 5.1 and 6.2). The programs are its Figure 4(b), a flight
booking whose seat count moves, and Figure 5(b), an order whose ID another
order takes first."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, Optional

import dory
import pydantic
import pytest
from agents import Agent, Runner, SQLiteSession, function_tool
from conftest import Business, Events, FakeModel, Runners, tool_results
from sqlalchemy import text
from sqlalchemy.orm import Session

from dory_openai_agents import db_step
from dory_openai_agents._reduction import Reduction, accepting_variables, filled, filled_item


class Shop:
    """The two programs' database and tools."""

    def __init__(self, business: Business) -> None:
        self.business, engine = business, business.engine
        self.flights = flights = business.create("flights", "flight {key} PRIMARY KEY, price INT NOT NULL, seats INT NOT NULL")
        self.counters = counters = business.create("counters", "name {key} PRIMARY KEY, n INT NOT NULL")
        self.orders = orders = business.create("orders", "order_id INT PRIMARY KEY, items {key}, note {key}")
        self.change(f"INSERT INTO {flights} VALUES ('HAT271', 174, 10)")
        self.change(f"INSERT INTO {counters} VALUES ('order', 3001)")
        self.sent: list[str] = []

        def search(flight: str) -> dict[str, Any]:
            """A direct flight."""
            with Session(engine) as session:
                row = session.execute(text(f"SELECT price, seats FROM {flights} WHERE flight = :f"), {"f": flight})
                return dict(row.one()._mapping)

        def order(items: str) -> dict[str, Any]:
            """Place a new order."""
            with Session(engine) as session, session.begin():
                n = session.execute(text(f"SELECT n FROM {counters} WHERE name = 'order'")).scalar_one()
                session.execute(text(f"UPDATE {counters} SET n = n + 1 WHERE name = 'order'"))
                session.execute(text(f"INSERT INTO {orders} VALUES (:o, :i, '-')"), {"o": n, "i": items})
            return {"order_id": n, "status": "PLACED"}

        def note(order_id: int, note: str) -> dict[str, Any]:
            """Write a note on an order."""
            with Session(engine) as session, session.begin():
                done = session.execute(
                    text(f"UPDATE {orders} SET note = :n WHERE order_id = :o"), {"n": note, "o": order_id}
                )
            return {"noted": done.rowcount}

        @function_tool
        def send(message: str) -> str:
            """Send a message."""
            self.sent.append(message)
            return "sent"

        self.search, self.order, self.send = search, order, send
        self.note = function_tool(name_override="add_note")(db_step(note))

    def tools(self, plain: bool = False) -> list[Any]:
        predicate, bind = {"seats_for_2": "seats >= 2"}, ["order_id"]
        return [
            function_tool(name_override="search_direct_flight")(
                db_step(self.search) if plain else db_step(predicate=predicate)(self.search)
            ),
            function_tool(name_override="place_new_order")(
                db_step(self.order) if plain else db_step(bind=bind)(self.order)
            ),
            self.note,
            self.send,
        ]

    def agent(self, fake: FakeModel, plain: bool = False, **more: Any) -> Agent[Any]:
        return Agent(name="shop", instructions="Serve.", model=fake.model, tools=self.tools(plain), **more)

    def change(self, sql: str) -> None:
        with self.business.engine.begin() as connection:
            connection.exec_driver_sql(sql)

    def rows(self) -> list[tuple[Any, ...]]:
        with self.business.engine.connect() as connection:
            found = connection.exec_driver_sql(f"SELECT order_id, items, note FROM {self.orders} ORDER BY order_id")
            return [tuple(row) for row in found]

    def another_order(self) -> None:
        """Another order takes the next ID and commits."""
        self.change(f"UPDATE {self.counters} SET n = n + 1 WHERE name = 'order'")


def turns(*replies: Any, before: Optional[dict[int, Callable[[], None]]] = None) -> Callable[..., Any]:
    """A model that answers by how many tool results it was sent; before[n]
    runs once, before its first answer to n results."""
    waiting = dict(before or {})

    def respond(request: dory.ChatRequest) -> Any:
        n = len(tool_results(request))
        waiting.pop(n, lambda: None)()
        reply = replies[n]
        return dory.ChatReply(tool_calls=(dory.ToolCallReply(*reply),)) if isinstance(reply, tuple) else reply

    return respond


def validations(events: Events) -> tuple[int, bool]:
    """How many V began, and whether any repair ran."""
    lines = [line for wid in events.workflows() for line in events.of(wid)]
    return sum(1 for x in lines if x.endswith("VALIDATE begin V")), any(x.startswith("REPAIR ") for x in lines)


# --- predicate pushdown: Figure 4(b) -----------------------------------------------------


SEARCH = ("search_direct_flight", {"flight": "HAT271"})


@pytest.mark.parametrize(
    "plain, left, seen, repaired",
    [
        (False, 8, "{'price': 174, 'seats_for_2': True}", False),
        (False, 1, "{'price': 174, 'seats_for_2': False}", True),
        (True, 8, "{'price': 174, 'seats': 8}", True),
    ],
)
def test_a_predicate_stands_in_place_of_the_field_it_tests(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel],
    plain: bool, left: int, seen: str, repaired: bool,
) -> None:
    """While the model thinks, others take seats. The prompt changes only when
    the outcome does; without the predicate it changes in any case."""
    app = Shop(business)
    take = lambda: app.change(f"UPDATE {app.flights} SET seats = {left}")  # noqa: E731
    fake = fake_model(turns(SEARCH, "Booked.", before={1: take}))
    assert dory_runner().run_sync(app.agent(fake, plain), "Two seats?").final_output == "Booked."
    assert tool_results(fake.server.requests[-1]) == [seen]
    assert len(fake.server.requests) == (3 if repaired else 2)
    assert validations(events) == ((2, True) if repaired else (1, False))


def test_early_validation_compares_the_outcome(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    app = Shop(business)
    take = lambda: app.change(f"UPDATE {app.flights} SET seats = 8")  # noqa: E731
    fake = fake_model(turns(SEARCH, ("place_new_order", {"items": "a"}), "Done.", before={1: take}))
    dory_runner(early_validation="repair").run_sync(app.agent(fake), "Two seats?")
    [wid] = events.workflows()
    assert any("early check" in line for line in events.of(wid))
    assert not any("early miss" in line for line in events.of(wid))
    assert validations(events) == (1, False)


# --- opaque variable bindings: Figure 5(b) ---------------------------------------------------


ORDER = ("place_new_order", {"items": "a"})
NOTE = ("add_note", {"order_id": "$order_id", "note": "for $order_id"})


@pytest.mark.parametrize("skip", [False, True])
def test_a_variable_is_v_s_value(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel], skip: bool
) -> None:
    """Another order takes 3001 while the model thinks, so V's is 3002. The
    model saw the variable only: nothing is repaired, and V's value is in the
    later tool call, the reply, and the session."""
    app, session = Shop(business), SQLiteSession("s1")
    fake = fake_model(turns(ORDER, NOTE, "Order $order_id is placed ($order_id).", before={1: app.another_order}))
    result = dory_runner(skip_unchanged_run=skip).run_sync(app.agent(fake), "Order a.", session=session)
    assert result.final_output == "Order 3002 is placed (3002)."
    assert app.rows() == [(3002, "a", "for 3002")]
    assert validations(events) == (1, False) and len(fake.server.requests) == 3
    assert tool_results(fake.server.requests[-1])[0] == "{'order_id': '$order_id', 'status': 'PLACED'}"
    assert not any("300" in json.dumps(request.messages) for request in fake.server.requests)
    # What a later run reads has the values.
    import asyncio

    items = asyncio.get_event_loop().run_until_complete(session.get_items())
    for history in (items, result.to_input_list()):
        said = json.dumps(history)
        assert "$order_id" not in said and "Order 3002 is placed" in said
        assert [json.loads(i["arguments"]) for i in history if i.get("type") == "function_call"][1] == {
            "order_id": 3002, "note": "for 3002",
        }
        assert [i["output"] for i in history if i.get("type") == "function_call_output"][0] == (
            "{'order_id': 3002, 'status': 'PLACED'}"
        )
    assert [item.output for item in result.new_items if item.type == "tool_call_output_item"][0] == {
        "order_id": 3002, "status": "PLACED",
    }


def test_without_bind_the_id_is_in_the_prompt(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    app = Shop(business)
    fake = fake_model(turns(ORDER, "Placed.", before={1: app.another_order}))
    dory_runner().run_sync(app.agent(fake, plain=True), "Order a.")
    assert validations(events) == (2, True) and app.rows() == [(3002, "a", "-")]


def test_each_binding_of_a_field_has_its_own_variable(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    app = Shop(business)
    second = ("add_note", {"order_id": "$order_id_2", "note": "b"})
    fake = fake_model(turns(ORDER, ORDER, second, "_$order_id_ and $order_id_2, not $order_ids.", before={2: app.another_order}))
    result = dory_runner().run_sync(app.agent(fake), "Twice.")
    assert result.final_output == "_3002_ and 3003, not $order_ids."
    assert app.rows() == [(3002, "a", "-"), (3003, "a", "b")]


def test_a_tool_outside_the_database_does_not_get_a_variable(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    """Its call is a Reason call, outside any transaction: there is no value.
    The model hears so, and the tool is not called."""
    app = Shop(business)
    fake = fake_model(turns(ORDER, ("send", {"message": "$order_id"}), ("send", {"message": "$5"}), "Done."))
    dory_runner().run_sync(app.agent(fake), "Order a.")
    assert app.sent == ["$5"]
    assert "send was not called" in tool_results(fake.server.requests[-1])[1]


def test_an_error_about_an_argument_does_not_show_the_value(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    app = Shop(business)

    def number(items: list[int]) -> str:
        """Takes numbers."""
        return "taken"

    agent = app.agent(fake := fake_model(turns(ORDER, ("number", {"items": "$order_id"}), "Done.", before={1: app.another_order})))
    tell = lambda context, error: f"number failed: {error}"  # noqa: E731
    agent.tools.append(function_tool(failure_error_function=tell)(db_step(number)))
    dory_runner().run_sync(agent, "Order a.")
    told = tool_results(fake.server.requests[-1])[1]
    assert "items" in told and "300" not in told
    assert validations(events) == (1, False)


def test_a_typed_reply(business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]) -> None:
    class Reply(pydantic.BaseModel):
        order: str
        status: str

    app = Shop(business)
    fake = fake_model(turns(ORDER, '{"order": "no. $order_id", "status": "PLACED"}', before={1: app.another_order}))
    result = dory_runner().run_sync(app.agent(fake, output_type=Reply), "Order a.")
    assert result.final_output == Reply(order="no. 3002", status="PLACED")


def test_what_the_model_is_told(business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]) -> None:
    """The tools' parameters take a variable, and a declared result is
    described; the application's own tools stay as they were."""
    app = Shop(business)
    agent = app.agent(fake := fake_model(turns("Hello.")))
    before = [(tool.description, json.dumps(tool.params_json_schema)) for tool in agent.tools]
    dory_runner().run_sync(agent, "Hi.")
    told = {tool["function"]["name"]: tool["function"] for tool in fake.server.requests[0].body["tools"]}
    assert "seats_for_2 is the outcome of seats >= 2" in told["search_direct_flight"]["description"]
    assert "order_id is a variable, such as $order_id" in told["place_new_order"]["description"]
    order_id = told["add_note"]["parameters"]["properties"]["order_id"]
    assert [kind["type"] for kind in order_id["anyOf"]] == ["integer", "string"]
    assert told["add_note"]["parameters"]["properties"]["note"]["type"] == "string"
    assert "anyOf" not in json.dumps(told["send"])
    assert [(tool.description, json.dumps(tool.params_json_schema)) for tool in agent.tools] == before


def test_under_the_sdk_s_own_runner_the_tool_is_what_it_is(
    business: Business, fake_model: Callable[..., FakeModel]
) -> None:
    app = Shop(business)
    fake = fake_model(turns(ORDER, "Done."))
    Runner.run_sync(app.agent(fake), "Order a.")
    assert tool_results(fake.server.requests[-1]) == ["{'order_id': 3001, 'status': 'PLACED'}"]


# --- the parts, without a database --------------------------------------------------------


def test_reducing_results_of_every_shape() -> None:
    reduce = Reduction({"cheap": "prices.economy < 200 && seats > 0"}, None).reduce
    row = {"id": "a", "prices": {"economy": 174, "business": 500}, "seats": 3}
    less = {"id": "a", "prices": {"cheap": True, "business": 500}}
    assert reduce(row) == less
    assert reduce([row, {"error": "gone"}, 7]) == [less, {"error": "gone"}, 7]
    assert json.loads(reduce(json.dumps([row]))) == [less]
    assert reduce("no JSON") == "no JSON" and reduce(None) is None and reduce("7") == "7"

    class Flight(pydantic.BaseModel):
        seats: int

    assert Reduction({"seats": "seats >= 2"}, None).reduce(Flight(seats=3)) == {"seats": True}
    with pytest.raises(ValueError, match="needs|number"):
        Reduction({"ok": "seats >= 2"}, None).reduce({"seats": "many"})


def test_marks_that_cannot_be() -> None:
    for wrong, error in (
        ({"predicate": {"ok": "seats >="}}, ValueError),
        ({"predicate": {"ok": "1 < 2"}}, ValueError),
        ({"predicate": "seats >= 2"}, TypeError),
        ({"bind": "order_id"}, TypeError),
        ({"bind": ["order id"]}, ValueError),
        ({"bind": ["this"]}, ValueError),
    ):
        with pytest.raises(error):
            db_step(**wrong)

    @db_step(bind=["order_id"])
    def tool() -> None: ...

    assert tool() is None


def test_putting_values_in() -> None:
    values = {"order_id": 3002, "name": "O'Neil", "lines": [1, 2]}
    assert filled({"a": "$order_id", "b": ["$lines", "x$name"], "c": 1}, values) == {"a": 3002, "b": [[1, 2], "xO'Neil"], "c": 1}
    assert filled("$other costs $5", values) == "$other costs $5"
    assert filled("$order_id\u53f7", values) == "3002\u53f7"
    item = {"type": "function_call", "arguments": '{"id": "$order_id", "n": "$name"}', "id": "$order_id"}
    assert filled_item(item, values) == {"type": "function_call", "arguments": '{"id": 3002, "n": "O\'Neil"}', "id": "3002"}


def test_parameters_that_take_variables() -> None:
    schema = {
        "type": "object",
        "properties": {
            "n": {"type": "integer", "description": "how many"},
            "maybe": {"anyOf": [{"type": "number"}, {"type": "null"}]},
            "text": {"type": "string"},
            "kind": {"enum": ["a", "b"], "type": "string"},
            "rows": {"type": "array", "items": {"$ref": "#/$defs/Row"}},
        },
        "$defs": {"Row": {"type": "object", "properties": {"id": {"type": "integer"}}}},
    }
    made = accepting_variables(schema)["properties"]
    assert made["n"]["description"] == "how many" and [m["type"] for m in made["n"]["anyOf"]] == ["integer", "string"]
    assert [m["type"] for m in made["maybe"]["anyOf"]] == ["number", "null", "string"]
    assert made["text"] == {"type": "string"} and len(made["kind"]["anyOf"]) == 2
    assert "anyOf" in accepting_variables(schema)["$defs"]["Row"]["properties"]["id"]
