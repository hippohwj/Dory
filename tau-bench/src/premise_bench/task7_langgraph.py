"""
Task 7 with Dory on LangGraph (dory-langgraph), beside task7_isos.py and
task7_dbos_cc.py; task7_dory.py is the same on DBOS.

The workload is theirs (task7_dory_common.py). Each candidate's workflow
is one invoke of an ordinary StateGraph, in the order of
task7_isos.run_candidate. The nodes that call a tool are marked @db_step
and run AirlineTools' SQL through dory_langgraph.sql_session(); each of
the three reasoning pauses is a Reason call whose request is only what
the decision depends on, so its result stands while that is unchanged.
Each invoke commits all of its writes in one SERIALIZABLE transaction, or
none. Nothing of DBOS is used.

It needs dory-langgraph, dory-core and toolspec (and LangGraph). From
tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-langgraph:../dory-core:../toolspec \\
        python -m premise_bench.task7_langgraph
"""

from __future__ import annotations

from typing import Any, TypedDict

import dory
import dory_langgraph
from dory_langgraph import db_step, sql_session
from langgraph.graph import END, START, StateGraph

from premise_bench import task7_dory_common as common
from premise_bench.task7_dory_common import (
    DORY_DATABASE_URL,
    DORY_SETTINGS,
    TENANT_ID,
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


# ============================================================
# Nodes
# ============================================================

@db_step
def get_first(state: Task7) -> Task7:
    reservation = common.get_reservation_details(
        sql_session(), state["reservation_ids"][0]
    )
    return {"first_before": reservation, "first_plan": plan_facts(reservation)}


@db_step
def get_second(state: Task7) -> Task7:
    reservation = common.get_reservation_details(
        sql_session(), state["reservation_ids"][1]
    )
    return {"second_before": reservation, "second_plan": plan_facts(reservation)}


@db_step
def update_first(state: Task7) -> Task7:
    reservation = common.update_reservation_flights(
        sql_session(),
        state["reservation_ids"][0],
        "business",
        flights_of(state["first_before"]),
        state["payment_id"],
    )
    return {"first_after": reservation, "first_after_plan": plan_facts(reservation)}


@db_step
def update_second(state: Task7) -> Task7:
    reservation = common.update_reservation_flights(
        sql_session(),
        state["reservation_ids"][1],
        "business",
        flights_of(state["second_before"]),
        state["payment_id"],
    )
    return {"second_after": reservation}


@db_step
def cancel_first(state: Task7) -> Task7:
    return {
        "first_cancelled": common.cancel_reservation(
            sql_session(), state["reservation_ids"][0]
        )
    }


@db_step
def cancel_second(state: Task7) -> Task7:
    return {
        "second_cancelled": common.cancel_reservation(
            sql_session(), state["reservation_ids"][1]
        )
    }


def build_graph(core: dory.Dory) -> StateGraph:
    """The nodes in a line, in the order of task7_isos.run_candidate."""

    def reasoning(name: str, stage: str, facts: list[Any]) -> dict[str, Any]:
        return core.reason_call(
            (stage, facts),
            lambda stage, facts: common.reasoning(stage),
            name=name,
        )

    def reason_request(state: Task7) -> Task7:
        facts = [state["user_id"], state["reservation_ids"], state["payment_id"]]
        return {"request": reasoning("reason_request", "request", facts)}

    def reason_upgrade(state: Task7) -> Task7:
        facts = [state["first_plan"], state["second_plan"]]
        return {"upgrade": reasoning("reason_upgrade", "upgrade", facts)}

    def reason_second_upgrade(state: Task7) -> Task7:
        facts = [state["first_after_plan"], state["second_plan"]]
        return {
            "second_upgrade": reasoning(
                "reason_second_upgrade", "second upgrade", facts
            )
        }

    builder = StateGraph(Task7)
    builder.add_sequence(
        [
            reason_request,
            get_first,
            get_second,
            reason_upgrade,
            update_first,
            reason_second_upgrade,
            update_second,
            cancel_first,
            cancel_second,
        ]
    )
    builder.add_edge(START, "reason_request")
    builder.add_edge("cancel_second", END)
    return builder


# ============================================================
# Running it
# ============================================================

def start() -> tuple[dory.Dory, dory_langgraph.DoryGraph]:
    common.ensure_database(DORY_DATABASE_URL)
    core = dory.Dory(DORY_DATABASE_URL, **DORY_SETTINGS)
    task7 = dory_langgraph.graph(
        build_graph(core).compile(),
        core,
        tenant_id=TENANT_ID,
        name="task7",
    )
    return core, task7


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
    core, task7 = start()
    common.run_experiment(
        lambda workflow_id, candidate: run_candidate(
            task7, workflow_id, candidate
        ),
        launch=lambda: None,
        destroy=core.close,
    )
