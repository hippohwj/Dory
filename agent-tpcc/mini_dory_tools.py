from __future__ import annotations

import os
from decimal import Decimal
from typing import Any

from agents import function_tool, RunContextWrapper, RunHooks
from dbos import SQLAlchemyDatasource
from pydantic import BaseModel, Field
from sqlalchemy import text

from tpcc_context import TPCCContext

# ============================================================
# Dory Datasource
# ============================================================

TPCC_DATABASE_URL = os.environ.get(
    "TPCC_DATABASE_URL",
    "postgresql+psycopg://junhaohu@localhost:5432/tpcc",
)

ds = SQLAlchemyDatasource.create(
    TPCC_DATABASE_URL
)


# ============================================================
# Debug Hooks
# ============================================================

class DebugHooks(RunHooks):

    async def on_tool_start(
        self,
        context,
        agent,
        tool,
    ):
        print(
            f"[TOOL START] {tool.name}",
            flush=True,
        )

    async def on_tool_end(
        self,
        context,
        agent,
        tool,
        result,
    ):
        print(
            f"[TOOL END] {tool.name}: "
            f"{str(result)[:500]}",
            flush=True,
        )


# ============================================================
# Step 1: Get Latest Pending Order
# ============================================================

@ds.transaction()
def read_latest_pending_order_step(
    warehouse_id: int,
    district_id: int,
    customer_id: int,
) -> dict:
    row = (
        ds.sql_session()
        .execute(
            text(
                """
                SELECT
                    o.o_w_id AS warehouse_id,
                    o.o_d_id AS district_id,
                    o.o_id AS order_id,
                    o.o_c_id AS customer_id
                FROM orders AS o
                JOIN new_order AS no
                  ON no.no_w_id = o.o_w_id
                 AND no.no_d_id = o.o_d_id
                 AND no.no_o_id = o.o_id
                WHERE o.o_w_id = :warehouse_id
                  AND o.o_d_id = :district_id
                  AND o.o_c_id = :customer_id
                ORDER BY o.o_id DESC
                LIMIT 1
                """
            ),
            {
                "warehouse_id": warehouse_id,
                "district_id": district_id,
                "customer_id": customer_id,
            },
        )
        .mappings()
        .one_or_none()
    )

    return {
        "order": (
            dict(row)
            if row is not None
            else None
        )
    }


@function_tool
async def get_latest_pending_order(
    ctx: RunContextWrapper[TPCCContext],
) -> dict:
    """Find the customer's latest pending order."""

    state = ctx.context

    return read_latest_pending_order_step(
        warehouse_id=state.warehouse_id,
        district_id=state.district_id,
        customer_id=state.customer_id,
    )


# ============================================================
# Step 2: Get Order Lines
# ============================================================

@ds.transaction()
def read_order_lines_step(
    warehouse_id: int,
    district_id: int,
    order_id: int,
) -> dict:
    rows = (
        ds.sql_session()
        .execute(
            text(
                """
                SELECT
                    ol.ol_number AS line_number,
                    ol.ol_i_id AS item_id,
                    i.i_name AS item_name,
                    ol.ol_quantity AS quantity,
                    ol.ol_supply_w_id
                        AS supply_warehouse_id,
                    ol.ol_amount
                        AS historical_line_amount,
                    i.i_price AS current_unit_price
                FROM order_line AS ol
                JOIN item AS i
                  ON i.i_id = ol.ol_i_id
                WHERE ol.ol_w_id = :warehouse_id
                  AND ol.ol_d_id = :district_id
                  AND ol.ol_o_id = :order_id
                ORDER BY ol.ol_number
                """
            ),
            {
                "warehouse_id": warehouse_id,
                "district_id": district_id,
                "order_id": order_id,
            },
        )
        .mappings()
        .all()
    )

    lines = [
        dict(row)
        for row in rows
    ]

    total = sum(
        (
            Decimal(
                str(
                    row[
                        "historical_line_amount"
                    ]
                )
            )
            for row in lines
        ),
        Decimal("0"),
    )

    for row in lines:
        row["historical_line_amount"] = str(
            row["historical_line_amount"]
        )
        row["current_unit_price"] = str(
            row["current_unit_price"]
        )

    return {
        "order_id": order_id,
        "lines": lines,
        "original_budget": str(total),
    }


@function_tool
async def get_order_lines(
    ctx: RunContextWrapper[TPCCContext],
    order_id: int,
) -> dict:
    """
    Get order lines, quantities, prices,
    and original order total.
    """

    state = ctx.context

    return read_order_lines_step(
        warehouse_id=state.warehouse_id,
        district_id=state.district_id,
        order_id=order_id,
    )


# ============================================================
# Step 3: Get Item Details
# ============================================================

@ds.transaction()
def read_item_details_step(
    item_id: int,
) -> dict:
    row = (
        ds.sql_session()
        .execute(
            text(
                """
                SELECT
                    i_id AS item_id,
                    i_name AS item_name,
                    i_price AS unit_price
                FROM item
                WHERE i_id = :item_id
                """
            ),
            {
                "item_id": item_id,
            },
        )
        .mappings()
        .one_or_none()
    )

    if row is None:
        return {
            "item": None,
        }

    item = dict(row)
    item["unit_price"] = str(
        item["unit_price"]
    )

    return {
        "item": item,
    }


@function_tool
async def get_item_details(
    ctx: RunContextWrapper[TPCCContext],
    item_id: int,
) -> dict:
    """Get the current price and name of an item."""

    return read_item_details_step(
        item_id=item_id,
    )


# ============================================================
# Item.py Logic
# ============================================================

@ds.transaction()
def read_item_info_step(
    warehouse_id: int,
    item_ids: list[int],
) -> list[dict]:
    """
    Replacement for primitives/item.py:get_item_info().

    This function is included here so item.py is no longer
    needed by the Dory tools.
    """

    result = []

    for item_id in item_ids:
        row = (
            ds.sql_session()
            .execute(
                text(
                    """
                    SELECT
                        i.i_id AS item_id,
                        i.i_name AS item_name,
                        i.i_price AS item_price,
                        s.s_quantity AS stock_quantity
                    FROM item AS i
                    JOIN stock AS s
                      ON s.s_i_id = i.i_id
                    WHERE i.i_id = :item_id
                      AND s.s_w_id = :warehouse_id
                    """
                ),
                {
                    "item_id": item_id,
                    "warehouse_id": warehouse_id,
                },
            )
            .mappings()
            .one_or_none()
        )

        if row is not None:
            result.append(
                {
                    "item_id": row["item_id"],
                    "name": row["item_name"],
                    "price": float(
                        row["item_price"]
                    ),
                    "stock": (
                        row["stock_quantity"]
                    ),
                }
            )

    return result


from sqlalchemy import text, bindparam

# ============================================================
# Step 4: Find Alternative Warehouses
# ============================================================

# The step returns each warehouse's stock level, not its quantity.
# Concurrent NewOrders on these stock rows change the quantity, and
# Dory validates what the workflow read: a changed result means the
# model calls after it run again before the workflow can commit. The
# level changes on far fewer of those NewOrders.

STOCK_LEVELS = ("high", "medium", "low")


def stock_level(quantity: int) -> str:
    if quantity >= 50:
        return "high"
    if quantity >= 20:
        return "medium"
    return "low"


@ds.transaction()
def find_alternative_warehouses_step(
    item_id: int,
    excluded_warehouse_id: int,
    warehouse_ids: list[int],
) -> dict:

    # Preserve the LLM-selected warehouse IDs.
    # Remove duplicates and the home warehouse.
    candidate_ids = list(dict.fromkeys(
        wid for wid in warehouse_ids
        if wid != excluded_warehouse_id
    ))

    if not candidate_ids:
        print(
            f"[EMPTY CANDIDATES] "
            f"item={item_id} "
            f"home={excluded_warehouse_id} "
            f"requested={warehouse_ids}",
            flush=True,
        )
        return {"warehouses": []}

    rows = (
        ds.sql_session()
        .execute(
            text(
                """
                SELECT
                    s.s_w_id AS warehouse_id,
                    s.s_i_id AS item_id,
                    s.s_quantity AS stock_quantity
                FROM stock AS s
                WHERE s.s_i_id = :item_id
                  AND s.s_w_id IN :warehouse_ids
                """
            ).bindparams(
                bindparam("warehouse_ids", expanding=True)
            ),
            {
                "item_id": item_id,
                "warehouse_ids": candidate_ids,
            },
        )
        .mappings()
        .all()
    )

    warehouses = [
        {
            "warehouse_id": row["warehouse_id"],
            "item_id": row["item_id"],
            "stock_level": stock_level(
                row["stock_quantity"]
            ),
        }
        for row in rows
    ]

    # Healthiest first.
    warehouses.sort(
        key=lambda w: (
            STOCK_LEVELS.index(w["stock_level"]),
            w["warehouse_id"],
        )
    )

    return {
        "warehouses": warehouses,
    }


@function_tool(failure_error_function=None)
async def find_alternative_warehouses(
    ctx: RunContextWrapper[TPCCContext],
    item_id: int,
    warehouse_ids: list[int],
) -> dict:
    """
    Check stock availability for an item in selected
    alternative warehouses. Returns each warehouse's
    stock level for the item, healthiest first: high
    (50 or more), medium (20 to 49) or low (under 20).

    Args:
        item_id: The item to investigate.
        warehouse_ids: Warehouse IDs selected by the agent.
            Choose at most 2 alternative warehouses.
            Do not include the customer's home warehouse.
    """

    if not 1 <= len(warehouse_ids) <= 2:
        return {
            "error": "Choose 1 or 2 warehouse IDs."
        }

    state = ctx.context

    return find_alternative_warehouses_step(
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
    quantity: int = Field(
        ge=1,
        le=10,
    )

# TPC-C NewOrder is one transaction, so here it is one db step,
# new_order_step below; the functions before it run inside it.
#
# Under Dory each db step runs in a transaction of its own that is
# rolled back until the whole workflow commits. Split into several
# steps, the order ID one step allocates is not reserved for the
# next, and a concurrent NewOrder on the district can take it.

def validate_new_order(
    district_id: int,
    items: list[dict],
) -> list[dict]:
    if not 1 <= district_id <= 10:
        raise ValueError(
            "district_id must be between 1 and 10"
        )

    if not 5 <= len(items) <= 15:
        raise ValueError(
            "TPC-C NewOrder requires 5 to 15 items"
        )

    if any(
        not 1 <= int(item["quantity"]) <= 10
        for item in items
    ):
        raise ValueError(
            "Each item quantity must be between 1 and 10"
        )

    return [
        {
            "item_id": int(item["item_id"]),
            "supply_warehouse_id": int(
                item["supply_warehouse_id"]
            ),
            "quantity": int(item["quantity"]),
        }
        for item in items
    ]



def read_warehouse(
    warehouse_id: int,
) -> dict:
    row = (
        ds.sql_session()
        .execute(
            text(
                """
                SELECT w_tax
                FROM warehouse
                WHERE w_id = :warehouse_id
                """
            ),
            {
                "warehouse_id": warehouse_id,
            },
        )
        .mappings()
        .one_or_none()
    )

    if row is None:
        raise ValueError(
            f"Warehouse {warehouse_id} not found"
        )

    return {
        "warehouse_id": warehouse_id,
        "warehouse_tax": str(row["w_tax"]),
    }



def read_customer(
    warehouse_id: int,
    district_id: int,
    customer_id: int,
) -> dict:
    row = (
        ds.sql_session()
        .execute(
            text(
                """
                SELECT
                    c_discount,
                    c_last,
                    c_credit
                FROM customer
                WHERE c_w_id = :warehouse_id
                  AND c_d_id = :district_id
                  AND c_id = :customer_id
                """
            ),
            {
                "warehouse_id": warehouse_id,
                "district_id": district_id,
                "customer_id": customer_id,
            },
        )
        .mappings()
        .one_or_none()
    )

    if row is None:
        raise ValueError(
            f"Customer {customer_id} not found"
        )

    return {
        "customer_id": customer_id,
        "customer_discount": str(
            row["c_discount"]
        ),
        "customer_last_name": row["c_last"],
        "customer_credit": row["c_credit"],
    }





def allocate_order_id(
    warehouse_id: int,
    district_id: int,
) -> dict:
    session = ds.sql_session()

    district = (
        session.execute(
            text(
                """
                SELECT
                    d_tax,
                    d_next_o_id
                FROM district
                WHERE d_w_id = :warehouse_id
                  AND d_id = :district_id
                FOR UPDATE
                """
            ),
            {
                "warehouse_id": warehouse_id,
                "district_id": district_id,
            },
        )
        .mappings()
        .one_or_none()
    )

    if district is None:
        raise ValueError(
            f"District {district_id} not found"
        )

    order_id = int(
        district["d_next_o_id"]
    )

    session.execute(
        text(
            """
            UPDATE district
            SET d_next_o_id = d_next_o_id + 1
            WHERE d_w_id = :warehouse_id
              AND d_id = :district_id
            """
        ),
        {
            "warehouse_id": warehouse_id,
            "district_id": district_id,
        },
    )

    return {
        "order_id": order_id,
        "district_tax": str(
            district["d_tax"]
        ),
    }



## 5. insert Order Header

def insert_order_header(
    warehouse_id: int,
    district_id: int,
    customer_id: int,
    order_id: int,
    order_line_count: int,
    all_local: bool,
) -> None:
    ds.sql_session().execute(
        text(
            """
            INSERT INTO orders (
                o_id,
                o_d_id,
                o_w_id,
                o_c_id,
                o_entry_d,
                o_carrier_id,
                o_ol_cnt,
                o_all_local
            )
            VALUES (
                :order_id,
                :district_id,
                :warehouse_id,
                :customer_id,
                CURRENT_TIMESTAMP,
                NULL,
                :order_line_count,
                :all_local
            )
            """
        ),
        {
            "order_id": order_id,
            "district_id": district_id,
            "warehouse_id": warehouse_id,
            "customer_id": customer_id,
            "order_line_count": order_line_count,
            "all_local": int(all_local),
        },
    )

## 6. insert NEW_ORDER

def insert_new_order(
    warehouse_id: int,
    district_id: int,
    order_id: int,
) -> None:
    ds.sql_session().execute(
        text(
            """
            INSERT INTO new_order (
                no_o_id,
                no_d_id,
                no_w_id
            )
            VALUES (
                :order_id,
                :district_id,
                :warehouse_id
            )
            """
        ),
        {
            "order_id": order_id,
            "district_id": district_id,
            "warehouse_id": warehouse_id,
        },
    )



def process_order_line(
    warehouse_id: int,
    district_id: int,
    order_id: int,
    line_number: int,
    item_id: int,
    supply_warehouse_id: int,
    quantity: int,
) -> dict:
    session = ds.sql_session()

    item = (
        session.execute(
            text(
                """
                SELECT
                    i_price,
                    i_name,
                    i_data
                FROM item
                WHERE i_id = :item_id
                """
            ),
            {
                "item_id": item_id,
            },
        )
        .mappings()
        .one_or_none()
    )

    if item is None:
        raise ValueError(
            f"Invalid item ID: {item_id}"
        )

    stock = (
        session.execute(
            text(
                """
                SELECT
                    s_quantity,
                    s_data,
                    s_dist_01,
                    s_dist_02,
                    s_dist_03,
                    s_dist_04,
                    s_dist_05,
                    s_dist_06,
                    s_dist_07,
                    s_dist_08,
                    s_dist_09,
                    s_dist_10
                FROM stock
                WHERE s_w_id = :supply_warehouse_id
                  AND s_i_id = :item_id
                FOR UPDATE
                """
            ),
            {
                "supply_warehouse_id": (
                    supply_warehouse_id
                ),
                "item_id": item_id,
            },
        )
        .mappings()
        .one_or_none()
    )

    if stock is None:
        raise ValueError(
            "Stock not found: "
            f"warehouse={supply_warehouse_id}, "
            f"item={item_id}"
        )

    item_price = Decimal(
        str(item["i_price"])
    )
    stock_quantity = int(
        stock["s_quantity"]
    )

    if stock_quantity >= quantity + 10:
        new_stock_quantity = (
            stock_quantity - quantity
        )
    else:
        new_stock_quantity = (
            stock_quantity - quantity + 91
        )

    remote_increment = int(
        supply_warehouse_id != warehouse_id
    )

    session.execute(
        text(
            """
            UPDATE stock
            SET
                s_quantity = :new_stock_quantity,
                s_ytd = s_ytd + :quantity,
                s_order_cnt = s_order_cnt + 1,
                s_remote_cnt = (
                    s_remote_cnt + :remote_increment
                )
            WHERE s_w_id = :supply_warehouse_id
              AND s_i_id = :item_id
            """
        ),
        {
            "new_stock_quantity": (
                new_stock_quantity
            ),
            "quantity": quantity,
            "remote_increment": remote_increment,
            "supply_warehouse_id": (
                supply_warehouse_id
            ),
            "item_id": item_id,
        },
    )

    line_amount = (
        item_price * quantity
    )

    distribution_key = (
        f"s_dist_{district_id:02d}"
    )
    distribution_info = stock[
        distribution_key
    ]

    item_data = item["i_data"] or ""
    stock_data = stock["s_data"] or ""

    brand_generic = (
        "B"
        if (
            "ORIGINAL" in item_data
            and "ORIGINAL" in stock_data
        )
        else "G"
    )

    session.execute(
        text(
            """
            INSERT INTO order_line (
                ol_o_id,
                ol_d_id,
                ol_w_id,
                ol_number,
                ol_i_id,
                ol_supply_w_id,
                ol_delivery_d,
                ol_quantity,
                ol_amount,
                ol_dist_info
            )
            VALUES (
                :order_id,
                :district_id,
                :warehouse_id,
                :line_number,
                :item_id,
                :supply_warehouse_id,
                NULL,
                :quantity,
                :line_amount,
                :distribution_info
            )
            """
        ),
        {
            "order_id": order_id,
            "district_id": district_id,
            "warehouse_id": warehouse_id,
            "line_number": line_number,
            "item_id": item_id,
            "supply_warehouse_id": (
                supply_warehouse_id
            ),
            "quantity": quantity,
            "line_amount": line_amount,
            "distribution_info": (
                distribution_info
            ),
        },
    )

    return {
        "line_number": line_number,
        "item_id": item_id,
        "item_name": item["i_name"],
        "supply_warehouse_id": (
            supply_warehouse_id
        ),
        "quantity": quantity,
        "item_price": str(item_price),
        "amount": str(line_amount),
        "stock_quantity_after": (
            new_stock_quantity
        ),
        "brand_generic": brand_generic,
    }



def calculate_order_total(
    order_lines: list[dict],
    customer_discount: str,
    warehouse_tax: str,
    district_tax: str,
) -> dict:
    subtotal = sum(
        (
            Decimal(line["amount"])
            for line in order_lines
        ),
        Decimal("0"),
    )

    total = (
        subtotal
        * (
            Decimal("1")
            - Decimal(customer_discount)
        )
        * (
            Decimal("1")
            + Decimal(warehouse_tax)
            + Decimal(district_tax)
        )
    )

    return {
        "subtotal": str(subtotal),
        "total": str(total),
    }

## 9. new_order_step: the whole NewOrder, one db step



@ds.transaction()
def new_order_step(
    warehouse_id: int,
    district_id: int,
    customer_id: int,
    items: list[dict],
) -> dict:
    normalized_items = validate_new_order(
        district_id,
        items,
    )

    warehouse = read_warehouse(
        warehouse_id,
    )

    customer = read_customer(
        warehouse_id,
        district_id,
        customer_id,
    )

    allocation = allocate_order_id(
        warehouse_id,
        district_id,
    )

    order_id = allocation["order_id"]

    all_local = all(
        item["supply_warehouse_id"]
        == warehouse_id
        for item in normalized_items
    )

    insert_order_header(
        warehouse_id=warehouse_id,
        district_id=district_id,
        customer_id=customer_id,
        order_id=order_id,
        order_line_count=len(normalized_items),
        all_local=all_local,
    )

    insert_new_order(
        warehouse_id=warehouse_id,
        district_id=district_id,
        order_id=order_id,
    )

    order_lines = []

    for line_number, item in enumerate(
        normalized_items,
        start=1,
    ):
        line = process_order_line(
            warehouse_id=warehouse_id,
            district_id=district_id,
            order_id=order_id,
            line_number=line_number,
            item_id=item["item_id"],
            supply_warehouse_id=(
                item["supply_warehouse_id"]
            ),
            quantity=item["quantity"],
        )

        order_lines.append(line)

    totals = calculate_order_total(
        order_lines=order_lines,
        customer_discount=(
            customer["customer_discount"]
        ),
        warehouse_tax=(
            warehouse["warehouse_tax"]
        ),
        district_tax=(
            allocation["district_tax"]
        ),
    )

    # return {
    #     "order_id": order_id,
    #     "warehouse_id": warehouse_id,
    #     "district_id": district_id,
    #     "customer_id": customer_id,
    #     "customer_last_name": (
    #         customer["customer_last_name"]
    #     ),
    #     "customer_credit": (
    #         customer["customer_credit"]
    #     ),
    #     "all_local": all_local,
    #     "order_line_count": len(
    #         normalized_items
    #     ),
    #     "subtotal": totals["subtotal"],
    #     "total": totals["total"],
    #     "order_lines": order_lines,
    # }
    return {
        "warehouse_id": warehouse_id,
        "district_id": district_id,
        "customer_id": customer_id,
        "customer_last_name": customer["customer_last_name"],
        "customer_credit": customer["customer_credit"],
        "all_local": all_local,
        "order_line_count": len(normalized_items),
        "subtotal": totals["subtotal"],
        "total": totals["total"],
        "order_lines": [
            {
                key: value
                for key, value in line.items()
                if key != "stock_quantity_after"
            }
            for line in order_lines
        ],
    }


@function_tool
async def place_new_order(
    ctx: RunContextWrapper[TPCCContext],
    items: list[OrderItem],
) -> dict:
    """
    Place a new order through the TPC-C NewOrder
    transaction. The result leaves out the order ID,
    which is assigned when the workflow commits.
    """

    state = ctx.context

    if state.order_created:
        print("rejected An order has already been created.")
        return {
            "status": "REJECTED",
            "reason": (
                "An order has already been created."
            ),
        }

    if not 5 <= len(items) <= 15:
        print("rejected TPC-C requires 5 to 15 order lines.")
        return {
            "status": "REJECTED",
            "reason": (
                "TPC-C requires 5 to 15 order lines."
            ),
        }

    if any(
        not 1 <= item.quantity <= 10
        for item in items
    ):
        print("rejected Each quantity must be between 1 and 10")
        return {
            "status": "REJECTED",
            "reason": (
                "Each quantity must be "
                "between 1 and 10."
            ),
        }


    normalized_items = [
        {
            "item_id": item.item_id,
            "supply_warehouse_id": (
                item.supply_warehouse_id
            ),
            "quantity": item.quantity,
        }
        for item in items
    ]

    result = new_order_step(
        warehouse_id=state.warehouse_id,
        district_id=state.district_id,
        customer_id=state.customer_id,
        items=normalized_items,
    )

    state.order_created = True
    state.new_order_result = result

    # The model gets the order without its ID and the stock
    # left after it: both change whenever another NewOrder
    # commits on the district or the stock rows, and a model
    # call whose input changed must run again before Dory can
    # commit. The workflow returns the whole result.
    # return {
    # "status": "PLACED",
    # }
    return {
        key: value
        for key, value in result.items()
        if key not in ("order_id", "order_lines")
    } | {
        "status": "PLACED",
        "order_lines": [
            {
                key: value
                for key, value in line.items()
                if key != "stock_quantity_after"
            }
            for line in result["order_lines"]
        ],
    }
    # state.order_created = True
    # state.new_order_result = result

    # return {
    #     "status": "PLACED",
    #     **result,
    # }
#     return {
#     "order_lines": [
#         {
#             "item_id": item["item_id"],
#             "quantity": item["quantity"],
#             "supply_warehouse_id": item["supply_warehouse_id"],
#         }
#         for item in normalized_items
#     ],
# }
    
# ============================================================
# Get Latest Order (regardless of pending status)
# ============================================================

@ds.transaction()
def read_latest_order_step(
    warehouse_id: int,
    district_id: int,
    customer_id: int,
) -> dict:
    """
    Find the customer's latest order regardless of whether
    it is pending or already completed.
    """

    row = (
        ds.sql_session()
        .execute(
            text(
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
                        THEN TRUE
                        ELSE FALSE
                    END AS is_pending
                FROM orders AS o
                LEFT JOIN new_order AS no
                  ON no.no_w_id = o.o_w_id
                 AND no.no_d_id = o.o_d_id
                 AND no.no_o_id = o.o_id
                WHERE o.o_w_id = :warehouse_id
                  AND o.o_d_id = :district_id
                  AND o.o_c_id = :customer_id
                ORDER BY o.o_id DESC
                LIMIT 1
                """
            ),
            {
                "warehouse_id": warehouse_id,
                "district_id": district_id,
                "customer_id": customer_id,
            },
        )
        .mappings()
        .one_or_none()
    )

    if row is None:
        return {
            "order": None,
        }

    order = dict(row)

    if order["entry_date"] is not None:
        order["entry_date"] = str(
            order["entry_date"]
        )

    return {
        "order": order,
    }


@function_tool
async def get_latest_order(
    ctx: RunContextWrapper[TPCCContext],
) -> dict:
    """
    Find the customer's latest order, whether pending
    or completed.
    """

    state = ctx.context

    return read_latest_order_step(
        warehouse_id=state.warehouse_id,
        district_id=state.district_id,
        customer_id=state.customer_id,
    )