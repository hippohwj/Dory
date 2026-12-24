"""The run of the SDK's run loop in V, the transaction that commits: what it
calls and does not call, guardrails of every kind, the tools of an MCP server,
and what the application's workflow code may not do there."""

from __future__ import annotations

import asyncio
from typing import Any, Callable

import mcp.types
import pytest
from agents import (
    Agent,
    GuardrailFunctionOutput,
    InputGuardrailTripwireTriggered,
    RunConfig,
    RunContextWrapper,
    ToolGuardrailFunctionOutput,
    function_tool,
    input_guardrail,
    output_guardrail,
    set_tracing_disabled,
    tool_input_guardrail,
    tool_output_guardrail,
)
from agents.mcp import MCPServer
from agents.tracing import TracingProcessor, set_trace_processors
from sqlalchemy import text

import dory
from conftest import Business, Events, FakeModel, Runners, counter_script, counters, tool_results
from dory import DoryError, Reason
from dory import _runtime as core


class Words(MCPServer):
    """An MCP server with one tool, in this process. It notes each request,
    and whether V was open then."""

    def __init__(self) -> None:
        super().__init__()
        self.listed: list[bool] = []
        self.asked: list[bool] = []

    @property
    def name(self) -> str:
        return "words"

    async def connect(self) -> None:
        pass

    async def cleanup(self) -> None:
        pass

    async def list_tools(self, run_context: Any = None, agent: Any = None) -> list[Any]:
        self.listed.append(core.validating())
        schema = {"type": "object", "properties": {"word": {"type": "string"}}, "required": ["word"]}
        return [mcp.types.Tool(name="lookup", description="Look a word up.", inputSchema=schema)]

    async def call_tool(self, tool_name: str, arguments: Any, meta: Any = None) -> Any:
        self.asked.append(core.validating())
        return mcp.types.CallToolResult(content=[mcp.types.TextContent(type="text", text="found")])

    async def list_prompts(self) -> Any:
        raise NotImplementedError

    async def get_prompt(self, name: str, arguments: Any = None) -> Any:
        raise NotImplementedError


def test_nothing_outside_the_database_is_called_while_v_is_open(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """A run with a guardrail of every kind, an MCP server, a tool that is
    not a db tool and a concurrent write, so the loop runs in V twice: every
    call that leaves the process or is the application's own service was
    made outside V, and each once for what it was asked."""
    app = counters(business)
    server = Words()
    checks: list[tuple[str, bool]] = []
    raced: list[int] = []

    def fine(name: str) -> GuardrailFunctionOutput:
        checks.append((name, core.validating()))
        return GuardrailFunctionOutput(output_info={"by": name}, tripwire_triggered=False)

    @input_guardrail
    async def agent_input(context: Any, agent: Agent[Any], input: Any) -> GuardrailFunctionOutput:
        await asyncio.sleep(0.005)
        return fine("agent_input")

    @input_guardrail(run_in_parallel=False)
    def config_input(context: Any, agent: Agent[Any], input: Any) -> GuardrailFunctionOutput:
        return fine("config_input")

    @output_guardrail
    async def agent_output(context: Any, agent: Agent[Any], output: Any) -> GuardrailFunctionOutput:
        return fine("agent_output")

    @output_guardrail
    def config_output(context: Any, agent: Agent[Any], output: Any) -> GuardrailFunctionOutput:
        return fine("config_output")

    @tool_input_guardrail
    def tool_input(data: Any) -> ToolGuardrailFunctionOutput:
        checks.append(("tool_input", core.validating()))
        return ToolGuardrailFunctionOutput.allow()

    @tool_output_guardrail
    async def tool_output(data: Any) -> ToolGuardrailFunctionOutput:
        checks.append(("tool_output", core.validating()))
        return ToolGuardrailFunctionOutput.allow(output_info=data.output)

    noted: list[bool] = []

    @function_tool(tool_input_guardrails=[tool_input], tool_output_guardrails=[tool_output])
    def note(what: str) -> str:
        """Note something."""
        noted.append(core.validating())
        return "noted"

    def script(request: dory.ChatRequest) -> Any:
        assert not business_in_v(events), "the model was asked while V was open"
        results = tool_results(request)
        if not results:
            calls = (
                dory.ToolCallReply("lookup", {"word": "refund"}),
                dory.ToolCallReply("note", {"what": "start"}),
                dory.ToolCallReply("read", {"key": "a"}),
            )
            return dory.ChatReply(tool_calls=calls)
        if not raced:  # meanwhile another workflow sets the counter
            raced.append(1)
            with business.engine.begin() as conn:
                conn.exec_driver_sql(f"UPDATE {app.table} SET n = 7 WHERE name = 'a'")
        return f"a is {results[2]}"

    fake = fake_model(script)
    agent = Agent(
        name="a", instructions="Go.", model=fake.model, tools=[app.read, note], mcp_servers=[server],
        input_guardrails=[agent_input], output_guardrails=[agent_output],
    )
    config = RunConfig(input_guardrails=[config_input], output_guardrails=[config_output])
    result = dory_runner().run_sync(agent, "go", run_config=config)
    assert result.final_output == "a is 7" and len(fake.server.requests) == 3
    [wid] = events.workflows()
    story = events.of(wid)
    assert sum("VALIDATE begin V" in x for x in story) == 2, story
    assert server.listed == [False] and server.asked == [False] and noted == [False]
    # An output guardrail saw two outputs ("a is 1", "a is 7"), the others one thing each.
    assert sorted(checks) == [
        ("agent_input", False), ("agent_output", False), ("agent_output", False), ("config_input", False),
        ("config_output", False), ("config_output", False), ("tool_input", False), ("tool_output", False),
    ]
    # The result has the application's guardrails with what they returned.
    assert {r.guardrail.get_name() for r in result.input_guardrail_results} == {"agent_input", "config_input"}
    assert {id(r.guardrail) for r in result.output_guardrail_results} == {id(agent_output), id(config_output)}
    [checked] = result.tool_output_guardrail_results
    assert checked.guardrail is tool_output and checked.output.output_info == "noted"


def business_in_v(events: Events) -> bool:
    """Whether the last thing Dory said of V is that it began."""
    said = [x for x in events.lines if "VALIDATE begin V" in x or "roll back V" in x or "VALIDATE commit" in x]
    return bool(said) and "VALIDATE begin V" in said[-1]


def test_a_tripwire_or_a_broken_guardrail_ends_the_run(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    """The SDK gets the application's guardrail output, or the error the
    guardrail raised, and ends the run with its own exception. The caller
    gets it as Dory gives any error of the workflow: a WORKFLOW_ERROR, or,
    for a declared business error, the committed outcome. The guardrail runs
    before the model here, so no model is asked, and nothing is written."""
    fake = fake_model(counter_script)
    app = counters(business)
    broken: list[int] = []
    checked: list[int] = []

    @input_guardrail(run_in_parallel=False)
    def refuse(context: Any, agent: Agent[Any], input: Any) -> GuardrailFunctionOutput:
        checked.append(1)
        if broken:
            raise LookupError("no rules")
        return GuardrailFunctionOutput(output_info="no", tripwire_triggered=True)

    agent = app.agent(fake.model)
    agent.input_guardrails = [refuse]
    declared = dory_runner(business_errors=(InputGuardrailTripwireTriggered, LookupError))
    for runner, reason in ((dory_runner(), Reason.WORKFLOW_ERROR), (declared, Reason.BUSINESS_ERROR)):
        for name in ("InputGuardrailTripwireTriggered", "LookupError"):
            broken[:] = [1] if name == "LookupError" else []
            checked.clear()
            with pytest.raises(DoryError) as failed:
                runner.run_sync(agent, "a")
            assert failed.value.reason is reason and name in f"{failed.value} {failed.value.detail}"
            assert checked == [1]  # once: V took its answer from the memo
    assert fake.server.requests == [] and app.value("a") == 1


def test_the_run_in_v_is_not_traced(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    started: list[bool] = []

    class Notes(TracingProcessor):
        def on_trace_start(self, trace: Any) -> None:
            started.append(core.validating())

        def on_trace_end(self, trace: Any) -> None:
            started.append(core.validating())

        def on_span_start(self, span: Any) -> None:
            started.append(core.validating())

        def on_span_end(self, span: Any) -> None:
            started.append(core.validating())

        def shutdown(self) -> None:
            pass

        def force_flush(self) -> None:
            pass

    app = counters(business)
    agent = app.agent(fake_model(counter_script).model)
    set_trace_processors([Notes()])
    set_tracing_disabled(False)
    try:
        assert dory_runner().run_sync(agent, "a").final_output == "a is now 2"
    finally:
        set_tracing_disabled(True)
        set_trace_processors([])
    assert started and not any(started)


def test_a_context_that_a_compute_tool_writes_is_found_out(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """What a tool leaves in the context is not part of its recorded result:
    in V the tool is not run, so instructions made from the context differ.
    The run fails at once and commits nothing; the DEBUG events show where
    the two requests differ."""
    app = counters(business)

    @function_tool
    def remember(wrapper: RunContextWrapper[list[str]], what: str) -> str:
        """Remember something."""
        wrapper.context.append(what)
        return "ok"

    def instructions(wrapper: RunContextWrapper[list[str]], agent: Agent[Any]) -> str:
        return f"Remembered: {wrapper.context}"

    def script(request: dory.ChatRequest) -> Any:
        if not tool_results(request):
            calls = (
                dory.ToolCallReply("remember", {"what": "x"}),
                dory.ToolCallReply("write", {"key": "a", "value": 9}),
            )
            return dory.ChatReply(tool_calls=calls)
        return "done"

    fake = fake_model(script)
    agent = Agent(name="a", instructions=instructions, model=fake.model, tools=[remember, app.write])
    with pytest.raises(DoryError) as failed:
        dory_runner().run_sync(agent, "go", context=[])
    assert failed.value.reason is Reason.NONDETERMINISTIC_WORKFLOW
    [wid] = events.workflows()
    assert any("VALIDATE request changed 3:model:m1" in x and "Remembered" in x for x in events.of(wid)), events.of(wid)
    assert app.value("a") == 1 and len(fake.server.requests) == 2


def test_sql_in_a_hook_is_refused(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    from agents import RunHooks

    app = counters(business)

    class Hooks(RunHooks[Any]):
        async def on_agent_start(self, context: Any, agent: Any) -> None:
            with app.sessions() as session:
                session.execute(text("SELECT 1"))

    with pytest.raises(DoryError) as failed:
        dory_runner().run_sync(app.agent(fake_model(counter_script).model), "a", hooks=Hooks())
    assert failed.value.reason is Reason.UNSUPPORTED


def test_guardrails_that_share_a_name_and_one_with_any_object(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    """Two guardrails of one name each keep their own answer in V, and
    output_info may be anything, as in the SDK: the result has the object
    the guardrail returned."""
    app = counters(business)
    marker = object()

    def named(info: Any) -> Any:
        @input_guardrail(name="check", run_in_parallel=False)
        def check(context: Any, agent: Agent[Any], input: Any) -> GuardrailFunctionOutput:
            return GuardrailFunctionOutput(output_info=info, tripwire_triggered=False)

        return check

    agent = app.agent(fake_model(counter_script).model)
    agent.input_guardrails = [named("first"), named(marker)]
    result = dory_runner().run_sync(agent, "a")
    assert result.final_output == "a is now 2"
    assert [r.output.output_info for r in result.input_guardrail_results] == ["first", marker]


def test_a_guardrail_s_answers_to_one_question_are_kept_apart(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    """A tool guardrail that is asked the same twice and answers differently
    (an agent in it may): V gets each answer at its own place."""
    app = counters(business)
    asked: list[int] = []

    @tool_input_guardrail
    def second_time(data: Any) -> ToolGuardrailFunctionOutput:
        asked.append(1)
        if len(asked) == 1:
            return ToolGuardrailFunctionOutput.allow()
        return ToolGuardrailFunctionOutput.reject_content("asked already")

    app.read.tool_input_guardrails = [second_time]

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        call = dory.ToolCallReply("read", {"key": "a"})
        return " / ".join(results) if results else dory.ChatReply(tool_calls=(call, call))

    result = dory_runner().run_sync(app.agent(fake_model(script).model), "go")
    assert result.final_output == "1 / asked already" and len(asked) == 2


@pytest.mark.parametrize("declared", [False, True], ids=["an error", "a business error"])
def test_a_tripwire_that_cancels_the_model_call_beside_it(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel], declared: bool
) -> None:
    """A guardrail that runs beside the first model call trips while the
    model is still answering: the SDK cancels the call. The run in V ends the
    same way, without waiting for an answer nobody recorded."""
    import time

    app = counters(business)

    def slow(request: dory.ChatRequest) -> Any:
        time.sleep(0.5)
        return counter_script(request)

    @input_guardrail
    async def refuse(context: Any, agent: Agent[Any], input: Any) -> GuardrailFunctionOutput:
        await asyncio.sleep(0.1)
        return GuardrailFunctionOutput(output_info="no", tripwire_triggered=True)

    fake = fake_model(slow)
    agent = app.agent(fake.model)
    agent.input_guardrails = [refuse]
    runner = dory_runner(business_errors=(InputGuardrailTripwireTriggered,) if declared else ())
    with pytest.raises(DoryError) as failed:
        runner.run_sync(agent, "a")
    assert failed.value.reason is (Reason.BUSINESS_ERROR if declared else Reason.WORKFLOW_ERROR)
    assert len(fake.server.requests) == 1 and app.value("a") == 1
    [wid] = events.workflows()
    assert sum("VALIDATE begin V" in x for x in events.of(wid)) == 1, events.of(wid)
