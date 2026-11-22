"""
Task 8 on Dory on DBOS, beside task7_dory.py: dory and dory-facts. The
same dory-dbos package as plain and long-ssi, with Dory configured. The
workflow is @DBOS.workflow(dory=True): the tools are db steps
(@ds.transaction(), on Dory's session; Dory runs them in transactions that
are rolled back, replays them in validate and commits the run there), the
reasoning calls compute steps (@DBOS.step(dory=...), versioned by the
model behind them, task8_common.reasoning_version); Dory owns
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
attempts, reasoning steps run and reused; conflicts_unchanged: validate
conflicts after which the next validate found no deviation) and the
workflow's attempts and step executions from dory_meta.workflow_status.
Workflow IDs are
task8-<variant>-<run ID>-<request ID>. The business database must exist
when this module is imported (build-template creates it). From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m premise_bench.task8_dory --variant dory --manifest manifest.json \\
        --run-id RUN --out results.json
"""

from __future__ import annotations

import dataclasses
import logging
from collections import Counter
from typing import Any

import sqlalchemy as sa
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from dory import StepError

from premise_bench import task8_common as common
from premise_bench.task7_dory_common import DoryEvents, count_dory_events


VARIANTS = ("dory", "dory-facts")

BUSINESS_URL = common.database_url(common.TASK8_DATABASE)

ds = SQLAlchemyDatasource.create(
    BUSINESS_URL,
    engine_kwargs={"pool_size": common.POOL_SIZE, "max_overflow": 0},
)


# On SQL Server, whose SERIALIZABLE is lock-based, Dory's transactions outside
# V hold real locks and can deadlock with each other and with a V, and the
# server's deadlock monitor may take seconds to notice. A transaction outside
# V costs milliseconds to run again, so it gives up a lock wait after this
# long (Dory's default is 2 s) and whoever it stood in the way of goes on.
MSSQL_OUTSIDE_V_LOCK_TIMEOUT_MS = 200

# On SQL Server's memory-optimized tables (TASK8_MSSQL_TABLES=memory) Dory
# cannot see whether others committed, so it counts validations and a step's
# deviations instead of asking. Left alone, the counts would end an attempt
# after five validates, back to prepare and every reasoning call, and fail a
# step that deviated three times, though here both only mean contention.
MSSQL_MEMORY_LIMIT = 1_000_000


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
        **({"outside_v_lock_timeout_ms": MSSQL_OUTSIDE_V_LOCK_TIMEOUT_MS} if common.MSSQL else {}),
        **(
            {"max_validations": MSSQL_MEMORY_LIMIT, "max_step_deviations": MSSQL_MEMORY_LIMIT}
            if common.MSSQL_MEMORY else {}
        ),
        **common.DORY_EXTRA,  # an installed experiment's settings (task8_ablation); none otherwise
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


@DBOS.step(dory={"version": common.reasoning_version()})
def reason(stage: str, history: list[list[Any]]) -> dict[str, Any]:
    """
    Dory records its input and output; repair reuses the output while the
    input is unchanged. Its version names the model and the prompts
    (TASK8_LLM_*), which its code does not show.
    """

    return common.reasoning_call(stage, history)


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

class OrderedDoryEvents(DoryEvents):
    """DoryEvents that also keeps, per workflow, the order of the events it counts."""

    def __init__(self) -> None:
        super().__init__()
        self.order: dict[str, list[str]] = {}

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if not message.startswith("Dory "):
            return
        workflow_id = message.split(" ", 2)[1]
        counts = self.counts.setdefault(workflow_id, Counter())
        order = self.order.setdefault(workflow_id, [])
        for name, pattern in self.patterns.items():
            if pattern.search(message):
                counts[name] += 1
                order.append(name)

    def of(self, workflow_id: str) -> dict[str, int]:
        counts = super().of(workflow_id)
        with self.lock:
            order = list(self.order.get(workflow_id, []))
        counts["conflicts_unchanged"] = conflicts_unchanged(order)
        return counts


def conflicts_unchanged(order: list[str]) -> int:
    """
    Validate conflicts (40001 or 40P01 in V) after which Dory's next
    validate found no deviation before it committed or met another
    conflict: serialization failures without an observed result change.
    """

    unchanged = 0
    for i, name in enumerate(order):
        if name != "conflicts":
            continue
        for later in order[i + 1:]:
            if later == "deviations":
                break
            if later in ("conflicts", "commits", "repairs"):
                unchanged += 1
                break
    return unchanged


def ordered_dory_events() -> OrderedDoryEvents:
    """count_dory_events with OrderedDoryEvents: after DBOS.launch()."""

    dory_logger = logging.getLogger("dory")
    existing = next(
        (h for h in dory_logger.handlers if isinstance(h, OrderedDoryEvents)), None
    )
    # Sets the dory logger's levels; returns the existing handler (a
    # DoryEvents too) or adds a plain DoryEvents, which ours replaces.
    events = count_dory_events()
    if existing is not None:
        return existing
    dory_logger.removeHandler(events)
    ordered = OrderedDoryEvents()
    dory_logger.addHandler(ordered)
    return ordered


def workflow_budgets() -> dict[str, dict[str, Any]]:
    """Each task8 workflow's status, attempts and step executions, from Dory's status table."""

    engine = sa.create_engine(BUSINESS_URL)
    try:
        with engine.connect() as conn:
            rows = conn.execute(sa.text(
                "SELECT workflow_id, status, error_reason, attempts_used, "
                "step_executions_used, max_step_executions "
                "FROM dory_meta.workflow_status WHERE tenant_id = 'task8'"
            )).mappings().all()
    finally:
        engine.dispose()
    return {row["workflow_id"]: dict(row) for row in rows}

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
    b_oltp: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One run of the manifest in this process (task8_common.run_on_dbos), with b_oltp beside it when given."""

    events: list[OrderedDoryEvents] = []
    budgets: list[dict[str, dict[str, Any]]] = []

    def on_launch() -> dict[str, Any]:
        events.append(ordered_dory_events())
        return effective_limits()

    def record_extra(req: dict[str, Any]) -> dict[str, Any]:
        if not budgets:
            budgets.append(workflow_budgets())
        wid = workflow_id(variant, run_id, req)
        budget = budgets[0].get(wid, {})
        return {"dory": {
            **events[0].of(wid),
            "status": budget.get("status"),
            "error_reason": budget.get("error_reason"),
            "attempts_used": budget.get("attempts_used"),
            "step_executions": budget.get("step_executions_used"),
            "max_step_executions": budget.get("max_step_executions"),
        }}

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
        record_extra=record_extra,
        b_oltp=b_oltp,
    )


if __name__ == "__main__":
    common.method_cli("dory", run, __doc__.splitlines()[1], variants=VARIANTS)
