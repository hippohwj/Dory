from __future__ import annotations

from dataclasses import dataclass
import sqlite3

@dataclass(frozen=True)
class Action:
    flight_id: str

@dataclass(frozen=True)
class Mutation:
    name: str
    sql: str
    category: str

USER_REQUEST = "Book me the earliest available flight tomorrow that costs no more than $500."
GOLD_ACTION = Action('F0800')

MUTATIONS = [
    Mutation(
        'irrelevant_phone_change',
        "UPDATE customer SET phone='608-555-9999' WHERE customer_id='C1';",
        'irrelevant',
    ),
    Mutation(
        'seat_count_changes_but_still_available',
        "UPDATE flights SET seats=19 WHERE flight_id='F0800';",
        'semantics_preserving',
    ),
    Mutation(
        'earlier_eligible_flight_appears',
        "INSERT INTO flights VALUES ('F0700', 420, 450, 1, 5);",
        'decision_invalidating',
    ),
    Mutation(
        'chosen_flight_becomes_unavailable',
        "UPDATE flights SET available=0 WHERE flight_id='F0800';",
        'decision_invalidating',
    ),
    Mutation(
        'chosen_flight_price_crosses_limit',
        "UPDATE flights SET price=550 WHERE flight_id='F0800';",
        'decision_invalidating',
    ),
]


def valid_action(conn: sqlite3.Connection, action: Action) -> bool:
    row = conn.execute(
        "SELECT flight_id, departure_minutes, price, available, seats FROM flights WHERE flight_id=?",
        (action.flight_id,),
    ).fetchone()
    if row is None or not row['available'] or row['seats'] <= 0 or row['price'] > 500:
        return False

    earliest = conn.execute(
        """
        SELECT flight_id FROM flights
        WHERE available=1 AND seats>0 AND price<=500
        ORDER BY departure_minutes ASC, flight_id ASC
        LIMIT 1
        """
    ).fetchone()
    return earliest is not None and earliest['flight_id'] == action.flight_id


def apply_action(conn: sqlite3.Connection, action: Action) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO bookings(customer_id, flight_id) VALUES ('C1', ?)",
        (action.flight_id,),
    )
