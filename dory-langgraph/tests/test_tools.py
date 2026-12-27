"""The tools of a ReAct agent as LangGraph has them (create_react_agent, or a
ToolNode of the application's own graph): each call of a tool marked @db_step is
one Data call, of any other tool one Reason call.

The cases: an agent that commits, and one whose read changes; several tool
calls of a turn; a tool whose function fails, with the message its ToolNode
makes of the error; the arguments LangGraph injects; a tool that returns a
Command, or an artifact; the application's own wrapper; and what
@db_step(predicate=, bind=) does with a result.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from typing import Annotated, Any, TypedDict

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import InjectedToolCallId, tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import InjectedState, ToolNode, ToolRuntime, create_react_agent
from langgraph.types import Command, interrupt
from sqlalchemy import text
from sqlalchemy.orm import Session

import dory_langgraph
from conftest import Business, Events, Scripted, in_order
from dory import DataCallError, Dory, DoryError, Reason, ReasonCallError
from dory_langgraph import db_step

THREAD = {"configurable": {"thread_id": "t1"}}


class Shop:
    """Orders and stock, and the tools that use them."""

    def __init__(self, business: Business) -> None:
        self.engine = engine = business.engine
        self.stock, self.orders = f"{business.prefix}stock", f"{business.prefix}orders"
        with engine.begin() as conn:
            conn.exec_driver_sql(f"CREATE TABLE {self.stock} (item text PRIMARY KEY, price int, left_ int)")
            conn.exec_driver_sql(f"INSERT INTO {self.stock} VALUES ('book', 12, 10), ('pen', 2, 1)")
            conn.exec_driver_sql(f"CREATE TABLE {self.orders} (id int PRIMARY KEY, item text, note text)")
        stock, orders = self.stock, self.orders
        self.mailed: list[str] = []

        @tool
        @db_step
        def look_up(item: str) -> dict[str, Any]:
            """The price and stock of an item."""
            with Session(engine) as session:
                row = session.execute(text(f"SELECT price, left_ FROM {stock} WHERE item = :i"), {"i": item}).one()
            return {"item": item, "price": row.price, "left": row.left_}

        @tool
        @db_step
        def order(item: str) -> str:
            """Order one of an item."""
            with Session(engine) as session, session.begin():
                session.execute(text(f"UPDATE {stock} SET left_ = left_ - 1 WHERE item = :i"), {"i": item})
                number = session.execute(text(f"SELECT COALESCE(MAX(id), 3000) + 1 FROM {orders}")).scalar_one()
                session.execute(text(f"INSERT INTO {orders} VALUES (:n, :i, '')"), {"n": number, "i": item})
            return f"order {number}"

        @tool
        def mail(to: str) -> str:
            """Send a mail."""
            self.mailed.append(to)
            return f"mailed {to}"

        self.look_up, self.order, self.mail = look_up, order, mail

    def sql(self, statement: str) -> list[Any]:
        with self.engine.connect() as conn:
            result = conn.exec_driver_sql(statement)
            rows = list(result.all()) if result.returns_rows else []
            conn.commit()
            return rows


def script(*turns: Any) -> Callable[[Any], Any]:
    """A model that takes these turns; a turn may be a function of the
    messages."""

    def answer(messages: Any) -> Any:
        turn = turns[sum(isinstance(m, AIMessage) for m in messages)]
        return turn(messages) if callable(turn) else turn

    return answer


def tool_node(tools: list[Any], *calls: tuple[str, dict[str, Any]], **options: Any) -> StateGraph:
    """A graph that runs these tool calls in a ToolNode."""
    turn = [{"name": name, "args": args, "id": f"c{n}"} for n, (name, args) in enumerate(calls)]
    builder = StateGraph(options.pop("state", MessagesState))
    builder.add_node("ask", lambda state: {"messages": [AIMessage("", tool_calls=turn)]})
    builder.add_node("tools", ToolNode(tools, **options))
    builder.add_edge(START, "ask")
    builder.add_edge("ask", "tools")
    return builder


def outputs(state: Any) -> list[str]:
    return [m.content for m in state["messages"] if isinstance(m, ToolMessage)]


# --- an agent ----------------------------------------------------------------------------------


def test_a_react_agent(business: Business, core: Dory, events: Events, tenant: str) -> None:
    shop = Shop(business)
    fake = Scripted(
        answer=script(
            [("look_up", {"item": "book"}), ("look_up", {"item": "pen"})],
            [("order", {"item": "book"}), ("mail", {"to": "ann"})],
            lambda messages: f"Done: {messages[-2].content}.",
        )
    )
    compiled = create_react_agent(
        dory_langgraph.model(fake), [shop.look_up, shop.order, shop.mail], checkpointer=InMemorySaver()
    )
    agent = dory_langgraph.graph(compiled, core, tenant_id=tenant)
    result = agent.invoke({"messages": [HumanMessage("A book, please.")]}, THREAD)
    assert result["messages"][-1].content == "Done: order 3001."
    assert outputs(result)[2:] == ["order 3001", "mailed ann"]
    assert json.loads(outputs(result)[0]) == {"item": "book", "price": 12, "left": 10}
    assert shop.sql(f"SELECT id, item FROM {shop.orders}") == [(3001, "book")]
    assert shop.mailed == ["ann"] and len(fake.asked) == 3  # nothing again in V
    [wid] = events.workflows()
    in_v = [e.split(" ", 1)[1] for e in events.of(wid) if e.startswith("VALIDATE ") and ":" in e and "dory" not in e]
    assert in_v == [
        "take recorded output 0:agent", "run in V 1:look_up", "run in V 2:look_up", "take recorded output 3:agent",
        "run in V 4:order", "take recorded output 5:mail", "take recorded output 6:agent",
    ], events.of(wid)
    assert agent.compiled.get_state(THREAD).values["messages"] == result["messages"]


def test_an_agent_whose_read_changes(business: Business, core: Dory, events: Events, tenant: str) -> None:
    """While the model decides, the price goes up. The agent asks again with the
    new price, and only that commits."""
    shop = Shop(business)

    def decide(messages: Any) -> Any:
        price = json.loads(messages[-1].content)["price"]
        if len(fake.asked) == 2:
            shop.sql(f"UPDATE {shop.stock} SET price = 99 WHERE item = 'book'")
        return [("order", {"item": "book"})] if price < 20 else "Too expensive."

    fake = Scripted(answer=script([("look_up", {"item": "book"})], decide, "Ordered."))
    agent = dory_langgraph.graph(
        create_react_agent(dory_langgraph.model(fake), [shop.look_up, shop.order]), core, tenant_id=tenant
    )
    result = agent.invoke({"messages": [HumanMessage("A book below 20.")]})
    assert result["messages"][-1].content == "Too expensive."
    assert shop.sql(f"SELECT * FROM {shop.orders}") == []
    assert shop.sql(f"SELECT left_ FROM {shop.stock} WHERE item = 'book'") == [(10,)]
    [wid] = events.workflows()
    assert in_order(events.of(wid), ["SPECULATE early miss 1:look_up", "REPAIR", "VALIDATE commit"]), events.of(wid)


def test_the_calls_of_a_turn_run_one_at_a_time(business: Business, core: Dory, tenant: str) -> None:
    threads: list[int] = []

    @tool
    def where(n: int) -> str:
        """The thread."""
        threads.append(threading.get_ident())
        return str(n)

    graph = tool_node([where], *[("where", {"n": n}) for n in range(4)])
    agent = dory_langgraph.graph(graph.compile(), core, tenant_id=tenant)
    assert outputs(agent.invoke({"messages": []})) == ["0", "1", "2", "3"]
    assert threads == [threading.get_ident()] * 4


# --- a tool that fails -----------------------------------------------------------------------------


@pytest.mark.parametrize("handled", [True, "Try another item.", (ValueError,), lambda e: f"no: {e}"])
def test_an_error_its_tool_node_handles(
    business: Business, core: Dory, tenant: str, handled: Any
) -> None:
    """The model reads the message the plain graph gives it, and what the
    failed call wrote is undone, also what its function had committed."""
    shop = Shop(business)

    @tool
    @db_step
    def cancel(item: str) -> str:
        """Cancel an item."""
        with Session(shop.engine) as session, session.begin():
            session.execute(text(f"UPDATE {shop.stock} SET left_ = 0 WHERE item = 'pen'"))
        raise ValueError(f"no order of {item}\nat all")

    graph = tool_node([cancel, shop.order], ("cancel", {"item": "x"}), ("order", {"item": "book"}),
                      handle_tool_errors=handled)
    plain = graph.compile().invoke({"messages": []})
    shop.sql(f"UPDATE {shop.stock} SET left_ = 1 WHERE item = 'pen'")
    result = dory_langgraph.graph(graph.compile(), core, tenant_id=tenant).invoke({"messages": []})
    assert outputs(result)[0] == outputs(plain)[0]
    assert [m.status for m in result["messages"] if isinstance(m, ToolMessage)] == ["error", "success"]
    assert outputs(result)[1] == "order 3002"
    assert shop.sql(f"SELECT left_ FROM {shop.stock} ORDER BY item") == [(8,), (1,)]


def test_an_error_its_tool_node_does_not_handle(business: Business, core: Dory, tenant: str) -> None:
    @tool
    @db_step
    def cancel(item: str) -> str:
        """Cancel an item."""
        raise KeyError(item)

    @tool
    def mail(to: str) -> str:
        """Send a mail."""
        raise KeyError(to)

    for tools, call, error in (([cancel], ("cancel", {"item": "x"}), DataCallError), ([mail], ("mail", {"to": "x"}), ReasonCallError)):
        for handled in (False, (ValueError,)):
            graph = tool_node(tools, call, handle_tool_errors=handled)
            with pytest.raises(error, match="KeyError: 'x'"):
                dory_langgraph.graph(graph.compile(), core, tenant_id=tenant).invoke({"messages": []})


def test_a_database_error_and_wrong_calls(business: Business, core: Dory, tenant: str) -> None:
    shop = Shop(business)
    shop.sql(f"INSERT INTO {shop.orders} VALUES (1, 'pen', '')")

    @tool
    @db_step
    def add(number: int) -> str:
        """Add an order."""
        with Session(shop.engine) as session, session.begin():
            session.execute(text(f"INSERT INTO {shop.orders} VALUES (:n, 'book', '')"), {"n": number})
        return "added"

    graph = tool_node(
        [add], ("add", {"number": 1}), ("add", {"number": 2}), ("add", {"number": "x"}), ("none", {}), handle_tool_errors=True
    )
    result = dory_langgraph.graph(graph.compile(), core, tenant_id=tenant).invoke({"messages": []})
    duplicate, added, invalid, unknown = outputs(result)
    assert "UNIQUE" in duplicate.upper() and added == "added"
    assert "valid integer" in invalid and "none is not a valid tool" in unknown
    assert shop.sql(f"SELECT id FROM {shop.orders} ORDER BY id") == [(1,), (2,)]


def test_interrupt_in_a_tool(business: Business, core: Dory, tenant: str) -> None:
    @tool
    @db_step
    def approve(n: int) -> str:
        """Ask a person."""
        return str(interrupt("approve?"))

    @tool
    def confirm(n: int) -> str:
        """Ask a person."""
        return str(interrupt("approve?"))

    for asks in (approve, confirm):
        with pytest.raises(DoryError, match="interrupt") as failed:
            graph = tool_node([asks], (asks.name, {"n": 1}), handle_tool_errors=True)
            dory_langgraph.graph(graph.compile(), core, tenant_id=tenant).invoke({"messages": []})
        assert failed.value.reason is Reason.UNSUPPORTED


# --- what LangGraph gives a tool, and takes from it -----------------------------------------------


class Customer(MessagesState, total=False):
    customer: str
    noted: str


def test_injected_arguments_and_commands(business: Business, core: Dory, events: Events, tenant: str) -> None:
    shop = Shop(business)

    @tool
    @db_step
    def note(
        body: str, runtime: ToolRuntime, state: Annotated[dict[str, Any], InjectedState],
        call_id: Annotated[str, InjectedToolCallId], config: RunnableConfig,
    ) -> Command:
        """Note something."""
        who = state["customer"]
        assert runtime.state["customer"] == who and config["configurable"]["thread_id"] == "t1"
        with Session(shop.engine) as session, session.begin():
            session.execute(text(f"INSERT INTO {shop.orders} VALUES (1, :c, :b)"), {"c": who, "b": body})
        return Command(update={"noted": f"{who}: {body}", "messages": [ToolMessage("noted", tool_call_id=call_id)]})

    @tool
    def greet(state: Annotated[dict[str, Any], InjectedState]) -> str:
        """Greet the customer."""
        return f"Hello {state['customer']}"

    @tool(response_format="content_and_artifact")
    @db_step
    def rows() -> tuple[str, list[dict[str, Any]]]:
        """All orders."""
        with Session(shop.engine) as session:
            found = [dict(row) for row in session.execute(text(f"SELECT id, note FROM {shop.orders}")).mappings()]
        return f"{len(found)} orders", found

    graph = tool_node([note, greet, rows], ("note", {"body": "x"}), ("greet", {}), ("rows", {}), state=Customer)
    agent = dory_langgraph.graph(graph.compile(checkpointer=InMemorySaver()), core, tenant_id=tenant)
    result = agent.invoke({"messages": [], "customer": "ann"}, THREAD)
    assert result["noted"] == "ann: x" and outputs(result) == ["noted", "Hello ann", "1 orders"]
    assert result["messages"][-1].artifact == [{"id": 1, "note": "x"}]
    assert shop.sql(f"SELECT item, note FROM {shop.orders}") == [("ann", "x")]


@pytest.mark.usefixtures("glue_code_in_v")
def test_a_tool_that_reads_the_state_has_it_in_its_request(
    business: Business, core: Dory, tenant: str
) -> None:
    """The state another run of the graph gives such a tool is part of its
    request; to a tool that does not read it, it makes no difference."""
    runs: list[int] = []
    called: list[str] = []

    @tool
    def greet(state: Annotated[dict[str, Any], InjectedState]) -> str:
        """Greet the customer."""
        called.append(state["customer"])
        return f"Hello {state['customer']}"

    @tool
    def ping() -> str:
        """Ping."""
        called.append("ping")
        return "pong"

    def ask(state: Customer) -> Customer:
        runs.append(1)
        calls = [{"name": "ping", "args": {}, "id": "c0"}, {"name": "greet", "args": {}, "id": "c1"}]
        return {"messages": [AIMessage("", tool_calls=calls)], "customer": "ann" if len(runs) == 1 else "bob"}

    builder = StateGraph(Customer)
    builder.add_node("ask", ask)
    builder.add_node("tools", ToolNode([greet, ping]))
    builder.add_edge(START, "ask")
    builder.add_edge("ask", "tools")
    result = dory_langgraph.graph(builder.compile(), core, tenant_id=tenant).invoke({"messages": []})
    assert outputs(result) == ["pong", "Hello bob"] and called == ["ping", "ann", "bob"]


def test_the_applications_own_wrapper(business: Business, core: Dory, tenant: str) -> None:
    """ToolNode's wrap_tool_call runs inside the call."""
    shop, wrapped = Shop(business), []

    def wrapper(request: Any, execute: Any) -> Any:
        wrapped.append(request.tool_call["name"])
        message = execute(request)
        return message.model_copy(update={"content": message.content.upper()})

    graph = tool_node([shop.order, shop.mail], ("order", {"item": "pen"}), ("mail", {"to": "ann"}), wrap_tool_call=wrapper)
    result = dory_langgraph.graph(graph.compile(), core, tenant_id=tenant).invoke({"messages": []})
    assert outputs(result) == ["ORDER 3001", "MAILED ANN"] and shop.mailed == ["ann"]
    assert wrapped.count("mail") == 1


def test_db_step_on_what_it_cannot_mark() -> None:
    @tool
    def plain(n: int) -> str:
        """A tool."""
        return ""

    async def later() -> None: ...

    for wrong in (plain, later, 7):
        with pytest.raises(TypeError, match="@db_step marks"):
            db_step(wrong)  # type: ignore[type-var]


def test_a_db_step_that_calls_another(business: Business, core: Dory, events: Events, tenant: str) -> None:
    """The inner one runs in the outer one's Data call."""
    shop = Shop(business)

    @db_step
    def left(item: str) -> int:
        with Session(shop.engine) as session:
            return int(session.execute(text(f"SELECT left_ FROM {shop.stock} WHERE item = :i"), {"i": item}).scalar_one())

    @tool
    @db_step
    def total() -> int:
        """The whole stock."""
        return left("book") + left("pen")

    result = dory_langgraph.graph(tool_node([total], ("total", {})).compile(), core, tenant_id=tenant).invoke({"messages": []})
    assert outputs(result) == ["11"]
    [wid] = events.workflows()
    assert [e for e in events.of(wid) if "VALIDATE run in V" in e] == ["VALIDATE run in V 0:total"]


# --- what the model reads of a result --------------------------------------------------------


def test_a_predicate(business: Business, core: Dory, events: Events, tenant: str) -> None:
    """The paper's flight booking: the stock moves while the model decides, and
    its outcome for the condition stays, so nothing is asked again."""
    shop = Shop(business)

    @tool
    @db_step(predicate={"enough": "left >= 2"})
    def look(item: str) -> dict[str, Any]:
        """The price and stock of an item."""
        with Session(shop.engine) as session:
            row = session.execute(text(f"SELECT price, left_ FROM {shop.stock} WHERE item = :i"), {"i": item}).one()
        return {"price": row.price, "left": row.left_}

    def decide(messages: Any) -> Any:
        shop.sql(f"UPDATE {shop.stock} SET left_ = left_ - 1 WHERE item = 'book'")
        assert json.loads(messages[-1].content) == {"price": 12, "enough": True}
        return [("order", {"item": "book"})]

    fake = Scripted(answer=script([("look", {"item": "book"})], decide, "Ordered."))
    agent = dory_langgraph.graph(create_react_agent(dory_langgraph.model(fake), [look, shop.order]), core, tenant_id=tenant)
    assert agent.invoke({"messages": [HumanMessage("a book")]})["messages"][-1].content == "Ordered."
    assert len(fake.asked) == 3 and shop.sql(f"SELECT left_ FROM {shop.stock} WHERE item = 'book'") == [(8,)]
    [wid] = events.workflows()
    assert events.of(wid)[-1] == "committed in attempt 1"
    # The model is told what the field is; the tool's own description stays.
    [told] = [t["function"] for t in fake.tools_told[0] if t["function"]["name"] == "look"]
    assert told["description"].endswith("In the result, enough is the outcome of left >= 2.")
    assert look.description == "The price and stock of an item."


class Basket(MessagesState, total=False):
    last_order: Any


def test_bound_variables(business: Business, core: Dory, events: Events, tenant: str) -> None:
    """The paper's order program: another order takes the number while the
    model writes its answer. The model has seen $order_id only, so nothing is
    asked again, and V's number is put in: in a later tool's arguments, in the
    messages, in the state and in the thread."""
    shop = Shop(business)

    @tool
    @db_step(bind=["order_id"])
    def place(item: str, call_id: Annotated[str, InjectedToolCallId]) -> dict[str, Any]:
        """Order one of an item."""
        with Session(shop.engine) as session, session.begin():
            number = session.execute(text(f"SELECT COALESCE(MAX(id), 3000) + 1 FROM {shop.orders}")).scalar_one()
            session.execute(text(f"INSERT INTO {shop.orders} VALUES (:n, :i, '')"), {"n": number, "i": item})
        return {"order_id": number, "status": "PLACED"}

    @tool
    @db_step
    def add_note(order_id: int, body: str) -> str:
        """Note something on an order."""
        assert type(order_id) is int
        with Session(shop.engine) as session, session.begin():
            session.execute(text(f"UPDATE {shop.orders} SET note = :b WHERE id = :n"), {"b": body, "n": order_id})
        return "noted"

    def reply(messages: Any) -> str:
        assert messages[2].content == '{"order_id": "$order_id", "status": "PLACED"}'
        shop.sql(f"INSERT INTO {shop.orders} VALUES (3001, 'pen', 'another')")
        return "Your order is $order_id."

    fake = Scripted(
        answer=script(
            [("place", {"item": "book"})],
            [("add_note", {"order_id": "$order_id", "body": "gift, order $order_id"}), ("mail", {"to": "$order_id"})],
            reply,
        )
    )
    tools = [place, add_note, shop.mail]
    llm = dory_langgraph.model(fake).bind_tools(tools)
    builder = StateGraph(Basket)
    builder.add_node("ask", lambda state: {"messages": [llm.invoke(state["messages"])]})
    builder.add_node("tools", ToolNode(tools))
    builder.add_node("keep", lambda state: {"last_order": [json.loads(state["messages"][2].content)["order_id"]]})
    builder.add_edge(START, "ask")
    builder.add_conditional_edges("ask", lambda state: "tools" if state["messages"][-1].tool_calls else "keep")
    builder.add_edge("tools", "ask")
    agent = dory_langgraph.graph(builder.compile(checkpointer=InMemorySaver()), core, tenant_id=tenant)
    result = agent.invoke({"messages": [HumanMessage("a book")]}, THREAD)
    assert result["messages"][-1].content == "Your order is 3002." and result["last_order"] == [3002]
    assert outputs(result)[:2] == ['{"order_id": 3002, "status": "PLACED"}', "noted"]
    assert "mail was not called" in outputs(result)[2] and shop.mailed == []
    assert result["messages"][3].tool_calls[0]["args"] == {"order_id": 3002, "body": "gift, order 3002"}
    assert shop.sql(f"SELECT id, item, note FROM {shop.orders} ORDER BY id") == [
        (3001, "pen", "another"), (3002, "book", "gift, order 3002"),
    ]
    assert len(fake.asked) == 3
    assert agent.compiled.get_state(THREAD).values["messages"][-1].content == "Your order is 3002."
    # add_note takes a variable where it takes a number.
    [told] = [t["function"] for t in fake.tools_told[0] if t["function"]["name"] == "add_note"]
    assert "anyOf" in told["parameters"]["properties"]["order_id"]


def test_reduced_results_of_functions_a_node_calls(business: Business, core: Dory, tenant: str) -> None:
    """@db_step(bind=) on a function: the variable goes through the state, and
    the value into a later function's arguments."""
    shop = Shop(business)

    @db_step(bind=["number"])
    def next_number() -> dict[str, int]:
        with Session(shop.engine) as session:
            return {"number": session.execute(text(f"SELECT COALESCE(MAX(id), 3000) + 1 FROM {shop.orders}")).scalar_one()}

    @db_step
    def save(number: int, item: str) -> None:
        with Session(shop.engine) as session, session.begin():
            session.execute(text(f"INSERT INTO {shop.orders} VALUES (:n, :i, '')"), {"n": number, "i": item})

    class Order(TypedDict, total=False):
        number: Any

    def number(state: Order) -> Any:
        return next_number()

    def write(state: Order) -> Order:
        assert state["number"] == "$number"
        save(state["number"], item="pen")
        return {}

    builder = StateGraph(Order)
    builder.add_sequence([number, write])
    builder.add_edge(START, "number")
    assert dory_langgraph.graph(builder.compile(), core, tenant_id=tenant).invoke({}) == {"number": 3001}
    assert shop.sql(f"SELECT id, item FROM {shop.orders}") == [(3001, "pen")]
