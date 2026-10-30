from decimal import Decimal

from agents import function_tool, RunContextWrapper, RunHooks
from dbos import DBOS
from pydantic import BaseModel, Field

from connect import connect_db
from primitives.order import new_order
from tpcc_context import TPCCContext


# ============================================================
# Debug Hooks
# ============================================================

class DebugHooks(RunHooks):

    async def on_tool_start(self, context, agent, tool):
        print(
            f"[TOOL START] {tool.name}",
            flush=True,
        )

    async def on_tool_end(self, context, agent, tool, result):
        print(
            f"[TOOL END] {tool.name}: {str(result)[:500]}",
            flush=True,
        )


# ============================================================
# Database Helpers
# ============================================================

def query_all(conn, sql, params=()):
    cursor = conn.cursor(dictionary=True)

    try:
        cursor.execute(sql, params)
        return cursor.fetchall()
    
    except BaseException:
        raise



def execute_read(query_fn, conn, *args):
    """
    Execute a read in its own short-lived DB transaction.

    No transaction is held across LLM calls.
    """

    try:
        result = query_fn(conn, *args)
        return result

    except BaseException:
        raise




# ============================================================
# Step 1: Get Latest Pending Order
# ============================================================


def read_latest_pending_order_step(
    conn,
    warehouse_id: int,
    district_id: int,
    customer_id: int,
) -> dict:

    def query(conn):

        rows = query_all(
            conn,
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
                warehouse_id,
                district_id,
                customer_id,
            ),
        )

        return {
            "order": rows[0] if rows else None
        }

    return execute_read(query, conn)


@function_tool
def get_latest_pending_order(
    ctx: RunContextWrapper[TPCCContext],
) -> dict:
    """Find the customer's latest pending order."""

    state = ctx.context

    return read_latest_pending_order_step(
        state.conn,
        state.warehouse_id,
        state.district_id,
        state.customer_id,
    )


# ============================================================
# Step 2: Get Order Lines
# ============================================================


def read_order_lines_step(
    conn,
    warehouse_id: int,
    district_id: int,
    order_id: int,
) -> dict:

    def query(conn):

        rows = query_all(
            conn,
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
                warehouse_id,
                district_id,
                order_id,
            ),
        )

        total = sum(
            (
                Decimal(str(row["historical_line_amount"]))
                for row in rows
            ),
            Decimal("0"),
        )

        return {
            "order_id": order_id,
            "lines": [
                {
                    **row,
                    "historical_line_amount": str(
                        row["historical_line_amount"]
                    ),
                    "current_unit_price": str(
                        row["current_unit_price"]
                    ),
                }
                for row in rows
            ],
            "original_budget": str(total),
        }

    return execute_read(query, conn)


@function_tool
def get_order_lines(
    ctx: RunContextWrapper[TPCCContext],
    order_id: int,
) -> dict:
    """Get order lines, quantities, prices, and order total."""

    state = ctx.context

    return read_order_lines_step(
        state.conn,
        state.warehouse_id,
        state.district_id,
        order_id,
    )


# ============================================================
# Step 3: Get Item Details
# ============================================================


def read_item_details_step(
    conn,
    item_id: int,
) -> dict:

    def query(conn):

        rows = query_all(
            conn,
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

    return execute_read(query, conn)


@function_tool
def get_item_details(
    ctx: RunContextWrapper[TPCCContext],
    item_id: int,
) -> dict:
    """Get the current price and name of an item."""
    state = ctx.context
    return read_item_details_step(state.conn, item_id)

# ============================================================
# Step 4: Find Alternative Warehouses
# ============================================================

def stock_level(quantity: int) -> str:
    if quantity >= 50:
        return "high"
    elif quantity >= 20:
        return "medium"
    return "low"



def find_alternative_warehouses_step(
    conn,
    item_id: int,
    excluded_warehouse_id: int,
    warehouse_ids: list[int],
) -> dict:

    candidate_ids = list(dict.fromkeys(
        wid for wid in warehouse_ids
        if wid != excluded_warehouse_id
    ))

    if not candidate_ids:
        return {"warehouses": []}

    # Use two placeholders even when one warehouse is selected.
    if len(candidate_ids) == 1:
        candidate_ids.append(candidate_ids[0])

    def query(conn):
        rows = query_all(
            conn,
            """
            SELECT
                s.s_w_id AS warehouse_id,
                s.s_i_id AS item_id,
                s.s_quantity AS stock_quantity
            FROM stock s
            WHERE s.s_i_id = ?
              AND s.s_w_id <> ?
              AND s.s_w_id IN (?, ?)
            ORDER BY s.s_w_id
            """,
            (
                item_id,
                excluded_warehouse_id,
                candidate_ids[0],
                candidate_ids[1],
            ),
        )

        return {
            "warehouses": [
                {
                    "warehouse_id": row["warehouse_id"],
                    "item_id": row["item_id"],
                    "stock_level": stock_level(
                        row["stock_quantity"]
                    ),
                }
                for row in rows
            ],
        }

    return execute_read(query, conn)


@function_tool
def find_alternative_warehouses(
    ctx: RunContextWrapper[TPCCContext],
    item_id: int,
    warehouse_ids: list[int],
) -> dict:
    """
    Check stock availability for an item in selected
    alternative warehouses.

    Returns each warehouse's inventory level:
    high (50 or more), medium (20 to 49), or
    low (under 20).

    Args:
        item_id: The item to investigate.
        warehouse_ids: Warehouse IDs selected by
            the agent. Choose at most 2 alternative
            warehouses, excluding the home warehouse.
    """

    if not 1 <= len(warehouse_ids) <= 2:
        return {
            "error": "Choose 1 or 2 warehouse IDs."
        }

    state = ctx.context

    return find_alternative_warehouses_step(
        state.conn,
        item_id=item_id,
        excluded_warehouse_id=state.warehouse_id,
        warehouse_ids=warehouse_ids,
    )

# ============================================================
# Step 5: Place New Order
# ============================================================

class OrderItem(BaseModel):
    item_id: int
    supply_warehouse_id: int
    quantity: int = Field(ge=1, le=10)



def place_new_order_step(
    conn,
    warehouse_id: int,
    district_id: int,
    customer_id: int,
    items: list[dict],
) -> dict:
    """
    Execute a standard TPC-C NewOrder operation.

    The NewOrder primitive executes within one short
    PostgreSQL transaction, committed before returning.
    """

   

    try:
        result = new_order(
            conn,
            warehouse_id=warehouse_id,
            district_id=district_id,
            customer_id=customer_id,
            items=[
                (
                    item["item_id"],
                    item["supply_warehouse_id"],
                    item["quantity"],
                )
                for item in items
            ],
        )



        return {
            "status": "COMMITTED",
            "result": str(result),
        }

    except BaseException:
        raise



@function_tool
def place_new_order(
    ctx: RunContextWrapper[TPCCContext],
    items: list[OrderItem],
) -> dict:
    """
    Place a new order using the standard TPC-C NewOrder
    operation. The operation commits independently.
    """

    state = ctx.context
    try:
        if state.order_created:
            return {
                "status": "REJECTED",
                "reason": "An order has already been created.",
            }

        if not 5 <= len(items) <= 15:
            return {
                "status": "REJECTED",
                "reason": "TPC-C requires 5 to 15 order lines.",
            }

        if any(not 1 <= x.quantity <= 10 for x in items):
            return {
                "status": "REJECTED",
                "reason": "Each quantity must be between 1 and 10.",
            }

        # Keep the original experiment's alternative-warehouse rule.
        if any(
            x.supply_warehouse_id == state.warehouse_id
            for x in items
        ):
            return {
                "status": "REJECTED",
                "reason": "Use alternative supply warehouses.",
            }

        result = place_new_order_step(
            state.conn,
            warehouse_id=state.warehouse_id,
            district_id=state.district_id,
            customer_id=state.customer_id,
            items=[
                {
                    "item_id": x.item_id,
                    "supply_warehouse_id": x.supply_warehouse_id,
                    "quantity": x.quantity,
                }
                for x in items
            ],
        )

        state.order_created = True
        state.new_order_result = result

        return result
    except BaseException as exc:
        print(
            "[place_new_order_step ERROR] "
            f"{type(exc).__name__}: {exc!r}",
            flush=True,
        )
        raise


# ============================================================
# Get Latest Order
# ============================================================


def read_latest_order_step(
    conn,
    warehouse_id: int,
    district_id: int,
    customer_id: int,
) -> dict:
    """
    Find the customer's latest order regardless of whether
    it is pending or completed.
    """

    def query(conn):
        rows = query_all(
            conn,
            """
            SELECT
                o.o_w_id AS warehouse_id,
                o.o_d_id AS district_id,
                o.o_id AS order_id,
                o.o_c_id AS customer_id,
                o.o_entry_d AS entry_date,
                o.o_carrier_id AS carrier_id,
                CASE
                    WHEN no.no_o_id IS NOT NULL
                    THEN 1
                    ELSE 0
                END AS is_pending
            FROM orders o
            LEFT JOIN new_order no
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
                warehouse_id,
                district_id,
                customer_id,
            ),
        )

        if not rows:
            return {
                "order": None,
            }

        order = rows[0]

        if order["entry_date"] is not None:
            order["entry_date"] = str(
                order["entry_date"]
            )

        order["is_pending"] = bool(
            order["is_pending"]
        )

        return {
            "order": order,
        }

    return execute_read(query, conn)


@function_tool
def get_latest_order(
    ctx: RunContextWrapper[TPCCContext],
) -> dict:
    """
    Find the customer's latest order, whether pending
    or completed.
    """

    state = ctx.context

    return read_latest_order_step(
        state.conn,
        warehouse_id=state.warehouse_id,
        district_id=state.district_id,
        customer_id=state.customer_id,
    )