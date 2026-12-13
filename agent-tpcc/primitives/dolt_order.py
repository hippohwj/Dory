from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

import pymysql


class NewOrderSQLError(RuntimeError):
    def __init__(self, operation, params):
        self.failed_operation = operation
        self.failed_params = params

        super().__init__(
            f"NewOrder failed at {operation}, params={params}"
        )


def traced_execute(cur, sql, params, operation):
    try:
        return cur.execute(sql, params)

    except Exception as exc:
        raise NewOrderSQLError(operation, params) from exc


def new_order(
    conn: Any,
    warehouse_id: int,
    district_id: int,
    customer_id: int,
    items: list[tuple[int, int, int]],
) -> dict:
    """
    Execute a TPC-C NewOrder operation on Dolt.

    Assumptions:
        - Each branch is exclusively accessed by one client.
        - SQL operations are executed sequentially.
        - No SELECT FOR UPDATE is required.
        - The caller is responsible for committing the transaction.

    Items:
        (item_id, supply_warehouse_id, quantity)
    """

    if not 1 <= district_id <= 10:
        raise ValueError(
            "district_id must be between 1 and 10"
        )

    if not 5 <= len(items) <= 15:
        raise ValueError(
            "TPC-C New-Order requires 5 to 15 items"
        )

    if any(not 1 <= qty <= 10 for _, _, qty in items):
        raise ValueError(
            "Each item quantity must be between 1 and 10"
        )

    cur = None

    try:
        cur = conn.cursor(pymysql.cursors.DictCursor)

        # --------------------------------------------------
        # 1. Read warehouse tax
        # --------------------------------------------------

        traced_execute(
            cur,
            """
            SELECT w_tax
            FROM warehouse1
            WHERE w_id = %s
            """,
            (warehouse_id,),
            "warehouse_read",
        )

        warehouse = cur.fetchone()

        if warehouse is None:
            raise ValueError(
                f"Warehouse {warehouse_id} not found"
            )

        w_tax = Decimal(str(warehouse["w_tax"]))

        # --------------------------------------------------
        # 2. Read district and allocate order ID
        # No FOR UPDATE: exclusive branch access
        # --------------------------------------------------

        traced_execute(
            cur,
            """
            SELECT d_tax, d_next_o_id
            FROM district1
            WHERE d_w_id = %s
              AND d_id = %s
            """,
            (warehouse_id, district_id),
            "district_read",
        )

        district = cur.fetchone()

        if district is None:
            raise ValueError(
                f"District {district_id} not found"
            )

        d_tax = Decimal(str(district["d_tax"]))
        order_id = int(district["d_next_o_id"])

        # --------------------------------------------------
        # 3. Read customer
        # --------------------------------------------------

        traced_execute(
            cur,
            """
            SELECT c_discount, c_last, c_credit
            FROM customer1
            WHERE c_w_id = %s
              AND c_d_id = %s
              AND c_id = %s
            """,
            (
                warehouse_id,
                district_id,
                customer_id,
            ),
            "customer_read",
        )

        customer = cur.fetchone()

        if customer is None:
            raise ValueError(
                f"Customer {customer_id} not found"
            )

        c_discount = Decimal(
            str(customer["c_discount"])
        )

        # --------------------------------------------------
        # 4. Increment district next order ID
        # --------------------------------------------------

        traced_execute(
            cur,
            """
            UPDATE district1
            SET d_next_o_id = d_next_o_id + 1
            WHERE d_w_id = %s
              AND d_id = %s
            """,
            (warehouse_id, district_id),
            "district_update",
        )

        # --------------------------------------------------
        # 5. Insert order header
        # --------------------------------------------------

        all_local = int(
            all(
                supply_w_id == warehouse_id
                for _, supply_w_id, _ in items
            )
        )

        entry_date = datetime.now()

        traced_execute(
            cur,
            """
            INSERT INTO orders1 (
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
                %s, %s, %s, %s,
                %s, NULL, %s, %s
            )
            """,
            (
                order_id,
                district_id,
                warehouse_id,
                customer_id,
                entry_date,
                len(items),
                all_local,
            ),
            "orders_insert",
        )

        # --------------------------------------------------
        # 6. Insert NEW_ORDER record
        # --------------------------------------------------

        traced_execute(
            cur,
            """
            INSERT INTO new_orders1 (
                no_o_id,
                no_d_id,
                no_w_id
            )
            VALUES (%s, %s, %s)
            """,
            (
                order_id,
                district_id,
                warehouse_id,
            ),
            "new_order_insert",
        )

        subtotal = Decimal("0")
        order_lines = []

        # --------------------------------------------------
        # 7. Process each order line
        # --------------------------------------------------

        for line_number, (
            item_id,
            supply_w_id,
            quantity,
        ) in enumerate(items, start=1):

            # ----------------------------------------------
            # 7.1 Read item information
            # ----------------------------------------------

            traced_execute(
                cur,
                """
                SELECT
                    i_price,
                    i_name,
                    i_data
                FROM item1
                WHERE i_id = %s
                """,
                (item_id,),
                "item_read",
            )

            item = cur.fetchone()

            if item is None:
                raise ValueError(
                    f"Invalid item ID: {item_id}"
                )

            item_price = Decimal(
                str(item["i_price"])
            )

            item_name = item["i_name"]
            item_data = item["i_data"] or ""

            # ----------------------------------------------
            # 7.2 Read stock row
            # No FOR UPDATE: exclusive branch access
            # ----------------------------------------------

            traced_execute(
                cur,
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
                FROM stock1
                WHERE s_w_id = %s
                  AND s_i_id = %s
                """,
                (supply_w_id, item_id),
                "stock_read",
            )

            stock = cur.fetchone()

            if stock is None:
                raise ValueError(
                    "Stock not found: "
                    f"warehouse={supply_w_id}, "
                    f"item={item_id}"
                )

            stock_qty = int(stock["s_quantity"])
            stock_data = stock["s_data"] or ""

            # District-specific distribution information

            dist_key = f"s_dist_{district_id:02d}"
            dist_info = stock[dist_key]

            # ----------------------------------------------
            # 7.3 Apply TPC-C stock quantity rule
            # ----------------------------------------------

            if stock_qty >= quantity + 10:
                new_stock_qty = stock_qty - quantity
            else:
                new_stock_qty = (
                    stock_qty - quantity + 91
                )

            remote_increment = int(
                supply_w_id != warehouse_id
            )

            # ----------------------------------------------
            # 7.4 Update stock counters
            # ----------------------------------------------

            traced_execute(
                cur,
                """
                UPDATE stock1
                SET
                    s_quantity = %s,
                    s_ytd = s_ytd + %s,
                    s_order_cnt = s_order_cnt + 1,
                    s_remote_cnt = s_remote_cnt + %s
                WHERE s_w_id = %s
                  AND s_i_id = %s
                """,
                (
                    new_stock_qty,
                    quantity,
                    remote_increment,
                    supply_w_id,
                    item_id,
                ),
                "stock_update",
            )

            # ----------------------------------------------
            # 7.5 Calculate line amount
            # ----------------------------------------------

            line_amount = item_price * quantity
            subtotal += line_amount

            brand_generic = (
                "B"
                if (
                    "ORIGINAL" in item_data
                    and "ORIGINAL" in stock_data
                )
                else "G"
            )

            # ----------------------------------------------
            # 7.6 Insert order line
            # ----------------------------------------------

            traced_execute(
                cur,
                """
                INSERT INTO order_line1 (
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
                    %s, %s, %s, %s,
                    %s, %s, NULL, %s, %s, %s
                )
                """,
                (
                    order_id,
                    district_id,
                    warehouse_id,
                    line_number,
                    item_id,
                    supply_w_id,
                    quantity,
                    line_amount,
                    dist_info,
                ),
                "order_line_insert",
            )

            order_lines.append(
                {
                    "line_number": line_number,
                    "item_id": item_id,
                    "item_name": item_name,
                    "supply_warehouse_id": supply_w_id,
                    "quantity": quantity,
                    "item_price": item_price,
                    "amount": line_amount,
                    "stock_quantity_after": new_stock_qty,
                    "brand_generic": brand_generic,
                }
            )

        # --------------------------------------------------
        # 8. Calculate total
        # --------------------------------------------------

        total = (
            subtotal
            * (Decimal("1") - c_discount)
            * (Decimal("1") + w_tax + d_tax)
        )

        # --------------------------------------------------
        # 9. Return order information
        # --------------------------------------------------

        return {
            "order_id": order_id,
            "warehouse_id": warehouse_id,
            "district_id": district_id,
            "customer_id": customer_id,
            "customer_last_name": customer["c_last"],
            "customer_credit": customer["c_credit"],
            "all_local": bool(all_local),
            "order_line_count": len(items),
            "subtotal": subtotal,
            "total": total,
            "order_lines": order_lines,
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        if cur is not None:
            cur.close()