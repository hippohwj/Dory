"""The reference's correctness checks, separate from performance: receipts
against commits, both hot counters against the committed increments, each
committed foreground tool call replayed on τ²'s in-memory tools, and the
foreground's database goals. τ²'s own reward is not scored: its gold
answers assume a fixed database, which this concurrent workload changes."""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from tau2.domains.airline.data_model import FlightDB
from tau2.domains.airline.tools import AirlineTools
from tau2.environment.environment import Environment

from .. import airline
from . import workload
from .context import Run


def receipts(run: Run, method: Any, conn: Any) -> set[str]:
    """The workflows the method recorded as committed: Dory's SUCCESS rows
    of the run's tenant."""
    logical = {method.dory_id(w): w for w in workload.workflow_ids(run.params)}
    rows = conn.execute(
        sa.text("SELECT workflow_id FROM dory_meta.workflow_status"
                " WHERE tenant_id = :t AND status = 'SUCCESS'"), {"t": run.tenant})
    return {logical.get(row[0], row[0]) for row in rows}


def replay(audit: dict[str, Any], tool: dict[str, Any]) -> bool:
    """A committed tool call against τ²'s own tools on the rows it read."""
    db = FlightDB.model_validate(audit["before"])
    try:
        content, error = Environment.to_json_str(AirlineTools(db).use_tool(audit["name"], **audit["arguments"])), False
    except Exception as exc:  # τ²'s get_response answers any exception of a tool
        content, error = f"Error: {exc}", True
    return (audit["name"] == tool["name"] and content == tool["content"] and error == tool["error"]
            and db.model_dump() == audit["after"])


def _changed(audits: list[dict[str, Any]], read: Any) -> int:
    """How much the foreground's own tool calls changed a counter."""
    total = 0
    for a in audits:
        before, after = read(a["before"]), read(a["after"])
        if before is not None and after is not None:
            total += after - before
    return total


def _price(db: dict[str, Any]) -> Any:
    date = db["flights"].get(workload.FLIGHT["flight_number"], {}).get("dates", {}).get(workload.FLIGHT["date"])
    return (date or {}).get("prices", {}).get("business")


def _bags(db: dict[str, Any]) -> Any:
    return db["reservations"].get(workload.RESERVATION, {}).get("total_baggages")


def evaluate(run: Run, method: Any, records: list[dict[str, Any]], engine: Any, template: str) -> dict[str, Any]:
    t, base = run.tables, airline.tables(template)
    committed = {r["workflow_id"] for r in records if r["outcome"] == "committed"}
    foreground = next(r for r in records if r["workflow_id"] == workload.FOREGROUND)
    tools = (foreground["output"] or {}).get("tools", []) if foreground["outcome"] == "committed" else []
    audits = run.audits.committed() if tools else []
    with engine.connect() as conn:
        recorded = receipts(run, method, conn)
        expected_price = workload.read_counter(conn, base, 0) + _changed(audits, _price)
        expected_bags = workload.read_counter(conn, base, 1) + _changed(audits, _bags)
        for r in records:
            if r["workflow_id"] in committed and r["workflow_id"] != workload.FOREGROUND:
                if r["output"]["column"] == "price_business":
                    expected_price += r["output"]["delta"]
                else:
                    expected_bags += r["output"]["delta"]
        actual_price = workload.read_counter(conn, t, 0)
        actual_bags = workload.read_counter(conn, t, 1)
        goals = {}
        for rid in ("XEHM4B", workload.RESERVATION):
            row = conn.execute(sa.select(t.reservations.c.status, t.reservations.c.cabin)
                               .where(t.reservations.c.reservation_id == rid)).one()
            paid = conn.execute(sa.select(sa.func.coalesce(sa.func.sum(t.reservation_payments.c.amount), 0))
                                .where(t.reservation_payments.c.reservation_id == rid)).scalar_one()
            goals[rid] = {"cancelled": row.status == "cancelled", "cabin": row.cabin, "net_payment": int(paid)}
    replays = [replay(a, tool) for a, tool in zip(audits, tools)]
    tool_ok = len(audits) == len(tools) and all(replays)
    receipts_ok = recorded == committed
    counters_ok = actual_price == expected_price and actual_bags == expected_bags
    return {
        "receipts_match": receipts_ok,
        "no_lost_updates": counters_ok,
        "tool_replay_matches": tool_ok,
        "tool_replay_count": len(replays),
        "concurrency_checks_pass": receipts_ok and counters_ok and tool_ok,
        "foreground_database_goals": foreground["outcome"] == "committed"
        and all(g["cancelled"] and g["net_payment"] == 0 for g in goals.values())
        and goals["XEHM4B"]["cabin"] == "business",
        "reservation_outcomes": goals,
        "expected_price": expected_price, "actual_price": actual_price,
        "expected_baggages": expected_bags, "actual_baggages": actual_bags,
        "tau2_reward": None,
    }
