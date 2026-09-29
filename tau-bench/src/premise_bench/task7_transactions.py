# import threading
# from collections.abc import Callable

# from loguru import logger

# from premise_bench.airline_to_mysql import MYSQL_CONFIG, connect_mysql

# # from premise_bench.airline_to_odbc import ODBC_CONFIG, connect_odbc
# from premise_bench.db_connect import connect_db

# def run_transaction(
#       name: str,
#       operation: Callable,
#   ) -> None:
    
    

#     conn = connect_db()


#     cursor = conn.cursor(dictionary=True)

#     try:
#         # conn.start_transaction(
#         #     isolation_level="SERIALIZABLE"
#         # )
#         conn.begin_serializable()

#         logger.info(f"[concurrent transaction] BEGIN {name}")
#         operation(cursor)

#         conn.commit()
#         logger.info(f"[concurrent transaction] COMMIT {name}")

#     except Exception:
#         conn.rollback()
#         logger.exception(f"[concurrent transaction] ROLLBACK {name}")
#         raise

#     finally:
#         cursor.close()
#         conn.close()
    


# def task7_interference(stop_event: threading.Event) -> None:
#     print("!!!!!!!! INTERFERENCE THREAD STARTED !!!!!!!!")
      

    
#     if stop_event.wait(6):
#         print("QUIT HERE?????????????????????????????????")
#         return

#     def remove_business_seats(cursor) -> None:
#         cursor.execute(
#               """
#               UPDATE flight_dates
#               SET available_business = 0
#               WHERE flight_number = %s
#                 AND date = %s
#               """,
#               ("HAT005", "2024-05-20"),
#           )
        
#     print("!!!!!!!! ABOUT TO RUN T2 !!!!!!!!")
#     run_transaction(
#           "remove HAT005 business seats",
#           remove_business_seats,
#       )


#     if stop_event.wait(8):
#         print("QUIT HERE2?????????????????????????????????")
#         return

#     def remove_insurance(cursor) -> None:
#           cursor.execute(
#               """
#               UPDATE reservations
#               SET insurance = 'no'
#               WHERE reservation_id = %s
#               """,
#               ("59XX6W",),
#           )
#     print("!!!!!!!! ABOUT TO RUN T2 REMOVE INSURANCE !!!!!!!!")
#     run_transaction(
#           "remove insurance from 59XX6W",
#           remove_insurance,
#       )
import threading
import time
from collections.abc import Callable

from premise_bench.db_connect import connect_db

import random

def load_keys():
    conn = connect_db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT flight_number, date
        FROM flight_dates
        WHERE available_business IS NOT NULL
        AND available_business > 0
        AND price_business IS NOT NULL
    """)
    flight_keys = [
        (row["flight_number"], row["date"])
        for row in cursor.fetchall()
    ]

    cursor.execute("""
        SELECT reservation_id
        FROM reservations
        WHERE insurance != 'no'
    """)
    reservation_keys = [
        row["reservation_id"]
        for row in cursor.fetchall()
    ]

    cursor.close()
    conn.close()

    return flight_keys, reservation_keys

def prioritize_key(keys, target):
    return [
        target,
        *[key for key in keys if key != target],
    ]

def make_zipf_weights(n: int, theta: float) -> list[float]:
    return [
        1.0 / ((rank + 1) ** theta)
        for rank in range(n)
    ]



def sample_key(keys, weights):
    return random.choices(
        keys,
        weights=weights,
        k=1,
    )[0]

def run_transaction(
    name: str,
    operation: Callable,
    reasoning_delay: float,
    stats: dict,
    stats_lock: threading.Lock,
    max_retries: int = 3,
) -> None:

    total_start = time.monotonic()

    for attempt in range(max_retries + 1):
        with stats_lock:
            stats["attempts"] += 1
        conn = connect_db()
        cursor = conn.cursor(dictionary=True)

        attempt_start = time.monotonic()

        try:
            conn.begin_serializable()

            print(
                f"[concurrent transaction] BEGIN {name}; "
                f"thread={threading.current_thread().name}; "
                f"attempt={attempt + 1}"
            )

            operation(cursor, reasoning_delay)

            conn.commit()
            with stats_lock:
                stats["commits"] += 1
            end = time.monotonic()

            print(
                f"[concurrent transaction] COMMIT {name}; "
                f"thread={threading.current_thread().name}; "
                f"attempt={attempt + 1}; "
                f"attempt_elapsed={end - attempt_start:.3f}s; "
                f"total_elapsed={end - total_start:.3f}s"
            )

            return

        except Exception as e:
            conn.rollback()
            with stats_lock:
                stats["aborts"] += 1

            end = time.monotonic()

            print(
                f"[concurrent transaction] ABORT {name}; "
                f"thread={threading.current_thread().name}; "
                f"attempt={attempt + 1}; "
                f"attempt_elapsed={end - attempt_start:.3f}s; "
                f"error={e}"
            )

            if attempt == max_retries:
                print(
                    f"[concurrent transaction] GIVE UP {name}; "
                    f"thread={threading.current_thread().name}; "
                    f"attempts={attempt + 1}; "
                    f"total_elapsed={end - total_start:.3f}s"
                )
                with stats_lock:
                    stats["giveups"] += 1
                return

        finally:
            cursor.close()
            conn.close()


def task7_interference(
    reasoning_delay: float,
    concurrency: int,
    stats: dict,
    stats_lock: threading.Lock
) -> None:
    flight_keys, reservation_keys = load_keys()
    flight_keys = prioritize_key(
        flight_keys,
        ("HAT005", "2024-05-20"),
    )

    reservation_keys = prioritize_key(
        reservation_keys,
        "59XX6W",
    )
    theta = 1.2

    flight_weights = make_zipf_weights(
        len(flight_keys),
        theta,
    )

    reservation_weights = make_zipf_weights(
        len(reservation_keys),
        theta,
    )
    flight_key = sample_key(flight_keys, flight_weights)
    reservation_key = sample_key(reservation_keys, reservation_weights)
    flight_numer, flight_date = flight_key
    
    def remove_business_seats(
        cursor,
        delay: float,
    ) -> None:

        # Read 1: inspect the target flight.
        cursor.execute(
            """
            SELECT available_business, price_business
            FROM flight_dates
            WHERE flight_number = %s
              AND date = %s
            """,
            (flight_numer, flight_date),
        )
        flight = cursor.fetchone()

        print(
            f"[{threading.current_thread().name}] "
            f"flight={flight}"
        )

        # Simulated LLM inference.
        time.sleep(delay)

        # Read 2: inspect reservations using this flight.
        #
        # cabin is NOT in reservation_flights.
        cursor.execute(
            """
            SELECT reservation_id, flight_number, date, price
            FROM reservation_flights
            WHERE flight_number = %s
              AND date = %s
            """,
            (flight_numer, flight_date),
        )
        reservations = cursor.fetchall()

        print(
            f"[{threading.current_thread().name}] "
            f"reservations={reservations}"
        )

        # Simulated LLM inference.
        time.sleep(delay)

        # Write.
        cursor.execute(
            """
            UPDATE flight_dates
            SET available_business = 0
            WHERE flight_number = %s
              AND date = %s
            """,
            (flight_numer, flight_date),
        )

    def remove_insurance(
        cursor,
        delay: float,
    ) -> None:

        # Read 1: inspect reservation state.
        cursor.execute(
            """
            SELECT reservation_id, insurance, status
            FROM reservations
            WHERE reservation_id = %s
            """,
            (reservation_key,),
        )
        reservation = cursor.fetchone()

        print(
            f"[{threading.current_thread().name}] "
            f"reservation={reservation}"
        )

        # Simulated LLM inference.
        time.sleep(delay)

        # Read 2: inspect flights belonging to the reservation.
        #
        # cabin is NOT in reservation_flights.
        cursor.execute(
            """
            SELECT flight_number, date, price
            FROM reservation_flights
            WHERE reservation_id = %s
            """,
            (reservation_key,),
        )
        flights = cursor.fetchall()

        print(
            f"[{threading.current_thread().name}] "
            f"flights={flights}"
        )

        # Simulated LLM inference.
        time.sleep(delay)

        # Write.
        cursor.execute(
            """
            UPDATE reservations
            SET insurance = 'no'
            WHERE reservation_id = %s
            """,
            (reservation_key,),
        )

    operations = [
        (
            "remove business seats",
            remove_business_seats,
        ),
        (
            "remove insurance",
            remove_insurance,
        ),
    ]

    threads: list[threading.Thread] = []

    start = time.monotonic()

    print(
        f"[interference] START "
        f"concurrency={concurrency}, "
        f"reasoning_delay={reasoning_delay}; "
        f"t={start:.6f}"
    )
    

    # concurrency = TOTAL number of concurrent transactions.
    # Operations are assigned round-robin.
    for index in range(concurrency):
        name, operation = operations[index % len(operations)]

        thread = threading.Thread(
            target=run_transaction,
            args=(
                name,
                operation,
                reasoning_delay,
                stats, 
                stats_lock,
            ),
            name=f"task7-transaction-{index}",
        )

        threads.append(thread)
        thread.start()

    # Wait until every transaction has committed or rolled back.
    for thread in threads:
        thread.join()

    end = time.monotonic()
    elapsed = end - start

    print(
        f"[interference] ALL TRANSACTIONS FINISHED "
        f"concurrency={concurrency}, "
        f"reasoning_delay={reasoning_delay}, "
        f"elapsed={elapsed:.3f}s; "
        f"t={end:.6f}"
    )