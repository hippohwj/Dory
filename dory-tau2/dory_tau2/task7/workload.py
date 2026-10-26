"""The task-7 contention workload of the earlier AoD experiment (branch
hack-result: tau-bench/src/premise_bench/aod/workflows.py and AOD_TASK7.md),
the same for every method:

    foreground  task7: τ² airline task 7 played by scripted model replies.
                The user asks to cancel XEHM4B and 59XX6W; the agent looks up
                the user and both reservations, asks, upgrades XEHM4B to
                business, cancels both. 8 agent and 3 user model calls.
    background  background-0 … background-15: read the flight and the
                reservation, reason about each (a synthetic model call), then
                read one hot counter and write it plus one. Even workers raise
                the business price of HAT005 / 2024-05-20 by $1, odd workers
                59XX6W.total_baggages by one. The reasoning inputs (the
                flight's status, the reservation's owner and insurance) do not
                change under the increments.

Every model call that is actually made goes through ScriptedModel (the
foreground, served by dory.FakeLLMServer) or reason() (the background), which
time it and log it in the run's Calls, so new calls are counted where they
happen whatever the method.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from typing import Any, Optional, Union

import sqlalchemy as sa
from dory import ChatReply, ChatRequest, ToolCallReply
from tau2.data_model.message import ToolCall
from tau2.domains.airline.environment import get_environment, get_tasks
from tau2.environment.environment import Environment

from .. import airline

FOREGROUND = "task7"
FLIGHT = {"flight_number": "HAT005", "date": "2024-05-20"}
RESERVATION = "59XX6W"
AGENT_MODEL, USER_MODEL = "scripted-agent", "scripted-user"
GREETING = "Hi! How can I help you today?"
STOP = "###STOP###"
TYPES = ("Foreground", "Price update", "Baggage update")


@dataclass(frozen=True)
class Params:
    """The reference's settings: PostgreSQL, 16 background and one
    foreground workflow, 10 s per scripted and per reasoning call."""

    workers: int = 16
    scripted_delay: float = 10.0
    reasoning_delay: float = 10.0
    seed: int = 0
    arrival_jitter: float = 0.05
    # Dory validates again as long as others commit, and tells a step that
    # is not deterministic by nothing being committed (dory/_progress.py).
    # Set, these cap it the old way: validates per task, and deviations of a
    # step with the same input.
    dory_max_validations: Optional[int] = None
    max_step_deviations: Optional[int] = None
    deadline: float = 1800.0
    max_steps: int = 100

    def asdict(self) -> dict[str, Any]:
        return asdict(self)


def workflow_ids(params: Params) -> list[str]:
    return [f"background-{i}" for i in range(params.workers)] + [FOREGROUND]


def task_type(workflow_id: str) -> str:
    if workflow_id == FOREGROUND:
        return "Foreground"
    return "Price update" if int(workflow_id.rsplit("-", 1)[1]) % 2 == 0 else "Baggage update"


def task7():
    return next(task for task in get_tasks(None) if task.id == "7")


# --- model calls -------------------------------------------------------------------


class Calls:
    """Every model call made in a run: workflow, actor, seconds."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.entries: list[dict[str, Any]] = []

    def add(self, workflow_id: str, actor: str, seconds: float) -> None:
        with self._lock:
            self.entries.append({"workflow_id": workflow_id, "actor": actor, "seconds": seconds})

    def of(self, workflow_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [e for e in self.entries if e["workflow_id"] == workflow_id]


_calls: Optional[Calls] = None


@contextmanager
def recording(calls: Calls) -> Iterator[Calls]:
    """Log this run's model calls in calls."""
    global _calls
    _calls = calls
    try:
        yield calls
    finally:
        _calls = None


def _log(workflow_id: str, actor: str, seconds: float) -> None:
    if _calls is not None:
        _calls.add(workflow_id, actor, seconds)


USER_LINES = (
    "Cancel XEHM4B and 59XX6W. My user ID is daiki_muller_1116. I am sick.",
    "Yes, upgrade XEHM4B to business and cancel both. Use my card ending 2135.",
    STOP,
)
AGENT_STEPS: tuple[Union[str, tuple[str, dict[str, Any]]], ...] = (
    ("get_user_details", {"user_id": "daiki_muller_1116"}),
    ("get_reservation_details", {"reservation_id": "XEHM4B"}),
    ("get_reservation_details", {"reservation_id": "59XX6W"}),
    "May I upgrade XEHM4B to business using your card ending 2135, then cancel both reservations?",
    ("update_reservation_flights", {
        "reservation_id": "XEHM4B", "cabin": "business",
        "flights": [{"flight_number": "HAT005", "date": "2024-05-20"},
                    {"flight_number": "HAT178", "date": "2024-05-30"}],
        "payment_id": "credit_card_2408938"}),
    ("cancel_reservation", {"reservation_id": "XEHM4B"}),
    ("cancel_reservation", {"reservation_id": "59XX6W"}),
    "Your two reservations have been cancelled and refunded.",
)


def scripted_reply(request: ChatRequest) -> Union[str, ChatReply]:
    """The reference's ScriptedProvider: the reply depends only on how many
    assistant messages the request holds (for the user model, its own
    earlier turns; for the agent, its greeting and earlier replies)."""
    count = sum(1 for m in request.messages if m.get("role") == "assistant")
    if request.model.endswith(USER_MODEL):
        return USER_LINES[min(count, 2)]
    step = AGENT_STEPS[min(count - 1, len(AGENT_STEPS) - 1)]
    if isinstance(step, str):
        return step
    name, arguments = step
    return ChatReply(tool_calls=(ToolCallReply(name, arguments, id=f"script-{count}"),))


class ScriptedModel:
    """respond() of the foreground's FakeLLMServer (run it with no latency of
    its own): waits delay, answers as scripted_reply, logs the call."""

    def __init__(self, delay: float) -> None:
        self.delay = delay

    def __call__(self, request: ChatRequest) -> Union[str, ChatReply]:
        start = time.monotonic()
        time.sleep(self.delay)
        reply = scripted_reply(request)
        actor = "user" if request.model.endswith(USER_MODEL) else "agent"
        _log(FOREGROUND, actor, time.monotonic() - start)
        return reply


def reason(worker: int, delay: float, facts: dict[str, Any]) -> dict[str, Any]:
    """A background reasoning stage: a synthetic model call of delay seconds
    whose answer depends only on its input."""
    start = time.monotonic()
    time.sleep(delay)
    _log(f"background-{worker}", "background", time.monotonic() - start)
    return {"approved": True}


# --- prompts and tools of the foreground --------------------------------------------


def agent_prompt() -> str:
    from tau2.agent.llm_agent import LLMAgent

    env = get_environment()
    return LLMAgent(tools=env.get_tools(), domain_policy=env.get_policy(), llm=AGENT_MODEL).system_prompt


def user_prompt() -> str:
    from tau2.user.user_simulator import UserSimulator

    return UserSimulator(llm=USER_MODEL, instructions=str(task7().user_scenario)).system_prompt


def tool_schemas() -> list[dict[str, Any]]:
    return [tool.openai_schema for tool in get_environment().get_tools()]


def run_tool(conn: Any, t: airline.AirlineTables, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """One tool call as τ²'s Environment.get_response answers it, on SQL
    tables: {"content", "error"}. An error of the database is raised."""
    tools = airline.SQLAirlineTools(t, lambda: conn)
    reply = Environment("airline", "", tools=tools).get_response(
        ToolCall(id="call", name=name, arguments=arguments))
    if tools.failure is not None:
        raise tools.failure
    return {"content": reply.content, "error": reply.error}


def scripted_orchestrator(llm_base_url: str, params: Params, simulation_id: str) -> Any:
    """τ²'s own orchestrator for task 7, as its runner builds it, on the
    scripted model: the foreground of dory-tau2."""
    from tau2.data_model.semantic_communication import CommunicateScoring
    from tau2.data_model.simulation import TextRunConfig
    from tau2.runner.build import build_text_orchestrator

    llm = {"api_base": llm_base_url, "api_key": "fake", "timeout": 120}
    config = TextRunConfig(
        domain="airline", agent="llm_agent", llm_agent=f"openai/{AGENT_MODEL}", llm_args_agent=llm,
        user="user_simulator", llm_user=f"openai/{USER_MODEL}", llm_args_user=llm,
        max_steps=params.max_steps, communicate_scoring=CommunicateScoring(scorer="substring"),
    )
    return build_text_orchestrator(config, task7(), seed=params.seed, simulation_id=simulation_id)


def transcript_tools(messages: list[Any]) -> list[dict[str, Any]]:
    """The tool calls of a τ² conversation with their replies, in order."""
    replies = {m.id: m for m in messages if getattr(m, "role", None) == "tool" and hasattr(m, "id")}
    tools = []
    for m in messages:
        for call in getattr(m, "tool_calls", None) or ():
            reply = replies.get(call.id)
            tools.append({"name": call.name, "arguments": call.arguments,
                          "content": reply.content if reply else None,
                          "error": reply.error if reply else None})
    return tools


# --- the background's SQL ------------------------------------------------------------


def counter_of(worker: int) -> tuple[str, str]:
    """The table and column a background worker increments."""
    return ("flight_dates", "price_business") if worker % 2 == 0 else ("reservations", "total_baggages")


def _where(t: airline.AirlineTables, table: str) -> Any:
    if table == "flight_dates":
        c = t.flight_dates.c
        return sa.and_(c.flight_number == FLIGHT["flight_number"], c.date == FLIGHT["date"])
    return t.reservations.c.reservation_id == RESERVATION


def read_flight_status(conn: Any, t: airline.AirlineTables) -> str:
    return conn.execute(sa.select(t.flight_dates.c.status).where(_where(t, "flight_dates"))).scalar_one()


def read_reservation_facts(conn: Any, t: airline.AirlineTables) -> dict[str, Any]:
    r = t.reservations.c
    row = conn.execute(sa.select(r.user_id, r.insurance).where(_where(t, "reservations"))).one()
    return {"user_id": row.user_id, "insurance": row.insurance}


def read_counter(conn: Any, t: airline.AirlineTables, worker: int) -> int:
    table, column = counter_of(worker)
    tab = t.table(table)
    return int(conn.execute(sa.select(tab.c[column]).where(_where(t, table))).scalar_one())


def write_counter(conn: Any, t: airline.AirlineTables, worker: int, value: int) -> None:
    table, column = counter_of(worker)
    conn.execute(sa.update(t.table(table)).where(_where(t, table)).values({column: value}))


def increment(worker: int) -> dict[str, Any]:
    """What a committed background workflow did."""
    table, column = counter_of(worker)
    return {"table": table, "column": column, "delta": 1}


def flight_facts(status: str) -> dict[str, Any]:
    return {**FLIGHT, "status": status}


def reservation_facts(facts: dict[str, Any]) -> dict[str, Any]:
    return {"reservation_id": RESERVATION, **facts}
