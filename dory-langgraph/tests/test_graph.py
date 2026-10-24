"""A LangGraph graph as a Dory workflow: each invoke of dory_langgraph.graph(...)
commits once. db nodes and compute nodes are its steps, the other nodes
workflow code; the thread gets one checkpoint, after the commit.

The cases: a commit and its steps; a concurrent write that makes validate
miss and repair run, with a chat model over HTTP; an invoke tried again
after the commit but before the checkpoint was written; the next turn of a
thread; parallel nodes and Send; what a Dory graph refuses; a compute node's
retry_policy, and compute_retry for one without; a node's parents, the
writers of the state keys it reads, through workflow code too, with which
repair claims a node a deviation does not affect; a Dory graph
called from a node of another graph that is resumed; a ToolNode as a db
node; an explicit workflow ID; cancellation.
"""

from __future__ import annotations

import json
import operator
import threading
import uuid
from typing import Annotated, Any, TypedDict

import pytest
from sqlalchemy import text

import dory
import dory_langgraph
from conftest import Business, Events, in_order
from dory import DoryError, DoryRuntime, Reason
from dory_langgraph import DoryGraph, sql_session
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy, Send, interrupt

THREAD = {"configurable": {"thread_id": "t1"}}


class Counter(TypedDict, total=False):
    key: str
    value: int
    doubled: int


def counter_graph(business: Business, doubles: list[int]) -> StateGraph:
    """read (db) → double (compute) → write (db), on a counters table."""
    table = f"{business.prefix}counters"
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {table} (key text PRIMARY KEY, value int)")
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES ('a', 1), ('b', 5)")

    def read(state: Counter) -> Counter:
        value = sql_session().execute(text(f"SELECT value FROM {table} WHERE key = :k"), {"k": state["key"]})
        return {"value": value.scalar_one()}

    def double(state: Counter) -> Counter:
        doubles.append(threading.get_ident())
        return {"doubled": state["value"] * 2}

    def write(state: Counter) -> Counter:
        sql_session().execute(
            text(f"UPDATE {table} SET value = :v WHERE key = :k"), {"v": state["doubled"], "k": state["key"]}
        )
        return {}

    builder = StateGraph(Counter)
    builder.add_node("read", read, metadata={"dory": "db"})
    builder.add_node("double", double, metadata={"dory": "compute"})
    builder.add_node("write", write, metadata={"dory": "db"})
    builder.add_edge(START, "read")
    builder.add_edge("read", "double")
    builder.add_edge("double", "write")
    builder.add_edge("write", END)
    return builder


def value(business: Business, key: str) -> int:
    with business.engine.connect() as conn:
        return int(
            conn.exec_driver_sql(f"SELECT value FROM {business.prefix}counters WHERE key = '{key}'").scalar_one()
        )


def test_an_invoke_commits_once(business: Business, runtime: DoryRuntime, events: Events) -> None:
    doubles: list[int] = []
    saver = InMemorySaver()
    agent = dory_langgraph.graph(counter_graph(business, doubles).compile(checkpointer=saver), runtime)
    result = agent.invoke({"key": "a"}, THREAD)
    assert result == {"key": "a", "value": 1, "doubled": 2}
    assert value(business, "a") == 2
    # The nodes ran on the thread that invoked the graph.
    assert doubles == [threading.get_ident()]
    [wid] = events.workflows()
    assert wid.startswith("t1/start/")
    assert in_order(
        events.of(wid),
        [
            "a1 PREPARE run outside V 0:read",
            "a1 PREPARE execute 1:double",
            "a1 PREPARE run outside V 2:write",
            "a1 VALIDATE replay 0:read",
            "a1 VALIDATE take recorded output 1:double",
            "a1 VALIDATE replay 2:write",
            "a1 VALIDATE commit",
            "committed SUCCESS",
        ],
    ), events.of(wid)
    # The thread got one checkpoint: the committed state.
    assert len(list(agent.compiled.get_state_history(THREAD))) == 1
    assert agent.compiled.get_state(THREAD).values == result


def refund_review(request: dory.ChatRequest) -> str:
    """A reviewer model: approves within the cap, from the JSON it is sent."""
    data = json.loads(request.last())
    return json.dumps({"amount_cents": min(data["amount_cents"], 50_000 - data["others_cents"])})


class Review(TypedDict, total=False):
    amount_cents: int
    others_cents: int
    first: int
    second: int


def test_a_chat_model_through_a_repair(business: Business, runtime: DoryRuntime, events: Events) -> None:
    langchain_openai = pytest.importorskip("langchain_openai")
    from langchain_core.messages import HumanMessage

    refunds = f"{business.prefix}refunds"
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {refunds} (workflow_id text PRIMARY KEY, amount_cents int)")
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
    server = dory.FakeLLMServer(refund_review, latency_seconds=(0.01, 0.05)).start()
    llm = langchain_openai.ChatOpenAI(model="m1", base_url=server.base_url, api_key="fake", max_retries=0)

    def ask(amount_cents: int, others_cents: int) -> int:
        payload = json.dumps({"amount_cents": amount_cents, "others_cents": others_cents})
        return int(json.loads(llm.invoke([HumanMessage(payload)]).content)["amount_cents"])

    def first(state: Review) -> Review:
        return {"first": ask(state["amount_cents"], 0)}

    def others(state: Review) -> Review:
        total = sql_session().execute(text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one()
        return {"others_cents": int(total)}

    def second(state: Review) -> Review:
        if len(server.requests) == 1:  # meanwhile another workflow commits a refund
            with business.engine.begin() as conn:
                conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('other', 30000)")
        return {"second": ask(state["amount_cents"], state["others_cents"])}

    builder = StateGraph(Review)
    builder.add_node("first", first, metadata={"dory": "compute"})
    builder.add_node("others", others, metadata={"dory": "db"})
    builder.add_node("second", second, metadata={"dory": "compute"})
    builder.add_edge(START, "first")
    builder.add_edge("first", "others")
    builder.add_edge("others", "second")
    builder.add_edge("second", END)
    agent = dory_langgraph.graph(builder.compile(), runtime, name="review")
    try:
        result = agent.invoke({"amount_cents": 20000})
    finally:
        server.stop()
    assert (result["first"], result["second"]) == (20000, 10000)
    # prepare asked twice (others 10000); validate asked nothing and missed at
    # others; repair claimed the first answer and asked the second again (40000).
    asked = [json.loads(r.last())["others_cents"] for r in server.requests]
    assert asked == [0, 10000, 40000]
    [wid] = events.workflows()
    assert in_order(
        events.of(wid), ["a1 VALIDATE miss 1:others", "a1 REPAIR claim 0:first", "committed SUCCESS"]
    ), events.of(wid)


def test_an_invoke_tried_again_gets_the_committed_outcome(
    business: Business, runtime: DoryRuntime, events: Events, monkeypatch: pytest.MonkeyPatch
) -> None:
    doubles: list[int] = []
    saver = InMemorySaver()
    agent = dory_langgraph.graph(counter_graph(business, doubles).compile(checkpointer=saver), runtime)
    write = DoryGraph._write

    def stopped(*args: Any) -> None:
        raise RuntimeError("the process stopped before it wrote the checkpoint")

    monkeypatch.setattr(DoryGraph, "_write", stopped)
    with pytest.raises(RuntimeError):
        agent.invoke({"key": "a"}, THREAD)
    assert saver.get_tuple(THREAD) is None
    monkeypatch.setattr(DoryGraph, "_write", write)
    # Tried again: the thread has not moved on, so the workflow ID is the same,
    # and Dory returns the committed outcome without running anything.
    assert agent.invoke({"key": "a"}, THREAD) == {"key": "a", "value": 1, "doubled": 2}
    assert len(doubles) == 1 and value(business, "a") == 2
    [wid] = events.workflows()
    assert any(e.endswith("already: return the recorded outcome") for e in events.of(wid))
    assert agent.compiled.get_state(THREAD).values == {"key": "a", "value": 1, "doubled": 2}


def test_the_next_turn_starts_from_the_committed_state(
    business: Business, runtime: DoryRuntime, events: Events
) -> None:
    langchain_openai = pytest.importorskip("langchain_openai")
    from langchain_core.messages import HumanMessage
    from langgraph.graph import MessagesState

    server = dory.FakeLLMServer(lambda r: f"echo: {r.last()}", latency_seconds=(0.0, 0.01)).start()
    llm = langchain_openai.ChatOpenAI(model="m1", base_url=server.base_url, api_key="fake", max_retries=0)

    def chat(state: MessagesState) -> dict[str, Any]:
        return {"messages": [llm.invoke(state["messages"])]}

    builder = StateGraph(MessagesState)
    builder.add_node("chat", chat, metadata={"dory": "compute"})
    builder.add_edge(START, "chat")
    builder.add_edge("chat", END)
    agent = dory_langgraph.graph(builder.compile(checkpointer=InMemorySaver()), runtime)
    try:
        agent.invoke({"messages": [HumanMessage("hi")]}, THREAD)
        result = agent.invoke({"messages": [HumanMessage("refund o-42")]}, THREAD)
    finally:
        server.stop()
    kinds = [type(m).__name__ for m in result["messages"]]
    assert kinds == ["HumanMessage", "AIMessage", "HumanMessage", "AIMessage"]
    assert result["messages"][-1].content == "echo: refund o-42"
    assert len(server.requests[-1].messages) == 3  # the model saw the first turn
    first, second = events.workflows()
    assert first != second
    assert len(list(agent.compiled.get_state_history(THREAD))) == 2


class Fan(TypedDict, total=False):
    results: Annotated[list[str], operator.add]


def test_the_nodes_of_a_super_step_run_one_at_a_time(
    business: Business, runtime: DoryRuntime, events: Events
) -> None:
    threads: list[int] = []

    def node(label: str) -> Any:
        def run(state: Any) -> Fan:
            threads.append(threading.get_ident())
            return {"results": [label if "i" not in state else f"{label}{state['i']}"]}

        return run

    builder = StateGraph(Fan)
    builder.add_node("b", node("b"), metadata={"dory": "compute"})
    builder.add_node("a", node("a"), metadata={"dory": "compute"})
    builder.add_node("join", lambda state: {})
    builder.add_node("work", node("w"), metadata={"dory": "compute"})
    builder.add_edge(START, "a")
    builder.add_edge(START, "b")
    builder.add_edge(["a", "b"], "join")
    builder.add_conditional_edges("join", lambda state: [Send("work", {"i": i}) for i in range(3)])
    builder.add_edge("work", END)
    agent = dory_langgraph.graph(builder.compile(), runtime, name="fan")
    assert agent.invoke({"results": []})["results"] == ["a", "b", "w0", "w1", "w2"]
    assert set(threads) == {threading.get_ident()}
    [wid] = events.workflows()
    executed = [e.split(" ")[3] for e in events.of(wid) if e.startswith("a1 PREPARE execute ")]
    assert executed == ["0:a", "1:b", "2:work", "3:work", "4:work"]


def test_what_a_dory_graph_refuses(business: Business, runtime: DoryRuntime) -> None:
    def graph_with(name: str, function: Any, **options: Any) -> StateGraph:
        builder = StateGraph(Counter)
        builder.add_node(name, function, **options)
        builder.add_edge(START, name)
        builder.add_edge(name, END)
        return builder

    def asks(state: Counter) -> Counter:
        return {"value": interrupt("approve?")}

    def reads(state: Counter) -> Counter:
        sql_session()
        return {}

    # While the graph runs: interrupt() waits for the outside world, and only
    # a db node has a session.
    for function in (asks, reads):
        agent = dory_langgraph.graph(graph_with("node", function).compile(), runtime)
        with pytest.raises(DoryError) as failed:
            agent.invoke({"key": "a"})
        assert failed.value.reason is Reason.UNSUPPORTED
    with pytest.raises(DoryError):
        sql_session()

    # When the graph is wrapped.
    from langgraph.store.memory import InMemoryStore
    from langgraph.types import CachePolicy

    def plain(state: Counter) -> Counter:
        return {}

    inner = graph_with("inner", plain).compile()
    refused = [
        graph_with("node", plain).compile(store=InMemoryStore()),
        graph_with("node", plain, cache_policy=CachePolicy()).compile(),
        graph_with("node", plain, metadata={"dory": "db"}, retry_policy=RetryPolicy()).compile(),
        graph_with("node", plain, metadata={"dory": "sql"}).compile(),
        graph_with("node", plain).compile(interrupt_before=["node"]),
        graph_with("node", inner).compile(),
    ]
    for compiled in refused:
        with pytest.raises(DoryError) as failed:
            dory_langgraph.graph(compiled, runtime)
        assert failed.value.reason is Reason.UNSUPPORTED


def test_a_compute_node_is_tried_again_as_its_retry_policy_says(
    business: Business, runtime: DoryRuntime, events: Events
) -> None:
    langchain_openai = pytest.importorskip("langchain_openai")
    from langchain_core.messages import HumanMessage

    server = dory.FakeLLMServer(lambda r: f"{r.model}: {r.last()}", latency_seconds=(0.0, 0.01)).start()
    server.fail_next(1, 429)
    llm = langchain_openai.ChatOpenAI(model="m1", base_url=server.base_url, api_key="fake", max_retries=0)

    class Ask(TypedDict, total=False):
        question: str
        answer: str

    def ask(state: Ask) -> Ask:
        return {"answer": str(llm.invoke([HumanMessage(state["question"])]).content)}

    builder = StateGraph(Ask)
    builder.add_node(
        "ask", ask, metadata={"dory": "compute"}, retry_policy=RetryPolicy(max_attempts=3, initial_interval=0.01)
    )
    builder.add_edge(START, "ask")
    builder.add_edge("ask", END)
    agent = dory_langgraph.graph(builder.compile(), runtime)
    try:
        assert agent.invoke({"question": "Refund o-42?"})["answer"] == "m1: Refund o-42?"
        assert len(server.requests) == 2  # the 429, then the answer; validate asked nothing
        # Five failures: prepare tries three times, validate never takes the
        # error, repair tries twice more and gets the answer.
        server.fail_next(5, 429)
        assert agent.invoke({"question": "Refund o-43?"})["answer"] == "m1: Refund o-43?"
        assert len(server.requests) == 2 + 6
    finally:
        server.stop()
    # Every failure is a try of the one step 0:ask: LangGraph never ran the node again.
    failed = [e for e in events.of(events.workflows()[1]) if " try " in e and " failed " in e]
    assert len(failed) == 5 and all(" 0:ask: " in e for e in failed), failed
    wid = events.workflows()[0]
    story = events.of(wid)
    assert in_order(story, ["a1 PREPARE try 1 failed 0:ask: ", "a1 PREPARE result 0:ask", "committed SUCCESS"]), story
    assert any("RateLimitError" in line for line in story), story


def test_a_node_s_parents_are_the_writers_of_the_state_it_reads(
    business: Business, runtime: DoryRuntime, events: Events
) -> None:
    """read_refunds deviates. draft reads only "orders" (input_schema), which
    read_order wrote: it is not affected, and repair claims it. review gets
    the whole state, so read_refunds is its parent: it runs again. flag is
    workflow code: the key it writes gets the writers of the state it got,
    so note, which reads only that key, is affected too, and reuses its
    output since its input did not change."""
    orders, refunds = f"{business.prefix}orders", f"{business.prefix}refunds"
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {orders} (v text)")
        conn.exec_driver_sql(f"CREATE TABLE {refunds} (v text)")
        conn.exec_driver_sql(f"INSERT INTO {orders} VALUES ('o-42')")
    calls: list[str] = []

    class Notes(TypedDict, total=False):
        orders: int
        refunds: int
        draft: str
        review: str
        many: bool
        note: str

    class DraftInput(TypedDict):
        orders: int

    class NoteInput(TypedDict):
        many: bool

    def count(table: str) -> int:
        return int(sql_session().execute(text(f"SELECT count(*) FROM {table}")).scalar_one())

    def read_order(state: Notes) -> Notes:
        return {"orders": count(orders)}

    def read_refunds(state: Notes) -> Notes:
        return {"refunds": count(refunds)}

    def draft(state: DraftInput) -> Notes:
        calls.append("draft")
        if calls.count("draft") == 1:
            with business.engine.begin() as conn:  # another workflow refunds: validate misses
                conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('other')")
        return {"draft": f"draft {state['orders']}"}

    def review(state: Notes) -> Notes:
        calls.append("review")
        return {"review": f"review {state['refunds']}"}

    def flag(state: Notes) -> Notes:
        return {"many": state["refunds"] > 5}

    def note(state: NoteInput) -> Notes:
        calls.append("note")
        return {"note": "many" if state["many"] else "few"}

    builder = StateGraph(Notes)
    builder.add_node("read_order", read_order, metadata={"dory": "db"})
    builder.add_node("read_refunds", read_refunds, metadata={"dory": "db"})
    builder.add_node("draft", draft, input_schema=DraftInput, metadata={"dory": "compute"})
    builder.add_node("review", review, metadata={"dory": "compute"})
    builder.add_node("flag", flag)
    builder.add_node("note", note, input_schema=NoteInput, metadata={"dory": "compute"})
    builder.add_edge(START, "read_order")
    builder.add_edge("read_order", "read_refunds")
    builder.add_edge("read_refunds", "draft")
    builder.add_edge("draft", "review")
    builder.add_edge("review", "flag")
    builder.add_edge("flag", "note")
    builder.add_edge("note", END)
    agent = dory_langgraph.graph(builder.compile(), runtime)
    assert agent.invoke({}) == {
        "orders": 1,
        "refunds": 1,
        "draft": "draft 1",
        "review": "review 1",
        "many": False,
        "note": "few",
    }
    assert calls == ["draft", "review", "note", "review"]
    [wid] = events.workflows()
    story = events.of(wid)
    assert in_order(
        story,
        [
            "a1 VALIDATE miss 1:read_refunds",
            "a1 VALIDATE take recorded output 2:draft",
            "a1 VALIDATE skip 3:review: a parent is affected",
            "a1 VALIDATE skip 4:note: a parent is affected",
            "a1 REPAIR claim 2:draft: not affected",
            "a1 REPAIR affected 3:review: a parent is affected",
            "a1 REPAIR affected 4:note: a parent is affected",
            "a1 REPAIR reuse 4:note: input unchanged",
            "a1 VALIDATE commit",
        ],
    ), story


def test_an_operation_in_workflow_code_writes_a_plain_float(
    business: Business, runtime: DoryRuntime
) -> None:
    """halve is workflow code that computes with dory.truediv. Its float goes
    into the state, through the checkpointers, and back to the caller as a
    plain float."""
    table = f"{business.prefix}nums"
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {table} (v int)")
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES (7)")

    class Nums(TypedDict, total=False):
        n: int
        half: float
        note: str

    class HalfInput(TypedDict):
        half: float

    def read(state: Nums) -> Nums:
        return {"n": int(sql_session().execute(text(f"SELECT v FROM {table}")).scalar_one())}

    def halve(state: Nums) -> Nums:
        return {"half": dory.truediv(state["n"], 2)}

    def note(state: HalfInput) -> Nums:
        return {"note": f"half is {state['half']}"}

    builder = StateGraph(Nums)
    builder.add_node("read", read, metadata={"dory": "db"})
    builder.add_node("halve", halve)
    builder.add_node("note", note, input_schema=HalfInput, metadata={"dory": "compute"})
    builder.add_edge(START, "read")
    builder.add_edge("read", "halve")
    builder.add_edge("halve", "note")
    builder.add_edge("note", END)
    agent = dory_langgraph.graph(builder.compile(checkpointer=InMemorySaver()), runtime)
    result = agent.invoke({}, {"configurable": {"thread_id": f"t-{uuid.uuid4().hex[:8]}"}})
    assert result == {"n": 7, "half": 3.5, "note": "half is 3.5"}
    assert type(result["half"]) is float


def test_compute_retry_retries_the_compute_nodes_without_a_retry_policy(business: Business) -> None:
    runtime = DoryRuntime(
        {
            "database_url": business.url,
            "tenant_id": f"tenant-{uuid.uuid4().hex[:8]}",
            "compute_retry": {"max_attempts": 3, "interval_seconds": 0.01},
        }
    )
    runtime.migrate()
    tries: list[int] = []

    class Ask(TypedDict, total=False):
        question: str
        answer: str

    def ask(state: Ask) -> Ask:
        tries.append(1)
        if len(tries) < 3:
            raise TimeoutError("rate limited")
        return {"answer": state["question"].upper()}

    builder = StateGraph(Ask)
    builder.add_node("ask", ask, metadata={"dory": "compute"})
    builder.add_edge(START, "ask")
    builder.add_edge("ask", END)
    try:
        agent = dory_langgraph.graph(builder.compile(), runtime)
        assert agent.invoke({"question": "refund o-42?"})["answer"] == "REFUND O-42?"
    finally:
        runtime.destroy()
    assert tries == [1, 1, 1]  # tried three times, as compute_retry says


def test_called_from_a_node_of_another_graph(business: Business, runtime: DoryRuntime, events: Events) -> None:
    doubles: list[int] = []
    agent = dory_langgraph.graph(counter_graph(business, doubles).compile(), runtime, name="counter")
    results: list[Counter] = []

    def refund(state: Counter) -> Counter:
        results.append(agent.invoke({"key": state["key"]}))
        if len(results) == 1:
            raise RuntimeError("the process stopped")
        return {"doubled": results[-1]["doubled"]}

    outer = StateGraph(Counter)
    outer.add_node("refund", refund)
    outer.add_edge(START, "refund")
    outer.add_edge("refund", END)
    graph = outer.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "outer-1"}}
    with pytest.raises(RuntimeError):
        graph.invoke({"key": "b"}, config)
    # Resumed, the node runs again under the same task ID, so the Dory graph
    # gets the same workflow ID and returns the committed outcome.
    assert graph.invoke(None, config)["doubled"] == 10
    assert results[0] == results[1] and len(doubles) == 1 and value(business, "b") == 10
    [wid] = events.workflows()
    assert wid.startswith("outer-1/refund:")
    assert any(e.endswith("already: return the recorded outcome") for e in events.of(wid))


def test_a_tool_node_as_a_db_node(business: Business, runtime: DoryRuntime, events: Events) -> None:
    from langchain_core.messages import AIMessage, HumanMessage
    from langchain_core.tools import tool
    from langgraph.graph import MessagesState
    from langgraph.prebuilt import ToolNode

    notes = f"{business.prefix}notes"
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {notes} (id text PRIMARY KEY, body text)")

    @tool
    def save_note(note_id: str, body: str) -> str:
        """Save a note."""
        sql_session().execute(text(f"INSERT INTO {notes} VALUES (:i, :b)"), {"i": note_id, "b": body})
        return f"saved {note_id}"

    builder = StateGraph(MessagesState)
    builder.add_node("tools", ToolNode([save_note]), metadata={"dory": "db"})
    builder.add_edge(START, "tools")
    builder.add_edge("tools", END)
    agent = dory_langgraph.graph(builder.compile(), runtime)
    calls = AIMessage(
        "",
        tool_calls=[
            {"name": "save_note", "args": {"note_id": "n1", "body": "one"}, "id": "c1"},
            {"name": "save_note", "args": {"note_id": "n2", "body": "two"}, "id": "c2"},
        ],
    )
    result = agent.invoke({"messages": [HumanMessage("save two notes"), calls]})
    assert [m.content for m in result["messages"][2:]] == ["saved n1", "saved n2"]
    with business.engine.connect() as conn:
        assert conn.exec_driver_sql(f"SELECT id FROM {notes} ORDER BY id").scalars().all() == ["n1", "n2"]
    [wid] = events.workflows()
    assert in_order(
        events.of(wid), ["a1 PREPARE run outside V 0:tools", "a1 VALIDATE replay 0:tools", "committed SUCCESS"]
    )


def test_an_explicit_workflow_id(business: Business, runtime: DoryRuntime, events: Events) -> None:
    doubles: list[int] = []
    agent = dory_langgraph.graph(counter_graph(business, doubles).compile(), runtime)
    config = {"configurable": {"dory_workflow_id": "refund-0001"}}
    first = agent.invoke({"key": "a"}, config)
    assert agent.invoke({"key": "a"}, config) == first
    assert len(doubles) == 1 and value(business, "a") == 2
    with pytest.raises(DoryError) as failed:
        agent.invoke({"key": "b"}, config)
    assert failed.value.reason is Reason.INPUT_MISMATCH
    assert events.workflows() == ["refund-0001"]


def test_a_cancelled_workflow_does_not_commit(business: Business, runtime: DoryRuntime) -> None:
    doubles: list[int] = []
    builder = counter_graph(business, doubles)
    agents: list[DoryGraph] = []

    def cancel(state: Counter) -> Counter:
        agents[0].cancel(dory_langgraph.workflow_id())
        return {}

    builder.add_node("cancel", cancel, metadata={"dory": "compute"})
    builder.add_edge(START, "cancel")
    agents.append(dory_langgraph.graph(builder.compile(), runtime))
    with pytest.raises(DoryError) as failed:
        agents[0].invoke({"key": "a"})
    assert failed.value.reason is Reason.CANCELLED
    assert value(business, "a") == 1
