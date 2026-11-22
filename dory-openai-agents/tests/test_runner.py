"""An agent of the OpenAI Agents SDK as a Dory workflow: each run of
DoryRunner commits once. Model calls, db tools and compute tools are its
steps, the rest of the run loop workflow code; a session gets the run's
items once, after the commit.
"""

from __future__ import annotations

import json
import threading
from typing import Any, Callable

import pytest
from agents import Agent, RunContextWrapper
from agents.tool import default_tool_error_function
from sqlalchemy import text

import dory
from conftest import Business, Events, FakeModel, in_order, tool_results
from dory import DoryError, DoryRuntime, Reason
from dory_openai_agents import DoryRunner, compute_tool, db_tool, sql_session


def counter_agent(business: Business, model: Any, threads: list[int]) -> Agent[Any]:
    """read (db), double (compute) and write (db), on a counters table."""
    table = business.create("counters", "name {key} PRIMARY KEY, n INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES ('a', 1), ('b', 5)")

    @db_tool
    def read(key: str) -> int:
        """The counter's value."""
        value = sql_session().execute(text(f"SELECT n FROM {table} WHERE name = :k"), {"k": key})
        return int(value.scalar_one())

    @compute_tool
    def double(value: int) -> int:
        """Twice the value."""
        threads.append(threading.get_ident())
        return value * 2

    @db_tool
    def write(key: str, value: int) -> str:
        """Set the counter."""
        sql_session().execute(text(f"UPDATE {table} SET n = :v WHERE name = :k"), {"v": value, "k": key})
        return "ok"

    return Agent(name="counter", instructions="Double the counter.", model=model, tools=[read, double, write])


def counter_script(request: dory.ChatRequest, skip: int = 0) -> Any:
    """The model of the counter agent: read, double, write, then answer.
    skip leaves out the first tool results (a handoff's)."""
    key = request.last("user")
    results = tool_results(request)[skip:]
    if len(results) == 0:
        return dory.ChatReply(tool_calls=(dory.ToolCallReply("read", {"key": key}),))
    if len(results) == 1:
        return dory.ChatReply(tool_calls=(dory.ToolCallReply("double", {"value": int(results[0])}),))
    if len(results) == 2:
        return dory.ChatReply(tool_calls=(dory.ToolCallReply("write", {"key": key, "value": int(results[1])}),))
    return f"{key} is now {results[1]}"


def value(business: Business, key: str) -> int:
    with business.engine.connect() as conn:
        return int(
            conn.exec_driver_sql(f"SELECT n FROM {business.prefix}counters WHERE name = '{key}'").scalar_one()
        )


def test_a_run_commits_once(
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    fake = fake_model(counter_script)
    threads: list[int] = []
    agent = counter_agent(business, fake.model, threads)
    result = DoryRunner(runtime).run_sync(agent, "a")
    assert result.final_output == "a is now 2"
    assert value(business, "a") == 2
    assert result.last_agent is agent
    assert len(fake.server.requests) == 4
    [wid] = events.workflows()
    assert in_order(
        events.of(wid),
        [
            "a1 PREPARE execute 0:model:m1",
            "a1 PREPARE run outside V 1:read",
            "a1 PREPARE execute 2:model:m1",
            "a1 PREPARE execute 3:double",
            "a1 PREPARE execute 4:model:m1",
            "a1 PREPARE run outside V 5:write",
            "a1 PREPARE execute 6:model:m1",
            "a1 VALIDATE take recorded output 0:model:m1",
            "a1 VALIDATE replay 1:read",
            "a1 VALIDATE replay 5:write",
            "a1 VALIDATE commit",
            "committed SUCCESS",
        ],
    ), events.of(wid)


def test_a_concurrent_write_makes_validate_miss_and_repair_run(
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    refunds = business.create("refunds", "workflow_id {key} PRIMARY KEY, amount_cents INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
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

    @db_tool
    def others() -> int:
        """The refunds so far, in cents."""
        return int(sql_session().execute(text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one())

    fake = fake_model(reviewer)
    agent = Agent(name="reviewer", instructions="Review the refund.", model=fake.model, tools=[others])
    result = DoryRunner(runtime).run_sync(agent, "Refund 20000?")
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
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    def both(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            calls = [dory.ToolCallReply("read", {"key": k}) for k in ("b", "a", "b")]
            return dory.ChatReply(tool_calls=tuple(calls))
        return " ".join(results)

    fake = fake_model(both)
    agent = counter_agent(business, fake.model, [])
    result = DoryRunner(runtime).run_sync(agent, "read them")
    assert result.final_output == "5 1 5"
    [wid] = events.workflows()
    ran = [e for e in events.of(wid) if e.startswith("a1 PREPARE run outside V")]
    assert [e.split(" V ")[1] for e in ran] == ["1:read: 5", "2:read: 1", "3:read: 5"], ran
    assert in_order(events.of(wid), ["a1 PREPARE execute 4:model:m1", "committed SUCCESS"])


def echo(request: dory.ChatRequest) -> str:
    """A model that answers with the user messages it was sent."""
    return "heard: " + " | ".join(str(m["content"]) for m in request.messages if m.get("role") == "user")


def test_the_session_gets_the_run_s_items_once_after_the_commit(
    business: Business,
    runtime: DoryRuntime,
    events: Events,
    fake_model: Callable[..., FakeModel],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    from agents import SQLiteSession

    import dory_openai_agents._adapter as adapter

    fake = fake_model(echo)
    agent = Agent(name="echo", instructions="Echo.", model=fake.model)
    session = SQLiteSession("s1")
    runner = DoryRunner(runtime)
    items = lambda: asyncio.get_event_loop().run_until_complete(session.get_items())  # noqa: E731
    write = adapter._write

    async def stopped(*args: Any) -> None:
        raise RuntimeError("the process stopped before it wrote the session")

    monkeypatch.setattr(adapter, "_write", stopped)
    with pytest.raises(RuntimeError):
        runner.run_sync(agent, "hello", session=session)
    assert items() == []
    monkeypatch.setattr(adapter, "_write", write)
    # Tried again: the session has not moved on, so the workflow ID is the
    # same, and Dory returns the committed outcome without running anything.
    first = runner.run_sync(agent, "hello", session=session)
    assert first.final_output == "heard: hello" and len(fake.server.requests) == 1
    [wid] = events.workflows()
    assert wid.startswith("s1/0/")
    assert any(e.endswith("already: return the recorded outcome") for e in events.of(wid))
    assert [i.get("role") for i in items()] == ["user", "assistant"]
    # The next turn starts from the committed items: a new workflow.
    second = runner.run_sync(agent, "again", session=session)
    assert second.final_output == "heard: hello | again"
    assert events.workflows()[1].startswith("s1/2/")
    assert len(items()) == 4
    assert second.to_input_list()[0] == {"content": "again", "role": "user"}


def test_what_a_dory_run_refuses(
    business: Business, runtime: DoryRuntime, fake_model: Callable[..., FakeModel]
) -> None:
    from agents import WebSearchTool, function_tool

    fake = fake_model(echo)
    runner = DoryRunner(runtime)

    def refused(agent: Agent[Any]) -> str:
        with pytest.raises(DoryError) as failed:
            runner.run_sync(agent, "go")
        assert failed.value.reason is Reason.UNSUPPORTED
        return failed.value.message

    @function_tool
    def plain_tool() -> str:
        """Not marked."""
        return "x"

    @db_tool(needs_approval=True)
    def approved() -> str:
        """Needs approval."""
        return "x"

    assert "not made with db_tool or compute_tool" in refused(
        Agent(name="a", model=fake.model, tools=[plain_tool])
    )
    assert "WebSearchTool" in refused(Agent(name="a", model=fake.model, tools=[WebSearchTool()]))
    assert "needs approval" in refused(Agent(name="a", model=fake.model, tools=[approved]))
    # Also on an agent the run could hand off to.
    inner = Agent(name="inner", model=fake.model, tools=[plain_tool])
    assert "inner: plain_tool" in refused(Agent(name="a", model=fake.model, handoffs=[inner]))
    assert len(fake.server.requests) == 0  # refused before anything ran

    with pytest.raises(DoryError, match="a db tool is a sync function"):

        @db_tool
        async def later() -> str:
            return "x"

    with pytest.raises(DoryError, match="outside a db tool"):
        sql_session()

    # sql_session() in a compute tool fails the run, though the SDK would
    # hand the tool's error to the model.
    @compute_tool
    def sneaky() -> str:
        """Uses the database."""
        sql_session()
        return "x"

    def call_sneaky(request: dory.ChatRequest) -> Any:
        return "done" if tool_results(request) else dory.ChatReply(tool_calls=(dory.ToolCallReply("sneaky", {}),))

    with pytest.raises(DoryError) as failed:
        runner.run_sync(Agent(name="a", model=fake_model(call_sneaky).model, tools=[sneaky]), "go")
    assert failed.value.reason is Reason.UNSUPPORTED and "outside a db tool" in failed.value.message


def test_a_model_call_is_tried_again_as_its_retry_settings_say(
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    from agents import ModelRetrySettings, ModelSettings

    fake = fake_model(echo)
    fake.server.fail_next(1, 429)
    settings = ModelSettings(retry=ModelRetrySettings(max_retries=2, backoff={"initial_delay": 0.01}))
    agent = Agent(name="echo", instructions="Echo.", model=fake.model, model_settings=settings)
    assert DoryRunner(runtime).run_sync(agent, "hi").final_output == "heard: hi"
    assert len(fake.server.requests) == 2  # the 429, then the answer; validate asked nothing
    [wid] = events.workflows()
    story = events.of(wid)
    assert in_order(
        story, ["a1 PREPARE try 1 failed 0:model:m1: ", "a1 PREPARE result 0:model:m1", "committed SUCCESS"]
    ), story
    assert any("RateLimitError" in line for line in story), story


def test_compute_retry_retries_the_steps_without_retry_settings(
    business: Business, fake_model: Callable[..., FakeModel]
) -> None:
    runtime = DoryRuntime(
        {
            "database_url": business.url,
            "tenant_id": "retry",
            "compute_retry": {"max_attempts": 3, "interval_seconds": 0.01},
        }
    )
    runtime.migrate()
    tries: list[int] = []

    @compute_tool
    def flaky() -> str:
        """Fails once."""
        tries.append(1)
        if len(tries) == 1:
            raise TimeoutError("the service did not answer")
        return "ok"

    def call_flaky(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        return results[0] if results else dory.ChatReply(tool_calls=(dory.ToolCallReply("flaky", {}),))

    fake = fake_model(call_flaky)
    fake.server.fail_next(1, 503)
    try:
        agent = Agent(name="a", instructions="Call flaky.", model=fake.model, tools=[flaky])
        assert DoryRunner(runtime).run_sync(agent, "go").final_output == "ok"
    finally:
        runtime.destroy()
    assert len(tries) == 2 and len(fake.server.requests) == 3


def test_a_tool_s_error_goes_to_the_model_as_the_sdk_would_send_it(
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    table = business.create("orders", "id {key} PRIMARY KEY")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES ('o-1')")

    @db_tool
    def add(order_id: str) -> str:
        """Add an order."""
        sql_session().execute(text(f"INSERT INTO {table} VALUES (:id)"), {"id": order_id})
        return "added"

    @db_tool(failure_error_function=lambda ctx, error: f"failed: {type(error).__name__}")
    def add_too(order_id: str) -> str:
        """Add an order, telling the model what went wrong."""
        sql_session().execute(text(f"INSERT INTO {table} VALUES (:id)"), {"id": order_id})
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
    result = DoryRunner(runtime).run_sync(agent, "go")
    # The duplicate keys are the steps' results: the run goes on and commits.
    default = default_tool_error_function(None, ValueError())  # type: ignore[arg-type]
    assert result.final_output == f"{default} / failed: StepError / added"
    with business.engine.connect() as conn:
        assert conn.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar_one() == 2


def test_a_handoff_stays_in_the_workflow(
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    def script(request: dory.ChatRequest) -> Any:
        if request.last("system").startswith("Triage"):
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("transfer_to_counter", {}),))
        return counter_script(request, skip=1)  # after the handoff's own tool result

    fake = fake_model(script)
    counter = counter_agent(business, fake.model, [])
    triage = Agent(name="triage", instructions="Triage.", model=fake.named("triage"), handoffs=[counter])
    result = DoryRunner(runtime).run_sync(triage, "a")
    assert result.final_output == "a is now 2" and value(business, "a") == 2
    assert result.last_agent is counter and result.last_agent_name == "counter"
    [wid] = events.workflows()
    assert in_order(
        events.of(wid),
        ["a1 PREPARE execute 0:model:triage", "a1 PREPARE execute 1:model:m1", "a1 PREPARE run outside V 2:read"],
    ), events.of(wid)


def test_an_agent_run_as_a_tool_is_part_of_the_workflow(
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """others deviates. The policy agent, run as a tool, reads only its
    tool call's arguments, which the first model call wrote: it is not
    affected, and repair claims its model call. The last model call reads
    the whole conversation, so it runs again."""
    refunds = business.create("refunds", "workflow_id {key} PRIMARY KEY, amount_cents INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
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

    @db_tool
    def others() -> int:
        """The refunds so far, in cents."""
        return int(sql_session().execute(text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one())

    fake = fake_model(script)
    policy = Agent(name="policy", instructions="Policy.", model=fake.named("policy"))
    tools = [others, policy.as_tool(tool_name="policy", tool_description="Ask about the refund policy.")]
    agent = Agent(name="main", instructions="Main.", model=fake.model, tools=tools)
    result = DoryRunner(runtime).run_sync(agent, "go")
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
    business: Business, runtime: DoryRuntime, fake_model: Callable[..., FakeModel]
) -> None:
    import pydantic

    class Decision(pydantic.BaseModel):
        amount_cents: int
        reason: str

    fake = fake_model(lambda request: json.dumps({"amount_cents": 4000, "reason": "within the cap"}))
    agent = Agent(name="decider", instructions="Decide.", model=fake.model, output_type=Decision)
    runner = DoryRunner(runtime)
    first = runner.run_sync(agent, "Refund o-42?", workflow_id="decision-1")
    assert first.final_output == Decision(amount_cents=4000, reason="within the cap")
    # The recorded outcome comes back as the same type.
    again = runner.run_sync(agent, "Refund o-42?", workflow_id="decision-1")
    assert again.final_output == first.final_output and len(fake.server.requests) == 1


def test_an_explicit_workflow_id(
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    fake = fake_model(counter_script)
    agent = counter_agent(business, fake.model, [])
    runner = DoryRunner(runtime, name="double")
    first = runner.run_sync(agent, "a", workflow_id="double-0001")
    again = runner.run_sync(agent, "a", workflow_id="double-0001")
    assert again == first and first.workflow_id == "double-0001"
    assert len(fake.server.requests) == 4 and value(business, "a") == 2
    with pytest.raises(DoryError) as failed:
        runner.run_sync(agent, "b", workflow_id="double-0001")
    assert failed.value.reason is Reason.INPUT_MISMATCH
    assert events.workflows() == ["double-0001"]


def test_a_cancelled_workflow_does_not_commit(
    business: Business, runtime: DoryRuntime, fake_model: Callable[..., FakeModel]
) -> None:
    import dory_openai_agents

    runner = DoryRunner(runtime)
    agent = counter_agent(business, None, [])

    @compute_tool
    def double(value: int) -> int:
        """Twice the value; meanwhile someone cancels the workflow."""
        runner.cancel(dory_openai_agents.workflow_id())
        return value * 2

    agent.tools[1] = double
    agent.model = fake_model(counter_script).model
    with pytest.raises(DoryError) as failed:
        runner.run_sync(agent, "a")
    assert failed.value.reason is Reason.CANCELLED
    assert value(business, "a") == 1


def test_run_on_the_caller_s_event_loop_with_async_tools(
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    import asyncio

    threads: dict[str, int] = {}
    agent = counter_agent(business, None, [])

    @compute_tool
    async def double(value: int) -> int:
        """Twice the value."""
        await asyncio.sleep(0)
        threads["tool"] = threading.get_ident()
        return value * 2

    agent.tools[1] = double

    async def main() -> Any:
        threads["loop"] = threading.get_ident()
        agent.model = fake_model(counter_script).model  # its client lives on this loop
        return await DoryRunner(runtime).run(agent, "b")

    result = asyncio.run(main())
    assert result.final_output == "b is now 10" and value(business, "b") == 10
    assert threads["tool"] == threads["loop"]  # the run loop ran on the caller's event loop


def test_an_agent_run_by_a_guardrail_is_part_of_the_workflow(
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """The guardrail's agent runs beside the first model call (the SDK's
    default), as a parallel group: both are numbered alike in prepare and in
    the repair after others deviates."""
    from agents import GuardrailFunctionOutput, Runner, input_guardrail

    refunds = business.create("refunds", "workflow_id {key} PRIMARY KEY, amount_cents INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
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

    @db_tool
    def others() -> int:
        """The refunds so far, in cents."""
        return int(sql_session().execute(text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one())

    fake = fake_model(script)
    checker = Agent(name="checker", instructions="Check the request.", model=fake.named("checker"))

    @input_guardrail
    async def check(context: Any, agent: Agent[Any], input: Any) -> GuardrailFunctionOutput:
        verdict = await Runner.run(checker, input, context=context.context)
        return GuardrailFunctionOutput(output_info=verdict.final_output, tripwire_triggered=False)

    agent = Agent(
        name="main", instructions="Sum.", model=fake.model, tools=[others], input_guardrails=[check]
    )
    result = DoryRunner(runtime).run_sync(agent, "go")
    assert result.final_output == "40000"
    assert sorted(asked) == ["answer", "answer", "check", "first"]  # repair asked only the answer again
    [wid] = events.workflows()
    story = events.of(wid)
    first_two = sorted(e.split()[-1] for e in story if e.startswith("a1 PREPARE execute"))[:2]
    assert {s.split(":", 1)[1] for s in first_two} == {"model:checker", "model:m1"}, story
    assert in_order(story, ["a1 VALIDATE miss 2:others", "a1 REPAIR claim 0:", "a1 REPAIR claim 1:", "a1 VALIDATE commit"]), story


def test_each_run_of_the_run_loop_gets_a_copy_of_the_context(
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    refunds = business.create("refunds", "workflow_id {key} PRIMARY KEY, amount_cents INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
    seen: list[list[int]] = []

    @db_tool
    def others(wrapper: RunContextWrapper[list[int]]) -> int:
        """The refunds so far, in cents."""
        total = int(sql_session().execute(text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one())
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
    assert DoryRunner(runtime).run_sync(agent, "go", context=context).final_output == "40000"
    # The caller's context is untouched; prepare and repair each started from
    # a copy of it (validate replays a tool with the context of its run).
    assert context == [] and seen[0] == [] and seen.count([]) == 2, seen


def test_outside_a_dory_run_the_sdk_runs_as_before(
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    from agents import Runner

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        return results[0] if results else dory.ChatReply(tool_calls=(dory.ToolCallReply("double", {"value": 4}),))

    @compute_tool
    def double(value: int) -> int:
        """Twice the value."""
        return value * 2

    agent = Agent(name="a", instructions="Double.", model=fake_model(script).model, tools=[double])
    DoryRunner(runtime)  # this package is in use: its runner is the SDK's default one
    assert Runner.run_sync(agent, "go").final_output == "8"
    assert events.workflows() == []


def test_a_run_that_ends_early_goes_on_in_repair(
    business: Business,
    runtime: DoryRuntime,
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
    agent = counter_agent(business, fake.model, [])
    result = DoryRunner(runtime).run_sync(agent, "a")
    assert result.final_output == "a is now 2" and value(business, "a") == 2
    [wid] = events.workflows()
    story = events.of(wid)
    assert sum("early end" in e for e in story) == 1, story
    assert in_order(story, ["a1 PREPARE early end", "a1 REPAIR claim 4:model:m1", "committed SUCCESS"]), story
    assert len(fake.server.requests) == 4  # repair asked only the last call, which prepare never reached


def test_marking_a_function_tool_that_exists(
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    from agents import function_tool

    table = business.create("counters", "name {key} PRIMARY KEY, n INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES ('a', 1)")

    @function_tool
    def read(key: str) -> int:
        """The counter's value."""
        value = sql_session().execute(text(f"SELECT n FROM {table} WHERE name = :k"), {"k": key})
        return int(value.scalar_one())

    @function_tool(name_override="double")
    async def twice(value: int) -> int:
        """Twice the value."""
        return value * 2

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("read", {"key": "a"}),))
        if len(results) == 1:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("double", {"value": int(results[0])}),))
        return results[1]

    tools = [db_tool(read), compute_tool(twice, version="v2")]
    assert not hasattr(read, "_dory")  # the caller's tools stay as they are
    agent = Agent(name="a", instructions="Double.", model=fake_model(script).model, tools=tools)
    assert DoryRunner(runtime).run_sync(agent, "go").final_output == "2"
    [wid] = events.workflows()
    assert in_order(
        events.of(wid), ["a1 PREPARE run outside V 1:read", "a1 PREPARE execute 3:double", "committed SUCCESS"]
    ), events.of(wid)
    # A tool that runs an agent is not marked: its agent's steps are the steps.
    with pytest.raises(DoryError, match="an agent tool is not marked"):
        compute_tool(agent.as_tool(tool_name="sub", tool_description="A sub-agent."))


def test_a_handoff_object_and_a_model_from_the_run_config(
    business: Business, runtime: DoryRuntime, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    from agents import RunConfig, handoff

    def script(request: dory.ChatRequest) -> Any:
        if request.last("system").startswith("Triage"):
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("to_counter", {}),))
        return counter_script(request, skip=1)

    fake = fake_model(script)
    counter = counter_agent(business, None, [])  # no model of its own: the run_config's
    triage = Agent(
        name="triage",
        instructions="Triage.",
        handoffs=[handoff(counter, tool_name_override="to_counter")],
    )
    result = DoryRunner(runtime).run_sync(triage, "a", run_config=RunConfig(model=fake.model))
    assert result.final_output == "a is now 2" and value(business, "a") == 2
    assert result.last_agent is counter
    assert len(fake.server.requests) == 5


def test_what_a_run_inside_the_run_may_not_do(
    business: Business, runtime: DoryRuntime, fake_model: Callable[..., FakeModel]
) -> None:
    from agents import GuardrailFunctionOutput, Runner, SQLiteSession, input_guardrail

    fake = fake_model(echo)
    checker = Agent(name="checker", instructions="Check.", model=fake.model)
    runner = DoryRunner(runtime)

    def refused(check: Any) -> str:
        agent = Agent(name="a", instructions="Echo.", model=fake.model, input_guardrails=[check])
        with pytest.raises(DoryError) as failed:
            runner.run_sync(agent, "go")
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


def test_a_session_is_not_written_twice_under_an_explicit_workflow_id(
    business: Business, runtime: DoryRuntime, fake_model: Callable[..., FakeModel]
) -> None:
    import asyncio

    from agents import SQLiteSession

    fake = fake_model(echo)
    agent = Agent(name="echo", instructions="Echo.", model=fake.model)
    session = SQLiteSession("s2")
    runner = DoryRunner(runtime)
    first = runner.run_sync(agent, "hello", session=session, workflow_id="turn-1")
    again = runner.run_sync(agent, "hello", session=session, workflow_id="turn-1")
    assert again == first and len(fake.server.requests) == 1
    assert len(asyncio.get_event_loop().run_until_complete(session.get_items())) == 2
