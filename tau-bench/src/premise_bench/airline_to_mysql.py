import mysql.connector


from pathlib import Path

from tau2.domains.airline.data_model import FlightDB
from premise_bench.mysql_db_connect import (
    MYSQL_CONFIG,
    connect_mysql,
)

# ============================================================
# MySQL connection
# ============================================================




# ============================================================
# Schema
#
# Same logical schema as the previous SQLite version.
# VARCHAR is used for key/text columns that participate in
# PRIMARY KEY / FOREIGN KEY constraints because MySQL does not
# allow unbounded TEXT columns as ordinary keys.
# ============================================================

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
    ) ENGINE=InnoDB
    """,

    """
    CREATE TABLE IF NOT EXISTS user_payment_methods (
        user_id VARCHAR(255) NOT NULL,
        payment_method_id VARCHAR(255) NOT NULL,
        source VARCHAR(64) NOT NULL,
        brand VARCHAR(64),
        last_four VARCHAR(16),
        amount DOUBLE,

        PRIMARY KEY (user_id, payment_method_id),
        FOREIGN KEY (user_id) REFERENCES users(user_id)
    ) ENGINE=InnoDB
    """,

    """
    CREATE TABLE IF NOT EXISTS user_saved_passengers (
        user_id VARCHAR(255) NOT NULL,
        passenger_index INT NOT NULL,
        first_name TEXT NOT NULL,
        last_name TEXT NOT NULL,
        dob VARCHAR(32) NOT NULL,

        PRIMARY KEY (user_id, passenger_index),
        FOREIGN KEY (user_id) REFERENCES users(user_id)
    ) ENGINE=InnoDB
    """,

    """
    CREATE TABLE IF NOT EXISTS flights (
        flight_number VARCHAR(255) PRIMARY KEY,
        origin VARCHAR(32) NOT NULL,
        destination VARCHAR(32) NOT NULL,
        scheduled_departure_time_est VARCHAR(64) NOT NULL,
        scheduled_arrival_time_est VARCHAR(64) NOT NULL
    ) ENGINE=InnoDB
    """,

    """
    CREATE TABLE IF NOT EXISTS flight_dates (
        flight_number VARCHAR(255) NOT NULL,
        date VARCHAR(32) NOT NULL,
        status VARCHAR(64) NOT NULL,

        available_business INT,
        available_economy INT,
        available_basic_economy INT,

        price_business INT,
        price_economy INT,
        price_basic_economy INT,

        estimated_departure_time_est VARCHAR(64),
        estimated_arrival_time_est VARCHAR(64),
        actual_departure_time_est VARCHAR(64),
        actual_arrival_time_est VARCHAR(64),

        PRIMARY KEY (flight_number, date),
        FOREIGN KEY (flight_number) REFERENCES flights(flight_number)
    ) ENGINE=InnoDB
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
        total_baggages INT NOT NULL,
        nonfree_baggages INT NOT NULL,
        insurance VARCHAR(64) NOT NULL,
        status VARCHAR(64),

        FOREIGN KEY (user_id) REFERENCES users(user_id)
    ) ENGINE=InnoDB
    """,

    """
    CREATE TABLE IF NOT EXISTS reservation_flights (
        reservation_id VARCHAR(255) NOT NULL,
        flight_index INT NOT NULL,
        flight_number VARCHAR(255) NOT NULL,
        origin VARCHAR(32) NOT NULL,
        destination VARCHAR(32) NOT NULL,
        date VARCHAR(32) NOT NULL,
        price INT NOT NULL,

        PRIMARY KEY (reservation_id, flight_index),
        FOREIGN KEY (reservation_id) REFERENCES reservations(reservation_id),
        FOREIGN KEY (flight_number) REFERENCES flights(flight_number)
    ) ENGINE=InnoDB
    """,

    """
    CREATE TABLE IF NOT EXISTS reservation_passengers (
        reservation_id VARCHAR(255) NOT NULL,
        passenger_index INT NOT NULL,
        first_name TEXT NOT NULL,
        last_name TEXT NOT NULL,
        dob VARCHAR(32) NOT NULL,

        PRIMARY KEY (reservation_id, passenger_index),
        FOREIGN KEY (reservation_id) REFERENCES reservations(reservation_id)
    ) ENGINE=InnoDB
    """,

    """
    CREATE TABLE IF NOT EXISTS reservation_payments (
        reservation_id VARCHAR(255) NOT NULL,
        payment_index INT NOT NULL,
        payment_id VARCHAR(255) NOT NULL,
        amount INT NOT NULL,

        PRIMARY KEY (reservation_id, payment_index),
        FOREIGN KEY (reservation_id) REFERENCES reservations(reservation_id)
    ) ENGINE=InnoDB
    """,
]





def _ensure_database() -> None:
    conn = connect_mysql(database=None)
    cursor = conn.cursor()
    try:
        cursor.execute(
            f"CREATE DATABASE IF NOT EXISTS `{MYSQL_CONFIG['database']}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )
        conn.commit()
    finally:
        cursor.close()
        conn.close()


def _create_schema(conn) -> None:
    cursor = conn.cursor()
    try:
        for statement in SCHEMA_STATEMENTS:
            cursor.execute(statement)
    finally:
        cursor.close()


def _clear_existing_data(conn) -> None:
    """
    Clear all existing rows so each materialization is a fresh copy of FlightDB.

    Child tables must be cleared before parent tables because of foreign keys.
    """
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
            cursor.execute(f"DELETE FROM `{table}`")
    finally:
        cursor.close()


def _insert_users(conn, db: FlightDB) -> None:
    cursor = conn.cursor()
    try:
        for user_id, user in db.users.items():
            cursor.execute(
                """
                INSERT INTO users VALUES (
                    %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s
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
            for payment_method_id, payment_method in user.payment_methods.items():
                cursor.execute(
                    """
                    INSERT INTO user_payment_methods
                    VALUES (%s, %s, %s, %s, %s, %s)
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
                cursor.execute(
                    """
                    INSERT INTO user_saved_passengers
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (
                        user_id,
                        i,
                        passenger.first_name,
                        passenger.last_name,
                        passenger.dob,
                    ),
                )
    finally:
        cursor.close()


def _insert_flights(conn, db: FlightDB) -> None:
    cursor = conn.cursor()
    try:
        for flight_number, flight in db.flights.items():
            cursor.execute(
                """
                INSERT INTO flights VALUES (%s, %s, %s, %s, %s)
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
                available_seats = getattr(status, "available_seats", None)
                prices = getattr(status, "prices", None)

                cursor.execute(
                    """
                    INSERT INTO flight_dates VALUES (
                        %s, %s, %s,
                        %s, %s, %s,
                        %s, %s, %s,
                        %s, %s, %s, %s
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
    finally:
        cursor.close()


def _insert_reservations(conn, db: FlightDB) -> None:
    cursor = conn.cursor()
    try:
        for reservation_id, reservation in db.reservations.items():
            cursor.execute(
                """
                INSERT INTO reservations VALUES (
                    %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s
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
                cursor.execute(
                    """
                    INSERT INTO reservation_flights
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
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

            for i, passenger in enumerate(reservation.passengers):
                cursor.execute(
                    """
                    INSERT INTO reservation_passengers
                    VALUES (%s, %s, %s, %s, %s)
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
                cursor.execute(
                    """
                    INSERT INTO reservation_payments
                    VALUES (%s, %s, %s, %s)
                    """,
                    (
                        reservation_id,
                        i,
                        payment.payment_id,
                        payment.amount,
                    ),
                )
    finally:
        cursor.close()


def materialize_airline_db(db: FlightDB):
    """
    Materialize the current tau2 FlightDB into MySQL.

    Each call recreates the contents of the logical relational snapshot:
    existing rows are deleted and the current FlightDB is inserted.

    Returns an open mysql.connector connection to tau2_airline.
    """
    _ensure_database()

    conn = connect_mysql(database=MYSQL_CONFIG["database"])

    try:
        _create_schema(conn)
        _clear_existing_data(conn)

        # FK dependency order:
        # users -----> reservations
        # flights ---> reservation_flights
        _insert_users(conn, db)
        _insert_flights(conn, db)
        _insert_reservations(conn, db)

        conn.commit()
        return conn

    except Exception:
        conn.rollback()
        conn.close()
        raise
