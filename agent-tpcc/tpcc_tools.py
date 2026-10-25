
from agents import function_tool, RunContextWrapper
from primitives.order import new_order
from tpcc_context import TPCCContext


from agents import RunHooks

class DebugHooks(RunHooks):
    async def on_tool_start(self, context, agent, tool):
        print(f"[TOOL START] {tool.name}", flush=True)

    async def on_tool_end(self, context, agent, tool, result):
        print(f"[TOOL END] {tool.name}: {str(result)[:500]}", flush=True)
        
def query_all(conn, sql, params=()):
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(sql, params)
        return cursor.fetchall()
    finally:
              cursor.close()


@function_tool
def get_latest_pending_order(
    ctx: RunContextWrapper[TPCCContext],
) -> dict:
    """Find the customer's latest pending order."""
    state = ctx.context

    rows = query_all(
        state.conn,
        """
        SELECT
            o.o_w_id AS warehouse_id,
            o.o_d_id AS district_id,
            o.o_id AS order_id,
            o.o_c_id AS customer_id
        FROM orders o
        JOIN new_order no
          ON no.no_w_id = o.o_w_id
         AND no.no_d_id = o.o_d_id
         AND no.no_o_id = o.o_id
        WHERE o.o_w_id = ?
          AND o.o_d_id = ?
          AND o.o_c_id = ?
        ORDER BY o.o_id DESC
        LIMIT 1
        """,
        (
            state.warehouse_id,
            state.district_id,
            state.customer_id,
        ),
    )

    return {"order": rows[0] if rows else None}

import traceback

from pydantic import BaseModel

class OrderItem(BaseModel):
    item_id: int
    supply_warehouse_id: int
    quantity: int

@function_tool
def place_new_order(
    ctx: RunContextWrapper[TPCCContext],
    items: list[OrderItem],
) -> dict:
    state = ctx.context

 

    if not 5 <= len(items) <= 15:
        return {
            "status": "REJECTED",
            "reason": "TPC-C requires 5 to 15 items",
        }

    if any(not 1 <= x.quantity <= 10 for x in items):
        return {
            "status": "REJECTED",
            "reason": "Each quantity must be between 1 and 10",
        }

    if any(x.supply_warehouse_id == state.warehouse_id for x in items):
        return {
            "status": "REJECTED",
            "reason": "Use alternative supply warehouses",
        }

    result = new_order(
        state.conn,
        warehouse_id=state.warehouse_id,
        district_id=state.district_id,
        customer_id=state.customer_id,
        items=[
            (x.item_id, x.supply_warehouse_id, x.quantity)
            for x in items
        ],
    )

    state.order_created = True
    state.new_order_result = result

    return {"status": "STAGED", "result": str(result)}

@function_tool
def find_alternative_warehouses(
    ctx: RunContextWrapper[TPCCContext],
    item_id: int,
    excluded_warehouse_id: int,
) -> dict:
    """Find other warehouses that hold the requested item."""
    rows = query_all(
        ctx.context.conn,
        """
        SELECT
            s.s_w_id AS warehouse_id,
            s.s_i_id AS item_id,
            s.s_quantity AS stock_quantity
        FROM stock s
        WHERE s.s_i_id = ?
          AND s.s_w_id <> ?
        ORDER BY s.s_quantity DESC, s.s_w_id
        """,
        (item_id, excluded_warehouse_id),
    )

    return {"warehouses": rows}





from decimal import Decimal

@function_tool
def get_order_lines(
    ctx: RunContextWrapper[TPCCContext],
    order_id: int,
) -> dict:
    """Get the order lines, quantities, prices, and original order total."""
    state = ctx.context

    rows = query_all(
        state.conn,
        """
        SELECT
            ol.ol_number AS line_number,
            ol.ol_i_id AS item_id,
            i.i_name AS item_name,
            ol.ol_quantity AS quantity,
            ol.ol_supply_w_id AS supply_warehouse_id,
            ol.ol_amount AS historical_line_amount,
            i.i_price AS current_unit_price
        FROM order_line ol
        JOIN item i
          ON i.i_id = ol.ol_i_id
        WHERE ol.ol_w_id = ?
          AND ol.ol_d_id = ?
          AND ol.ol_o_id = ?
        ORDER BY ol.ol_number
        """,
        (
            state.warehouse_id,
            state.district_id,
            order_id,
        ),
    )

    total = sum(
        (Decimal(str(row["historical_line_amount"])) for row in rows),
        Decimal("0"),
    )

    return {
        "order_id": order_id,
        "lines": [
            {
                **row,
                "historical_line_amount": str(row["historical_line_amount"]),
                "current_unit_price": str(row["current_unit_price"]),
            }
            for row in rows
        ],
        "original_budget": str(total),
    }
    
    
    
@function_tool
def get_item_details(
    ctx: RunContextWrapper[TPCCContext],
    item_id: int,
) -> dict:
    """Get the current price and name of an item."""
    rows = query_all(
        ctx.context.conn,
        """
        SELECT
            i_id AS item_id,
            i_name AS item_name,
            i_price AS unit_price
        FROM item
        WHERE i_id = ?
        """,
        (item_id,),
    )

    if not rows:
        return {"item": None}

    item = rows[0]
    item["unit_price"] = str(item["unit_price"])

    return {"item": item}