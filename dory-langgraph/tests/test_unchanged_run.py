"""The core's setting skip_unchanged_run under the adapter: when nothing the
graph read has changed, the graph is not run in V. The output and the thread's
checkpoint are those of the run before V, with V's values for the variables."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from sqlalchemy import text
from sqlalchemy.orm import Session

import dory
import dory_langgraph
from conftest import Business, Events, Scripted
from dory_langgraph import DoryGraph, db_step
from test_graph import THREAD, Counter, Counters

Graphs = Callable[..., DoryGraph]


@pytest.fixture
def graphs(business: Business, tenant: str) -> Iterator[Graphs]:
    """dory_langgraph.graph with the setting. No early validation, which would
    find a change before V."""
    made: list[DoryGraph] = []

    def make(compiled: Any) -> DoryGraph:
        settings = {"skip_unchanged_run": True, "early_validation": "off"}
        made.append(dory_langgraph.graph(compiled, business.engine, tenant_id=tenant, **settings))
        return made[-1]

    try:
        yield make
    finally:
        for agent in made:
            agent.close()


def in_v(events: Events) -> list[str]:
    [wid] = events.workflows()
    return [e.removeprefix("VALIDATE ") for e in events.of(wid) if e.startswith("VALIDATE run in V")]


def watched(builder: StateGraph, ran: list[bool]) -> StateGraph:
    """The graph with a last node that notes where it ran: in V or before it."""

    def last(state: Any) -> dict[str, Any]:
        now = dory.current()
        assert now is not None
        ran.append(now.in_v)
        return {}

    builder.add_node("last", last)
    builder.add_edge("write", "last")
    builder.add_edge("last", END)
    return builder


def test_the_graph_does_not_run_in_v(business: Business, graphs: Graphs, events: Events) -> None:
    app, ran = Counters(business), []
    agent = graphs(watched(app.graph(), ran).compile(checkpointer=InMemorySaver()))
    named = {"configurable": {**THREAD["configurable"], "dory_workflow_id": "w"}}
    result = agent.invoke({"key": "a"}, named)
    assert result == {"key": "a", "value": 1, "doubled": 2} and app.value("a") == 2
    assert ran == [False] and len(app.model.asked) == 1
    assert in_v(events) == ["run in V 0:read_value", "run in V 2:write", "run in V 3:dory.complete"]
    assert len(list(agent.compiled.get_state_history(THREAD))) == 1
    assert agent.compiled.get_state(THREAD).values == result
    assert agent.invoke({"key": "a"}, named) == result and app.value("a") == 2 and ran == [False]


@pytest.mark.parametrize("stays", [False, True])
def test_a_read_that_changed(business: Business, graphs: Graphs, stays: bool) -> None:
    """While the model answers, someone sets the value to 3. When it stays, the
    graph runs in V, and the model is asked again, since its request has the
    value. When it is 1 again by then, nothing has changed."""
    ran: list[bool] = []

    def answer(messages: Any) -> str:
        if len(app.model.asked) == 1:
            app.set("a", 3)
            if not stays:
                app.set("a", 1)
        return str(int(messages[-1].content) * 2)

    app = Counters(business, answer)
    agent = graphs(watched(app.graph(), ran).compile())
    n = 3 if stays else 1
    assert agent.invoke({"key": "a"}) == {"key": "a", "value": n, "doubled": 2 * n}
    assert app.value("a") == 2 * n and len(app.model.asked) == 1 + stays
    assert True not in ran  # V found the changed request before the last node


def test_a_changed_read_that_no_request_has(business: Business, graphs: Graphs, events: Events) -> None:
    """The model does not see what changed: the graph runs in V, and its output
    has what it read there."""
    app, ran = Counters(business), []
    llm = dory_langgraph.model(Scripted(answer=lambda messages: app.set("a", 3) or "yes"))

    @db_step
    def value(key: str) -> int:
        with Session(app.engine) as session:
            return session.execute(text(f"SELECT value FROM {app.table} WHERE key = :k"), {"k": key}).scalar_one()

    @db_step
    def write(state: Counter) -> Counter:
        with Session(app.engine) as session, session.begin():
            session.execute(text(f"UPDATE {app.table} SET value = {state['value'] + 100} WHERE key = 'a'"))
        return {}

    builder = StateGraph(Counter)
    builder.add_node("read", lambda state: {"value": value(state["key"])})
    builder.add_node("ask", lambda state: {"key": state["key"] if llm.invoke([HumanMessage("Go on?")]) else ""})
    builder.add_node("write", write)
    builder.add_edge(START, "read")
    builder.add_edge("read", "ask")
    builder.add_edge("ask", "write")
    agent = graphs(watched(builder, ran).compile())
    assert agent.invoke({"key": "a"}) == {"key": "a", "value": 3} and app.value("a") == 103
    [wid] = events.workflows()
    assert ran == [False, True] and "REPAIR" not in " ".join(events.of(wid))


def test_the_state_has_v_s_value(business: Business, graphs: Graphs, events: Events) -> None:
    """Another order takes the number while the model answers. The model has
    seen $order_id only, so no result changed: V runs the SQL alone, and its
    number is in the output, in the thread and in the workflow's record."""
    orders = f"{business.prefix}orders"
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {orders} (id int PRIMARY KEY)")

    @db_step(bind=["order_id"])
    def place() -> dict[str, Any]:
        with Session(business.engine) as session, session.begin():
            number = session.execute(text(f"SELECT COALESCE(MAX(id), 0) + 1 FROM {orders}")).scalar_one()
            session.execute(text(f"INSERT INTO {orders} VALUES (:n)"), {"n": number})
        return {"order_id": number}

    def answer(messages: Any) -> str:
        assert json.loads(messages[-1].content) == {"order_id": "$order_id"}
        with business.engine.begin() as conn:
            conn.exec_driver_sql(f"INSERT INTO {orders} VALUES (1)")
        return "Order $order_id is placed."

    fake = Scripted(answer=answer)
    llm = dory_langgraph.model(fake)
    builder = StateGraph(dict)
    builder.add_node("place", lambda state: place())
    builder.add_node("write", lambda state: {**state, "reply": llm.invoke([HumanMessage(json.dumps(state))])})
    builder.add_edge(START, "place")
    builder.add_edge("place", "write")
    agent = graphs(builder.compile(checkpointer=InMemorySaver()))
    named = {"configurable": {**THREAD["configurable"], "dory_workflow_id": "w"}}
    result = agent.invoke({"any": 1}, named)
    assert result["order_id"] == 2 and isinstance(result["reply"], AIMessage)
    assert result["reply"].content == "Order 2 is placed." and len(fake.asked) == 1
    assert agent.invoke({"any": 1}, named) == result
    assert "another result" not in " ".join(events.lines)
    with business.engine.connect() as conn:
        assert [r[0] for r in conn.exec_driver_sql(f"SELECT id FROM {orders} ORDER BY id")] == [1, 2]
