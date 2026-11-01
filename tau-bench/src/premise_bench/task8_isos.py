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

A run (run()) resets the business database, migrates the datasource's
tables on it, launches DBOS on a fresh system database, runs the manifest
in task8_common.run_workers and drops the system database; workflow IDs
are task8-plain-<run ID>-<request ID>. The business database must exist
when this module is imported (build-template creates it). From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m premise_bench.task8_isos --manifest manifest.json \\
        --run-id RUN --out results.json
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource

from premise_bench import task8_common as common


METHOD = "plain"

# A connection per worker plus the margin, for the largest run: no request
# waits for a pooled connection.
POOL_SIZE = common.MAX_WORKERS + common.POOL_MARGIN

ds = SQLAlchemyDatasource.create(
    common.database_url(common.TASK8_DATABASE),
    engine_kwargs={"pool_size": POOL_SIZE, "max_overflow": 0},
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

    return common.simulated_reasoning(stage, history)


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
) -> dict[str, Any]:
    """
    One run of the manifest in this process. The business database is left
    as the run ended, for business_check and consistency_check. Returns
    run_workers' records and batch duration, and each workflow's DBOS
    status.
    """

    common.reset_business_database()
    ds.engine.dispose()
    ds.run_migrations()
    system_url = common.create_system_database(METHOD, run_id)
    try:
        DBOS(config={
            "name": "task8-plain",
            "system_database_url": system_url,
            "sys_db_pool_size": POOL_SIZE,
            "log_level": os.environ.get("DBOS_LOG_LEVEL", "WARNING"),
        })
        DBOS.launch()
        try:
            outcome = common.run_workers(
                manifest,
                lambda req: execute_logical_request(req, run_id),
                deadline,
            )
            outcome["workflows"] = {
                req["request_id"]: DBOS.get_workflow_status(workflow_id(run_id, req)).status
                for req in manifest["requests"]
            }
        finally:
            DBOS.destroy()
            ds.engine.dispose()
    finally:
        common.drop_system_database(system_url)
    return {"method": METHOD, "run_id": run_id, **outcome}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--deadline", type=float, default=common.DEADLINE_SECONDS)
    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text())
    result = run(manifest, args.run_id, args.deadline)
    result["business_check"] = common.business_check(
        common.TASK8_DATABASE, manifest, result["records"]
    )
    result["consistency_check"] = common.consistency_check(
        common.TASK8_DATABASE, result["records"]
    )
    args.out.write_text(json.dumps(result, indent=2, default=str))
    outcomes = sorted({r["outcome"] for r in result["records"]})
    print(
        f"{METHOD} {args.run_id}: {len(result['records'])} requests "
        f"({', '.join(f'{o} {sum(r['outcome'] == o for r in result['records'])}' for o in outcomes)}), "
        f"batch {result['batch_seconds']:.2f} s, business problems "
        f"{len(result['business_check'])}, inconsistent {len(result['consistency_check'])}"
    )


if __name__ == "__main__":
    main()
