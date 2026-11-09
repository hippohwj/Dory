"""
Task 8 on plain DBOS, beside task7_isos.py: the dory-dbos package with no
Dory configuration. Each tool call is its own short transaction
(@ds.transaction(), SERIALIZABLE by default, which DBOS reruns on a
serialization failure) and each reasoning call a DBOS step between them;
the workflow is task8_common.task8_body.

Every tool transaction starts with enforce_deadline(): DeadlineExceeded
once the request's deadline has passed, else statement_timeout set to the
time left, so DBOS's rerun loop and a statement blocked on a lock both
stop at the deadline.

A run (run(), through task8_common.run_on_dbos) resets the business
database, migrates the datasource's tables on it, launches DBOS on a
fresh system database, runs the manifest in task8_common.run_workers and
drops the system database; workflow IDs are task8-plain-<run ID>-<request
ID>. The business database must exist when this module is imported
(build-template creates it). From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m premise_bench.task8_isos --manifest manifest.json \\
        --run-id RUN --out results.json
"""

from __future__ import annotations

from typing import Any

from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource

from premise_bench import task8_common as common


METHOD = "plain"

ds = SQLAlchemyDatasource.create(
    common.database_url(common.TASK8_DATABASE),
    engine_kwargs={"pool_size": common.POOL_SIZE, "max_overflow": 0},
)


# ============================================================
# Database steps: one short transaction each
# ============================================================

def _tool(name: str, **args: Any) -> Any:
    session = ds.sql_session()
    common.count_tool_attempt(name)
    common.enforce_deadline(session)
    return common.TOOLS[name](session, **args)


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
    # Conditional decrement, certificate, reservation rows and booking_audit,
    # in this one transaction.
    return _tool("book_reservation", args=args, request_id=request_id, booking_id=booking_id)


TOOLS = {
    "get_user_details": get_user_details,
    "get_reservation_details": get_reservation_details,
    "search_direct_flight": search_direct_flight,
    "book_reservation": book_reservation,
}


# ============================================================
# Reasoning step and workflow
# ============================================================

@DBOS.step()
def reason(stage: str, history: list[list[Any]]) -> dict[str, Any]:
    """A checkpointed DBOS step that runs between transactions and holds no locks."""

    return common.reasoning_call(stage, history)


@DBOS.workflow()
def run_request(req: dict[str, Any]) -> dict[str, Any]:
    return common.task8_body(
        req,
        db=lambda name, **args: TOOLS[name](**args),
        reason=reason,
    )


def workflow_id(run_id: str, req: dict[str, Any]) -> str:
    return f"task8-{METHOD}-{run_id}-{req['request_id']}"


def execute_logical_request(req: dict[str, Any], run_id: str) -> dict[str, Any]:
    with SetWorkflowID(workflow_id(run_id, req)):
        return run_request(req)


# ============================================================
# A run
# ============================================================

def run(
    manifest: dict[str, Any],
    run_id: str,
    deadline: float = common.DEADLINE_SECONDS,
    b_oltp: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One run of the manifest in this process (task8_common.run_on_dbos), with b_oltp beside it when given."""

    return common.run_on_dbos(
        METHOD,
        ds,
        manifest,
        run_id,
        execute=lambda req: execute_logical_request(req, run_id),
        workflow_id=lambda req: workflow_id(run_id, req),
        deadline=deadline,
        retry_units="tools",
        b_oltp=b_oltp,
    )


if __name__ == "__main__":
    common.method_cli(METHOD, run, __doc__.splitlines()[1])
