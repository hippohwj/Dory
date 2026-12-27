"""A LangGraph graph as a Dory workflow: each invoke of dory_langgraph.graph(...)
commits once. The calls of a model from dory_langgraph.model() and of the
functions marked @db_step are its calls, and the nodes are workflow code; the
thread gets one checkpoint, after the commit.

The cases: a commit and its calls; a concurrent write that changes a request
and makes repair run, with a chat model over HTTP; an invoke tried again after
the commit but before the checkpoint was written; the next turn of a thread;
parallel nodes and Send; what a Dory graph refuses; a node's retry_policy, and
compute_retry for one without; a Dory graph called from a node of another graph
that is resumed; an explicit workflow ID, and none; cancelling. test_model.py
has the ways a model is called, test_tools.py the tools.
"""

from __future__ import annotations

import json
import operator
import threading
from collections.abc import Callable
from typing import Annotated, Any, Optional, TypedDict

import pytest
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.types import Command, RetryPolicy, Send, interrupt
from sqlalchemy import text
from sqlalchemy.orm import Session

import dory
import dory_langgraph
from conftest import Business, Events, Scripted, in_order
from dory import Dory, DoryError, Once, Reason, ReasonCallError
from dory_langgraph import DoryGraph, db_step, sql_session

THREAD = {"configurable": {"thread_id": "t1"}}


class Counter(TypedDict, total=False):
    key: str
    value: int
    doubled: int


def double(messages: Any) -> str:
    return str(int(messages[-1].content) * 2)


class Counters:
    """A table of counters, and the graph read → double → write: the first and
    the last node use the database, the second asks the model."""

    def __init__(self, business: Business, answer: Callable[[Any], str] = double) -> None:
        self.engine, self.table = business.engine, f"{business.prefix}counters"
        self.model = Scripted(answer=answer)
        with business.engine.begin() as conn:
            conn.exec_driver_sql(f"CREATE TABLE {self.table} (key text PRIMARY KEY, value int)")
            conn.exec_driver_sql(f"INSERT INTO {self.table} VALUES ('a', 1), ('b', 5)")

    def graph(self) -> StateGraph:
        llm, table, engine = dory_langgraph.model(self.model), self.table, self.engine

        @db_step
        def read_value(key: str) -> int:
            with Session(engine) as session:
                return session.execute(text(f"SELECT value FROM {table} WHERE key = :k"), {"k": key}).scalar_one()

        def read(state: Counter) -> Counter:
            return {"value": read_value(state["key"])}

        def double(state: Counter) -> Counter:
            return {"doubled": int(llm.invoke([HumanMessage(str(state["value"]))]).content)}

        @db_step
        def write(state: Counter) -> Counter:
            with Session(engine) as session, session.begin():
                session.execute(
                    text(f"UPDATE {table} SET value = :v WHERE key = :k"), {"v": state["doubled"], "k": state["key"]}
                )
            return {}

        builder = StateGraph(Counter)
        builder.add_node("read", read)
        builder.add_node("double", double)
        builder.add_node("write", write)
        builder.add_edge(START, "read")
        builder.add_edge("read", "double")
        builder.add_edge("double", "write")
        builder.add_edge("write", END)
        return builder

    def set(self, key: str, value: int) -> None:
        with self.engine.begin() as conn:
            conn.exec_driver_sql(f"UPDATE {self.table} SET value = {value} WHERE key = '{key}'")

    def value(self, key: str) -> int:
        with self.engine.connect() as conn:
            return int(conn.exec_driver_sql(f"SELECT value FROM {self.table} WHERE key = '{key}'").scalar_one())


def test_an_invoke_commits_once(business: Business, core: Dory, events: Events, tenant: str) -> None:
    app = Counters(business)
    agent = dory_langgraph.graph(app.graph().compile(checkpointer=InMemorySaver()), core, tenant_id=tenant)
    result = agent.invoke({"key": "a"}, THREAD)
    assert result == {"key": "a", "value": 1, "doubled": 2}
    assert app.value("a") == 2
    # The nodes ran on the thread that invoked the graph.
    assert app.model.threads == [threading.get_ident()]
    [wid] = events.workflows()
    assert wid.startswith("t1/start/")
    assert in_order(
        events.of(wid),
        [
            "SPECULATE run outside V 0:read_value: 1",
            "SPECULATE execute 1:double",
            "SPECULATE run outside V 2:write",
            "VALIDATE run in V 0:read_value",
            "VALIDATE take recorded output 1:double",
            "VALIDATE run in V 2:write",
            "VALIDATE commit",
            "committed in attempt",
        ],
    ), events.of(wid)
    # The thread got one checkpoint: the committed state.
    assert len(list(agent.compiled.get_state_history(THREAD))) == 1
    assert agent.compiled.get_state(THREAD).values == result


def test_the_engine_in_place_of_a_dory(business: Business, tenant: str) -> None:
    app = Counters(business)
    agent = dory_langgraph.graph(app.graph().compile(), business.engine, tenant_id=tenant, K=3)
    try:
        assert agent.invoke({"key": "b"})["doubled"] == 10 and app.value("b") == 10
        assert agent.dory.config.K == 3
    finally:
        agent.close()
    with pytest.raises(TypeError, match="settings"):
        dory_langgraph.graph(app.graph().compile(), agent.dory, K=3)


def test_the_plain_graph_is_what_it_is_without_dory(business: Business, events: Events) -> None:
    """The compiled graph's own invoke: the marks and the model do nothing."""
    app = Counters(business)
    assert app.graph().compile().invoke({"key": "a"}) == {"key": "a", "value": 1, "doubled": 2}
    assert app.value("a") == 2 and events.lines == []


def refund_review(request: dory.ChatRequest) -> str:
    """A reviewer model: approves within the cap, from the JSON it is sent."""
    data = json.loads(request.last())
    return json.dumps({"amount_cents": min(data["amount_cents"], 50_000 - data["others_cents"])})


class Review(TypedDict, total=False):
    amount_cents: int
    others_cents: int
    first: int
    second: int


@pytest.mark.parametrize("early_validation", ["repair", "off"])
def test_a_chat_model_through_a_repair(
    business: Business, events: Events, tenant: str, early_validation: str
) -> None:
    langchain_openai = pytest.importorskip("langchain_openai")
    refunds = f"{business.prefix}refunds"
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {refunds} (workflow_id text PRIMARY KEY, amount_cents int)")
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
    server = dory.FakeLLMServer(refund_review, latency_seconds=(0.01, 0.05)).start()
    llm = dory_langgraph.model(
        langchain_openai.ChatOpenAI(model="m1", base_url=server.base_url, api_key="fake", max_retries=0)
    )

    def ask(amount_cents: int, others_cents: int) -> int:
        payload = json.dumps({"amount_cents": amount_cents, "others_cents": others_cents})
        return int(json.loads(llm.invoke([HumanMessage(payload)]).content)["amount_cents"])

    def first(state: Review) -> Review:
        return {"first": ask(state["amount_cents"], 0)}

    @db_step
    def others(state: Review) -> Review:
        total = sql_session().execute(text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one()
        return {"others_cents": int(total)}

    def second(state: Review) -> Review:
        if len(server.requests) == 1:  # meanwhile another workflow commits a refund
            with business.engine.connect() as conn:
                conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('other', 30000)")
                conn.commit()
        return {"second": ask(state["amount_cents"], state["others_cents"])}

    builder = StateGraph(Review)
    builder.add_sequence([first, others, second])
    builder.add_edge(START, "first")
    core = Dory(business.url, early_validation=early_validation)
    agent = dory_langgraph.graph(builder.compile(), core, tenant_id=tenant, name="review")
    try:
        result = agent.invoke({"amount_cents": 20000})
    finally:
        server.stop()
        core.close()
    assert (result["first"], result["second"]) == (20000, 10000)
    # Outside V the model was asked twice (others 10000). In V nothing was asked,
    # and the second request had changed: the repair claimed the first answer and
    # asked again (40000).
    asked = [json.loads(r.last())["others_cents"] for r in server.requests]
    assert asked == [0, 10000, 40000]
    [wid] = events.workflows()
    assert in_order(
        events.of(wid),
        ["VALIDATE changed 1:others", "VALIDATE request changed 2:second", "REPAIR claim 0:first", "committed in attempt"],
    ), events.of(wid)


def test_an_invoke_tried_again_gets_the_committed_output(
    business: Business, core: Dory, events: Events, monkeypatch: pytest.MonkeyPatch, tenant: str
) -> None:
    app, saver = Counters(business), InMemorySaver()
    agent = dory_langgraph.graph(app.graph().compile(checkpointer=saver), core, tenant_id=tenant)
    write = DoryGraph._write

    def stopped(*args: Any) -> None:
        raise RuntimeError("the process stopped before it wrote the checkpoint")

    monkeypatch.setattr(DoryGraph, "_write", stopped)
    with pytest.raises(RuntimeError):
        agent.invoke({"key": "a"}, THREAD)
    assert saver.get_tuple(THREAD) is None
    monkeypatch.setattr(DoryGraph, "_write", write)
    # Tried again: the thread has not moved on, so the workflow ID is the same,
    # and Dory returns the committed output without running anything.
    assert agent.invoke({"key": "a"}, THREAD) == {"key": "a", "value": 1, "doubled": 2}
    assert len(app.model.asked) == 1 and app.value("a") == 2
    assert len(events.workflows()) == 1
    assert agent.compiled.get_state(THREAD).values == {"key": "a", "value": 1, "doubled": 2}


def test_the_next_turn_starts_from_the_committed_state(
    business: Business, core: Dory, events: Events, tenant: str
) -> None:
    fake = Scripted(answer=lambda messages: f"echo: {messages[-1].content}")
    llm = dory_langgraph.model(fake)

    def chat(state: MessagesState) -> dict[str, Any]:
        return {"messages": [llm.invoke(state["messages"])]}

    builder = StateGraph(MessagesState)
    builder.add_node("chat", chat)
    builder.add_edge(START, "chat")
    agent = dory_langgraph.graph(builder.compile(checkpointer=InMemorySaver()), core, tenant_id=tenant)
    agent.invoke({"messages": [HumanMessage("hi")]}, THREAD)
    result = agent.invoke({"messages": [HumanMessage("refund o-42")]}, THREAD)
    kinds = [type(m).__name__ for m in result["messages"]]
    assert kinds == ["HumanMessage", "AIMessage", "HumanMessage", "AIMessage"]
    assert result["messages"][-1].content == "echo: refund o-42"
    # The messages are LangGraph's own, with their IDs and the model's usage.
    assert all(m.id for m in result["messages"]) and result["messages"][-1].usage_metadata["total_tokens"] == 15
    assert result["messages"] == agent.compiled.get_state(THREAD).values["messages"]
    assert len(fake.asked[-1]) == 3  # the model saw the first turn
    first, second = events.workflows()
    assert first != second
    assert len(list(agent.compiled.get_state_history(THREAD))) == 2


class Fan(TypedDict, total=False):
    results: Annotated[list[str], operator.add]


def test_the_nodes_of_a_super_step_run_one_at_a_time(
    business: Business, core: Dory, events: Events, tenant: str
) -> None:
    fake = Scripted(answer=lambda messages: messages[-1].content)
    llm = dory_langgraph.model(fake)

    def node(label: str) -> Any:
        def run(state: Any) -> Fan:
            return {"results": [llm.invoke(label if "i" not in state else f"{label}{state['i']}").content]}

        return run

    @db_step
    def join(state: Fan) -> Any:  # a Command with Sends comes back from a Data call
        return Command(update={"results": ["join"]}, goto=[Send("work", {"i": i}) for i in range(3)])

    builder = StateGraph(Fan)
    builder.add_node("b", node("b"))
    builder.add_node("a", node("a"))
    builder.add_node("join", join, destinations=("work",))
    builder.add_node("work", node("w"))
    builder.add_edge(START, "a")
    builder.add_edge(START, "b")
    builder.add_edge(["a", "b"], "join")
    agent = dory_langgraph.graph(builder.compile(), core, tenant_id=tenant, name="fan")
    assert agent.invoke({"results": []})["results"] == ["a", "b", "join", "w0", "w1", "w2"]
    assert set(fake.threads) == {threading.get_ident()} and len(fake.asked) == 5
    [wid] = events.workflows()
    executed = [e.split(" ")[2] for e in events.of(wid) if e.startswith("SPECULATE execute ")]
    assert executed == ["0:a", "1:b", "3:work", "4:work", "5:work"]


def one_node(function: Any, **options: Any) -> StateGraph:
    builder = StateGraph(Counter)
    builder.add_node("node", function, **options)
    builder.add_edge(START, "node")
    return builder


def test_what_a_dory_graph_refuses(business: Business, core: Dory, tenant: str) -> None:
    def plain(state: Counter) -> Counter:
        return {}

    other = dory_langgraph.graph(one_node(plain).compile(), core, tenant_id=tenant)

    def asks(state: Counter) -> Counter:
        return {"value": interrupt("approve?")}

    def reads(state: Counter) -> Counter:
        sql_session()
        return {}

    def opens(state: Counter) -> Counter:
        with Session(business.engine) as session:
            session.execute(text("SELECT 1"))
        return {}

    def unwrapped(state: Counter) -> Counter:
        Scripted(answer=lambda messages: "5").invoke("a")
        return {}

    def nested(state: Counter) -> Counter:
        other.invoke({})
        return {}

    def names(state: Counter) -> Counter:  # this invoke has no ID
        dory_langgraph.workflow_id()
        return {}

    # While the graph runs: interrupt() waits for the outside world; only a db
    # step may use the database, also through a session of its own; and a model
    # Dory does not know of would be asked in V.
    for function, why in (
        (asks, "interrupt"), (reads, "session"), (opens, "database session"), (unwrapped, "model()"),
        (nested, "inside another"), (names, "workflow ID"),
    ):
        agent = dory_langgraph.graph(one_node(function).compile(), core, tenant_id=tenant)
        with pytest.raises(DoryError, match=why.replace("(", r"\(").replace(")", r"\)")) as failed:
            agent.invoke({"key": "a"})
        assert failed.value.reason is Reason.UNSUPPORTED
    with pytest.raises(DoryError):
        sql_session()

    # When the graph is wrapped.
    from langgraph.store.memory import InMemoryStore
    from langgraph.types import CachePolicy

    refused = [
        one_node(plain).compile(store=InMemoryStore()),
        one_node(plain, cache_policy=CachePolicy()).compile(),
        one_node(plain, retry_policy=[RetryPolicy(), RetryPolicy()]).compile(),
        one_node(plain).compile(interrupt_before=["node"]),
        one_node(one_node(plain).compile()).compile(),
    ]
    for compiled in refused:
        with pytest.raises(DoryError) as failed:
            dory_langgraph.graph(compiled, core, tenant_id=tenant)
        assert failed.value.reason is Reason.UNSUPPORTED


class Ask(TypedDict, total=False):
    question: str
    answer: str


def test_a_nodes_retry_policy(business: Business, core: Dory, events: Events, tenant: str) -> None:
    langchain_openai = pytest.importorskip("langchain_openai")
    server = dory.FakeLLMServer(lambda r: f"{r.model}: {r.last()}", latency_seconds=(0.0, 0.01)).start()
    server.fail_next(1, 429)
    llm = dory_langgraph.model(
        langchain_openai.ChatOpenAI(model="m1", base_url=server.base_url, api_key="fake", max_retries=0)
    )

    def ask(state: Ask) -> Ask:
        return {"answer": str(llm.invoke([HumanMessage(state["question"])]).content)}

    builder = StateGraph(Ask)
    builder.add_node("ask", ask, retry_policy=RetryPolicy(max_attempts=3, initial_interval=0.01))
    builder.add_edge(START, "ask")
    agent = dory_langgraph.graph(builder.compile(), core, tenant_id=tenant)
    try:
        assert agent.invoke({"question": "Refund o-42?"})["answer"] == "m1: Refund o-42?"
        assert len(server.requests) == 2  # the 429, then the answer; V asked nothing
        # Three failures: the node's error, which in V too ends the invoke.
        server.fail_next(3, 429)
        with pytest.raises(ReasonCallError, match="RateLimitError"):
            agent.invoke({"question": "Refund o-43?"})
        assert len(server.requests) == 2 + 3
    finally:
        server.stop()
    # Every failure but the last is a try of the one call 0:ask: the node did
    # not run again.
    failed = [line for line in events.lines if line.startswith("Dory LLM call: try ")]
    assert len(failed) == 3 and all("RateLimitError" in line for line in failed), failed
    story = events.of(events.workflows()[0])
    assert in_order(story, ["SPECULATE execute 0:ask", "SPECULATE result 0:ask", "committed in attempt"]), story


@pytest.mark.usefixtures("glue_code_in_v")
def test_a_node_whose_own_code_fails_runs_again(
    business: Business, core: Dory, events: Events, tenant: str
) -> None:
    """The model's first reply is no number, so the node raises, and its
    retry_policy runs it again. In V the same happens with the recorded
    replies, and nothing waits there."""
    replies = ["seven", "7"]
    fake = Scripted(answer=lambda messages: replies.pop(0))
    llm = dory_langgraph.model(fake)

    def ask(state: Counter) -> Counter:
        return {"value": int(llm.invoke("a number").content)}

    policy = RetryPolicy(max_attempts=2, initial_interval=0.3, retry_on=ValueError)
    agent = dory_langgraph.graph(one_node(ask, retry_policy=policy).compile(), core, tenant_id=tenant)
    assert agent.invoke({}) == {"value": 7}
    assert len(fake.asked) == 2
    [wid] = events.workflows()
    assert in_order(
        events.of(wid), ["VALIDATE take recorded output 0:node", "VALIDATE take recorded output 1:node", "committed"]
    ), events.of(wid)
    fake.asked.clear()
    replies += ["never", "never"]
    with pytest.raises(ValueError, match="never"):
        agent.invoke({})
    assert len(fake.asked) == 2


def test_compute_retry(business: Business, core: Dory, tenant: str) -> None:
    """How a model call is tried again in a node without a retry_policy."""

    def answer(messages: Any) -> str:
        if len(fake.asked) < 3:
            raise TimeoutError("rate limited")
        return "yes"

    fake = Scripted(answer=answer)
    llm = dory_langgraph.model(fake)

    def ask(state: Ask) -> Ask:
        return {"answer": llm.invoke(state["question"]).content}

    builder = StateGraph(Ask)
    builder.add_node("ask", ask)
    builder.add_edge(START, "ask")
    retry = {"max_attempts": 3, "interval_seconds": 0.01}
    agent = dory_langgraph.graph(builder.compile(), core, tenant_id=tenant, compute_retry=retry)
    assert agent.invoke({"question": "refund o-42?"})["answer"] == "yes"
    assert len(fake.asked) == 3


def test_called_from_a_node_of_another_graph(business: Business, core: Dory, events: Events, tenant: str) -> None:
    app = Counters(business)
    agent = dory_langgraph.graph(app.graph().compile(), core, tenant_id=tenant, name="counter")
    results: list[Counter] = []

    def refund(state: Counter) -> Counter:
        results.append(agent.invoke({"key": state["key"]}))
        if len(results) == 1:
            raise RuntimeError("the process stopped")
        return {"doubled": results[-1]["doubled"]}

    outer = StateGraph(Counter)
    outer.add_node("refund", refund)
    outer.add_edge(START, "refund")
    graph = outer.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "outer-1"}}
    with pytest.raises(RuntimeError):
        graph.invoke({"key": "b"}, config)
    # Resumed, the node runs again under the same task ID, so the Dory graph
    # gets the same workflow ID and returns the committed output.
    assert graph.invoke(None, config)["doubled"] == 10
    assert results[0] == results[1] and len(app.model.asked) == 1 and app.value("b") == 10
    [wid] = events.workflows()
    assert wid.startswith("outer-1/refund:")


def test_an_explicit_workflow_id(business: Business, core: Dory, events: Events, tenant: str) -> None:
    app = Counters(business)
    agent = dory_langgraph.graph(app.graph().compile(), core, tenant_id=tenant)
    config = {"configurable": {"dory_workflow_id": "refund-0001"}}
    first = agent.invoke({"key": "a"}, config)
    assert agent.invoke({"key": "a"}, config) == first
    assert len(app.model.asked) == 1 and app.value("a") == 2
    with pytest.raises(DoryError) as failed:
        agent.invoke({"key": "b"}, config)
    assert failed.value.reason is Reason.INPUT_MISMATCH
    assert events.workflows() == ["refund-0001"]


def test_an_invoke_without_an_id_leaves_no_record(
    business: Business, core: Dory, events: Events, tenant: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def used(*_: Any) -> None:
        raise AssertionError("dory_meta.completion is used")

    monkeypatch.setattr(Once, "_connect", used)
    monkeypatch.setattr(Once, "insert", used)
    app = Counters(business)
    agent = dory_langgraph.graph(app.graph().compile(), core, tenant_id=tenant)
    assert agent.invoke({"key": "a"})["doubled"] == 2 and app.value("a") == 2
    [wid] = events.workflows()
    assert [x for x in events.of(wid) if x.startswith("VALIDATE run in V")] == [
        "VALIDATE run in V 0:read_value", "VALIDATE run in V 2:write",
    ]
    with pytest.raises(AssertionError, match="is used"):
        agent.invoke({"key": "b"}, {"configurable": {"dory_workflow_id": "w"}})


def test_a_cancelled_workflow_does_not_commit(business: Business, core: Dory, tenant: str) -> None:
    agents: list[DoryGraph] = []
    wid: Optional[str] = None

    def cancel(messages: Any) -> str:
        assert wid is not None
        agents[0].cancel(wid)
        return "2"

    app = Counters(business, cancel)
    builder = app.graph()

    def note(state: Counter) -> Counter:
        nonlocal wid
        wid = dory_langgraph.workflow_id()
        return {}

    builder.add_node("note", note)
    builder.add_edge(START, "note")
    agents.append(dory_langgraph.graph(builder.compile(), core, tenant_id=tenant))
    with pytest.raises(DoryError) as failed:
        agents[0].invoke({"key": "a"}, {"configurable": {"dory_workflow_id": "w"}})
    assert failed.value.reason is Reason.CANCELLED and wid == "w"
    assert agents[0].cancel("another") == "CANCELLED"  # one that never began
    assert app.value("a") == 1
