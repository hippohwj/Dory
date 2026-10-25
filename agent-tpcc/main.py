from connect import connect_db
from primitives.order import new_order

conn = connect_db()
from primitives.customer import get_customer




customer = get_customer(
    conn,
    w_id=1,
    d_id=1,
    c_id=1,
)

print(customer)

conn.close()

if __name__ == "__main__":
    conn = connect_db(autocommit=False)

    try:
        conn.begin_serializable()
        result = new_order(
            conn,
            warehouse_id=1,
            district_id=1,
            customer_id=100,
            items=[
                (101, 1, 5),
                (202, 1, 3),
                (303, 1, 2),
                (404, 1, 4),
                (505, 1, 1),
            ],
        )
        conn.commit()
        print("New order committed")
        print("Order ID:", result["order_id"])
        print("Total:", result["total"])

        for line in result["order_lines"]:
            print(line)

    finally:
        conn.close()