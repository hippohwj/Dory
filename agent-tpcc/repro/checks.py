"""Checks of the business database after a run.

consistency    the TPC-C consistency conditions that NewOrder can break
               (clause 3.3.2, conditions 2 to 4) and the stock counters:
               an order ID taken twice or skipped, an order without all of
               its lines, a stock update lost or applied twice
agent_order    the customer's orders since the load: exactly the one the
               workflow reported, with the lines it reported, or none when
               it placed none
dory_status    Dory's row for the workflow in dory_meta.workflow_status

Each returns the problems it found, as sentences; none means it passed.
"""

from __future__ import annotations

from typing import Any

import psycopg

from tpcc_schema import CUSTOMERS, psycopg_url


def consistency(conn: psycopg.Connection) -> list[str]:
    problems = []
    for w, d, next_o_id, max_o_id, max_no_o_id in conn.execute(
        """
        SELECT d_w_id, d_id, d_next_o_id,
               (SELECT max(o_id) FROM orders WHERE o_w_id = d_w_id AND o_d_id = d_id),
               (SELECT max(no_o_id) FROM new_order WHERE no_w_id = d_w_id AND no_d_id = d_id)
        FROM district ORDER BY 1, 2
        """
    ):
        if not next_o_id - 1 == max_o_id == max_no_o_id:
            problems.append(
                f"condition 2 fails on (W{w}, D{d}): d_next_o_id {next_o_id}, "
                f"max o_id {max_o_id}, max no_o_id {max_no_o_id}"
            )
    for w, d, span, count in conn.execute(
        "SELECT no_w_id, no_d_id, max(no_o_id) - min(no_o_id) + 1, count(*)"
        " FROM new_order GROUP BY 1, 2 ORDER BY 1, 2"
    ):
        if span != count:
            problems.append(
                f"condition 3 fails on (W{w}, D{d}): new_order spans {span} IDs, has {count} rows"
            )
    for w, d, ol_cnt, lines in conn.execute(
        """
        SELECT o_w_id, o_d_id, sum(o_ol_cnt),
               (SELECT count(*) FROM order_line WHERE ol_w_id = o_w_id AND ol_d_id = o_d_id)
        FROM orders GROUP BY 1, 2 ORDER BY 1, 2
        """
    ):
        if ol_cnt != lines:
            problems.append(
                f"condition 4 fails on (W{w}, D{d}): sum(o_ol_cnt) {ol_cnt}, {lines} order lines"
            )
    # The load leaves the stock counters at 0 and its orders' IDs at or
    # under CUSTOMERS, so the counters add up the lines written since.
    counters = conn.execute(
        "SELECT sum(s_ytd), sum(s_order_cnt), sum(s_remote_cnt) FROM stock"
    ).fetchone()
    lines = conn.execute(
        "SELECT coalesce(sum(ol_quantity), 0), count(*),"
        " count(*) FILTER (WHERE ol_supply_w_id <> ol_w_id)"
        " FROM order_line WHERE ol_o_id > %s",
        (CUSTOMERS,),
    ).fetchone()
    if tuple(counters) != tuple(lines):
        problems.append(
            "stock counters (s_ytd, s_order_cnt, s_remote_cnt) are "
            f"{tuple(counters)}, the order lines since the load add up to {tuple(lines)}"
        )
    return problems


def agent_order(conn: psycopg.Connection, w: int, d: int, c: int,
                result: dict[str, Any] | None) -> list[str]:
    problems = []
    placed = [
        o_id for (o_id,) in conn.execute(
            "SELECT o_id FROM orders WHERE o_w_id = %s AND o_d_id = %s AND o_c_id = %s"
            " AND o_id > %s ORDER BY o_id",
            (w, d, c, CUSTOMERS),
        )
    ]
    reported = [result["order_id"]] if result and result.get("order_id") is not None else []
    if placed != reported:
        problems.append(f"customer {c} has new orders {placed}, the workflow reported {reported}")
        return problems
    if not reported:
        return problems
    order = result["new_order"]
    o_id = reported[0]
    lines = [
        tuple(row) for row in conn.execute(
            "SELECT ol_number, ol_i_id, ol_supply_w_id, ol_quantity FROM order_line"
            " WHERE ol_w_id = %s AND ol_d_id = %s AND ol_o_id = %s ORDER BY ol_number",
            (w, d, o_id),
        )
    ]
    expected = [
        (line["line_number"], line["item_id"], line["supply_warehouse_id"], line["quantity"])
        for line in order["order_lines"]
    ]
    if lines != expected:
        problems.append(f"order {o_id} has lines {lines}, the workflow reported {expected}")
    ol_cnt, all_local = conn.execute(
        "SELECT o_ol_cnt, o_all_local FROM orders WHERE o_w_id = %s AND o_d_id = %s AND o_id = %s",
        (w, d, o_id),
    ).fetchone()
    if ol_cnt != len(expected) or bool(all_local) != order["all_local"]:
        problems.append(
            f"order {o_id} has o_ol_cnt {ol_cnt}, o_all_local {all_local}; the workflow "
            f"reported {len(expected)} lines, all_local {order['all_local']}"
        )
    if conn.execute(
        "SELECT count(*) FROM new_order WHERE no_w_id = %s AND no_d_id = %s AND no_o_id = %s",
        (w, d, o_id),
    ).fetchone()[0] != 1:
        problems.append(f"order {o_id} is not in new_order")
    return problems


def dory_status(conn: psycopg.Connection, workflow_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT status, error_reason, attempts_used, step_executions_used"
        " FROM dory_meta.workflow_status WHERE workflow_id = %s",
        (workflow_id,),
    ).fetchone()
    if row is None:
        return None
    status, reason, attempts, executions = row
    return {"status": status, "error_reason": reason, "attempts_used": attempts,
            "step_executions_used": executions}


def check_run(url: str, w: int, d: int, c: int, workflow_id: str,
              result: dict[str, Any] | None) -> dict[str, Any]:
    """All checks of one run, after its writers stopped."""
    with psycopg.connect(psycopg_url(url)) as conn:
        problems = consistency(conn) + agent_order(conn, w, d, c, result)
        status = dory_status(conn, workflow_id)
    committed = result is not None
    if status is None or (status["status"] == "SUCCESS") != committed:
        problems.append(f"dory_meta.workflow_status is {status}, the workflow "
                        f"{'returned' if committed else 'failed'}")
    return {"problems": problems, "dory_status": status}
