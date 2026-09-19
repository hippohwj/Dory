from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

SCHEMA = """
CREATE TABLE flights (
  flight_id TEXT PRIMARY KEY,
  departure_minutes INTEGER NOT NULL,
  price INTEGER NOT NULL,
  available INTEGER NOT NULL,
  seats INTEGER NOT NULL
);
CREATE TABLE customer (
  customer_id TEXT PRIMARY KEY,
  phone TEXT NOT NULL
);
CREATE TABLE bookings (
  customer_id TEXT PRIMARY KEY,
  flight_id TEXT NOT NULL
);
"""

INITIAL_DATA = """
INSERT INTO flights VALUES ('F0800', 480, 450, 1, 20);
INSERT INTO flights VALUES ('F0900', 540, 400, 1, 10);
INSERT INTO flights VALUES ('F1200', 720, 300, 1, 30);
INSERT INTO customer VALUES ('C1', '608-555-0100');
"""

@contextmanager
def fresh_db(path: str | Path = ':memory:') -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.executescript(INITIAL_DATA)
    try:
        yield conn
    finally:
        conn.close()


def dump_state(conn: sqlite3.Connection) -> str:
    flights = [dict(r) for r in conn.execute('SELECT * FROM flights ORDER BY departure_minutes')]
    customer = [dict(r) for r in conn.execute('SELECT * FROM customer')]
    bookings = [dict(r) for r in conn.execute('SELECT * FROM bookings')]
    return f"flights={flights}\ncustomer={customer}\nbookings={bookings}"


def eval_premise(conn: sqlite3.Connection, premise_sql: str) -> bool:
    sql = premise_sql.strip().rstrip(';')
    if not sql.lower().startswith('select'):
        raise ValueError('premise_sql must be a SELECT statement')
    cur = conn.execute(sql)
    row = cur.fetchone()
    if row is None or len(row) != 1:
        raise ValueError('premise_sql must return exactly one boolean-like scalar')
    return bool(row[0])
