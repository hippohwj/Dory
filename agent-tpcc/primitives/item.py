
def get_item_info(conn, warehouse_id: int, item_ids: list[int]):
    cur = conn.cursor(dictionary=True)
    try:
        result = []

        for item_id in item_ids:
            cur.execute(
                """
                SELECT
                    i.i_id,
                    i.i_name,
                    i.i_price,
                    s.s_quantity
                FROM item i
                JOIN stock s
                  ON s.s_i_id = i.i_id
                WHERE i.i_id = %s
                  AND s.s_w_id = %s
                """,
                (item_id, warehouse_id),
            )

            row = cur.fetchone()
            if row is not None:
                result.append({
                    "item_id": row["i_id"],
                    "name": row["i_name"],
                    "price": float(row["i_price"]),
                    "stock": row["s_quantity"],
                })

        return result
    finally:
        cur.close()
