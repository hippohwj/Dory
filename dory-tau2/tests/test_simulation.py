"""τ² simulations as Dory workflows, played by the oracle model on a fake
model server: the same conversation and reward as without Dory, nothing
visible before the commit, and a change committed by someone else while
the simulation runs is repaired: Dory runs again from the first request it
changed, asks the model again only where its request changed, and the
booking lands on the new state. On SQLite, and on PostgreSQL when
DORY_TEST_DATABASE_URL is set."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Callable, Optional

import dory
import pytest
import sqlalchemy as sa
from dory import DoryError
from tau2.data_model.semantic_communication import CommunicateScoring
from tau2.data_model.simulation import TextRunConfig
from tau2.domains.airline.environment import get_tasks
from tau2.runner.batch import run_single_task

import dory_tau2
from dory_tau2.oracle import Oracle

TASKS = {task.id: task for task in get_tasks(None)}


class Model:
    """The oracle on a fake model server; hook sees each request first."""

    def __init__(self) -> None:
        self.hook: Optional[Callable[[dory.ChatRequest], None]] = None
        self.server = dory.FakeLLMServer(Oracle(TASKS.values(), self._see), latency_seconds=(0, 0))

    def _see(self, request: dory.ChatRequest) -> None:
        if self.hook is not None:
            self.hook(request)

    def config(self) -> TextRunConfig:
        args = {"api_base": self.server.base_url, "api_key": "fake"}
        return TextRunConfig(
            domain="airline", agent="llm_agent", llm_agent="openai/oracle-agent",
            llm_args_agent=args, user="user_simulator", llm_user="openai/oracle-user",
            llm_args_user=args, communicate_scoring=CommunicateScoring(scorer="substring"),
        )


@pytest.fixture
def model() -> Iterator[Model]:
    m = Model()
    with m.server:
        yield m


@pytest.fixture(params=["sqlite", "postgresql"])
def database(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[dict[str, Any]]:
    """How to make a Store on each backend."""
    if request.param == "sqlite":
        yield {"database_url": f"sqlite:///{tmp_path / 'airline.sqlite'}"}
    else:
        url = request.getfixturevalue("pg_url")
        yield {"database_url": url, "template": request.getfixturevalue("pg_schema")}


def installed(database: dict[str, Any], **options: Any) -> dory_tau2.Store:
    verify = options.pop("verify", False)
    store = dory_tau2.Store(**database, **options)
    store.setup()
    dory_tau2.install(store, verify=verify)
    return store


@pytest.fixture(autouse=True)
def uninstall() -> Iterator[None]:
    yield
    dory_tau2.uninstall()


def template_engine(store: dory_tau2.Store) -> tuple[sa.Engine, Any]:
    from dory_tau2 import airline

    return store.engine, airline.tables(None if store.sqlite else store.template)


@pytest.mark.parametrize("task_id", ["7", "8", "11"])
def test_a_simulation_commits_with_tau2s_reward(task_id: str, model: Model, database: dict[str, Any]) -> None:
    config, task = model.config(), TASKS[task_id]
    plain = run_single_task(config, task, seed=3)
    store = installed(database, verify=True)
    before = len(model.server.requests)
    run = run_single_task(config, task, seed=3)
    assert run.reward_info.reward == plain.reward_info.reward == 1.0
    assert [m.role for m in run.messages] == [m.role for m in plain.messages]
    assert [m.content for m in run.messages if m.role == "tool"] == [
        m.content for m in plain.messages if m.role == "tool"]
    report = run.info["dory"]
    assert report["tables_match_tau2"] is True
    assert (report["validates"], report["repairs"]) == (1, 0)
    asked = len(model.server.requests) - before
    assert sum(report["model_calls"].values()) == asked == len(plain.messages) - len(
        [m for m in plain.messages if m.role == "tool"]) - 1  # the agent's greeting is no model call
    store.close()


def test_nothing_is_visible_before_the_commit(model: Model, database: dict[str, Any]) -> None:
    store = installed(database, isolation="shared")
    engine, t = template_engine(store)
    seen: list[Optional[str]] = []

    def status() -> Optional[str]:
        with engine.connect() as conn:
            return conn.execute(
                sa.select(t.reservations.c.status).where(t.reservations.c.reservation_id == "XEHM4B")
            ).scalar_one()

    def look(request: dory.ChatRequest) -> None:
        if request.model.endswith("user") and len(request.messages) > 2:
            seen.append(status())  # the call is over: every tool call has run

    model.hook = look
    run = run_single_task(model.config(), TASKS["7"], seed=3)
    assert run.reward_info.reward == 1.0
    assert seen == [None] and status() == "cancelled"
    store.close()


def test_a_change_during_the_simulation_is_repaired(model: Model, database: dict[str, Any]) -> None:
    """Task 8 searches flights, then books one. While the agent reads the
    search, another transaction takes an economy seat of that flight. V finds
    it; early validation, which would find it before V, is off."""
    store = installed(database, isolation="shared", settings={"early_validation": "off"})
    engine, t = template_engine(store)
    book = next(a for a in TASKS["8"].evaluation_criteria.actions if a.name == "book_reservation")
    [leg] = book.arguments["flights"]
    seats = t.flight_dates.c.available_economy
    where = (t.flight_dates.c.flight_number == leg["flight_number"]) & (t.flight_dates.c.date == leg["date"])
    with engine.connect() as conn:
        start = conn.execute(sa.select(seats).where(where)).scalar_one()
    asked: list[str] = []

    def interfere(request: dory.ChatRequest) -> None:
        asked.append(request.model)
        searched = any(
            m.get("role") == "tool" and '"available_seats"' in str(m.get("content")) for m in request.messages)
        if searched and not getattr(interfere, "done", False):
            interfere.done = True  # type: ignore[attr-defined]
            with engine.begin() as conn:
                conn.execute(sa.update(t.flight_dates).where(where).values(available_economy=seats - 1))

    model.hook = interfere
    run = run_single_task(model.config(), TASKS["8"], seed=3)
    assert run.reward_info.reward == 1.0
    report = run.info["dory"]
    # A V in which the search returns something else, one that runs the
    # simulation up to the changed request, and the one that commits.
    assert (report["validates"], report["repairs"]) == (3, 1)
    assert report["deviations"] == 1  # the agent's request after the search
    # Repair claimed the seven calls before that request, the search among
    # them. The agent sends the whole conversation each time, so its two calls
    # after the search ran again; the booking ran again on the new seats. The
    # user's goodbye saw the same agent reply as before and was reused.
    assert (report["claimed_steps"], report["reused_model_calls"]) == (7, 1), report
    prepare_calls = 2 + 5  # the user twice, the agent before and after four tool calls
    assert sum(report["model_calls"].values()) == len(asked) == prepare_calls + 2
    assert report["model_calls"]["agent_response"] == 5 + 2
    # the committed search shows the other transaction's seats, and the booking came after them
    search = next(m for m in run.messages if m.role == "tool" and '"available_seats"' in m.content)
    flights = {f["flight_number"]: f for f in json.loads(search.content)}
    assert flights[leg["flight_number"]]["available_seats"]["economy"] == start - 1
    with engine.connect() as conn:
        assert conn.execute(sa.select(seats).where(where)).scalar_one() == start - 1 - len(
            book.arguments["passengers"])
    store.close()


def test_what_dory_did_is_counted_whatever_the_logger_level(model: Model, tmp_path: Path) -> None:
    """info["dory"] comes from Dory's DEBUG events, also when the application
    raised the dory logger's level after an earlier simulation."""
    import logging

    installed({"database_url": f"sqlite:///{tmp_path / 'airline.sqlite'}"})
    run_single_task(model.config(), TASKS["7"], seed=3)
    logging.getLogger("dory").setLevel(logging.WARNING)
    report = run_single_task(model.config(), TASKS["7"], seed=3).info["dory"]
    assert report["validates"] == 1


def test_other_domains_are_refused(model: Model, tmp_path: Path) -> None:
    from tau2.domains.retail.environment import get_tasks as retail_tasks

    installed({"database_url": f"sqlite:///{tmp_path / 'airline.sqlite'}"})
    config = model.config().model_copy(update={"domain": "retail"})
    with pytest.raises(DoryError, match="only airline"):
        run_single_task(config, retail_tasks()[0], seed=3)


def test_outside_a_simulation_tau2_is_unchanged(model: Model, tmp_path: Path) -> None:
    """generate() and the evaluator's tools run as τ²'s outside Dory's workflows."""
    from tau2.utils import llm_utils

    installed({"database_url": f"sqlite:///{tmp_path / 'airline.sqlite'}"})
    assert llm_utils.generate is not dory_tau2._adapter._ORIGINAL_GENERATE
    dory_tau2.uninstall()
    assert llm_utils.generate is dory_tau2._adapter._ORIGINAL_GENERATE
    run = run_single_task(model.config(), TASKS["7"], seed=3)
    assert run.reward_info.reward == 1.0 and "dory" not in (run.info or {})
