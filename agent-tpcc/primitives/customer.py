def get_customer(conn, w_id: int, d_id: int, c_id: int):
    cursor = conn.cursor(dictionary=True)

    try:
        cursor.execute(
            """
            SELECT
                c_id,
                c_d_id,
                c_w_id,
                c_first,
                c_middle,
                c_last,
                c_credit,
                c_discount,
                c_balance
            FROM customer
            WHERE c_w_id = %s
              AND c_d_id = %s
              AND c_id = %s
            """,
            (w_id, d_id, c_id),
        )

        return cursor.fetchone()

    finally:
        cursor.close()
        
def get_customer_orders(conn, warehouse_id, district_id, customer_id):
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("""
            SELECT o_id, o_entry_d
            FROM orders
            WHERE o_w_id = %s
              AND o_d_id = %s
              AND o_c_id = %s
            ORDER BY o_id DESC
            LIMIT 1
        """, (warehouse_id, district_id, customer_id))

        order = cur.fetchone()
        if order is None:
            return None

        cur.execute("""
            SELECT ol_i_id, ol_quantity
            FROM order_line
            WHERE ol_w_id = %s
              AND ol_d_id = %s
              AND ol_o_id = %s
            ORDER BY ol_number
        """, (warehouse_id, district_id, order["o_id"]))

        items = cur.fetchall()

        return {
            "order_id": order["o_id"],
            "order_date": str(order["o_entry_d"]),
            "items": [
                {
                    "item_id": row["ol_i_id"],
                    "quantity": row["ol_quantity"],
                }
                for row in items
            ],
        }
    finally:
        cur.close()