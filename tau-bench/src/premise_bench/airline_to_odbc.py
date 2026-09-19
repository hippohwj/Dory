import pyodbc

from tau2.domains.airline.data_model import FlightDB

from premise_bench.odbc_db_connect import (
    POSTGRES_ODBC_CONFIG,
    connect_odbc,
)


SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS users (
        user_id VARCHAR(255) PRIMARY KEY,
        first_name TEXT NOT NULL,
        last_name TEXT NOT NULL,
        address1 TEXT NOT NULL,
        address2 TEXT,
        city TEXT NOT NULL,
        country TEXT NOT NULL,
        state TEXT NOT NULL,
        zip TEXT NOT NULL,
        email TEXT NOT NULL,
        dob VARCHAR(32) NOT NULL,
        membership VARCHAR(64) NOT NULL
    )
    """,

    """
    CREATE TABLE IF NOT EXISTS user_payment_methods (
        user_id VARCHAR(255) NOT NULL,
        payment_method_id VARCHAR(255) NOT NULL,
        source VARCHAR(64) NOT NULL,
        brand VARCHAR(64),
        last_four VARCHAR(16),
        amount DOUBLE PRECISION,

        PRIMARY KEY (user_id, payment_method_id),
        FOREIGN KEY (user_id) REFERENCES users(user_id)
    )
    """,

    """
    CREATE TABLE IF NOT EXISTS user_saved_passengers (
        user_id VARCHAR(255) NOT NULL,
        passenger_index INTEGER NOT NULL,
        first_name TEXT NOT NULL,
        last_name TEXT NOT NULL,
        dob VARCHAR(32) NOT NULL,

        PRIMARY KEY (user_id, passenger_index),
        FOREIGN KEY (user_id) REFERENCES users(user_id)
    )
    """,

    """
    CREATE TABLE IF NOT EXISTS flights (
        flight_number VARCHAR(255) PRIMARY KEY,
        origin VARCHAR(32) NOT NULL,
        destination VARCHAR(32) NOT NULL,
        scheduled_departure_time_est VARCHAR(64) NOT NULL,
        scheduled_arrival_time_est VARCHAR(64) NOT NULL
    )
    """,

    """
    CREATE TABLE IF NOT EXISTS flight_dates (
        flight_number VARCHAR(255) NOT NULL,
        date VARCHAR(32) NOT NULL,
        status VARCHAR(64) NOT NULL,

        available_business INTEGER,
        available_economy INTEGER,
        available_basic_economy INTEGER,

        price_business INTEGER,
        price_economy INTEGER,
        price_basic_economy INTEGER,

        estimated_departure_time_est VARCHAR(64),
        estimated_arrival_time_est VARCHAR(64),
        actual_departure_time_est VARCHAR(64),
        actual_arrival_time_est VARCHAR(64),

        PRIMARY KEY (flight_number, date),
        FOREIGN KEY (flight_number) REFERENCES flights(flight_number)
    )
    """,

    """
    CREATE TABLE IF NOT EXISTS reservations (
        reservation_id VARCHAR(255) PRIMARY KEY,
        user_id VARCHAR(255) NOT NULL,
        origin VARCHAR(32) NOT NULL,
        destination VARCHAR(32) NOT NULL,
        flight_type VARCHAR(64) NOT NULL,
        cabin VARCHAR(64) NOT NULL,
        created_at VARCHAR(64) NOT NULL,
        total_baggages INTEGER NOT NULL,
        nonfree_baggages INTEGER NOT NULL,
        insurance VARCHAR(64) NOT NULL,
        status VARCHAR(64),

        FOREIGN KEY (user_id) REFERENCES users(user_id)
    )
    """,

    """
    CREATE TABLE IF NOT EXISTS reservation_flights (
        reservation_id VARCHAR(255) NOT NULL,
        flight_index INTEGER NOT NULL,
        flight_number VARCHAR(255) NOT NULL,
        origin VARCHAR(32) NOT NULL,
        destination VARCHAR(32) NOT NULL,
        date VARCHAR(32) NOT NULL,
        price INTEGER NOT NULL,

        PRIMARY KEY (reservation_id, flight_index),
        FOREIGN KEY (reservation_id)
            REFERENCES reservations(reservation_id),
        FOREIGN KEY (flight_number)
            REFERENCES flights(flight_number)
    )
    """,

    """
    CREATE TABLE IF NOT EXISTS reservation_passengers (
        reservation_id VARCHAR(255) NOT NULL,
        passenger_index INTEGER NOT NULL,
        first_name TEXT NOT NULL,
        last_name TEXT NOT NULL,
        dob VARCHAR(32) NOT NULL,

        PRIMARY KEY (reservation_id, passenger_index),
        FOREIGN KEY (reservation_id)
            REFERENCES reservations(reservation_id)
    )
    """,

    """
    CREATE TABLE IF NOT EXISTS reservation_payments (
        reservation_id VARCHAR(255) NOT NULL,
        payment_index INTEGER NOT NULL,
        payment_id VARCHAR(255) NOT NULL,
        amount INTEGER NOT NULL,

        PRIMARY KEY (reservation_id, payment_index),
        FOREIGN KEY (reservation_id)
            REFERENCES reservations(reservation_id)
    )
    """,
]


def _quote_identifier(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _ensure_database() -> None:
    """
    Create the PostgreSQL database if it does not already exist.

    CREATE DATABASE must run outside a transaction, so this connection uses
    autocommit=True.
    """
    database = POSTGRES_ODBC_CONFIG["database"]

    conn = connect_odbc(
        database=None,
        autocommit=True,
    )
    cursor = conn.cursor()

    try:
        cursor.execute(
            """
            SELECT 1
            FROM pg_database
            WHERE datname = ?
            """,
            (database,),
        )

        if cursor.fetchone() is None:
            cursor.execute(
                f"CREATE DATABASE {_quote_identifier(database)} "
                "ENCODING 'UTF8'"
            )
    finally:
        cursor.close()
        conn.close()


def _create_schema(conn: pyodbc.Connection) -> None:
    cursor = conn.cursor()

    try:
        for statement in SCHEMA_STATEMENTS:
            cursor.execute(statement)
    finally:
        cursor.close()


def _clear_existing_data(conn: pyodbc.Connection) -> None:
    cursor = conn.cursor()

    try:
        for table in [
            "reservation_payments",
            "reservation_passengers",
            "reservation_flights",
            "reservations",
            "flight_dates",
            "flights",
            "user_saved_passengers",
            "user_payment_methods",
            "users",
        ]:
            cursor.execute(f'DELETE FROM "{table}"')
    finally:
        cursor.close()


def _insert_users(
    conn: pyodbc.Connection,
    db: FlightDB,
) -> None:
    cursor = conn.cursor()

    try:
        for user_id, user in db.users.items():
            cursor.execute(
                """
                INSERT INTO users VALUES (
                    ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?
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

            for payment_method_id, payment_method in (
                user.payment_methods.items()
            ):
                cursor.execute(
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

            for passenger_index, passenger in enumerate(
                user.saved_passengers
            ):
                cursor.execute(
                    """
                    INSERT INTO user_saved_passengers
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        passenger_index,
                        passenger.first_name,
                        passenger.last_name,
                        passenger.dob,
                    ),
                )
    finally:
        cursor.close()


def _insert_flights(
    conn: pyodbc.Connection,
    db: FlightDB,
) -> None:
    cursor = conn.cursor()

    try:
        for flight_number, flight in db.flights.items():
            cursor.execute(
                """
                INSERT INTO flights
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    flight_number,
                    flight.origin,
                    flight.destination,
                    flight.scheduled_departure_time_est,
                    flight.scheduled_arrival_time_est,
                ),
            )

            for date, status in flight.dates.items():
                available_seats = getattr(
                    status,
                    "available_seats",
                    None,
                )
                prices = getattr(
                    status,
                    "prices",
                    None,
                )

                cursor.execute(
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
                        getattr(
                            status,
                            "estimated_departure_time_est",
                            None,
                        ),
                        getattr(
                            status,
                            "estimated_arrival_time_est",
                            None,
                        ),
                        getattr(
                            status,
                            "actual_departure_time_est",
                            None,
                        ),
                        getattr(
                            status,
                            "actual_arrival_time_est",
                            None,
                        ),
                    ),
                )
    finally:
        cursor.close()


def _insert_reservations(
    conn: pyodbc.Connection,
    db: FlightDB,
) -> None:
    cursor = conn.cursor()

    try:
        for reservation_id, reservation in db.reservations.items():
            cursor.execute(
                """
                INSERT INTO reservations VALUES (
                    ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?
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

            for flight_index, flight in enumerate(
                reservation.flights
            ):
                cursor.execute(
                    """
                    INSERT INTO reservation_flights
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        reservation_id,
                        flight_index,
                        flight.flight_number,
                        flight.origin,
                        flight.destination,
                        flight.date,
                        flight.price,
                    ),
                )

            for passenger_index, passenger in enumerate(
                reservation.passengers
            ):
                cursor.execute(
                    """
                    INSERT INTO reservation_passengers
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        reservation_id,
                        passenger_index,
                        passenger.first_name,
                        passenger.last_name,
                        passenger.dob,
                    ),
                )

            for payment_index, payment in enumerate(
                reservation.payment_history
            ):
                cursor.execute(
                    """
                    INSERT INTO reservation_payments
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        reservation_id,
                        payment_index,
                        payment.payment_id,
                        payment.amount,
                    ),
                )
    finally:
        cursor.close()


def materialize_airline_db(
    db: FlightDB,
) -> pyodbc.Connection:
    """
    Materialize the current FlightDB into PostgreSQL through ODBC.

    Existing rows are cleared and replaced by the current FlightDB snapshot.
    Returns an open native pyodbc.Connection.
    """
    _ensure_database()

    conn = connect_odbc(
        database=POSTGRES_ODBC_CONFIG["database"]
    )

    try:
        _create_schema(conn)
        _clear_existing_data(conn)
        _insert_users(conn, db)
        _insert_flights(conn, db)
        _insert_reservations(conn, db)

        conn.commit()
        return conn

    except Exception:
        conn.rollback()
        conn.close()
        raise
