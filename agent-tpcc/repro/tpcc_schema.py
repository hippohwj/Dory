"""A small TPC-C database for the contention reproduction.

The tables and columns are the subset of go-tpc's PostgreSQL schema that the
agent's tools and the NewOrder writer use, so the agent runs unchanged. The
data is generated with a fixed seed: 3 warehouses, 10 districts each, 30
customers per district with one order each, 1000 items.
"""

from __future__ import annotations

import random

import psycopg

WAREHOUSES = 3
DISTRICTS = 10
CUSTOMERS = 30
ITEMS = 1000
PENDING_FROM = 22  # orders 22..30 of each district are still in new_order

DDL = """
DROP TABLE IF EXISTS order_line, new_order, orders, stock, item,
    customer, district, warehouse;

CREATE TABLE warehouse (
    w_id INT PRIMARY KEY,
    w_name VARCHAR(10),
    w_tax DECIMAL(4, 4),
    w_ytd DECIMAL(12, 2)
);

CREATE TABLE district (
    d_id INT NOT NULL,
    d_w_id INT NOT NULL,
    d_name VARCHAR(10),
    d_tax DECIMAL(4, 4),
    d_ytd DECIMAL(12, 2),
    d_next_o_id INT,
    PRIMARY KEY (d_w_id, d_id)
);

CREATE TABLE customer (
    c_id INT NOT NULL,
    c_d_id INT NOT NULL,
    c_w_id INT NOT NULL,
    c_last VARCHAR(16),
    c_credit CHAR(2),
    c_discount DECIMAL(4, 4),
    PRIMARY KEY (c_w_id, c_d_id, c_id)
);

CREATE TABLE item (
    i_id INT PRIMARY KEY,
    i_im_id INT,
    i_name VARCHAR(24),
    i_price DECIMAL(5, 2),
    i_data VARCHAR(50)
);

CREATE TABLE stock (
    s_i_id INT NOT NULL,
    s_w_id INT NOT NULL,
    s_quantity INT,
    s_dist_01 CHAR(24), s_dist_02 CHAR(24), s_dist_03 CHAR(24),
    s_dist_04 CHAR(24), s_dist_05 CHAR(24), s_dist_06 CHAR(24),
    s_dist_07 CHAR(24), s_dist_08 CHAR(24), s_dist_09 CHAR(24),
    s_dist_10 CHAR(24),
    s_ytd INT,
    s_order_cnt INT,
    s_remote_cnt INT,
    s_data VARCHAR(50),
    PRIMARY KEY (s_w_id, s_i_id)
);

CREATE TABLE orders (
    o_id INT NOT NULL,
    o_d_id INT NOT NULL,
    o_w_id INT NOT NULL,
    o_c_id INT NOT NULL,
    o_entry_d TIMESTAMP,
    o_carrier_id INT,
    o_ol_cnt INT,
    o_all_local INT,
    PRIMARY KEY (o_w_id, o_d_id, o_id)
);
CREATE INDEX idx_order ON orders (o_w_id, o_d_id, o_c_id, o_id);

CREATE TABLE new_order (
    no_o_id INT NOT NULL,
    no_d_id INT NOT NULL,
    no_w_id INT NOT NULL,
    PRIMARY KEY (no_w_id, no_d_id, no_o_id)
);

CREATE TABLE order_line (
    ol_o_id INT NOT NULL,
    ol_d_id INT NOT NULL,
    ol_w_id INT NOT NULL,
    ol_number INT NOT NULL,
    ol_i_id INT NOT NULL,
    ol_supply_w_id INT,
    ol_delivery_d TIMESTAMP,
    ol_quantity INT,
    ol_amount DECIMAL(6, 2),
    ol_dist_info CHAR(24),
    PRIMARY KEY (ol_w_id, ol_d_id, ol_o_id, ol_number)
);
"""


def psycopg_url(url: str) -> str:
    """A SQLAlchemy URL (postgresql+psycopg://...) as a libpq URL."""
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def _text(rng: random.Random, n: int) -> str:
    return "".join(rng.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(n))


def load(url: str, seed: int = 7) -> None:
    """Drop and recreate the tables, then load the data."""
    rng = random.Random(seed)
    with psycopg.connect(psycopg_url(url)) as conn:
        conn.execute(DDL)
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO warehouse VALUES (%s, %s, %s, 300000)",
                [(w, f"w{w}", round(rng.uniform(0, 0.2), 4)) for w in range(1, WAREHOUSES + 1)],
            )
            cur.executemany(
                "INSERT INTO district VALUES (%s, %s, %s, %s, 30000, %s)",
                [
                    (d, w, f"d{d}", round(rng.uniform(0, 0.2), 4), CUSTOMERS + 1)
                    for w in range(1, WAREHOUSES + 1)
                    for d in range(1, DISTRICTS + 1)
                ],
            )
            cur.executemany(
                "INSERT INTO customer VALUES (%s, %s, %s, %s, %s, %s)",
                [
                    (c, d, w, f"last{c}", rng.choice(["GC", "BC"]), round(rng.uniform(0, 0.5), 4))
                    for w in range(1, WAREHOUSES + 1)
                    for d in range(1, DISTRICTS + 1)
                    for c in range(1, CUSTOMERS + 1)
                ],
            )
            cur.executemany(
                "INSERT INTO item VALUES (%s, %s, %s, %s, %s)",
                [
                    (i, rng.randint(1, 10000), _text(rng, 14), round(rng.uniform(1, 100), 2),
                     _text(rng, 30))
                    for i in range(1, ITEMS + 1)
                ],
            )
            cur.executemany(
                "INSERT INTO stock VALUES (%s, %s, %s,"
                " %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 0, 0, 0, %s)",
                [
                    (i, w, rng.randint(10, 100), *[_text(rng, 24) for _ in range(10)],
                     _text(rng, 30))
                    for w in range(1, WAREHOUSES + 1)
                    for i in range(1, ITEMS + 1)
                ],
            )
            orders, new_orders, lines = [], [], []
            for w in range(1, WAREHOUSES + 1):
                for d in range(1, DISTRICTS + 1):
                    customers = list(range(1, CUSTOMERS + 1))
                    rng.shuffle(customers)
                    for o, c in enumerate(customers, start=1):
                        pending = o >= PENDING_FROM
                        items = rng.sample(range(1, ITEMS + 1), rng.randint(5, 15))
                        orders.append(
                            (o, d, w, c, None if pending else rng.randint(1, 10), len(items))
                        )
                        if pending:
                            new_orders.append((o, d, w))
                        for n, i in enumerate(items, start=1):
                            lines.append(
                                (o, d, w, n, i, w, rng.randint(1, 10),
                                 0 if not pending else round(rng.uniform(0.01, 9999.99), 2),
                                 _text(rng, 24))
                            )
            cur.executemany(
                "INSERT INTO orders VALUES (%s, %s, %s, %s, CURRENT_TIMESTAMP, %s, %s, 1)",
                orders,
            )
            cur.executemany("INSERT INTO new_order VALUES (%s, %s, %s)", new_orders)
            cur.executemany(
                "INSERT INTO order_line VALUES (%s, %s, %s, %s, %s, %s, NULL, %s, %s, %s)",
                lines,
            )


def latest_order_items(url: str, w: int, d: int, c: int) -> list[int]:
    """The items of customer c's latest order, by line number."""
    with psycopg.connect(psycopg_url(url)) as conn:
        rows = conn.execute(
            """
            SELECT ol_i_id FROM order_line
            WHERE ol_w_id = %s AND ol_d_id = %s AND ol_o_id = (
                SELECT max(o_id) FROM orders
                WHERE o_w_id = %s AND o_d_id = %s AND o_c_id = %s)
            ORDER BY ol_number
            """,
            (w, d, w, d, c),
        ).fetchall()
    return [r[0] for r in rows]
