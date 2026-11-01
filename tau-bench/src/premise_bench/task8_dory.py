"""
Task 8 on Dory on DBOS, beside task7_dory.py: dory and dory-facts. The
same dory-dbos package as plain and long-ssi, with Dory configured. The
workflow is @DBOS.workflow(dory=True): the tools are db steps
(@ds.transaction(), on Dory's session; Dory runs them in transactions that
are rolled back, replays them in validate and commits the run there), the
reasoning calls compute steps (@DBOS.step(dory=True)); Dory owns
speculation, validation and repair, and the business functions never
commit. dory and dory-facts differ only in the view task8_body passes to the
reasoning calls: the whole history, or facts_view's projection of the
search.

Dory's limits: deadline_seconds is the request deadline, so Dory's own
deadline ends a request when the harness's would; max_attempts,
max_step_executions and progress_stall_seconds are raised so that none of
them ends a request before it; the others keep Dory's defaults. run()
records the runtime's effective limits.

A business rejection raised inside a db step reaches the workflow as
dory.StepError, built from canonical fields only; db() turns one whose
category is BookingRejected back into BookingRejected, so task8_body ends
the request as rejected. Each record carries Dory's event counts
(task7_dory_common.DoryEvents: validates, conflicts, deviations, repairs,
attempts, reasoning steps run and reused). Workflow IDs are
task8-<variant>-<run ID>-<request ID>. The business database must exist
when this module is imported (build-template creates it). From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m premise_bench.task8_dory --variant dory --manifest manifest.json \\
        --run-id RUN --out results.json
"""

from __future__ import annotations

import dataclasses
from typing import Any

from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from dory import StepError

from premise_bench import task8_common as common
from premise_bench.task7_dory_common import count_dory_events


VARIANTS = ("dory", "dory-facts")

BUSINESS_URL = common.database_url(common.TASK8_DATABASE)

ds = SQLAlchemyDatasource.create(
    BUSINESS_URL,
    engine_kwargs={"pool_size": common.POOL_SIZE, "max_overflow": 0},
)


def dory_settings(deadline: float) -> dict[str, Any]:
    """DBOSConfig["dory"] for a run: the request deadline, limits that never end a request first."""

    return {
        "database_url": BUSINESS_URL,
        "tenant_id": "task8",
        "engine_kwargs": {"pool_size": common.POOL_SIZE, "max_overflow": 0},
        "deadline_seconds": deadline,
        "max_attempts": 1000,
        "max_step_executions": 100_000,
        "progress_stall_seconds": deadline,
    }


# ============================================================
# Db steps and compute steps
# ============================================================

def _tool(name: str, **args: Any) -> Any:
    common.count_tool_attempt(name)  # every execution: prepare, repair, validate
    return common.TOOLS[name](ds.sql_session(), **args)


@ds.transaction()
def get_user_details(user_id: str) -> dict[str, Any]:
    return _tool("get_user_details", user_id=user_id)


@ds.transaction()
def get_reservation_details(reservation_id: str) -> dict[str, Any]:
    return _tool("get_reservation_details", reservation_id=reservation_id)


@ds.transaction()
def search_direct_flight(origin: str, destination: str, date: str) -> list[dict[str, Any]]:
    return _tool("search_direct_flight", origin=origin, destination=destination, date=date)


@ds.transaction()
def book_reservation(args: dict[str, Any], request_id: str, booking_id: str) -> dict[str, Any]:
    return _tool("book_reservation", args=args, request_id=request_id, booking_id=booking_id)


TOOLS = {
    "get_user_details": get_user_details,
    "get_reservation_details": get_reservation_details,
    "search_direct_flight": search_direct_flight,
    "book_reservation": book_reservation,
}


def db(name: str, **args: Any) -> Any:
    try:
        return TOOLS[name](**args)
    except StepError as e:
        if e.error.category == common.BookingRejected.__name__:
            raise common.BookingRejected(e.error.message) from None
        raise


@DBOS.step(dory=True)
def reason(stage: str, history: list[list[Any]]) -> dict[str, Any]:
    """Dory records its input and output; repair reuses the output while the input is unchanged."""

    return common.simulated_reasoning(stage, history)


# ============================================================
# Workflows
# ============================================================

@DBOS.workflow(dory=True)
def run_request_dory(req: dict[str, Any]) -> dict[str, Any]:
    """Every reasoning call sees the whole history, exact seat counts included."""

    return common.task8_body(req, db=db, reason=reason)


@DBOS.workflow(dory=True)
def run_request_dory_facts(req: dict[str, Any]) -> dict[str, Any]:
    """The calls after the search see facts_view's projection of it."""

    return common.task8_body(req, db=db, reason=reason, view=common.facts_view)


WORKFLOWS = {"dory": run_request_dory, "dory-facts": run_request_dory_facts}


def workflow_id(variant: str, run_id: str, req: dict[str, Any]) -> str:
    return f"task8-{variant}-{run_id}-{req['request_id']}"


def execute_logical_request(req: dict[str, Any], variant: str, run_id: str) -> dict[str, Any]:
    with SetWorkflowID(workflow_id(variant, run_id, req)):
        return WORKFLOWS[variant](req)


# ============================================================
# A run
# ============================================================

def effective_limits() -> dict[str, Any]:
    """The running Dory runtime's limits, as it resolved its settings (no database URL)."""

    from dbos._dbos import _get_dbos_instance

    config = dataclasses.asdict(_get_dbos_instance()._dory_runtime.config)
    config.pop("database_url", None)
    config.pop("engine_kwargs", None)
    return {"dory_limits": config}


def run(
    manifest: dict[str, Any],
    run_id: str,
    deadline: float = common.DEADLINE_SECONDS,
    variant: str = "dory",
) -> dict[str, Any]:
    """One run of the manifest in this process (task8_common.run_on_dbos)."""

    events = []

    def on_launch() -> dict[str, Any]:
        events.append(count_dory_events())
        return effective_limits()

    return common.run_on_dbos(
        variant,
        ds,
        manifest,
        run_id,
        execute=lambda req: execute_logical_request(req, variant, run_id),
        workflow_id=lambda req: workflow_id(variant, run_id, req),
        deadline=deadline,
        dbos_config={"dory": dory_settings(deadline)},
        on_launch=on_launch,
        record_extra=lambda req: {"dory": events[0].of(workflow_id(variant, run_id, req))},
    )


if __name__ == "__main__":
    common.method_cli("dory", run, __doc__.splitlines()[1], variants=VARIANTS)
