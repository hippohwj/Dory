"""An agent of the OpenAI Agents SDK as a Dory workflow: a Runner.run whose
run_config is dory_openai_agents.RunConfig is one from its first db tool
call on, and commits once. Model calls and tool calls are its steps, the
rest of the run loop workflow code; a session gets the run's items once,
after the commit. test_run_config.py has what the RunConfig itself says,
and the cut.
"""

from __future__ import annotations

import json
import threading
from typing import Any, Callable

import pytest
from agents import Agent, RunContextWrapper, Runner, function_tool
from agents.tool import default_tool_error_function
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

import dory
from conftest import (
    Business,
    Events,
    FakeModel,
    WithDory,
    counter_script,
    counters,
    doubling_script,
    in_order,
    tool_results,
)
from dory import DoryError, Reason


def refunds_so_far(business: Business) -> tuple[str, Any]:
    """A refunds table with one earlier refund, and the application's tool
    that sums it, in a transaction of its own."""
    refunds = business.create("refunds", "workflow_id {key} PRIMARY KEY, amount_cents INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
    sessions = sessionmaker(business.engine)

    @function_tool
    def others() -> int:
        """The refunds so far, in cents."""
        with sessions.begin() as session:
            return int(session.execute(text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one())

    return refunds, others


def test_a_run_commits_once(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    fake = fake_model(counter_script)
    app = counters(business)
    agent = app.agent(fake.model)
    result = Runner.run_sync(agent, "a", run_config=with_dory(**app.kinds))
    assert result.final_output == "a is now 2"
    assert app.value("a") == 2
    assert result.last_agent is agent
    assert len(fake.server.requests) == 3
    [wid] = events.workflows()
    assert in_order(
        events.of(wid),
        [
            "a1 PREPARE execute 0:model:m1",
            "a1 PREPARE run outside V 1:read",
            "a1 PREPARE execute 2:model:m1",
            "a1 PREPARE run outside V 3:write",
            "a1 PREPARE execute 4:model:m1",
            "a1 VALIDATE take recorded output 0:model:m1",
            "a1 VALIDATE replay 1:read",
            "a1 VALIDATE replay 3:write",
            "a1 VALIDATE commit",
            "committed SUCCESS",
        ],
    ), events.of(wid)


def test_a_concurrent_write_makes_validate_miss_and_repair_run(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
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
    result = Runner.run_sync(agent, "Refund 20000?", run_config=with_dory(db_tools=[others]))
    assert json.loads(result.final_output) == {"amount_cents": 10000}
    # prepare asked twice (others 10000); validate asked nothing and missed at
    # others; repair claimed the first answer and asked the second again (40000).
    assert asked == [10000, 40000] and len(fake.server.requests) == 3
    [wid] = events.workflows()
    assert in_order(
        events.of(wid),
        [
            "a1 VALIDATE miss 1:others",
            "a1 VALIDATE skip 2:model:m1: a parent is affected",
            "a1 REPAIR claim 0:model:m1",
            "a1 REPAIR affected 2:model:m1: a parent is affected",
            "a1 REPAIR execute 2:model:m1",
            "committed SUCCESS",
        ],
    ), events.of(wid)


def test_the_tool_calls_of_a_turn_run_one_at_a_time_in_the_model_s_order(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    def both(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            calls = [dory.ToolCallReply("read", {"key": k}) for k in ("b", "a", "b")]
            return dory.ChatReply(tool_calls=tuple(calls))
        return " ".join(results)

    app = counters(business)
    agent = app.agent(fake_model(both).model)
    result = Runner.run_sync(agent, "read them", run_config=with_dory(**app.kinds))
    assert result.final_output == "5 1 5"
    [wid] = events.workflows()
    ran = [e for e in events.of(wid) if e.startswith("a1 PREPARE run outside V")]
    assert [e.split(" V ")[1] for e in ran] == ["1:read: 5", "2:read: 1", "3:read: 5"], ran
    assert in_order(events.of(wid), ["a1 PREPARE execute 4:model:m1", "committed SUCCESS"])


def echo(request: dory.ChatRequest) -> str:
    """A model that answers with the user messages it was sent."""
    return "heard: " + " | ".join(str(m["content"]) for m in request.messages if m.get("role") == "user")


def read_then_echo(request: dory.ChatRequest) -> Any:
    """A model that reads counter a when the user spoke last, and then
    answers as echo does: each turn has a db tool call, so Dory takes it."""
    if request.messages[-1].get("role") == "user":
        return dory.ChatReply(tool_calls=(dory.ToolCallReply("read", {"key": "a"}),))
    return echo(request)


def test_the_session_gets_the_run_s_items_once_after_the_commit(
    business: Business,
    with_dory: WithDory,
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
    config = with_dory(db_tools=[app.read])
    session = SQLiteSession("s1")
    items = lambda: asyncio.get_event_loop().run_until_complete(session.get_items())  # noqa: E731
    write = adapter._write

    async def stopped(*args: Any) -> None:
        raise RuntimeError("the process stopped before it wrote the session")

    monkeypatch.setattr(adapter, "_write", stopped)
    with pytest.raises(RuntimeError):
        Runner.run_sync(agent, "hello", session=session, run_config=config)
    assert items() == [] and len(fake.server.requests) == 2
    monkeypatch.setattr(adapter, "_write", write)
    # Tried again: the session has not moved on, so the workflow ID is the
    # same. The run asks the model once, comes to its db tool, and Dory
    # returns the committed outcome there: nothing is done again.
    first = Runner.run_sync(agent, "hello", session=session, run_config=config)
    assert first.final_output == "heard: hello" and len(fake.server.requests) == 3
    [wid] = events.workflows()
    assert wid.startswith("s1/0/")
    assert any(e.endswith("already: return the recorded outcome") for e in events.of(wid))
    assert [i.get("role") or i.get("type") for i in items()] == [
        "user", "function_call", "function_call_output", "assistant"
    ]
    # The next turn starts from the committed items: a new workflow.
    second = Runner.run_sync(agent, "again", session=session, run_config=config)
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
    business: Business, with_dory: WithDory, fake_model: Callable[..., FakeModel]
) -> None:
    from agents import LocalShellTool, WebSearchTool
    from agents.exceptions import UserError

    fake = fake_model(echo)

    def refused(agent: Agent[Any], **kinds: Any) -> str:
        with pytest.raises(DoryError) as failed:
            Runner.run_sync(agent, "go", run_config=with_dory(**kinds))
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
    assert len(fake.server.requests) == 0  # refused before anything ran

    # A tool the model's side runs is the model call's part, not refused:
    # here the SDK itself says that this model's API has no such tools.
    with pytest.raises(UserError, match="Hosted tools"):
        Runner.run_sync(Agent(name="a", model=fake.model, tools=[WebSearchTool()]), "go", run_config=with_dory())


def test_a_model_call_is_tried_again_as_its_retry_settings_say(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """In a Dory workflow Dory retries a model call, as its retry settings
    say: here the call after the db tool, which fails once with a 429."""
    from agents import ModelRetrySettings, ModelSettings

    app = counters(business)

    def script(request: dory.ChatRequest) -> Any:
        if not tool_results(request):
            fake.server.fail_next(1, 429)  # the next request, after the db tool
        return read_then_echo(request)

    fake = fake_model(script)
    settings = ModelSettings(retry=ModelRetrySettings(max_retries=2, backoff={"initial_delay": 0.01}))
    agent = Agent(name="echo", instructions="Echo.", model=fake.model, model_settings=settings, tools=[app.read])
    assert Runner.run_sync(agent, "hi", run_config=with_dory(db_tools=[app.read])).final_output == "heard: hi"
    assert len(fake.server.requests) == 3  # the tool call, the 429, the answer; validate asked nothing
    [wid] = events.workflows()
    story = events.of(wid)
    assert in_order(
        story, ["a1 PREPARE try 1 failed 2:model:m1: ", "a1 PREPARE result 2:model:m1", "committed SUCCESS"]
    ), story
    assert any("RateLimitError" in line for line in story), story


def test_compute_retry_retries_the_model_calls_without_retry_settings(
    business: Business, with_dory: WithDory, fake_model: Callable[..., FakeModel]
) -> None:
    app = counters(business)

    def script(request: dory.ChatRequest) -> Any:
        if not tool_results(request):
            fake.server.fail_next(1, 503)  # the next request, after the db tool
        return read_then_echo(request)

    fake = fake_model(script)
    agent = Agent(name="a", instructions="Echo.", model=fake.model, tools=[app.read])
    retries = {"compute_retry": {"max_attempts": 3, "interval_seconds": 0.01}}  # a setting of Dory's
    config = with_dory(db_tools=[app.read], dory_settings=retries)
    assert Runner.run_sync(agent, "go", run_config=config).final_output == "heard: go"
    assert len(fake.server.requests) == 3


def test_a_tool_s_error_goes_to_the_model_as_the_sdk_would_send_it(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    table = business.create("orders", "id {key} PRIMARY KEY")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES ('o-1')")
    sessions = sessionmaker(business.engine)

    @function_tool
    def add(order_id: str) -> str:
        """Add an order."""
        with sessions.begin() as session:
            session.execute(text(f"INSERT INTO {table} VALUES (:id)"), {"id": order_id})
        return "added"

    @function_tool(failure_error_function=lambda ctx, error: f"failed: {type(error).__name__}")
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
    result = Runner.run_sync(agent, "go", run_config=with_dory(db_tools=[add, add_too]))
    # The duplicate keys are the steps' results: the run goes on and commits.
    # Under Dory a tool's failure_error_function gets the step's error.
    default = default_tool_error_function(None, ValueError())  # type: ignore[arg-type]
    assert result.final_output == f"{default} / failed: StepError / added"
    with business.engine.connect() as conn:
        assert conn.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar_one() == 2


def test_a_handoff_stays_in_the_workflow(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    def script(request: dory.ChatRequest) -> Any:
        if request.last("system").startswith("Triage"):
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("transfer_to_counter", {}),))
        return counter_script(request, skip=1)  # after the handoff's own tool result

    fake = fake_model(script)
    app = counters(business)
    counter = app.agent(fake.model)
    triage = Agent(name="triage", instructions="Triage.", model=fake.named("triage"), handoffs=[counter])
    result = Runner.run_sync(triage, "a", run_config=with_dory(**app.kinds))
    assert result.final_output == "a is now 2" and app.value("a") == 2
    # The result names the application's agents, not what the SDK ran in their place.
    assert result.last_agent is counter
    assert all(item.agent is triage or item.agent is counter for item in result.new_items)
    assert result.new_items[0].agent is triage and result.new_items[-1].agent is counter
    [wid] = events.workflows()
    assert in_order(
        events.of(wid),
        ["a1 PREPARE execute 0:model:triage", "a1 PREPARE execute 1:model:m1", "a1 PREPARE run outside V 2:read"],
    ), events.of(wid)


def test_an_agent_run_as_a_tool_is_part_of_the_workflow(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """others deviates. The policy agent, run as a tool, reads only its
    tool call's arguments, which the first model call wrote: it is not
    affected, and repair claims its model call. The last model call reads
    the whole conversation, so it runs again."""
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
    # The tool that runs an agent is not named: its agent's model calls are the steps.
    result = Runner.run_sync(agent, "go", run_config=with_dory(db_tools=[others]))
    assert result.final_output == "40000 / the cap is 50000"
    assert asked == ["policy", "answer", "answer"]
    [wid] = events.workflows()  # the policy agent's run is not a workflow of its own
    story = events.of(wid)
    assert in_order(
        story,
        [
            "a1 PREPARE execute 0:model:m1",
            "a1 PREPARE run outside V 1:others",
            "a1 PREPARE execute 2:model:policy",
            "a1 PREPARE execute 3:model:m1",
            "a1 VALIDATE miss 1:others",
            "a1 VALIDATE take recorded output 2:model:policy",
            "a1 VALIDATE skip 3:model:m1: a parent is affected",
            "a1 REPAIR claim 2:model:policy: not affected",
            "a1 REPAIR affected 3:model:m1: a parent is affected",
            "a1 VALIDATE commit",
        ],
    ), story


def test_the_final_output_comes_back_as_the_agent_s_output_type(
    business: Business, with_dory: WithDory, fake_model: Callable[..., FakeModel]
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
    config = with_dory(db_tools=[others], workflow_id="decision-1")
    first = Runner.run_sync(agent, "Refund o-42?", run_config=config)
    assert first.final_output == Decision(amount_cents=4000, reason="within the cap")
    assert first.final_output_as(Decision, raise_if_incorrect_type=True).amount_cents == 4000
    # The recorded outcome comes back as the same type: the run with the same
    # ID asks the model once, and has the outcome at its db tool call.
    again = Runner.run_sync(agent, "Refund o-42?", run_config=config)
    assert again.final_output == first.final_output and len(fake.server.requests) == 3
    assert isinstance(again.final_output, Decision)


def test_a_cancelled_workflow_does_not_commit(
    business: Business, with_dory: WithDory, fake_model: Callable[..., FakeModel]
) -> None:
    app = counters(business)

    @function_tool
    def double(value: int) -> int:
        """Twice the value; meanwhile someone cancels the workflow."""
        config.cancel("to-cancel")
        return value * 2

    agent = Agent(
        name="counter",
        instructions="Double the counter.",
        model=fake_model(doubling_script).model,
        tools=[app.read, double, app.write],
    )
    config = with_dory(db_tools=[app.read, app.write], workflow_id="to-cancel")
    with pytest.raises(DoryError) as failed:
        Runner.run_sync(agent, "a", run_config=config)
    assert failed.value.reason is Reason.CANCELLED
    assert app.value("a") == 1


def test_run_on_the_caller_s_event_loop_with_async_tools(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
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
    config = with_dory(db_tools=[app.read, app.write])

    async def main() -> Any:
        threads["loop"] = threading.get_ident()
        agent.model = fake_model(doubling_script).model  # its client lives on this loop
        return await Runner.run(agent, "b", run_config=config)

    result = asyncio.run(main())
    assert result.final_output == "b is now 10" and app.value("b") == 10
    assert threads["tool"] == threads["loop"]  # the run loop ran on the caller's event loop


def test_an_agent_run_by_a_guardrail_is_part_of_the_workflow(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """The guardrail's agent runs beside the first model call (the SDK's
    default), as a parallel group: both are numbered alike in prepare and in
    the repair after others deviates."""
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
    result = Runner.run_sync(agent, "go", run_config=with_dory(db_tools=[others]))
    assert result.final_output == "40000"
    assert sorted(asked) == ["answer", "answer", "check", "first"]  # repair asked only the answer again
    [wid] = events.workflows()
    story = events.of(wid)
    first_two = sorted(e.split()[-1] for e in story if e.startswith("a1 PREPARE execute"))[:2]
    assert {s.split(":", 1)[1] for s in first_two} == {"model:checker", "model:m1"}, story
    assert in_order(story, ["a1 VALIDATE miss 2:others", "a1 REPAIR claim 0:", "a1 REPAIR claim 1:", "a1 VALIDATE commit"]), story


def test_each_run_of_the_run_loop_gets_a_copy_of_the_context(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    refunds = business.create("refunds", "workflow_id {key} PRIMARY KEY, amount_cents INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
    sessions = sessionmaker(business.engine)
    seen: list[list[int]] = []

    @function_tool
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
    config = with_dory(db_tools=[others])
    assert Runner.run_sync(agent, "go", context=context, run_config=config).final_output == "40000"
    # The caller's context is untouched; prepare and repair each started from
    # a copy of it (validate replays a tool with the context of its run).
    assert context == [] and seen[0] == [] and seen.count([]) == 2, seen


def test_a_run_that_ends_early_goes_on_in_repair(
    business: Business,
    with_dory: WithDory,
    events: Events,
    fake_model: Callable[..., FakeModel],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """write's transaction outside V meets a conflict twice: the run of the
    run loop ends there, through the SDK's tool call, and repair goes on."""
    from dory._binding import DatabaseBinding
    from dory._errors import RetryableDbError

    run_outside_v = DatabaseBinding.run_outside_v
    seen: list[int] = []

    def failing_run(self: DatabaseBinding, *args: Any) -> Any:
        seen.append(1)
        if len(seen) in (2, 3):  # 1 is read's transaction, 2 and 3 are write's
            raise RetryableDbError("40001")
        return run_outside_v(self, *args)

    monkeypatch.setattr(DatabaseBinding, "run_outside_v", failing_run)
    fake = fake_model(counter_script)
    app = counters(business)
    agent = app.agent(fake.model)
    result = Runner.run_sync(agent, "a", run_config=with_dory(**app.kinds))
    assert result.final_output == "a is now 2" and app.value("a") == 2
    [wid] = events.workflows()
    story = events.of(wid)
    assert sum("early end" in e for e in story) == 1, story
    assert in_order(story, ["a1 PREPARE early end", "a1 REPAIR claim 2:model:m1", "committed SUCCESS"]), story
    assert len(fake.server.requests) == 3  # repair asked only the last call, which prepare never reached


def test_tools_of_every_shape_function_tool_makes(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """A tool under another name, an async tool that waits and is not a db
    tool, and a db tool whose function is async and runs its SQL at once."""
    app = counters(business)
    sessions, table = app.sessions, app.table

    @function_tool(name_override="read")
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
    config = with_dory(db_tools=[look, app.write])
    assert Runner.run_sync(agent, "a", run_config=config).final_output == "a is now 2" and app.value("a") == 2
    [wid] = events.workflows()
    assert in_order(
        events.of(wid), ["a1 PREPARE run outside V 1:read", "a1 PREPARE execute 3:double", "committed SUCCESS"]
    ), events.of(wid)


def test_a_handoff_object_and_a_model_from_the_run_config(
    business: Business, with_dory: WithDory, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    from agents import handoff

    def script(request: dory.ChatRequest) -> Any:
        if request.last("system").startswith("Triage"):
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("to_counter", {}),))
        return counter_script(request, skip=1)

    fake = fake_model(script)
    app = counters(business)
    counter = app.agent(None)  # no model of its own: the run_config's, a field of the SDK's
    triage = Agent(
        name="triage",
        instructions="Triage.",
        handoffs=[handoff(counter, tool_name_override="to_counter")],
    )
    result = Runner.run_sync(triage, "a", run_config=with_dory(model=fake.model, **app.kinds))
    assert result.final_output == "a is now 2" and app.value("a") == 2
    assert result.last_agent is counter
    assert len(fake.server.requests) == 4


def test_what_a_run_inside_the_run_may_not_do(
    business: Business, with_dory: WithDory, fake_model: Callable[..., FakeModel]
) -> None:
    from agents import GuardrailFunctionOutput, SQLiteSession, input_guardrail

    fake = fake_model(echo)
    checker = Agent(name="checker", instructions="Check.", model=fake.model)

    def refused(check: Any) -> str:
        agent = Agent(name="a", instructions="Echo.", model=fake.model, input_guardrails=[check])
        with pytest.raises(DoryError) as failed:
            Runner.run_sync(agent, "go", run_config=with_dory())
        assert failed.value.reason is Reason.UNSUPPORTED
        return failed.value.message

    @input_guardrail
    async def with_session(context: Any, agent: Agent[Any], input: Any) -> GuardrailFunctionOutput:
        await Runner.run(checker, input, session=SQLiteSession("inner"))
        return GuardrailFunctionOutput(output_info=None, tripwire_triggered=False)

    @input_guardrail
    async def streamed(context: Any, agent: Agent[Any], input: Any) -> GuardrailFunctionOutput:
        Runner.run_streamed(checker, input)
        return GuardrailFunctionOutput(output_info=None, tripwire_triggered=False)

    @input_guardrail
    async def on_the_server(context: Any, agent: Agent[Any], input: Any) -> GuardrailFunctionOutput:
        await Runner.run(checker, input, previous_response_id="resp_1")
        return GuardrailFunctionOutput(output_info=None, tripwire_triggered=False)

    assert "a session of a run inside the run" in refused(with_session)
    assert "a streamed run" in refused(streamed)
    assert "a conversation kept on the server" in refused(on_the_server)


def test_a_session_is_not_written_twice_when_a_run_is_made_again(
    business: Business, with_dory: WithDory, fake_model: Callable[..., FakeModel]
) -> None:
    import asyncio

    from agents import SQLiteSession

    fake = fake_model(read_then_echo)
    app = counters(business)
    agent = Agent(name="echo", instructions="Echo.", model=fake.model, tools=[app.read])
    config = with_dory(db_tools=[app.read], workflow_id="turn-1")
    session = SQLiteSession("s3")
    first = Runner.run_sync(agent, "hello", session=session, run_config=config)
    again = Runner.run_sync(agent, "hello", session=session, run_config=config)
    # The run made again asked the model once, before its db tool call.
    assert again.final_output == first.final_output and len(fake.server.requests) == 3
    assert len(asyncio.get_event_loop().run_until_complete(session.get_items())) == 4
