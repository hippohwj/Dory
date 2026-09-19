import sqlite3
from pathlib import Path

from tau2.domains.airline.data_model import FlightDB


# ============================================================
# SQLite schema
#
# users(
#   user_id PK,
#   first_name, last_name,
#   address1, address2, city, country, state, zip,
#   email, dob, membership
# )
#
# user_payment_methods(
#   user_id FK -> users,
#   payment_method_id,
#   source,
#   brand, last_four, amount,
#   PK(user_id, payment_method_id)
# )
#
# user_saved_passengers(
#   user_id FK -> users,
#   passenger_index,
#   first_name, last_name, dob,
#   PK(user_id, passenger_index)
# )
#
# flights(
#   flight_number PK,
#   origin, destination,
#   scheduled_departure_time_est,
#   scheduled_arrival_time_est
# )
#
# flight_dates(
#   flight_number FK -> flights,
#   date,
#   status,
#   available_business,
#   available_economy,
#   available_basic_economy,
#   price_business,
#   price_economy,
#   price_basic_economy,
#   estimated_departure_time_est,
#   estimated_arrival_time_est,
#   actual_departure_time_est,
#   actual_arrival_time_est,
#   PK(flight_number, date)
# )
#
# reservations(
#   reservation_id PK,
#   user_id FK -> users,
#   origin, destination,
#   flight_type, cabin,
#   created_at,
#   total_baggages, nonfree_baggages,
#   insurance, status
# )
#
# reservation_flights(
#   reservation_id FK -> reservations,
#   flight_index,
#   flight_number FK -> flights,
#   origin, destination, date, price,
#   PK(reservation_id, flight_index)
# )
#
# reservation_passengers(
#   reservation_id FK -> reservations,
#   passenger_index,
#   first_name, last_name, dob,
#   PK(reservation_id, passenger_index)
# )
#
# reservation_payments(
#   reservation_id FK -> reservations,
#   payment_index,
#   payment_id, amount,
#   PK(reservation_id, payment_index)
# )
# ============================================================


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE users (
    user_id TEXT PRIMARY KEY,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    address1 TEXT NOT NULL,
    address2 TEXT,
    city TEXT NOT NULL,
    country TEXT NOT NULL,
    state TEXT NOT NULL,
    zip TEXT NOT NULL,
    email TEXT NOT NULL,
    dob TEXT NOT NULL,
    membership TEXT NOT NULL
);

CREATE TABLE user_payment_methods (
    user_id TEXT NOT NULL,
    payment_method_id TEXT NOT NULL,
    source TEXT NOT NULL,
    brand TEXT,
    last_four TEXT,
    amount REAL,

    PRIMARY KEY (user_id, payment_method_id),
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);

CREATE TABLE user_saved_passengers (
    user_id TEXT NOT NULL,
    passenger_index INTEGER NOT NULL,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    dob TEXT NOT NULL,

    PRIMARY KEY (user_id, passenger_index),
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);

CREATE TABLE flights (
    flight_number TEXT PRIMARY KEY,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    scheduled_departure_time_est TEXT NOT NULL,
    scheduled_arrival_time_est TEXT NOT NULL
);

CREATE TABLE flight_dates (
    flight_number TEXT NOT NULL,
    date TEXT NOT NULL,
    status TEXT NOT NULL,

    available_business INTEGER,
    available_economy INTEGER,
    available_basic_economy INTEGER,

    price_business INTEGER,
    price_economy INTEGER,
    price_basic_economy INTEGER,

    estimated_departure_time_est TEXT,
    estimated_arrival_time_est TEXT,
    actual_departure_time_est TEXT,
    actual_arrival_time_est TEXT,

    PRIMARY KEY (flight_number, date),
    FOREIGN KEY (flight_number) REFERENCES flights(flight_number)
);

CREATE TABLE reservations (
    reservation_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    flight_type TEXT NOT NULL,
    cabin TEXT NOT NULL,
    created_at TEXT NOT NULL,
    total_baggages INTEGER NOT NULL,
    nonfree_baggages INTEGER NOT NULL,
    insurance TEXT NOT NULL,
    status TEXT,

    FOREIGN KEY (user_id) REFERENCES users(user_id)
);

CREATE TABLE reservation_flights (
    reservation_id TEXT NOT NULL,
    flight_index INTEGER NOT NULL,
    flight_number TEXT NOT NULL,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    date TEXT NOT NULL,
    price INTEGER NOT NULL,

    PRIMARY KEY (reservation_id, flight_index),
    FOREIGN KEY (reservation_id) REFERENCES reservations(reservation_id),
    FOREIGN KEY (flight_number) REFERENCES flights(flight_number)
);

CREATE TABLE reservation_passengers (
    reservation_id TEXT NOT NULL,
    passenger_index INTEGER NOT NULL,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    dob TEXT NOT NULL,

    PRIMARY KEY (reservation_id, passenger_index),
    FOREIGN KEY (reservation_id) REFERENCES reservations(reservation_id)
);

CREATE TABLE reservation_payments (
    reservation_id TEXT NOT NULL,
    payment_index INTEGER NOT NULL,
    payment_id TEXT NOT NULL,
    amount INTEGER NOT NULL,

    PRIMARY KEY (reservation_id, payment_index),
    FOREIGN KEY (reservation_id) REFERENCES reservations(reservation_id)
);
"""


def _create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)


def _insert_users(conn: sqlite3.Connection, db: FlightDB) -> None:
    for user_id, user in db.users.items():
        conn.execute(
            """
            INSERT INTO users VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            (
                user_id,
                user.name.first_name,
                user.name.last_name,
                user.address.address1,
                user.address.address2,
                user.address.city,
                user.address.country,
                user.address.state,
                user.address.zip,
                user.email,
                user.dob,
                user.membership,
            ),
        )

        # payment_methods is Dict[str, PaymentMethod].
        # PaymentMethod is CreditCard | GiftCard | Certificate.
        # Subtype-specific fields become nullable SQL columns.
        for payment_method_id, payment_method in user.payment_methods.items():
            conn.execute(
                """
                INSERT INTO user_payment_methods
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    payment_method_id,
                    payment_method.source,
                    getattr(payment_method, "brand", None),
                    getattr(payment_method, "last_four", None),
                    getattr(payment_method, "amount", None),
                ),
            )

        # Passenger has no ID, so preserve list position as passenger_index.
        for i, passenger in enumerate(user.saved_passengers):
            conn.execute(
                """
                INSERT INTO user_saved_passengers
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    i,
                    passenger.first_name,
                    passenger.last_name,
                    passenger.dob,
                ),
            )


def _insert_flights(conn: sqlite3.Connection, db: FlightDB) -> None:
    for flight_number, flight in db.flights.items():
        conn.execute(
            """
            INSERT INTO flights VALUES (?, ?, ?, ?, ?)
            """,
            (
                flight_number,
                flight.origin,
                flight.destination,
                flight.scheduled_departure_time_est,
                flight.scheduled_arrival_time_est,
            ),
        )

        # Flight.dates:
        # Dict[str, FlightDateStatus]
        #
        # The key is the date.
        # FlightDateStatus is a union of available/on-time/flying/
        # landed/cancelled/delayed, so union-specific attributes
        # become nullable SQL columns.
        for date, status in flight.dates.items():
            available_seats = getattr(status, "available_seats", None)
            prices = getattr(status, "prices", None)

            conn.execute(
                """
                INSERT INTO flight_dates VALUES (
                    ?, ?, ?,
                    ?, ?, ?,
                    ?, ?, ?,
                    ?, ?, ?, ?
                )
                """,
                (
                    flight_number,
                    date,
                    status.status,

                    (
                        available_seats.get("business")
                        if available_seats is not None
                        else None
                    ),
                    (
                        available_seats.get("economy")
                        if available_seats is not None
                        else None
                    ),
                    (
                        available_seats.get("basic_economy")
                        if available_seats is not None
                        else None
                    ),

                    (
                        prices.get("business")
                        if prices is not None
                        else None
                    ),
                    (
                        prices.get("economy")
                        if prices is not None
                        else None
                    ),
                    (
                        prices.get("basic_economy")
                        if prices is not None
                        else None
                    ),

                    getattr(status, "estimated_departure_time_est", None),
                    getattr(status, "estimated_arrival_time_est", None),
                    getattr(status, "actual_departure_time_est", None),
                    getattr(status, "actual_arrival_time_est", None),
                ),
            )


def _insert_reservations(conn: sqlite3.Connection, db: FlightDB) -> None:
    for reservation_id, reservation in db.reservations.items():
        conn.execute(
            """
            INSERT INTO reservations VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            (
                reservation_id,
                reservation.user_id,
                reservation.origin,
                reservation.destination,
                reservation.flight_type,
                reservation.cabin,
                reservation.created_at,
                reservation.total_baggages,
                reservation.nonfree_baggages,
                reservation.insurance,
                reservation.status,
            ),
        )

        # Preserve Reservation.flights ordering using flight_index.
        for i, flight in enumerate(reservation.flights):
            conn.execute(
                """
                INSERT INTO reservation_flights
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    reservation_id,
                    i,
                    flight.flight_number,
                    flight.origin,
                    flight.destination,
                    flight.date,
                    flight.price,
                ),
            )

        # Passenger has no stable ID, so again use list index.
        for i, passenger in enumerate(reservation.passengers):
            conn.execute(
                """
                INSERT INTO reservation_passengers
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    reservation_id,
                    i,
                    passenger.first_name,
                    passenger.last_name,
                    passenger.dob,
                ),
            )

        for i, payment in enumerate(reservation.payment_history):
            conn.execute(
                """
                INSERT INTO reservation_payments
                VALUES (?, ?, ?, ?)
                """,
                (
                    reservation_id,
                    i,
                    payment.payment_id,
                    payment.amount,
                ),
            )


# def materialize_airline_db(
#     db: FlightDB,
#     sqlite_path: str | Path,
# ) -> Path:
#     """
#     Materialize the current τ² airline FlightDB into a new SQLite snapshot.

#     FlightDB remains the source of truth.
#     This SQLite database is read/counterfactual state for premise evaluation.
#     """

#     path = Path(sqlite_path)

#     # Every call represents a fresh snapshot.
#     # Never accidentally reuse stale relational state.
#     if path.exists():
#         path.unlink()

#     path.parent.mkdir(parents=True, exist_ok=True)

#     conn = sqlite3.connect(path)

#     try:
#         conn.execute("PRAGMA foreign_keys = ON")

#         _create_schema(conn)

#         # FK dependency order:
#         #
#         # users -----> reservations
#         # flights ---> reservation_flights
#         #
#         # Therefore users/flights must exist before reservations.
#         _insert_users(conn, db)
#         _insert_flights(conn, db)
#         _insert_reservations(conn, db)

#         conn.commit()

#     except Exception:
#         conn.rollback()

#         # Don't leave behind a half-materialized snapshot.
#         conn.close()
#         if path.exists():
#             path.unlink()

#         raise

#     else:
#         conn.close()

#     return path

def materialize_airline_db(db: FlightDB) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")

    _create_schema(conn)
    _insert_users(conn, db)
    _insert_flights(conn, db)
    _insert_reservations(conn, db)

    conn.commit()
    return conn