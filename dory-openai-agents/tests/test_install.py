"""An application written for the OpenAI Agents SDK alone, run with Dory by
what its startup sets: install() names the agents and their tools' kinds,
and sessionmaker() makes the sessions of the tools' own database code. The
agent, its @function_tool tools and Runner.run are the SDK's.
"""

from __future__ import annotations

import asyncio
import dataclasses
import threading
from collections.abc import Iterator
from typing import Any, Callable

import pytest
import sqlalchemy as sa
from agents import Agent, RunContextWrapper, Runner, function_tool
from sqlalchemy import text

import dory
from conftest import Business, Events, FakeModel, in_order, tool_results
from dory import DoryError, DoryRuntime, Reason
from dory_openai_agents import DoryRunResult, DoryRunner, db_tool, install, sessionmaker, uninstall


@pytest.fixture(autouse=True)
def nothing_installed() -> Iterator[None]:
    yield
    uninstall()


class Rejected(Exception):
    """A business error of the application."""


@dataclasses.dataclass
class Counters:
    """A counters table and an application's tools on it, as the SDK's
    function tools: no Dory in them."""

    business: Business
    sessions: Any
    table: str
    read: Any
    double: Any
    write: Any
    doubled: list[int]

    def agent(self, model: Any, name: str = "counter") -> Agent[Any]:
        return Agent(
            name=name, instructions="Double the counter.", model=model, tools=[self.read, self.double, self.write]
        )

    def value(self, key: str) -> int:
        with self.business.engine.connect() as conn:
            return int(conn.exec_driver_sql(f"SELECT n FROM {self.table} WHERE name = '{key}'").scalar_one())


def counters(business: Business) -> Counters:
    table = business.create("counters", "name {key} PRIMARY KEY, n INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES ('a', 1), ('b', 5)")
    sessions = sessionmaker(business.engine)
    doubled: list[int] = []

    @function_tool
    def read(key: str) -> int:
        """The counter's value."""
        with sessions.begin() as session:
            return int(session.execute(text(f"SELECT n FROM {table} WHERE name = :k"), {"k": key}).scalar_one())

    @function_tool
    def double(value: int) -> int:
        """Twice the value."""
        doubled.append(threading.get_ident())
        return value * 2

    @function_tool
    def write(key: str, value: int) -> str:
        """Set the counter."""
        with sessions() as session, session.begin():
            session.execute(text(f"UPDATE {table} SET n = :v WHERE name = :k"), {"v": value, "k": key})
        return "ok"

    return Counters(business, sessions, table, read, double, write, doubled)


def counter_script(request: dory.ChatRequest) -> Any:
    key = request.last("user")
    results = tool_results(request)
    if len(results) == 0:
        return dory.ChatReply(tool_calls=(dory.ToolCallReply("read", {"key": key}),))
    if len(results) == 1:
        return dory.ChatReply(tool_calls=(dory.ToolCallReply("double", {"value": int(results[0])}),))
    if len(results) == 2:
        return dory.ChatReply(tool_calls=(dory.ToolCallReply("write", {"key": key, "value": int(results[1])}),))
    return f"{key} is now {results[1]}"


def test_the_sdk_s_runner_runs_an_installed_agent_as_a_dory_workflow(
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    app = counters(business)
    agent = app.agent(fake_model(counter_script).model)

    # Without install() the application runs on the SDK alone: each tool
    # commits its own transaction.
    plain = Runner.run_sync(agent, "a")
    assert plain.final_output == "a is now 2" and app.value("a") == 2
    assert events.workflows() == []

    install(runtime, agents=[agent], db_tools=[app.read, app.write], compute_tools=[app.double])
    result = Runner.run_sync(agent, "b")
    assert isinstance(result, DoryRunResult)
    assert result.final_output == "b is now 10" and app.value("b") == 10
    assert result.last_agent is agent
    [wid] = events.workflows()
    assert wid == result.workflow_id
    assert in_order(
        events.of(wid),
        [
            "a1 PREPARE execute 0:model:m1",
            "a1 PREPARE run outside V 1:read",
            "a1 PREPARE execute 3:double",
            "a1 PREPARE run outside V 5:write",
            "a1 VALIDATE replay 1:read",
            "a1 VALIDATE replay 5:write",
            "a1 VALIDATE commit",
            "committed SUCCESS",
        ],
    ), events.of(wid)

    # The result reads like the SDK's.
    kinds = [item.type for item in result.new_items]
    assert kinds.count("tool_call_item") == 3 and kinds.count("tool_call_output_item") == 3
    assert kinds[-1] == "message_output_item"
    assert [item.to_input_item() for item in result.new_items] == [dict(item) for item in result.new_items]
    assert result.to_input_list()[0] == {"content": "b", "role": "user"}
    assert result.final_output_as(str) == "b is now 10"


def test_install_by_name_and_on_a_running_event_loop(
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    app = counters(business)
    install(runtime, agents=["counter"], db_tools=[app.read, app.write], compute_tools=[app.double])
    fake = fake_model(counter_script)

    async def main() -> Any:
        # An agent made for each request, as an application may: named, not registered.
        return await Runner.run(app.agent(fake.model), "a", max_turns=8)

    result = asyncio.run(main())
    assert isinstance(result, DoryRunResult) and result.final_output == "a is now 2"
    assert app.value("a") == 2 and len(events.workflows()) == 1

    # An agent that install() did not name runs as the SDK runs it.
    other = Runner.run_sync(app.agent(fake.model, name="other"), "b")
    assert not isinstance(other, DoryRunResult) and other.final_output == "b is now 10"
    assert len(events.workflows()) == 1


def test_a_concurrent_write_is_repaired_under_the_application_s_own_sessions(
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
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
    install(runtime, agents=[agent], db_tools=[others, refund])
    assert Runner.run_sync(agent, "Refund 20000?").final_output == "done"
    # Prepare decided on 10000 of others; validate missed, and repair asked
    # again with 40000: the refund that committed is the one for what is there.
    assert asked == [10000, 40000]
    with business.engine.connect() as conn:
        rows = conn.exec_driver_sql(f"SELECT workflow_id, amount_cents FROM {refunds} ORDER BY 1").all()
    assert [tuple(row) for row in rows] == [("earlier", 10000), ("mine", 10000), ("other", 30000)]
    [wid] = events.workflows()
    assert in_order(events.of(wid), ["a1 VALIDATE miss 1:others", "a1 REPAIR", "committed SUCCESS"]), events.of(wid)


def test_the_application_s_transaction_is_a_savepoint_of_the_step(
    business: Business, runtime: DoryRuntime, fake_model: Callable[..., FakeModel]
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
    install(runtime, agents=[agent], db_tools=[book])
    assert Runner.run_sync(agent, "go").final_output == "rejected: no"
    assert app.value("a") == 21


def test_a_conflict_goes_past_the_application_s_retry_loop(
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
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
    install(runtime, agents=[agent], db_tools=[bump])
    assert Runner.run_sync(agent, "go").final_output == "ok"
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
    business: Business, runtime: DoryRuntime, fake_model: Callable[..., FakeModel]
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
    install(runtime, agents=[agent], db_tools=[others])
    assert Runner.run_sync(agent, "go", context=context).final_output == "40000"
    # Every run of the run loop got the same engine and notes of its own.
    assert context.notes == [] and {engine for engine, _ in seen} == {id(business.engine)}
    assert [notes for _, notes in seen].count([]) == 2, seen


def test_what_an_installed_agent_may_not_do(
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    app = counters(business)
    fake = fake_model(counter_script)
    agent = app.agent(fake.model)

    def refused(run: Callable[[], Any]) -> str:
        with pytest.raises(DoryError) as failed:
            run()
        assert failed.value.reason is Reason.UNSUPPORTED
        return failed.value.message

    # A tool whose kind nobody named: it may act outside the database, and
    # Dory runs a tool more than once.
    install(runtime, agents=[agent], db_tools=[app.read, app.write])
    assert "counter: double" in refused(lambda: Runner.run_sync(agent, "a"))
    assert len(fake.server.requests) == 0 and app.value("a") == 1  # before anything ran
    install(runtime, agents=[], compute_tools=[app.double])

    # What a Dory run cannot take is refused, not run without Dory.
    assert "streamed" in refused(lambda: Runner.run_streamed(agent, "a"))
    assert "previous_response_id" in refused(lambda: Runner.run_sync(agent, "a", previous_response_id="r1"))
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
        """Uses the database in a compute tool."""
        with app.sessions.begin() as session:
            session.execute(text("SELECT 1"))
        return "x"

    @function_tool
    async def waits() -> str:
        """Waits for something inside the step."""
        await asyncio.sleep(0)
        return "x"

    for tool, kinds, what in (
        (stray, {"db_tools": [stray]}, "another database"),
        (sneaky, {"compute_tools": [sneaky]}, "outside a db tool"),
        (waits, {"db_tools": [waits]}, "waits for something"),
    ):

        def call(request: dory.ChatRequest, name: str = tool.name) -> Any:
            return "done" if tool_results(request) else dory.ChatReply(tool_calls=(dory.ToolCallReply(name, {}),))

        one = Agent(name=f"with-{tool.name}", model=fake_model(call).model, tools=[tool])
        install(runtime, agents=[one], **kinds)
        assert what in refused(lambda: Runner.run_sync(one, "go")), tool.name

    with pytest.raises(TypeError, match="function_tool made"):
        install(runtime, agents=[agent], db_tools=[lambda: None])  # type: ignore[list-item]


def test_a_tool_marked_and_a_tool_named_work_together_under_the_runner(
    business: Business, runtime: DoryRuntime, fake_model: Callable[..., FakeModel]
) -> None:
    """DoryRunner stays: it takes tools install() named as well as marked ones."""
    app = counters(business)
    install(runtime, agents=[], db_tools=[app.read], compute_tools=[app.double])
    agent = Agent(
        name="counter",
        instructions="Double the counter.",
        model=fake_model(counter_script).model,
        tools=[app.read, app.double, db_tool(app.write)],
    )
    assert DoryRunner(runtime).run_sync(agent, "b").final_output == "b is now 10"
    assert app.value("b") == 10
