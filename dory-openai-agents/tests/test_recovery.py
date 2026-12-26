"""What of a run is kept, and going on after a crash (the paper's Section 3.5):
a run without a workflow ID or a session leaves no record; one with an ID
leaves its completion record; and a durable framework's step, which run takes
as step=, records what a run executes outside V.

Here the framework is a dict: it keeps what each step returned, through JSON as
a real one would. A crash is a BaseException that the framework raises in the
middle of a run: the run is gone, as if the process had ended there.
"""

from __future__ import annotations

import inspect
import json
from collections.abc import Callable
from typing import Any, Optional

import pytest
from agents import Agent, GuardrailFunctionOutput, InputGuardrail, SQLiteSession

from conftest import Business, Events, FakeModel, Runners, counter_script, counters
from dory import Call, DoryError, Once, Reason


class Crash(BaseException):
    """The process ends here."""


class Framework:
    """One workflow of a durable framework: its steps' results, by position."""

    def __init__(self) -> None:
        self.recorded: dict[int, str] = {}
        self.executed: list[str] = []  # by the execution in progress
        self.crash_at: Optional[int] = None

    def step(self, call: Call, execute: Callable[[], Any]) -> Any:
        if call.position == self.crash_at:
            self.crash_at = None
            raise Crash
        found = self.recorded.get(call.position)
        if found is not None and json.loads(found)["digest"] == call.digest:
            result = json.loads(found)["result"]
            return _awaitable(result) if inspect.iscoroutinefunction(execute) else result
        self.executed.append(str(call))
        if inspect.iscoroutinefunction(execute):

            async def step() -> Any:
                return self.save(call, await execute())

            return step()
        return self.save(call, execute())

    def save(self, call: Call, result: Any) -> Any:
        self.recorded[call.position] = json.dumps({"digest": call.digest, "result": result})
        return result


async def _awaitable(value: Any) -> Any:
    return value


def test_a_run_without_an_id_leaves_no_record(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def used(*_: Any) -> None:
        raise AssertionError("dory_meta.completion is used")

    monkeypatch.setattr(Once, "_connect", used)
    monkeypatch.setattr(Once, "insert", used)
    app, fake = counters(business), fake_model(counter_script)
    agent = app.agent(fake.model)
    result = dory_runner().run_sync(agent, "a")
    assert result.final_output == "a is now 2" and app.value("a") == 2 and result.last_agent is agent
    [wid] = events.workflows()
    assert [x for x in events.of(wid) if x.startswith("VALIDATE run in V")] == [
        "VALIDATE run in V 1:read", "VALIDATE run in V 3:write",
    ]
    for named in ({"workflow_id": "w"}, {"session": SQLiteSession("s")}):  # these leave one
        with pytest.raises(AssertionError, match="is used"):
            dory_runner().run_sync(agent, "b", **named)


@pytest.mark.parametrize("crash_at", [1, 2, 3, 4])
def test_a_run_goes_on_after_a_crash(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel], crash_at: int
) -> None:
    """The run's calls are model, read, model, write, model. The process ends
    before one of them; the next execution takes the results of the calls
    before it from the framework and executes the others."""
    app, fake, framework = counters(business), fake_model(counter_script), Framework()
    agent = app.agent(fake.model)
    framework.crash_at = crash_at
    with pytest.raises(Crash):
        dory_runner().run_sync(agent, "a", workflow_id="w", step=framework.step)
    assert app.value("a") == 1 and len(framework.recorded) == crash_at
    framework.executed.clear()
    result = dory_runner().run_sync(agent, "a", workflow_id="w", step=framework.step)
    assert result.final_output == "a is now 2" and app.value("a") == 2
    calls = ["0:model:m1", "1:read", "2:model:m1", "3:write", "4:model:m1"]
    assert framework.executed == calls[crash_at:]
    assert len(fake.server.requests) == 3  # no answer was asked for twice
    # It committed: the same ID again runs nothing, with the framework or without.
    framework.executed.clear()
    assert dory_runner().run_sync(agent, "a", workflow_id="w", step=framework.step).final_output == "a is now 2"
    assert framework.executed == [] and app.value("a") == 2


def test_what_changed_while_the_workflow_was_down(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    """The recorded read is out of date: nothing trusts it, V finds the
    request that changed, and the steps after it are recorded anew."""
    app, fake, framework = counters(business), fake_model(counter_script), Framework()
    agent = app.agent(fake.model)
    framework.crash_at = 4
    with pytest.raises(Crash):
        dory_runner().run_sync(agent, "a", workflow_id="w", step=framework.step)
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"UPDATE {app.table} SET n = 7 WHERE name = 'a'")
    result = dory_runner().run_sync(agent, "a", workflow_id="w", step=framework.step)
    assert result.final_output == "a is now 14" and app.value("a") == 14


def test_a_guardrail_is_run_again_after_a_crash(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    """What it returned, any Python object, is no JSON value: it is no step
    of the framework."""
    checked: list[str] = []

    def check(context: Any, agent: Any, what: Any) -> GuardrailFunctionOutput:
        checked.append(what)
        return GuardrailFunctionOutput(output_info=object(), tripwire_triggered=False)

    app, fake, framework = counters(business), fake_model(counter_script), Framework()
    agent = Agent(
        name="counter", instructions="Double.", model=fake.model, tools=[app.read, app.write],
        input_guardrails=[InputGuardrail(guardrail_function=check, run_in_parallel=False)],
    )
    framework.crash_at = 3
    with pytest.raises(Crash):
        dory_runner().run_sync(agent, "a", workflow_id="w", step=framework.step)
    assert not any("guardrail" in name for name in framework.executed)
    result = dory_runner().run_sync(agent, "a", workflow_id="w", step=framework.step)
    assert result.final_output == "a is now 2" and app.value("a") == 2
    assert checked == ["a", "a"] and len(fake.server.requests) == 3


def test_a_step_needs_an_id(
    business: Business, dory_runner: Runners, fake_model: Callable[..., FakeModel]
) -> None:
    app, fake, framework = counters(business), fake_model(counter_script), Framework()
    with pytest.raises(DoryError, match="a step without a workflow_id or a session") as failed:
        dory_runner().run_sync(app.agent(fake.model), "a", step=framework.step)
    assert failed.value.reason is Reason.UNSUPPORTED and not fake.server.requests
    # A session gives one.
    result = dory_runner().run_sync(app.agent(fake.model), "a", session=SQLiteSession("s"), step=framework.step)
    assert result.final_output == "a is now 2" and len(framework.recorded) == 5
