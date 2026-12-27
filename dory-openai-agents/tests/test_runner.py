"""An agent of the OpenAI Agents SDK as a Dory workflow: a run of a
DoryRunner is one from its start to its final output, and commits once.
Model calls and tool calls are its steps, the rest of the run loop workflow
code; a session gets the run's items once, after the commit.
test_application.py has what the application writes for it.
"""

from __future__ import annotations

import json
import threading
from typing import Any, Callable

import pytest
from agents import Agent, RunConfig, RunContextWrapper, Runner, function_tool
from agents.tool import default_tool_error_function
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

import dory
from conftest import (
    Business,
    Events,
    FakeModel,
    Runners,
    counter_script,
    counters,
    doubling_script,
    in_order,
    tool_results,
)
from dory import DoryError, Reason, ReasonCallError
from dory_openai_agents import db_step


def refunds_so_far(business: Business) -> tuple[str, Any]:
    """A refunds table with one earlier refund, and the application's tool
    that sums it, in a transaction of its own."""
    refunds = business.create("refunds", "workflow_id {key} PRIMARY KEY, amount_cents INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
    sessions = sessionmaker(business.engine)

    @function_tool
    @db_step
    def others() -> int:
        """The refunds so far, in cents."""
        with sessions.begin() as session:
            return int(session.execute(text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one())

    return refunds, others


def test_a_run_commits_once(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    fake = fake_model(counter_script)
    app = counters(business)
    agent = app.agent(fake.model)
    result = dory_runner().run_sync(agent, "a")
    assert result.final_output == "a is now 2"
    assert app.value("a") == 2
    assert result.last_agent is agent
    assert len(fake.server.requests) == 3
    [wid] = events.workflows()
    assert in_order(
        events.of(wid),
        [
            "SPECULATE execute 0:model:m1",
            "SPECULATE run outside V 1:read",
            "SPECULATE execute 2:model:m1",
            "SPECULATE run outside V 3:write",
            "SPECULATE execute 4:model:m1",
            "VALIDATE take recorded output 0:model:m1",
            "VALIDATE run in V 1:read",
            "VALIDATE take recorded output 2:model:m1",
            "VALIDATE run in V 3:write",
            "VALIDATE take recorded output 4:model:m1",
            "VALIDATE commit",
            "committed in attempt",
        ],
    ), events.of(wid)


def test_a_concurrent_write_changes_the_request_and_repair_runs(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    refunds, others = refunds_so_far(business)
    asked: list[int] = []

    def reviewer(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("others", {}),))
        if not asked:  # meanwhile another workflow commits a refund
            with business.engine.begin() as conn:
                conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('other', 30000)")
        asked.append(int(results[0]))
        return json.dumps({"amount_cents": min(20000, 50000 - int(results[0]))})

    fake = fake_model(reviewer)
    agent = Agent(name="reviewer", instructions="Review the refund.", model=fake.model, tools=[others])
    result = dory_runner().run_sync(agent, "Refund 20000?")
    assert json.loads(result.final_output) == {"amount_cents": 10000}
    # Speculate asked twice (others 10000); V asked nothing and read 40000 in
    # others, so the second request changed; repair ran the loop again, took
    # what V had up to there and asked only that second request.
    assert asked == [10000, 40000] and len(fake.server.requests) == 3
    [wid] = events.workflows()
    assert in_order(
        events.of(wid),
        [
            "VALIDATE changed 1:others: recorded 10000, now 40000",
            "VALIDATE request changed 2:model:m1",
            "VALIDATE deviation at call 2: roll back V",
            "REPAIR claim 0:model:m1",
            "REPAIR claim 1:others",
            "REPAIR execute 2:model:m1",
            "VALIDATE commit",
            "committed in attempt",
        ],
    ), events.of(wid)


def test_the_tool_calls_of_a_turn_run_one_at_a_time_in_the_model_s_order(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    def both(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            calls = [dory.ToolCallReply("read", {"key": k}) for k in ("b", "a", "b")]
            return dory.ChatReply(tool_calls=tuple(calls))
        return " ".join(results)

    app = counters(business)
    agent = app.agent(fake_model(both).model)
    result = dory_runner().run_sync(agent, "read them")
    assert result.final_output == "5 1 5"
    [wid] = events.workflows()
    ran = [e for e in events.of(wid) if e.startswith("SPECULATE run outside V")]
    assert [e.split(" V ")[1] for e in ran] == ["1:read: 5", "2:read: 1", "3:read: 5"], ran
    assert in_order(events.of(wid), ["SPECULATE execute 4:model:m1", "committed in attempt"])


def echo(request: dory.ChatRequest) -> str:
    """A model that answers with the user messages it was sent."""
    return "heard: " + " | ".join(str(m["content"]) for m in request.messages if m.get("role") == "user")


def read_then_echo(request: dory.ChatRequest) -> Any:
    """A model that reads counter a when the user spoke last, and then
    answers as echo does."""
    if request.messages[-1].get("role") == "user":
        return dory.ChatReply(tool_calls=(dory.ToolCallReply("read", {"key": "a"}),))
    return echo(request)


def test_the_session_gets_the_run_s_items_once_after_the_commit(
    business: Business,
    dory_runner: Runners,
    events: Events,
    fake_model: Callable[..., FakeModel],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    from agents import SQLiteSession

    import dory_openai_agents._adapter as adapter

    fake = fake_model(read_then_echo)
    app = counters(business)
    agent = Agent(name="echo", instructions="Echo.", model=fake.model, tools=[app.read])
    runner = dory_runner()
    session = SQLiteSession("s1")
    items = lambda: asyncio.get_event_loop().run_until_complete(session.get_items())  # noqa: E731
    write = adapter._write

    async def stopped(*args: Any) -> None:
        raise RuntimeError("the process stopped before it wrote the session")

    monkeypatch.setattr(adapter, "_write", stopped)
    with pytest.raises(RuntimeError):
        runner.run_sync(agent, "hello", session=session)
    assert items() == [] and len(fake.server.requests) == 2
    monkeypatch.setattr(adapter, "_write", write)
    # Tried again: the session has not moved on, so the workflow ID is the
    # same, and Dory returns the committed outcome. Nothing is done again:
    # no model is asked and no tool is called.
    first = runner.run_sync(agent, "hello", session=session)
    assert first.final_output == "heard: hello" and len(fake.server.requests) == 2
    [wid] = events.workflows()
    assert wid.startswith("s1/0/")
    assert events.workflows() == [wid]  # one execution: the second run found the recorded output
    assert [i.get("role") or i.get("type") for i in items()] == [
        "user", "function_call", "function_call_output", "assistant"
    ]
    # The next turn starts from the committed items: a new workflow.
    second = runner.run_sync(agent, "again", session=session)
    assert second.final_output == "heard: hello | again"
    assert events.workflows()[1].startswith("s1/4/")
    assert len(items()) == 8

    # A session of the SDK's own, run without Dory, ends with the same items
    # and the same results (but for the IDs the model gives its responses
    # and tool calls).
    other = Agent(name="other", instructions="Echo.", model=fake.model, tools=[app.read])
    plain_session = SQLiteSession("s2")
    plain_first = Runner.run_sync(other, "hello", session=plain_session)
    plain_second = Runner.run_sync(other, "again", session=plain_session)
    plain_items = asyncio.get_event_loop().run_until_complete(plain_session.get_items())

    def said(found: list[Any]) -> list[Any]:
        return [{k: v for k, v in item.items() if k not in ("id", "call_id", "provider_data")} for item in found]

    assert said(items()) == said(plain_items)
    assert said(first.to_input_list()) == said(plain_first.to_input_list())
    assert said(second.to_input_list()) == said(plain_second.to_input_list())


def test_what_a_dory_run_refuses(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    from agents import LocalShellTool, WebSearchTool

    fake = fake_model(echo)

    def refused(agent: Agent[Any]) -> str:
        with pytest.raises(DoryError) as failed:
            dory_runner().run_sync(agent, "go")
        assert failed.value.reason is Reason.UNSUPPORTED
        return failed.value.message

    @function_tool(needs_approval=True)
    def approved() -> str:
        """Needs approval."""
        return "x"

    async def shell(request: Any) -> str:
        return "x"

    # A tool that needs approval, and a tool the SDK runs here that is not a
    # function: the SDK would run it again each time Dory runs the loop.
    assert "needs approval" in refused(Agent(name="a", model=fake.model, tools=[approved]))
    assert "LocalShellTool" in refused(Agent(name="a", model=fake.model, tools=[LocalShellTool(executor=shell)]))
    # Also on an agent the run could hand off to.
    inner = Agent(name="inner", model=fake.model, tools=[approved])
    assert "inner: approved" in refused(Agent(name="a", model=fake.model, handoffs=[inner]))
    assert len(fake.server.requests) == 0 and events.workflows() == []  # refused before anything ran

    # A tool the model's side runs is the model call's part, not refused:
    # the run starts, and the model call is a step. Here the SDK's model
    # itself says that its API has no such tools, each time Dory tries the
    # step, so the run fails with that call's error.
    with pytest.raises(ReasonCallError, match="UserError"):
        dory_runner().run_sync(Agent(name="a", model=fake.model, tools=[WebSearchTool()]), "go")
    [wid] = events.workflows()
    assert any("0:model:m1" in line and "UserError" in line for line in events.of(wid)), events.of(wid)


def test_a_model_call_is_tried_again_as_its_retry_settings_say(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """Dory retries a model call, as its retry settings say: here the call
    after the db tool, which fails once with a 429."""
    from agents import ModelRetrySettings, ModelSettings

    app = counters(business)

    def script(request: dory.ChatRequest) -> Any:
        if not tool_results(request):
            fake.server.fail_next(1, 429)  # the next request, after the db tool
        return read_then_echo(request)

    fake = fake_model(script)
    settings = ModelSettings(retry=ModelRetrySettings(max_retries=2, backoff={"initial_delay": 0.01}))
    agent = Agent(name="echo", instructions="Echo.", model=fake.model, model_settings=settings, tools=[app.read])
    assert dory_runner().run_sync(agent, "hi").final_output == "heard: hi"
    assert len(fake.server.requests) == 3  # the tool call, the 429, the answer; validate asked nothing
    [wid] = events.workflows()
    story = events.of(wid)
    assert in_order(
        story, ["SPECULATE execute 2:model:m1", "SPECULATE result 2:model:m1", "committed in attempt"]
    ), story
    assert any("LLM call: try 1 failed: RateLimitError" in line for line in events.lines), events.lines


def test_compute_retry_retries_the_model_calls_without_retry_settings(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    app = counters(business)

    def script(request: dory.ChatRequest) -> Any:
        if not tool_results(request):
            fake.server.fail_next(1, 503)  # the next request, after the db tool
        return read_then_echo(request)

    fake = fake_model(script)
    agent = Agent(name="a", instructions="Echo.", model=fake.model, tools=[app.read])
    runner = dory_runner(compute_retry={"max_attempts": 3, "interval_seconds": 0.01})  # for those without their own
    assert runner.run_sync(agent, "go").final_output == "heard: go"
    assert len(fake.server.requests) == 3


def test_a_tool_s_error_goes_to_the_model_as_the_sdk_would_send_it(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    table = business.create("orders", "id {key} PRIMARY KEY")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES ('o-1')")
    sessions = sessionmaker(business.engine)

    @function_tool
    @db_step
    def add(order_id: str) -> str:
        """Add an order."""
        with sessions.begin() as session:
            session.execute(text(f"INSERT INTO {table} VALUES (:id)"), {"id": order_id})
        return "added"

    @function_tool(failure_error_function=lambda ctx, error: f"failed: {type(error).__name__}")
    @db_step
    def add_too(order_id: str) -> str:
        """Add an order, telling the model what went wrong."""
        with sessions.begin() as session:
            session.execute(text(f"INSERT INTO {table} VALUES (:id)"), {"id": order_id})
        return "added"

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("add", {"order_id": "o-1"}),))
        if len(results) == 1:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("add_too", {"order_id": "o-1"}),))
        if len(results) == 2:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("add", {"order_id": "o-2"}),))
        return " / ".join(results)

    agent = Agent(name="a", instructions="Add.", model=fake_model(script).model, tools=[add, add_too])
    result = dory_runner().run_sync(agent, "go")
    # The duplicate keys are the steps' results: the run goes on and commits.
    # Under Dory a tool's failure_error_function gets the step's error.
    default = default_tool_error_function(None, ValueError())  # type: ignore[arg-type]
    assert result.final_output == f"{default} / failed: DataCallError / added"
    with business.engine.connect() as conn:
        assert conn.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar_one() == 2


def test_a_handoff_stays_in_the_workflow(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    def script(request: dory.ChatRequest) -> Any:
        if request.last("system").startswith("Triage"):
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("transfer_to_counter", {}),))
        return counter_script(request, skip=1)  # after the handoff's own tool result

    fake = fake_model(script)
    app = counters(business)
    counter = app.agent(fake.model)
    triage = Agent(name="triage", instructions="Triage.", model=fake.named("triage"), handoffs=[counter])
    result = dory_runner().run_sync(triage, "a")
    assert result.final_output == "a is now 2" and app.value("a") == 2
    # The result names the application's agents, not what the SDK ran in their place.
    assert result.last_agent is counter
    assert all(item.agent is triage or item.agent is counter for item in result.new_items)
    assert result.new_items[0].agent is triage and result.new_items[-1].agent is counter
    [wid] = events.workflows()
    assert in_order(
        events.of(wid),
        ["SPECULATE execute 0:model:triage", "SPECULATE execute 1:model:m1", "SPECULATE run outside V 2:read"],
    ), events.of(wid)


def test_an_agent_run_as_a_tool_is_one_compute_step(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """The policy agent, run as a tool, is one compute step as a whole.
    others reads another value in V, but what the policy agent is asked
    stays the same: V and repair take its recorded output, and its model is
    not asked again. The last model call reads the whole conversation, so
    its request changed."""
    refunds, others = refunds_so_far(business)
    asked: list[str] = []

    def script(request: dory.ChatRequest) -> Any:
        if request.last("system").startswith("Policy"):
            asked.append("policy")
            if asked.count("policy") == 1:  # meanwhile another workflow commits a refund
                with business.engine.begin() as conn:
                    conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('other', 30000)")
            return "the cap is 50000"
        results = tool_results(request)
        if not results:
            calls = (dory.ToolCallReply("others", {}), dory.ToolCallReply("policy", {"input": "the refund cap"}))
            return dory.ChatReply(tool_calls=calls)
        asked.append("answer")
        return " / ".join(results)

    fake = fake_model(script)
    policy = Agent(name="policy", instructions="Policy.", model=fake.named("policy"))
    tools = [others, policy.as_tool(tool_name="policy", tool_description="Ask about the refund policy.")]
    agent = Agent(name="main", instructions="Main.", model=fake.model, tools=tools)
    result = dory_runner().run_sync(agent, "go")
    assert result.final_output == "40000 / the cap is 50000"
    assert asked == ["policy", "answer", "answer"]
    [wid] = events.workflows()  # the policy agent's run is not a workflow of its own
    story = events.of(wid)
    assert in_order(
        story,
        [
            "SPECULATE execute 0:model:m1",
            "SPECULATE run outside V 1:others",
            "SPECULATE execute 2:policy",
            "SPECULATE execute 3:model:m1",
            "VALIDATE changed 1:others",
            "VALIDATE take recorded output 2:policy",
            "VALIDATE request changed 3:model:m1",
            "REPAIR claim 2:policy",
            "REPAIR execute 3:model:m1",
            "VALIDATE commit",
        ],
    ), story
    assert not any("model:policy" in line for line in story), story  # its model call is not a step


def test_an_agent_the_run_loop_starts_may_not_use_a_db_tool(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    """An agent run as a tool is one compute step: a db tool of its own is
    not a step there, so its session is refused, and the run fails whatever
    the SDK makes of the tool's error."""
    refunds, others = refunds_so_far(business)

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if request.last("system").startswith("Sums"):
            return results[0] if results else dory.ChatReply(tool_calls=(dory.ToolCallReply("others", {}),))
        return results[0] if results else dory.ChatReply(tool_calls=(dory.ToolCallReply("sums", {"input": "go"}),))

    fake = fake_model(script)
    sums = Agent(name="sums", instructions="Sums.", model=fake.named("sums"), tools=[others])
    agent = Agent(
        name="main",
        instructions="Main.",
        model=fake.model,
        tools=[sums.as_tool(tool_name="sums", tool_description="Sum the refunds.")],
    )
    with pytest.raises(DoryError) as failed:
        dory_runner().run_sync(agent, "go")
    assert failed.value.reason is Reason.UNSUPPORTED
    assert "a database session outside a Data call" in failed.value.message


def test_the_final_output_comes_back_as_the_agent_s_output_type(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    import pydantic

    class Decision(pydantic.BaseModel):
        amount_cents: int
        reason: str

    refunds, others = refunds_so_far(business)

    def decide(request: dory.ChatRequest) -> Any:
        if not tool_results(request):
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("others", {}),))
        return json.dumps({"amount_cents": 4000, "reason": "within the cap"})

    fake = fake_model(decide)
    agent = Agent(name="decider", instructions="Decide.", model=fake.model, tools=[others], output_type=Decision)
    runner = dory_runner()
    first = runner.run_sync(agent, "Refund o-42?", workflow_id="decision-1")
    assert first.final_output == Decision(amount_cents=4000, reason="within the cap")
    assert first.final_output_as(Decision, raise_if_incorrect_type=True).amount_cents == 4000
    # The recorded outcome comes back as the same type: the run with the same
    # ID asks no model.
    again = runner.run_sync(agent, "Refund o-42?", workflow_id="decision-1")
    assert again.final_output == first.final_output and len(fake.server.requests) == 2
    assert isinstance(again.final_output, Decision)


def test_a_cancelled_workflow_does_not_commit(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    app = counters(business)
    runner = dory_runner()

    @function_tool
    def double(value: int) -> int:
        """Twice the value; meanwhile someone cancels the workflow."""
        runner.cancel("to-cancel")
        return value * 2

    agent = Agent(
        name="counter",
        instructions="Double the counter.",
        model=fake_model(doubling_script).model,
        tools=[app.read, double, app.write],
    )
    with pytest.raises(DoryError) as failed:
        runner.run_sync(agent, "a", workflow_id="to-cancel")
    assert failed.value.reason is Reason.CANCELLED
    assert app.value("a") == 1


def test_run_on_the_caller_s_event_loop_with_async_tools(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    import asyncio

    threads: dict[str, int] = {}
    app = counters(business)

    @function_tool
    async def double(value: int) -> int:
        """Twice the value."""
        await asyncio.sleep(0)
        threads["tool"] = threading.get_ident()
        return value * 2

    agent = Agent(name="counter", instructions="Double the counter.", tools=[app.read, double, app.write])
    runner = dory_runner()

    async def main() -> Any:
        threads["loop"] = threading.get_ident()
        agent.model = fake_model(doubling_script).model  # its client lives on this loop
        return await runner.run(agent, "b")

    result = asyncio.run(main())
    assert result.final_output == "b is now 10" and app.value("b") == 10
    assert threads["tool"] == threads["loop"]  # the run loop ran on the caller's event loop


def test_a_guardrail_is_a_compute_step(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """The guardrail runs an agent with the SDK's own Runner. The guardrail
    as a whole is one compute step, so the checker is asked once, whatever
    Dory runs again: not in V, and not in the repair after others changed."""
    from agents import GuardrailFunctionOutput, input_guardrail

    refunds, others = refunds_so_far(business)
    asked: list[str] = []

    def script(request: dory.ChatRequest) -> Any:
        if request.last("system").startswith("Check"):
            asked.append("check")
            return "fine"
        results = tool_results(request)
        if not results:
            asked.append("first")
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("others", {}),))
        if asked.count("answer") == 0:  # meanwhile another workflow commits a refund
            with business.engine.begin() as conn:
                conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('other', 30000)")
        asked.append("answer")
        return results[0]

    fake = fake_model(script)
    checker = Agent(name="checker", instructions="Check the request.", model=fake.named("checker"))

    @input_guardrail
    async def check(context: Any, agent: Agent[Any], input: Any) -> GuardrailFunctionOutput:
        verdict = await Runner.run(checker, input, context=context.context)
        return GuardrailFunctionOutput(output_info=verdict.final_output, tripwire_triggered=False)

    agent = Agent(
        name="main", instructions="Sum.", model=fake.model, tools=[others], input_guardrails=[check]
    )
    result = dory_runner().run_sync(agent, "go")
    assert result.final_output == "40000"
    assert sorted(asked) == ["answer", "answer", "check", "first"]
    [checked] = result.input_guardrail_results  # the application's guardrail and what it returned
    assert checked.guardrail is check and checked.output.output_info == "fine"
    [wid] = events.workflows()
    story = events.of(wid)
    assert not any("model:checker" in line for line in story), story
    for taken in ("VALIDATE take recorded output", "REPAIR claim"):
        assert any(f"{taken} " in x and ":guardrail:check" in x for x in story), story
    assert in_order(story, ["VALIDATE changed 2:others", "REPAIR", "VALIDATE commit"]), story


def test_each_run_of_the_run_loop_gets_a_copy_of_the_context(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    refunds = business.create("refunds", "workflow_id {key} PRIMARY KEY, amount_cents INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
    sessions = sessionmaker(business.engine)
    seen: list[list[int]] = []

    @function_tool
    @db_step
    def others(wrapper: RunContextWrapper[list[int]]) -> int:
        """The refunds so far, in cents."""
        with sessions.begin() as session:
            total = int(session.execute(text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one())
        seen.append(list(wrapper.context))
        wrapper.context.append(total)
        return total

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("others", {}),))
        if len(seen) == 1:  # meanwhile another workflow commits a refund
            with business.engine.begin() as conn:
                conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('other', 30000)")
        return results[0]

    context: list[int] = []
    agent = Agent(name="a", instructions="Sum.", model=fake_model(script).model, tools=[others])
    result = dory_runner().run_sync(agent, "go", context=context)
    assert result.final_output == "40000"
    # The caller's context is untouched. Every run of the loop started from a
    # copy of it: speculate, V, and the repair, which took others from V's run.
    # A V that skips the glue code executes the tool with the copy of the run
    # before it: the first one, which found the change (10000 is speculate's),
    # and the last. The result has the copy of the run that committed.
    assert context == [] and seen == [[], [10000], [], []], seen
    assert result.context_wrapper.context is not context and result.context_wrapper.context[0] == 40000


def test_a_conflict_outside_v_is_tried_again(
    business: Business,
    dory_runner: Runners,
    events: Events,
    fake_model: Callable[..., FakeModel],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """write's private transaction meets a conflict three times: it is run
    again until it goes through, and the run of the run loop goes on."""
    from dory._binding import DatabaseBinding
    from dory._errors import RetryableDbError

    run_private = DatabaseBinding.run_private
    seen: list[int] = []

    def failing_run(self: DatabaseBinding, *args: Any) -> Any:
        seen.append(1)
        if len(seen) in (2, 3, 4):  # 1 is read's transaction, the next three are write's
            raise RetryableDbError("40001")
        return run_private(self, *args)

    monkeypatch.setattr(DatabaseBinding, "run_private", failing_run)
    fake = fake_model(counter_script)
    app = counters(business)
    result = dory_runner(outside_v_lock_backoff_seconds=0.01).run_sync(app.agent(fake.model), "a")
    assert result.final_output == "a is now 2" and app.value("a") == 2
    [wid] = events.workflows()
    story = events.of(wid)
    assert sum("40001 outside V" in e for e in story) == 3 and not any("REPAIR" in e for e in story), story
    assert len(fake.server.requests) == 3


def test_tools_of_every_shape_function_tool_makes(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """A tool under another name, an async tool that waits and is not a db
    tool, and a db tool whose function is async and runs its SQL at once."""
    app = counters(business)
    sessions, table = app.sessions, app.table

    @function_tool(name_override="read")
    @db_step
    async def look(key: str) -> int:
        """The counter's value."""
        with sessions.begin() as session:
            return int(session.execute(text(f"SELECT n FROM {table} WHERE name = :k"), {"k": key}).scalar_one())

    @function_tool(name_override="double")
    async def twice(value: int) -> int:
        """Twice the value."""
        import asyncio

        await asyncio.sleep(0)
        return value * 2

    agent = Agent(
        name="counter",
        instructions="Double the counter.",
        model=fake_model(doubling_script).model,
        tools=[look, twice, app.write],
    )
    assert dory_runner().run_sync(agent, "a").final_output == "a is now 2" and app.value("a") == 2
    [wid] = events.workflows()
    assert in_order(
        events.of(wid), ["SPECULATE run outside V 1:read", "SPECULATE execute 3:double", "committed in attempt"]
    ), events.of(wid)


def test_a_handoff_object_and_a_model_from_the_run_config(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    from agents import handoff

    def script(request: dory.ChatRequest) -> Any:
        if request.last("system").startswith("Triage"):
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("to_counter", {}),))
        return counter_script(request, skip=1)

    fake = fake_model(script)
    app = counters(business)
    counter = app.agent(None)  # no model of its own: the run_config's
    triage = Agent(
        name="triage",
        instructions="Triage.",
        handoffs=[handoff(counter, tool_name_override="to_counter")],
    )
    # The run_config is the SDK's own RunConfig.
    result = dory_runner().run_sync(triage, "a", run_config=RunConfig(model=fake.model))
    assert result.final_output == "a is now 2" and app.value("a") == 2
    assert result.last_agent is counter
    assert len(fake.server.requests) == 4


def test_a_session_is_not_written_twice_when_a_run_is_made_again(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    import asyncio

    from agents import SQLiteSession

    fake = fake_model(read_then_echo)
    app = counters(business)
    agent = Agent(name="echo", instructions="Echo.", model=fake.model, tools=[app.read])
    runner = dory_runner()
    session = SQLiteSession("s3")
    first = runner.run_sync(agent, "hello", session=session, workflow_id="turn-1")
    again = runner.run_sync(agent, "hello", session=session, workflow_id="turn-1")
    # The run made again asked no model: Dory returned the recorded outcome.
    assert again.final_output == first.final_output and len(fake.server.requests) == 2
    assert len(asyncio.get_event_loop().run_until_complete(session.get_items())) == 4
