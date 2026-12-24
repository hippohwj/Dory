"""
Task 7 with Dory on DBOS (dory-dbos), beside task7_isos.py and
task7_dbos_cc.py; task7_langgraph.py is the same on LangGraph.

The workload is theirs (task7_dory_common.py). Only run_candidate differs.
It is a Dory workflow (@DBOS.workflow(dory=True)): the reads, upgrades and
cancellations are db steps (@ds.transaction()) that run AirlineTools' SQL
on Dory's session, and each pause is a compute step
(@DBOS.step(dory=True)), so a repair reuses it when its input is unchanged.
The workflow commits all of its writes in one SERIALIZABLE transaction, or
none.

It needs dory-dbos, whose package is also called dbos and replaces the
official one, and dory-core. From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m premise_bench.task7_dory

DBOS_SYSTEM_DATABASE_URL sets DBOS's system database, by default
dbos_system_dory on the airline database's server. The output adds what
Dory did in each workflow.
"""

from __future__ import annotations

import os
from typing import Any

from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource

from premise_bench import task7_dory_common as common
from premise_bench.task7_dory_common import (
    DORY_DATABASE_URL,
    DORY_SETTINGS,
    TENANT_ID,
    flights_of,
    plan_facts,
)


# ============================================================
# Configuration
# ============================================================

DBOS_SYSTEM_DATABASE_URL = os.environ.get(
    "DBOS_SYSTEM_DATABASE_URL"
) or common.server_url("dbos_system_dory")


DBOS(
    config={
        "name": "tau2-task7-dory",
        "system_database_url": DBOS_SYSTEM_DATABASE_URL,
        "log_level": os.environ.get(
            "DBOS_LOG_LEVEL",
            "INFO",
        ),
        "dory": {
            "database_url": DORY_DATABASE_URL,
            "tenant_id": TENANT_ID,
            **DORY_SETTINGS,
        },
    }
)

common.ensure_database(DORY_DATABASE_URL)
ds = SQLAlchemyDatasource.create(DORY_DATABASE_URL)


# ============================================================
# Dory steps
# ============================================================

@ds.transaction()
def get_reservation_details_step(
    reservation_id: str,
) -> dict[str, Any]:
    return common.get_reservation_details(
        ds.sql_session(),
        reservation_id,
    )


@ds.transaction()
def update_reservation_flights_step(
    reservation_id: str,
    cabin: str,
    flights: list[dict[str, str]],
    payment_id: str,
) -> dict[str, Any]:
    return common.update_reservation_flights(
        ds.sql_session(),
        reservation_id,
        cabin,
        flights,
        payment_id,
    )


@ds.transaction()
def cancel_reservation_step(
    reservation_id: str,
) -> dict[str, Any]:
    return common.cancel_reservation(
        ds.sql_session(),
        reservation_id,
    )


@DBOS.step(dory=True)
def reason(
    stage: str,
    facts: Any,
) -> dict[str, Any]:
    """The reasoning before the next tool calls, on facts."""

    return common.reasoning(stage)


# ============================================================
# Dory workflow
# ============================================================

@DBOS.workflow(dory=True)
def run_candidate(
    user_id: str,
    reservation_ids: list[str],
    payment_id: str,
) -> dict[str, Any]:
    """
    Upgrade two reservations for one user back-to-back, then
    cancel both, in the order of task7_isos.run_candidate.
    """

    if len(reservation_ids) != 2:
        raise ValueError(
            "Exactly two reservation IDs are required"
        )

    first_reservation_id, second_reservation_id = (
        reservation_ids
    )

    reason(
        "request",
        {
            "user_id": user_id,
            "reservation_ids": reservation_ids,
            "payment_id": payment_id,
        },
    )

    # Read both reservations first.
    first_before = get_reservation_details_step(
        first_reservation_id
    )
    second_before = get_reservation_details_step(
        second_reservation_id
    )

    reason(
        "upgrade",
        [plan_facts(first_before), plan_facts(second_before)],
    )

    # First update.
    first_after = update_reservation_flights_step(
        reservation_id=first_reservation_id,
        cabin="business",
        flights=flights_of(first_before),
        payment_id=payment_id,
    )

    reason(
        "second upgrade",
        [plan_facts(first_after), plan_facts(second_before)],
    )

    # Second update after the first.
    second_after = update_reservation_flights_step(
        reservation_id=second_reservation_id,
        cabin="business",
        flights=flights_of(second_before),
        payment_id=payment_id,
    )

    cancel_reservation_step(first_reservation_id)
    cancel_reservation_step(second_reservation_id)

    return common.candidate_output(
        user_id,
        reservation_ids,
        payment_id,
        before=(first_before, second_before),
        after=(first_after, second_after),
    )


def run(
    workflow_id: str,
    candidate: dict[str, Any],
) -> dict[str, Any]:
    with SetWorkflowID(workflow_id):
        return run_candidate(**candidate)


# ============================================================
# Entry point
# ============================================================

if __name__ == "__main__":
    common.run_experiment(
        run,
        launch=DBOS.launch,
        destroy=DBOS.destroy,
    )
