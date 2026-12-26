"""What an application writes for Dory, and what follows from it: a
DoryRunner for its business database, whose run takes the place of the
SDK's Runner.run, and @db_step under @function_tool on the tools that use
that database. The agent, the tools' SQLAlchemy sessions, the SDK's
RunConfig and RunResult stay as they are; the same program run through the
SDK's own Runner is the SDK's, and the application makes no Dory runtime.
"""

from __future__ import annotations

import asyncio
import dataclasses
from typing import Any, Callable

import pytest
import sqlalchemy as sa
from agents import Agent, ItemHelpers, RunConfig, RunContextWrapper, Runner, function_tool
from agents.result import RunResult
from agents.tool import default_tool_error_function
from sqlalchemy import text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

import dory
from conftest import Business, Events, FakeModel, Runners, counter_script, counters, in_order, tool_results
from dory import DoryError, Reason
from dory_openai_agents import DoryRunner, db_step


class Rejected(Exception):
    """A business error of the application."""


def test_a_run_of_the_runner_is_a_dory_workflow(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    app = counters(business)
    agent = app.agent(fake_model(counter_script).model)

    # Through the SDK's own Runner the application runs on the SDK alone:
    # the marks do nothing, and each tool commits its own transaction.
    plain = Runner.run_sync(agent, "a")
    assert plain.final_output == "a is now 2" and app.value("a") == 2
    assert events.workflows() == []

    tools = [(tool, tool.on_invoke_tool, dict(vars(tool))) for tool in agent.tools]
    result = dory_runner().run_sync(agent, "b")
    assert result.final_output == "b is now 10" and app.value("b") == 10
    [wid] = events.workflows()
    assert in_order(
        events.of(wid),
        [
            "SPECULATE execute 0:model:m1",
            "SPECULATE run outside V 1:read",
            "SPECULATE run outside V 3:write",
            "VALIDATE run in V 1:read",
            "VALIDATE run in V 3:write",
            "VALIDATE commit",
            "committed in attempt",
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
    # through the SDK's Runner is the SDK's own again.
    assert all(tool.on_invoke_tool is invoke and vars(tool) == state for tool, invoke, state in tools)
    assert Runner.run_sync(agent, "b").final_output == "b is now 20" and len(events.workflows()) == 1


def test_the_application_makes_no_dory_runtime(
    business: Business, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """The runner takes the application's engine, or the database's URL,
    and nothing else of Dory: Dory's tables are made at the first run. Here
    on a running event loop, with an agent made for the request."""
    app = counters(business)
    fake = fake_model(counter_script)
    runner = DoryRunner(business.engine)
    by_url = DoryRunner(business.url)

    async def main() -> Any:
        return await runner.run(app.agent(fake.model), "a", max_turns=8)

    try:
        result = asyncio.run(main())
        assert result.final_output == "a is now 2"
        assert app.value("a") == 2 and len(events.workflows()) == 1
        # The URL in place of the engine, in a runner of its own: the same
        # database. (A model of its own: the first one's client lives on the
        # event loop that asyncio.run closed.)
        other = fake_model(counter_script).model
        assert by_url.run_sync(app.agent(other), "b").final_output == "b is now 10"
        assert app.value("b") == 10 and len(events.workflows()) == 2
        # A closed runner opens its connections again at its next run.
        by_url.close()
        assert by_url.run_sync(app.agent(other), "b").final_output == "b is now 20"
    finally:
        runner.close()
        by_url.close()

    # What the runner takes.
    with pytest.raises(TypeError, match="takes the engine, or the URL"):
        DoryRunner(None)
    with pytest.raises(TypeError, match="the database is the engine's"):
        DoryRunner(business.engine, database_url=business.url)


def test_db_step_marks_the_tool_s_function(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """@db_step is a mark on the function and nothing else: the function it
    returns is the one it was given. It also takes the tool @function_tool
    made, and a tool without the mark that uses the database is refused."""
    app = counters(business)
    sessions, table = app.sessions, app.table

    def plain_read(key: str) -> int:
        """The counter's value."""
        with sessions.begin() as session:
            return int(session.execute(text(f"SELECT n FROM {table} WHERE name = :k"), {"k": key}).scalar_one())

    assert db_step(plain_read) is plain_read and plain_read("b") == 5

    @db_step
    @function_tool
    def read(key: str) -> int:
        """The counter's value, with the mark above @function_tool."""
        with sessions.begin() as session:
            return int(session.execute(text(f"SELECT n FROM {table} WHERE name = :k"), {"k": key}).scalar_one())

    agent = Agent(name="counter", instructions="Double.", model=fake_model(counter_script).model, tools=[read, app.write])
    assert dory_runner().run_sync(agent, "a").final_output == "a is now 2" and app.value("a") == 2
    [wid] = events.workflows()
    assert in_order(events.of(wid), ["SPECULATE run outside V 1:read", "VALIDATE run in V 1:read"]), events.of(wid)

    with pytest.raises(TypeError, match="under @function_tool"):
        db_step("read")  # type: ignore[type-var]


def test_a_run_that_calls_no_db_tool_is_a_workflow_too(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """Every run of the runner is a Dory workflow, whatever it calls: here
    the model only asks for the tool that computes. Its steps are compute
    steps, and the run with the same ID again returns the recorded outcome
    without asking the model or calling the tool."""
    from agents import SQLiteSession

    app = counters(business)

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        return results[0] if results else dory.ChatReply(tool_calls=(dory.ToolCallReply("double", {"value": 21}),))

    fake = fake_model(script)
    agent = app.agent(fake.model)
    session = SQLiteSession("no-db")
    runner = dory_runner()
    result = runner.run_sync(agent, "go", session=session, workflow_id="no-db-1")
    assert type(result) is RunResult and result.final_output == "42" and result.last_agent is agent
    assert len(fake.server.requests) == 2 and len(app.doubled) == 1
    assert events.workflows() == ["no-db-1"]
    assert in_order(
        events.of("no-db-1"),
        ["SPECULATE execute 0:model:m1", "SPECULATE execute 1:double", "VALIDATE commit", "committed in attempt"],
    ), events.of("no-db-1")
    assert len(asyncio.get_event_loop().run_until_complete(session.get_items())) == 4
    again = runner.run_sync(agent, "go", session=session, workflow_id="no-db-1")
    assert again.final_output == "42" and len(fake.server.requests) == 2 and len(app.doubled) == 1
    assert len(asyncio.get_event_loop().run_until_complete(session.get_items())) == 4


def test_a_tool_that_is_not_a_db_tool_runs_as_the_sdk_runs_it(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """Three tools without the mark: a function tool, a tool of an MCP
    server, and a tool that fails. Each runs as in the SDK, as a compute
    step. When a concurrent refund makes Dory run the loop again, a tool is
    not called again for a call it has answered, and is called again when
    the model asks it for something else."""
    import mcp.types
    from agents.mcp import MCPServer

    refunds = business.create("refunds", "workflow_id {key} PRIMARY KEY, amount_cents INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
    sessions = sessionmaker(business.engine)
    noted: list[str] = []
    halved: list[int] = []

    @function_tool
    @db_step
    def others() -> int:
        """The refunds so far, in cents: a db tool."""
        with sessions.begin() as session:
            return int(session.execute(text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one())

    @function_tool
    @db_step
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
        if not results:  # two tools the SDK runs, then the db tool
            calls = (
                dory.ToolCallReply("note", {"what": "start"}),
                dory.ToolCallReply("lookup", {"word": "refund"}),
                dory.ToolCallReply("others", {}),
            )
            return dory.ChatReply(tool_calls=calls)
        if len(results) == 3:  # a tool the SDK runs beside a db tool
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
    # Without early validation, which would find the change before V.
    result = dory_runner(early_validation="off").run_sync(agent, "go")
    # others was 10000 at first and 40001 in V: repair asked the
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
            "SPECULATE execute 0:tools:a",  # what the MCP server lists
            "SPECULATE execute 2:note",
            "SPECULATE execute 3:lookup",
            "SPECULATE run outside V 4:others",
            "SPECULATE execute 6:half",
            "VALIDATE take recorded output 0:tools:a",
            "VALIDATE changed 4:others",
            "REPAIR claim 2:note",
            "REPAIR claim 3:lookup",
            "REPAIR execute 6:half",
            "committed in attempt",
        ],
    ), story


def test_a_tool_after_the_database_work_runs_before_the_commit(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """The model reads and writes the counter, and then asks for a tool that
    acts outside the database. The whole run is one workflow, so the tool
    runs inside it, before the commit, as a compute step: once for each
    value the model asks it for, here twice, since a concurrent write made
    repair ask the model again. What must happen once, with what committed,
    is done after run returns."""
    app = counters(business)
    told: list[tuple[int, bool]] = []
    raced: list[int] = []

    @function_tool
    def tell(value: int) -> str:
        """Tell someone the counter's new value, and whether the workflow
        has committed."""
        told.append((value, any("committed in attempt" in line for line in events.lines)))
        return "told"

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("read", {"key": "a"}),))
        twice = int(results[0]) * 2
        if len(results) == 1:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("write", {"key": "a", "value": twice}),))
        if len(results) == 2:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("tell", {"value": twice}),))
        if not raced:  # meanwhile another workflow sets the counter
            raced.append(1)
            with business.engine.begin() as conn:
                conn.exec_driver_sql(f"UPDATE {app.table} SET n = 5 WHERE name = 'a'")
        return f"a is now {twice}"

    fake = fake_model(script)
    agent = Agent(name="counter", instructions="Double.", model=fake.model, tools=[app.read, app.write, tell])
    result = dory_runner().run_sync(agent, "go")
    assert result.final_output == "a is now 10" and app.value("a") == 10
    # Speculate told 2, which never committed; repair told 10. Neither after the commit.
    assert told == [(2, False), (10, False)]
    [wid] = events.workflows()
    story = events.of(wid)
    assert in_order(
        story,
        [
            "SPECULATE execute 5:tell",
            "VALIDATE changed 1:read",
            "REPAIR claim 0:model:m1",
            "REPAIR execute 5:tell",
            "VALIDATE commit",
            "committed in attempt",
        ],
    ), story
    assert len(fake.server.requests) == 7  # 4 in speculate, and repair asked the last 3 again


def test_the_application_names_a_run_s_workflow(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """run's workflow_id is the workflow's ID: here the application's
    request ID. A run with the same ID again asks no model and calls no
    tool: it returns the committed outcome, and nothing is written again.
    workflow_name, a field of the SDK's RunConfig, names the workflow too."""
    fake = fake_model(counter_script)
    app = counters(business)
    agent = app.agent(fake.model)
    runner = dory_runner()
    named = RunConfig(workflow_name="double")

    first = runner.run_sync(agent, "a", workflow_id="double-0001", run_config=named)
    again = runner.run_sync(agent, "a", workflow_id="double-0001", run_config=named)
    assert len(fake.server.requests) == 3 and app.value("a") == 2
    assert events.workflows() == ["double-0001"]

    # The outcome Dory recorded comes back as a result of the SDK's too.
    assert type(again) is RunResult and again.final_output == first.final_output == "a is now 2"
    assert again.to_input_list() == first.to_input_list()
    assert [type(item) for item in again.new_items] == [type(item) for item in first.new_items]
    assert again.last_agent is agent and all(item.agent is agent for item in again.new_items)
    assert ItemHelpers.text_message_outputs(again.new_items) == "a is now 2"

    with pytest.raises(DoryError) as failed:
        runner.run_sync(agent, "b", workflow_id="double-0001", run_config=named)
    assert failed.value.reason is Reason.INPUT_MISMATCH

    # Without an ID, every run is a workflow of its own.
    runner.run_sync(agent, "b", run_config=named)
    assert len(events.workflows()) == 2 and app.value("b") == 10


def test_a_concurrent_write_is_repaired_under_the_application_s_own_sessions(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    refunds = business.create("refunds", "workflow_id {key} PRIMARY KEY, amount_cents INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
    sessions = sessionmaker(business.engine)
    asked: list[int] = []

    @function_tool
    @db_step
    async def others() -> int:
        """The refunds so far, in cents. Async, with synchronous SQL."""
        with sessions.begin() as session:
            return int(session.execute(text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one())

    @function_tool
    @db_step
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
    assert dory_runner().run_sync(agent, "Refund 20000?").final_output == "done"
    # Speculate decided on 10000 of others. Early validation, before the refund,
    # read 40000, and repair asked again with that: the refund that committed is
    # the one for what is there.
    assert asked == [10000, 40000]
    with business.engine.connect() as conn:
        rows = conn.exec_driver_sql(f"SELECT workflow_id, amount_cents FROM {refunds} ORDER BY 1").all()
    assert [tuple(row) for row in rows] == [("earlier", 10000), ("mine", 10000), ("other", 30000)]
    [wid] = events.workflows()
    assert in_order(events.of(wid), ["SPECULATE early miss 1:others", "REPAIR", "committed in attempt"]), events.of(wid)


def test_the_application_s_transaction_is_a_savepoint_of_the_step(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    app = counters(business)
    sessions, table = app.sessions, app.table

    opened: list[Any] = []

    def add(session: Any, key: str, by: int) -> None:
        session.execute(text(f"UPDATE {table} SET n = n + :by WHERE name = :k"), {"by": by, "k": key})

    @function_tool
    @db_step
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
    # With Dory the same, once: the tool ran outside V, and again in V.
    assert dory_runner().run_sync(agent, "go").final_output == "rejected: no"
    assert app.value("a") == 21


def test_sessions_of_every_shape_run_in_the_step(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    """The tools' database code is SQLAlchemy's own, in whatever shape: a
    session made on the engine, a session's connection with an isolation
    level of its own, and mapped objects. With Dory each adds once: on
    connections of their own, speculate and validate would both have added."""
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
    @db_step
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
    assert dory_runner().run_sync(agent, "go").final_output == "added"
    assert app.value("a") == 223


def test_a_conflict_goes_past_the_application_s_retry_loop(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    if business.backend != "postgresql":
        pytest.skip("the conflict is raised with PostgreSQL's RAISE ... USING ERRCODE")
    app = counters(business)
    sessions, table = app.sessions, app.table
    caught: list[str] = []
    raised: list[int] = []

    @function_tool
    @db_step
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
    assert dory_runner().run_sync(agent, "go").final_output == "ok"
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
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    refunds = business.create("refunds", "workflow_id {key} PRIMARY KEY, amount_cents INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
    sessions = sessionmaker(business.engine)

    seen: list[tuple[int, list[int]]] = []

    @function_tool
    @db_step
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
    result = dory_runner().run_sync(agent, "go", context=context)
    assert result.final_output == "40000"
    # Every run of the run loop (speculate, V, and V after the repair) got the
    # same engine and notes of its own.
    assert context.notes == [] and {engine for engine, _ in seen} == {id(business.engine)}
    assert [notes for _, notes in seen].count([]) == 3, seen
    # The caller's context is untouched, and the result has the copy of the
    # run of the loop that committed.
    copied = result.context_wrapper.context
    assert copied is not context and copied.engine is business.engine and copied.notes[0] == 40000


@pytest.mark.filterwarnings("ignore:nested transaction already deassociated")  # after the refused commit
def test_what_a_run_of_the_runner_may_not_do(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    app = counters(business)
    fake = fake_model(counter_script)
    agent = app.agent(fake.model)
    runner = dory_runner()

    def refused(run: Callable[[], Any]) -> str:
        with pytest.raises(DoryError) as failed:
            run()
        assert failed.value.reason is Reason.UNSUPPORTED
        return failed.value.message

    # What such a run cannot take is refused, not run without Dory.
    assert "previous_response_id" in refused(lambda: runner.run_sync(agent, "a", previous_response_id="r1"))
    assert "auto_previous_response_id" in refused(
        lambda: runner.run_sync(agent, "a", auto_previous_response_id=True)
    )
    assert not hasattr(runner, "run_streamed")  # a streamed run: the runner has none
    assert len(fake.server.requests) == 0 and events.workflows() == []

    # A session on a database Dory does not run.
    elsewhere = sessionmaker(sa.create_engine("sqlite:///:memory:" if business.backend != "sqlite" else "sqlite:///other.sqlite"))

    @function_tool
    @db_step
    def stray() -> str:
        """Uses another database."""
        with elsewhere.begin() as session:
            session.execute(text("SELECT 1"))
        return "x"

    @function_tool
    def sneaky() -> str:
        """Uses the database, and is not marked @db_step."""
        with app.sessions.begin() as session:
            session.execute(text("SELECT 1"))
        return "x"

    @function_tool
    @db_step
    async def waits() -> str:
        """Waits for something inside the step."""
        await asyncio.sleep(0)
        return "x"

    @function_tool
    @db_step
    def direct() -> str:
        """Opens a connection of its own: its SQL would be outside Dory's transaction."""
        with business.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return "x"

    @function_tool
    @db_step
    def ends() -> str:
        """Commits the whole transaction, not its session's."""
        with app.sessions() as session:
            session.execute(text("SELECT 1"))
            session.connection().commit()
        return "x"

    for tool, what in (
        (stray, "another database"),
        (sneaky, "outside a Data call"),
        (waits, "waits for something"),
        (direct, "a database connection of the function's own"),
        (ends, "a commit or rollback of the whole transaction"),
    ):

        def call(request: dory.ChatRequest, name: str = tool.name) -> Any:
            return "done" if tool_results(request) else dory.ChatReply(tool_calls=(dory.ToolCallReply(name, {}),))

        one = Agent(name=f"with-{tool.name}", model=fake_model(call).model, tools=[tool])
        assert what in refused(lambda: runner.run_sync(one, "go")), tool.name
