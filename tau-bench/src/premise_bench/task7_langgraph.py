"""
Task 7 with Dory on LangGraph (dory-langgraph), beside task7_isos.py and
task7_dbos_cc.py; task7_dory.py is the same on DBOS.

The workload is theirs (task7_dory_common.py). Each candidate's workflow
is one invoke of an ordinary StateGraph, in the order of
task7_isos.run_candidate. The nodes that call a tool are marked
{"dory": "db"} and run AirlineTools' SQL through
dory_langgraph.sql_session(); the three reasoning pauses are nodes marked
{"dory": "compute"} whose input_schema is only what the decision depends
on, so a repair reuses them while that is unchanged. Each invoke commits
all of its writes in one SERIALIZABLE transaction, or none. Nothing of
DBOS is used.

It needs dory-langgraph and dory-core (and LangGraph). From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-langgraph:../dory-core \\
        python -m premise_bench.task7_langgraph
"""

from __future__ import annotations

from typing import Any, TypedDict

import dory
import dory_langgraph
from dory_langgraph import sql_session
from langgraph.graph import END, START, StateGraph

from premise_bench import task7_dory_common as common
from premise_bench.task7_dory_common import (
    DORY_DATABASE_URL,
    DORY_SETTINGS,
    flights_of,
    plan_facts,
)


# ============================================================
# State
# ============================================================

class Task7(TypedDict, total=False):
    # The input: one candidate.
    user_id: str
    reservation_ids: list[str]
    payment_id: str
    # Tool results, and the decision facts of each reservation read.
    first_before: dict[str, Any]
    second_before: dict[str, Any]
    first_plan: dict[str, Any]
    second_plan: dict[str, Any]
    first_after: dict[str, Any]
    first_after_plan: dict[str, Any]
    second_after: dict[str, Any]
    first_cancelled: dict[str, Any]
    second_cancelled: dict[str, Any]
    # What each reasoning pause decided.
    request: dict[str, Any]
    upgrade: dict[str, Any]
    second_upgrade: dict[str, Any]


# What the reasoning nodes read: their input, and so their parents.

class RequestView(TypedDict):
    user_id: str
    reservation_ids: list[str]
    payment_id: str


class UpgradeView(TypedDict):
    first_plan: dict[str, Any]
    second_plan: dict[str, Any]


class SecondUpgradeView(TypedDict):
    first_after_plan: dict[str, Any]
    second_plan: dict[str, Any]


# ============================================================
# Nodes
# ============================================================

def reason_request(state: RequestView) -> Task7:
    return {"request": common.reasoning("request")}


def get_first(state: Task7) -> Task7:
    reservation = common.get_reservation_details(
        sql_session(), state["reservation_ids"][0]
    )
    return {"first_before": reservation, "first_plan": plan_facts(reservation)}


def get_second(state: Task7) -> Task7:
    reservation = common.get_reservation_details(
        sql_session(), state["reservation_ids"][1]
    )
    return {"second_before": reservation, "second_plan": plan_facts(reservation)}


def reason_upgrade(state: UpgradeView) -> Task7:
    return {"upgrade": common.reasoning("upgrade")}


def update_first(state: Task7) -> Task7:
    reservation = common.update_reservation_flights(
        sql_session(),
        state["reservation_ids"][0],
        "business",
        flights_of(state["first_before"]),
        state["payment_id"],
    )
    return {"first_after": reservation, "first_after_plan": plan_facts(reservation)}


def reason_second_upgrade(state: SecondUpgradeView) -> Task7:
    return {"second_upgrade": common.reasoning("second upgrade")}


def update_second(state: Task7) -> Task7:
    reservation = common.update_reservation_flights(
        sql_session(),
        state["reservation_ids"][1],
        "business",
        flights_of(state["second_before"]),
        state["payment_id"],
    )
    return {"second_after": reservation}


def cancel_first(state: Task7) -> Task7:
    return {
        "first_cancelled": common.cancel_reservation(
            sql_session(), state["reservation_ids"][0]
        )
    }


def cancel_second(state: Task7) -> Task7:
    return {
        "second_cancelled": common.cancel_reservation(
            sql_session(), state["reservation_ids"][1]
        )
    }


NODES = [
    ("reason_request", reason_request, "compute", RequestView),
    ("get_first", get_first, "db", None),
    ("get_second", get_second, "db", None),
    ("reason_upgrade", reason_upgrade, "compute", UpgradeView),
    ("update_first", update_first, "db", None),
    ("reason_second_upgrade", reason_second_upgrade, "compute", SecondUpgradeView),
    ("update_second", update_second, "db", None),
    ("cancel_first", cancel_first, "db", None),
    ("cancel_second", cancel_second, "db", None),
]


def build_graph() -> StateGraph:
    """The nodes in a line, in the order of task7_isos.run_candidate."""

    builder = StateGraph(Task7)
    previous = START
    for name, node, kind, view in NODES:
        builder.add_node(
            name,
            node,
            input_schema=view,
            metadata={"dory": kind},
        )
        builder.add_edge(previous, name)
        previous = name
    builder.add_edge(previous, END)
    return builder


# ============================================================
# Running it
# ============================================================

def start() -> tuple[dory.DoryRuntime, dory_langgraph.DoryGraph]:
    common.ensure_database(DORY_DATABASE_URL)
    runtime = dory.DoryRuntime(
        {"database_url": DORY_DATABASE_URL, **DORY_SETTINGS}
    )
    runtime.migrate()
    task7 = dory_langgraph.graph(
        build_graph().compile(),
        runtime,
        name="task7",
    )
    return runtime, task7


def run_candidate(
    task7: dory_langgraph.DoryGraph,
    workflow_id: str,
    candidate: dict[str, Any],
) -> dict[str, Any]:
    if len(candidate["reservation_ids"]) != 2:
        raise ValueError(
            "Exactly two reservation IDs are required"
        )

    final = task7.invoke(
        candidate,
        {"configurable": {"dory_workflow_id": workflow_id}},
    )
    return common.candidate_output(
        candidate["user_id"],
        candidate["reservation_ids"],
        candidate["payment_id"],
        before=(final["first_before"], final["second_before"]),
        after=(final["first_after"], final["second_after"]),
    )


# ============================================================
# Entry point
# ============================================================

if __name__ == "__main__":
    runtime, task7 = start()
    common.run_experiment(
        lambda workflow_id, candidate: run_candidate(
            task7, workflow_id, candidate
        ),
        launch=lambda: None,
        destroy=runtime.destroy,
    )
