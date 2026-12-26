"""Going on after a crash (the paper's Section 3.5): a durable framework's step,
which invoke takes as step=, records what the graph executes outside V. Here
the framework is a dict (conftest.Framework), and a crash is a BaseException
that it raises in the middle of a run."""

from __future__ import annotations

from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

import dory_langgraph
from conftest import Business, Crash, Framework
from dory import Dory, DoryError, Reason
from test_graph import THREAD, Counters

NAMED = {"configurable": {"dory_workflow_id": "w"}}
CALLS = ["0:read_value", "1:double", "2:write"]


@pytest.mark.parametrize("crash_at", [0, 1, 2])
@pytest.mark.parametrize("config", [NAMED, THREAD])
def test_an_invoke_goes_on_after_a_crash(
    business: Business, core: Dory, tenant: str, crash_at: int, config: Any
) -> None:
    app, framework = Counters(business), Framework()
    saver = InMemorySaver() if config is THREAD else None
    agent = dory_langgraph.graph(app.graph().compile(checkpointer=saver), core, tenant_id=tenant)
    framework.crash_at = crash_at
    with pytest.raises(Crash):
        agent.invoke({"key": "a"}, config, step=framework.step)
    assert app.value("a") == 1 and len(framework.recorded) == crash_at
    framework.executed.clear()
    assert agent.invoke({"key": "a"}, config, step=framework.step)["doubled"] == 2 and app.value("a") == 2
    assert framework.executed == CALLS[crash_at:]
    assert len(app.model.asked) == 1  # not asked twice


def test_an_invoke_that_had_committed(business: Business, core: Dory, tenant: str) -> None:
    app, framework = Counters(business), Framework()
    agent = dory_langgraph.graph(app.graph().compile(), core, tenant_id=tenant)
    first = agent.invoke({"key": "a"}, NAMED, step=framework.step)
    framework.executed.clear()
    assert agent.invoke({"key": "a"}, NAMED, step=framework.step) == first
    assert framework.executed == [] and app.value("a") == 2


def test_what_changed_while_the_workflow_was_down(business: Business, core: Dory, tenant: str) -> None:
    """The recorded read is out of date: nothing trusts it."""
    app, framework = Counters(business), Framework()
    agent = dory_langgraph.graph(app.graph().compile(), core, tenant_id=tenant)
    framework.crash_at = 2
    with pytest.raises(Crash):
        agent.invoke({"key": "a"}, NAMED, step=framework.step)
    app.set("a", 7)
    assert agent.invoke({"key": "a"}, NAMED, step=framework.step)["doubled"] == 14 and app.value("a") == 14


def test_a_step_needs_an_id(business: Business, core: Dory, tenant: str) -> None:
    app = Counters(business)
    agent = dory_langgraph.graph(app.graph().compile(), core, tenant_id=tenant)
    with pytest.raises(DoryError, match="a step without") as failed:
        agent.invoke({"key": "a"}, step=Framework().step)
    assert failed.value.reason is Reason.UNSUPPORTED and app.value("a") == 1
