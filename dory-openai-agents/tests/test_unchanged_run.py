"""The core's setting skip_unchanged_run under the adapter: when nothing the
run read has changed, the SDK's run loop is not run in V, and the result is the
one the run before V had, with V's values in the reply."""

from __future__ import annotations

from typing import Any, Callable

import pytest
from agents import Agent, RunContextWrapper, RunHooks, SQLiteSession, function_tool
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

import dory
from conftest import Business, Events, FakeModel, Runners, counter_script, counters, in_v, tool_results
from dory_openai_agents import db_step
from test_observed import order_script, shop


class Turns(RunHooks[Any]):
    """Where each model call of the run loop was: in V or before it."""

    def __init__(self) -> None:
        self.in_v: list[bool] = []

    async def on_llm_start(self, *args: Any, **kwargs: Any) -> None:
        self.in_v.append(in_v())


def test_the_loop_does_not_run_in_v(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """The same result as without the setting: the output, the items, the
    session, the caller's agent, and the recorded outcome of the same ID."""
    app, fake, hooks = counters(business), fake_model(counter_script), Turns()
    agent, session = app.agent(fake.model), SQLiteSession("s")
    runner = dory_runner(skip_unchanged_run=True)
    result = runner.run_sync(agent, "a", hooks=hooks, session=session, workflow_id="w")
    assert result.final_output == "a is now 2" and app.value("a") == 2
    assert hooks.in_v == [False] * 3 and len(fake.server.requests) == 3
    assert result.last_agent is agent and len(result.new_items) == 5
    [wid] = events.workflows()
    assert [x for x in events.of(wid) if x.startswith("VALIDATE run in V")] == [
        "VALIDATE run in V 1:read", "VALIDATE run in V 3:write", "VALIDATE run in V 5:dory.complete",
    ]
    again = runner.run_sync(agent, "a", workflow_id="w", session=SQLiteSession("s"))
    assert again.final_output == "a is now 2" and app.value("a") == 2
    assert len(again.new_items) == 5 and len(fake.server.requests) == 3


def test_the_reply_has_v_s_value(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel]
) -> None:
    """Another order takes the ID between the run and V. The model never saw
    the ID, so no result changed, and the reply names V's."""
    app = shop(business)
    fake, hooks = fake_model(order_script(app, [])), Turns()
    agent = app.agent(fake.model, "next_order", "create_order")
    result = dory_runner(skip_unchanged_run=True).run_sync(agent, "An order.", hooks=hooks, workflow_id="o")
    assert result.final_output == "Order 2 created." and True not in hooks.in_v
    assert app.rows("SELECT order_id FROM {orders}") == [(2,)]
    again = dory_runner(skip_unchanged_run=True).run_sync(agent, "An order.", workflow_id="o")
    assert again.final_output == "Order 2 created." and len(fake.server.requests) == 3


@pytest.mark.parametrize("change", [False, True])
def test_what_a_db_tool_sets_in_the_context(
    business: Business, dory_runner: Runners, events: Events, fake_model: Callable[..., FakeModel], change: bool
) -> None:
    """The result's context has what the tools set in V, whether the run loop
    ran there (a read changed, and no request with it) or not."""
    refunds = business.create("refunds", "workflow_id {key} PRIMARY KEY, amount_cents INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 100)")
    sessions = sessionmaker(business.engine)

    def total(session: Any) -> int:
        return int(session.execute(text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one())

    @function_tool
    @db_step
    def refund(wrapper: RunContextWrapper[dict[str, Any]]) -> str:
        """Refund 5 cents."""
        with sessions.begin() as session:
            session.execute(text(f"INSERT INTO {refunds} VALUES ('mine', 5)"))
            wrapper.context["total"] = total(session)
        return "recorded"

    @function_tool(failure_error_function=lambda *_: "a total")
    @db_step
    def fails_with_the_total() -> str:
        """Its error, which the model does not see, names the total."""
        with sessions.begin() as session:
            raise ValueError(f"the total is {total(session)}")

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("refund", {}),))
        if len(results) == 1:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("fails_with_the_total", {}),))
        if change:
            with business.engine.begin() as conn:
                conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('other', 1000)")
        return " / ".join(results)

    fake, hooks, given = fake_model(script), Turns(), {"total": None}
    agent = Agent(name="a", instructions="Refund.", model=fake.model, tools=[refund, fails_with_the_total])
    # Without early validation, which would find the change before V.
    runner = dory_runner(skip_unchanged_run=True, early_validation="off")
    result = runner.run_sync(agent, "go", context=given, hooks=hooks)
    assert result.final_output == "recorded / a total" and len(fake.server.requests) == 3
    assert (True in hooks.in_v) == change
    assert result.context_wrapper.context["total"] == (1105 if change else 105) and given == {"total": None}
