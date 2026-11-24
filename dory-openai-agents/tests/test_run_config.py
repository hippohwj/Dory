"""What a run's run_config says, and what follows: with
dory_openai_agents.RunConfig in place of the SDK's, which names the
database's engine and the tools that use it, the run's database work is
Dory's. The run starts as the SDK's own and becomes a Dory workflow at its
first db tool call (the cut); every other tool runs as the SDK runs it. The
agent, its @function_tool tools and Runner.run are the SDK's and the tools'
sessions SQLAlchemy's; a run without that run_config is the SDK's own, and
the application makes no Dory runtime.
"""

from __future__ import annotations

import asyncio
import dataclasses
from typing import Any, Callable

import pytest
import sqlalchemy as sa
from agents import Agent, ItemHelpers, RunContextWrapper, Runner, function_tool
from agents.result import RunResult
from agents.tool import default_tool_error_function
from sqlalchemy import text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

import dory
from conftest import Business, Events, FakeModel, WithDory, counter_script, counters, in_order, tool_results
from dory import DoryError, Reason
from dory_openai_agents import RunConfig, close


class Rejected(Exception):
    """A business error of the application."""


def test_a_run_with_the_run_config_is_a_dory_workflow(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    app = counters(business)
    agent = app.agent(fake_model(counter_script).model)

    # Without the run_config the application runs on the SDK alone: each
    # tool commits its own transaction.
    plain = Runner.run_sync(agent, "a")
    assert plain.final_output == "a is now 2" and app.value("a") == 2
    assert events.workflows() == []

    tools = [(tool, tool.on_invoke_tool, dict(vars(tool))) for tool in agent.tools]
    result = Runner.run_sync(agent, "b", run_config=with_dory(**app.kinds))
    assert result.final_output == "b is now 10" and app.value("b") == 10
    [wid] = events.workflows()
    assert in_order(
        events.of(wid),
        [
            "a1 PREPARE execute 0:model:m1",
            "a1 PREPARE run outside V 1:read",
            "a1 PREPARE run outside V 3:write",
            "a1 VALIDATE replay 1:read",
            "a1 VALIDATE replay 3:write",
            "a1 VALIDATE commit",
            "committed SUCCESS",
        ],
    ), events.of(wid)

    # The result is the SDK's, as of the run without Dory.
    assert type(result) is type(plain) is RunResult
    assert [type(item) for item in result.new_items] == [type(item) for item in plain.new_items]
    assert result.last_agent is agent and all(item.agent is agent for item in result.new_items)
    assert result.to_input_list()[0] == {"content": "b", "role": "user"}
    assert len(result.to_input_list()) == len(plain.to_input_list())
    assert result.final_output_as(str) == "b is now 10"
    assert ItemHelpers.text_message_outputs(result.new_items) == "b is now 10"
    assert len(result.raw_responses) == len(plain.raw_responses) == 3
    assert result.context_wrapper.usage.requests == plain.context_wrapper.usage.requests == 3
    # And the application's agent and tools are as they were: the next run
    # without the run_config is the SDK's own again.
    assert all(tool.on_invoke_tool is invoke and vars(tool) == state for tool, invoke, state in tools)
    assert Runner.run_sync(agent, "b").final_output == "b is now 20" and len(events.workflows()) == 1


def test_the_application_makes_no_dory_runtime(
    business: Business, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """The run_config names the application's engine, or the database's
    URL, and nothing else of Dory: Dory's tables are made at the first run.
    Here on a running event loop, with an agent made for the request."""
    app = counters(business)
    fake = fake_model(counter_script)
    made: list[RunConfig] = []

    async def main() -> Any:
        made.append(RunConfig(engine=business.engine, **app.kinds))
        return await Runner.run(app.agent(fake.model), "a", max_turns=8, run_config=made[0])

    try:
        result = asyncio.run(main())
        assert result.final_output == "a is now 2"
        assert app.value("a") == 2 and len(events.workflows()) == 1
        # The URL in place of the engine, in a config of its own: the same
        # database. (A model of its own: the first one's client lives on the
        # event loop that asyncio.run closed.)
        by_url = RunConfig(engine=business.url, **app.kinds)
        other = fake_model(counter_script).model
        assert Runner.run_sync(app.agent(other), "b", run_config=by_url).final_output == "b is now 10"
        assert app.value("b") == 10 and len(events.workflows()) == 2
    finally:
        close()

    # What the RunConfig takes.
    with pytest.raises(TypeError, match="the engine, or the URL"):
        RunConfig(**app.kinds)
    with pytest.raises(ValueError, match="the database is the engine's"):
        RunConfig(engine=business.engine, dory_settings={"database_url": business.url})


def test_a_run_that_calls_no_db_tool_is_the_sdk_s_own(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """The run_config alone does not make a Dory workflow: the model here
    only asks for the tool that computes, so the run never reaches the cut.
    It ends as the SDK ends it, and Dory has done nothing: no runtime, no
    workflow, nothing in the database."""
    import dory_openai_agents._adapter as adapter
    from agents import SQLiteSession

    app = counters(business)

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        return results[0] if results else dory.ChatReply(tool_calls=(dory.ToolCallReply("double", {"value": 21}),))

    fake = fake_model(script)
    agent = app.agent(fake.model)
    session = SQLiteSession("no-db")
    result = Runner.run_sync(agent, "go", session=session, run_config=with_dory(**app.kinds))
    assert type(result) is RunResult and result.final_output == "42" and result.last_agent is agent
    assert len(fake.server.requests) == 2 and len(app.doubled) == 1
    assert events.workflows() == [] and adapter._runtimes == {}
    assert len(asyncio.get_event_loop().run_until_complete(session.get_items())) == 4


def test_the_first_db_tool_call_is_the_cut(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """The model asks for the tool that computes, and then for a db tool.
    Until then the run is the SDK's own; at the db tool Dory takes it and
    runs the loop again from the start, with what the model and the tool
    returned before: neither is called a second time."""
    app = counters(business)

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("double", {"value": 21}),))
        if len(results) == 1:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("write", {"key": "a", "value": int(results[0])}),))
        return f"a is now {results[0]}"

    fake = fake_model(script)
    agent = app.agent(fake.model)
    result = Runner.run_sync(agent, "go", run_config=with_dory(**app.kinds))
    assert result.final_output == "a is now 42" and app.value("a") == 42
    assert len(fake.server.requests) == 3 and len(app.doubled) == 1
    [wid] = events.workflows()
    assert in_order(
        events.of(wid),
        [
            "a1 PREPARE execute 0:model:m1",
            "a1 PREPARE execute 1:double",
            "a1 PREPARE execute 2:model:m1",
            "a1 PREPARE run outside V 3:write",
            "a1 PREPARE execute 4:model:m1",
            "a1 VALIDATE replay 3:write",
            "a1 VALIDATE commit",
            "committed SUCCESS",
        ],
    ), events.of(wid)


def test_a_tool_that_is_not_a_db_tool_runs_as_the_sdk_runs_it(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """Three tools nobody named: a function tool, a tool of an MCP server,
    and a tool that fails. Each runs as in the SDK, before the cut and
    inside the workflow. When a concurrent refund makes Dory run the loop
    again, a tool is not called again for a call it has answered, and is
    called again when the model asks it for something else."""
    import mcp.types
    from agents.mcp import MCPServer

    refunds = business.create("refunds", "workflow_id {key} PRIMARY KEY, amount_cents INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
    sessions = sessionmaker(business.engine)
    noted: list[str] = []
    halved: list[int] = []

    @function_tool
    def others() -> int:
        """The refunds so far, in cents: the db tool."""
        with sessions.begin() as session:
            return int(session.execute(text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one())

    @function_tool
    def refund(amount_cents: int) -> str:
        """Record the refund: a db tool too."""
        with sessions.begin() as session:
            session.execute(text(f"INSERT INTO {refunds} VALUES ('mine', :a)"), {"a": amount_cents})
        return "recorded"

    @function_tool
    def note(what: str) -> str:
        """Acts outside the database."""
        noted.append(what)
        return "noted"

    @function_tool
    def half(value: int) -> int:
        """Half the value; fails for an odd one."""
        halved.append(value)
        if value % 2:
            raise ValueError("odd")
        return value // 2

    class Words(MCPServer):
        """An MCP server with one tool, in this process."""

        asked: list[Any] = []

        @property
        def name(self) -> str:
            return "words"

        async def connect(self) -> None:
            pass

        async def cleanup(self) -> None:
            pass

        async def list_tools(self, run_context: Any = None, agent: Any = None) -> list[Any]:
            schema = {"type": "object", "properties": {"word": {"type": "string"}}, "required": ["word"]}
            return [mcp.types.Tool(name="lookup", description="Look a word up.", inputSchema=schema)]

        async def call_tool(self, tool_name: str, arguments: Any, meta: Any = None) -> Any:
            self.asked.append(arguments)
            found = mcp.types.TextContent(type="text", text=f"found {arguments['word']}")
            return mcp.types.CallToolResult(content=[found])

        async def list_prompts(self) -> Any:
            raise NotImplementedError

        async def get_prompt(self, name: str, arguments: Any = None) -> Any:
            raise NotImplementedError

    raced: list[int] = []

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:  # before the cut: two tools the SDK runs, then the db tool
            calls = (
                dory.ToolCallReply("note", {"what": "start"}),
                dory.ToolCallReply("lookup", {"word": "refund"}),
                dory.ToolCallReply("others", {}),
            )
            return dory.ChatReply(tool_calls=calls)
        if len(results) == 3:  # in the workflow: a tool the SDK runs beside a db tool
            if not raced:  # meanwhile another workflow commits a refund
                raced.append(1)
                with business.engine.begin() as conn:
                    conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('other', 30001)")
            calls = (
                dory.ToolCallReply("half", {"value": int(results[2])}),
                dory.ToolCallReply("refund", {"amount_cents": 100}),
            )
            return dory.ChatReply(tool_calls=calls)
        return " / ".join(results)

    fake = fake_model(script)
    server = Words()
    tools = [others, refund, note, half]
    agent = Agent(name="a", instructions="Go.", model=fake.model, tools=tools, mcp_servers=[server])
    result = Runner.run_sync(agent, "go", run_config=with_dory(db_tools=[others, refund]))
    # others was 10000 in prepare and 40001 in validate: repair asked the
    # model again, which asked half for another value, and that one failed
    # as it fails in the SDK: the model got the SDK's message for it.
    assert halved == [10000, 40001]
    assert noted == ["start"] and server.asked == [{"word": "refund"}]  # once, whatever Dory ran again
    outputs = result.final_output.split(" / ")
    assert outputs[:3] == ["noted", "[{'type': 'text', 'text': 'found refund'}]", "40001"]
    assert outputs[3] == default_tool_error_function(None, ValueError("odd"))  # type: ignore[arg-type]
    assert outputs[4] == "recorded" and len(fake.server.requests) == 5  # repair asked the last two again
    [wid] = events.workflows()
    story = events.of(wid)
    assert in_order(
        story,
        [
            "a1 PREPARE execute 1:note",
            "a1 PREPARE execute 2:lookup",
            "a1 PREPARE run outside V 3:others",
            "a1 PREPARE execute 5:half",
            "a1 VALIDATE miss 3:others",
            "a1 REPAIR claim 1:note",
            "a1 REPAIR claim 2:lookup",
            "a1 REPAIR execute 5:half",
            "committed SUCCESS",
        ],
    ), story


def test_after_its_database_work_the_run_is_the_sdk_s_again(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """The model reads and writes the counter, and then asks for a tool that
    acts outside the database. The workflow ends where the model no longer
    asks for a db tool: Dory commits, and the SDK runs the rest. So the tool
    runs once, after the commit, with what was committed, although a
    concurrent write made Dory run the database work again."""
    app = counters(business)
    told: list[tuple[int, int, bool]] = []
    raced: list[int] = []

    @function_tool
    def tell(value: int) -> str:
        """Tell someone the counter's new value: what is in the database now,
        and whether the workflow has committed."""
        committed = any("committed SUCCESS" in line for line in events.lines)
        told.append((value, app.value("a"), committed))
        return "told"

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("read", {"key": "a"}),))
        twice = int(results[0]) * 2
        if len(results) == 1:
            if not raced:  # meanwhile another workflow sets the counter
                raced.append(1)
                with business.engine.begin() as conn:
                    conn.exec_driver_sql(f"UPDATE {app.table} SET n = 5 WHERE name = 'a'")
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("write", {"key": "a", "value": twice}),))
        if len(results) == 2:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("tell", {"value": twice}),))
        return f"a is now {twice}"

    fake = fake_model(script)
    agent = Agent(name="counter", instructions="Double.", model=fake.model, tools=[app.read, app.write, tell])
    result = Runner.run_sync(agent, "go", run_config=with_dory(**app.kinds))
    assert result.final_output == "a is now 10" and app.value("a") == 10
    # Prepare read 1 and asked to tell 2; that was never done. Told once,
    # the value that committed, after the commit.
    assert told == [(10, 10, True)]
    [wid] = events.workflows()
    story = events.of(wid)
    assert in_order(story, ["a1 VALIDATE miss 1:read", "a1 REPAIR", "a1 VALIDATE commit", "committed SUCCESS"]), story
    assert not any(":tell" in line for line in story), story  # not a step: it ran in the SDK's own run
    assert len(fake.server.requests) == 6  # 3 in prepare, 2 again in repair, and the answer after the tool


def test_a_db_tool_called_after_the_commit_starts_another_workflow(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """The model reads the counter, asks for the tool that computes, and
    only then writes. The read's workflow has committed by then; the write
    is a workflow of its own."""
    app = counters(business)

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("read", {"key": "a"}),))
        if len(results) == 1:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("double", {"value": int(results[0])}),))
        if len(results) == 2:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("write", {"key": "a", "value": int(results[1])}),))
        return f"a is now {results[1]}"

    fake = fake_model(script)
    agent = app.agent(fake.model)
    result = Runner.run_sync(agent, "go", run_config=with_dory(workflow_id="twice", **app.kinds))
    assert result.final_output == "a is now 2" and app.value("a") == 2
    assert events.workflows() == ["twice", "twice#2"]
    assert len(fake.server.requests) == 4 and len(app.doubled) == 1  # nothing was asked or run twice
    assert in_order(events.of("twice"), ["a1 PREPARE run outside V 1:read", "committed SUCCESS"])
    # In the second workflow the read is not a step: it returns what the first one committed.
    assert in_order(events.of("twice#2"), ["a1 PREPARE execute 2:double", "a1 PREPARE run outside V 4:write"])
    assert not any(":read" in line for line in events.of("twice#2")), events.of("twice#2")


def test_the_application_names_a_run_s_workflow(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """The RunConfig's workflow_id is the workflow's ID: here the
    application's request ID. A run with the same ID again asks the model
    until its first db tool call, and has the committed outcome there:
    nothing is written again. workflow_name, the SDK's own field, names the
    workflow too."""
    fake = fake_model(counter_script)
    app = counters(business)
    agent = app.agent(fake.model)

    def request(request_id: Any) -> RunConfig:
        return with_dory(workflow_id=request_id, workflow_name="double", **app.kinds)

    first = Runner.run_sync(agent, "a", run_config=request("double-0001"))
    again = Runner.run_sync(agent, "a", run_config=request("double-0001"))
    # The second run asked the model once and called no tool.
    assert len(fake.server.requests) == 4 and app.value("a") == 2
    assert events.workflows() == ["double-0001"]

    # The outcome Dory recorded comes back as a result of the SDK's too.
    assert type(again) is RunResult and again.final_output == first.final_output == "a is now 2"
    assert again.to_input_list() == first.to_input_list()
    assert [type(item) for item in again.new_items] == [type(item) for item in first.new_items]
    assert again.last_agent is agent and ItemHelpers.text_message_outputs(again.new_items) == "a is now 2"

    with pytest.raises(DoryError) as failed:
        Runner.run_sync(agent, "b", run_config=request("double-0001"))
    assert failed.value.reason is Reason.INPUT_MISMATCH

    # Without an ID, every run is a workflow of its own.
    Runner.run_sync(agent, "b", run_config=request(None))
    assert len(events.workflows()) == 2 and app.value("b") == 10


def test_a_concurrent_write_is_repaired_under_the_application_s_own_sessions(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    refunds = business.create("refunds", "workflow_id {key} PRIMARY KEY, amount_cents INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
    sessions = sessionmaker(business.engine)
    asked: list[int] = []

    @function_tool
    async def others() -> int:
        """The refunds so far, in cents. Async, with synchronous SQL."""
        with sessions.begin() as session:
            return int(session.execute(text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one())

    @function_tool
    async def refund(amount_cents: int) -> str:
        """Record the refund."""
        with sessions.begin() as session:
            session.execute(
                text(f"INSERT INTO {refunds} VALUES (:w, :a)"), {"w": "mine", "a": amount_cents}
            )
        return "recorded"

    def reviewer(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("others", {}),))
        if len(results) == 1:
            if not asked:  # meanwhile another workflow commits a refund
                with business.engine.begin() as conn:
                    conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('other', 30000)")
            asked.append(int(results[0]))
            amount = min(20000, 50000 - int(results[0]))
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("refund", {"amount_cents": amount}),))
        return "done"

    agent = Agent(name="reviewer", instructions="Review.", model=fake_model(reviewer).model, tools=[others, refund])
    config = with_dory(db_tools=[others, refund])
    assert Runner.run_sync(agent, "Refund 20000?", run_config=config).final_output == "done"
    # Prepare decided on 10000 of others; validate missed, and repair asked
    # again with 40000: the refund that committed is the one for what is there.
    assert asked == [10000, 40000]
    with business.engine.connect() as conn:
        rows = conn.exec_driver_sql(f"SELECT workflow_id, amount_cents FROM {refunds} ORDER BY 1").all()
    assert [tuple(row) for row in rows] == [("earlier", 10000), ("mine", 10000), ("other", 30000)]
    [wid] = events.workflows()
    assert in_order(events.of(wid), ["a1 VALIDATE miss 1:others", "a1 REPAIR", "committed SUCCESS"]), events.of(wid)


def test_the_application_s_transaction_is_a_savepoint_of_the_step(
    business: Business, with_dory: WithDory, fake_model: Callable[..., FakeModel]
) -> None:
    app = counters(business)
    sessions, table = app.sessions, app.table

    opened: list[Any] = []

    def add(session: Any, key: str, by: int) -> None:
        session.execute(text(f"UPDATE {table} SET n = n + :by WHERE name = :k"), {"by": by, "k": key})

    @function_tool
    def book(key: str) -> str:
        """Add 10 in a transaction that commits, 100 in one a business error
        ends, and 1000 in one that is never committed."""
        with sessions.begin() as session:
            add(session, key, 10)
        try:
            with sessions.begin() as session:
                add(session, key, 100)
                raise Rejected("no")
        except Rejected as error:
            outcome = f"rejected: {error}"
        left_open = sessions()
        add(left_open, key, 1000)
        opened.append(left_open)
        return outcome

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        return results[0] if results else dory.ChatReply(tool_calls=(dory.ToolCallReply("book", {"key": "a"}),))

    agent = Agent(name="booker", instructions="Book.", model=fake_model(script).model, tools=[book])
    # On the SDK alone: what the tool's own transactions make of it. (The
    # session left open is closed here, as the application's process would
    # at some time: under locks it would hold the row.)
    assert Runner.run_sync(agent, "go").final_output == "rejected: no"
    opened.pop().close()
    assert app.value("a") == 11
    # With Dory the same, once: prepare ran the tool and V replayed it.
    assert Runner.run_sync(agent, "go", run_config=with_dory(db_tools=[book])).final_output == "rejected: no"
    assert app.value("a") == 21


def test_sessions_of_every_shape_run_in_the_step(
    business: Business, with_dory: WithDory, fake_model: Callable[..., FakeModel]
) -> None:
    """The tools' database code is SQLAlchemy's own, in whatever shape: a
    session made on the engine, a session's connection with an isolation
    level of its own, and mapped objects. With Dory each adds once: on
    connections of their own, prepare and validate would both have added."""
    app = counters(business)
    table, engine = app.table, business.engine

    class Base(DeclarativeBase):
        pass

    class Counter(Base):
        __table__ = sa.Table(
            "counters",
            Base.metadata,
            sa.Column("name", sa.Unicode(64), primary_key=True),
            sa.Column("n", sa.Integer, nullable=False),
            schema=business.prefix.rstrip(".") or None,
        )

    @function_tool
    def add(key: str) -> str:
        """Add 1, 10 and 100, each in a transaction of its own."""
        with Session(engine) as session, session.begin():
            session.execute(text(f"UPDATE {table} SET n = n + 1 WHERE name = :k"), {"k": key})
        with Session(engine) as session:
            connection = session.connection(execution_options={"isolation_level": "SERIALIZABLE"})
            connection.execute(text(f"UPDATE {table} SET n = n + 10 WHERE name = :k"), {"k": key})
            session.commit()
        with app.sessions() as session:
            counter = session.get(Counter, key)
            assert counter is not None
            counter.n += 100
            session.commit()
        return "added"

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        return results[0] if results else dory.ChatReply(tool_calls=(dory.ToolCallReply("add", {"key": "a"}),))

    agent = Agent(name="adder", instructions="Add.", model=fake_model(script).model, tools=[add])
    assert Runner.run_sync(agent, "go").final_output == "added"
    assert app.value("a") == 112
    assert Runner.run_sync(agent, "go", run_config=with_dory(db_tools=[add])).final_output == "added"
    assert app.value("a") == 223


def test_a_conflict_goes_past_the_application_s_retry_loop(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    if business.backend != "postgresql":
        pytest.skip("the conflict is raised with PostgreSQL's RAISE ... USING ERRCODE")
    app = counters(business)
    sessions, table = app.sessions, app.table
    caught: list[str] = []
    raised: list[int] = []

    @function_tool
    def bump(key: str) -> str:
        """Add one, in a transaction the application tries again on a conflict."""
        while True:
            try:
                with sessions.begin() as session:
                    session.execute(text(f"UPDATE {table} SET n = n + 1 WHERE name = :k"), {"k": key})
                    if not raised:  # a serialization failure, the first time
                        raised.append(1)
                        session.execute(text("DO $$ BEGIN RAISE EXCEPTION 'x' USING ERRCODE = '40001'; END $$"))
                return "ok"
            except Exception as error:
                caught.append(str(getattr(getattr(error, "orig", None), "sqlstate", None)))
                if caught[-1] != "40001":
                    raise

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        return results[0] if results else dory.ChatReply(tool_calls=(dory.ToolCallReply("bump", {"key": "a"}),))

    agent = Agent(name="bumper", instructions="Bump.", model=fake_model(script).model, tools=[bump])
    # On the SDK alone the application's loop catches the conflict and tries again.
    assert Runner.run_sync(agent, "go").final_output == "ok"
    assert caught == ["40001"] and app.value("a") == 2

    caught.clear(), raised.clear()
    assert Runner.run_sync(agent, "go", run_config=with_dory(db_tools=[bump])).final_output == "ok"
    # Under Dory the loop never saw it: Dory ran the step again.
    assert caught == [] and raised == [1] and app.value("a") == 3
    [wid] = events.workflows()
    assert any("40001" in line for line in events.of(wid)), events.of(wid)


@dataclasses.dataclass
class Context:
    """A run's context with a part that cannot be copied."""

    engine: sa.Engine
    notes: list[int]


def test_a_context_that_cannot_be_copied_whole(
    business: Business, with_dory: WithDory, fake_model: Callable[..., FakeModel]
) -> None:
    refunds = business.create("refunds", "workflow_id {key} PRIMARY KEY, amount_cents INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
    sessions = sessionmaker(business.engine)

    seen: list[tuple[int, list[int]]] = []

    @function_tool
    def others(wrapper: RunContextWrapper[Context]) -> int:
        """The refunds so far, in cents."""
        with sessions.begin() as session:
            total = int(session.execute(text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one())
        seen.append((id(wrapper.context.engine), list(wrapper.context.notes)))
        wrapper.context.notes.append(total)
        return total

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("others", {}),))
        if len(seen) == 1:  # meanwhile another workflow commits a refund
            with business.engine.begin() as conn:
                conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('other', 30000)")
        return results[0]

    context = Context(business.engine, [])
    agent = Agent(name="a", instructions="Sum.", model=fake_model(script).model, tools=[others])
    result = Runner.run_sync(agent, "go", context=context, run_config=with_dory(db_tools=[others]))
    assert result.final_output == "40000"
    # Every run of the run loop got the same engine and notes of its own.
    assert context.notes == [] and {engine for engine, _ in seen} == {id(business.engine)}
    assert [notes for _, notes in seen].count([]) == 2, seen
    # The caller's context is untouched, and the result has the copy of the
    # run of the loop that ended the run: the SDK's own, after the commit,
    # in which the db tool was not called again.
    assert result.context_wrapper.context is not context and result.context_wrapper.context.notes == []


@pytest.mark.filterwarnings("ignore:nested transaction already deassociated")  # after the refused commit
def test_what_a_run_with_the_run_config_may_not_do(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    app = counters(business)
    fake = fake_model(counter_script)
    agent = app.agent(fake.model)

    def refused(run: Callable[[], Any]) -> str:
        with pytest.raises(DoryError) as failed:
            run()
        assert failed.value.reason is Reason.UNSUPPORTED
        return failed.value.message

    # What such a run cannot take is refused, not run without Dory.
    config = with_dory(**app.kinds)
    assert "streamed" in refused(lambda: Runner.run_streamed(agent, "a", run_config=config))
    assert "previous_response_id" in refused(
        lambda: Runner.run_sync(agent, "a", previous_response_id="r1", run_config=config)
    )
    assert len(fake.server.requests) == 0 and events.workflows() == []

    # A session on a database Dory does not run.
    elsewhere = sessionmaker(sa.create_engine("sqlite:///:memory:" if business.backend != "sqlite" else "sqlite:///other.sqlite"))

    @function_tool
    def stray() -> str:
        """Uses another database."""
        with elsewhere.begin() as session:
            session.execute(text("SELECT 1"))
        return "x"

    @function_tool
    def sneaky() -> str:
        """Uses the database, and is not named as a db tool."""
        with app.sessions.begin() as session:
            session.execute(text("SELECT 1"))
        return "x"

    @function_tool
    async def waits() -> str:
        """Waits for something inside the step."""
        await asyncio.sleep(0)
        return "x"

    @function_tool
    def direct() -> str:
        """Opens a connection of its own: its SQL would be outside Dory's transaction."""
        with business.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return "x"

    @function_tool
    def ends() -> str:
        """Commits the whole transaction, not its session's."""
        with app.sessions() as session:
            session.execute(text("SELECT 1"))
            session.connection().commit()
        return "x"

    for tool, kinds, what in (
        (stray, {"db_tools": [stray]}, "another database"),
        (sneaky, {}, "outside a db tool"),
        (waits, {"db_tools": [waits]}, "waits for something"),
        (direct, {"db_tools": [direct]}, "a database connection of the tool's own"),
        (ends, {"db_tools": [ends]}, "a commit or rollback of the whole transaction"),
    ):

        def call(request: dory.ChatRequest, name: str = tool.name) -> Any:
            return "done" if tool_results(request) else dory.ChatReply(tool_calls=(dory.ToolCallReply(name, {}),))

        one = Agent(name=f"with-{tool.name}", model=fake_model(call).model, tools=[tool])
        assert what in refused(lambda: Runner.run_sync(one, "go", run_config=with_dory(**kinds))), tool.name

    # What db_tools takes: the tools @function_tool made, but one that runs an agent.
    with pytest.raises(TypeError, match="function_tool made"):
        with_dory(db_tools=[lambda: None])
    sub = agent.as_tool(tool_name="sub", tool_description="A sub-agent.")
    with pytest.raises(DoryError, match="a tool that runs an agent is not a db tool"):
        Runner.run_sync(agent, "a", run_config=with_dory(db_tools=[sub]))
