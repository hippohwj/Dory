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
import random
import threading
import time
from collections.abc import Callable

from premise_bench.db_connect import connect_db


# ============================================================
# Key loading / Zipfian distribution
# ============================================================

def load_keys():
    conn = connect_db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute(
        """
        SELECT flight_number, date
        FROM flight_dates
        WHERE available_business IS NOT NULL
          AND available_business > 0
          AND price_business IS NOT NULL
        """
    )

    flight_keys = [
        (row["flight_number"], row["date"])
        for row in cursor.fetchall()
    ]

    cursor.execute(
        """
        SELECT reservation_id
        FROM reservations
        WHERE insurance != 'no'
        """
    )

    reservation_keys = [
        row["reservation_id"]
        for row in cursor.fetchall()
    ]
    
    cursor.execute(
        """
        SELECT DISTINCT user_id
        FROM reservations
        WHERE user_id IS NOT NULL
        """
    )

    user_keys = [
        row["user_id"]
        for row in cursor.fetchall()
    ]

    cursor.close()
    conn.close()

    return flight_keys, reservation_keys, user_keys


def prioritize_key(keys, target):
    """
    Put the Task 7 hot key at Zipf rank 1.
    """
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


# ============================================================
# One logical background transaction
# ============================================================

def run_transaction(
    name: str,
    operation: Callable,
    reasoning_delay: float,
    stats: dict,
    stats_lock: threading.Lock,
    stop_event: threading.Event,
    max_retries: int = 3,
) -> None:
    """
    Execute one logical transaction.

    Serialization/deadlock failures are retried using the SAME
    logical operation/key.

    The worker that calls this function is responsible for
    generating the next transaction after this one finishes.
    """

    total_start = time.monotonic()

    for attempt in range(max_retries + 1):

        # Task 7 already finished. Do not start another attempt.
        if stop_event.is_set():
            return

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

            operation(
                cursor,
                reasoning_delay,
                stop_event,
            )

            # Task 7 may have finished while this transaction
            # was doing simulated reasoning.
            #
            # Do not publish a background write after the
            # benchmark task has already finished.
            if stop_event.is_set():
                conn.rollback()

                print(
                    f"[concurrent transaction] STOP {name}; "
                    f"thread={threading.current_thread().name}; "
                    f"reason=task-finished"
                )

                return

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

            # Do not retry after Task 7 has finished.
            if stop_event.is_set():
                return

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






# ============================================================
# Task 7 interference workload
# ============================================================

def task7_interference(
    reasoning_delay: float,
    concurrency: int,
    stats: dict,
    stats_lock: threading.Lock,
    stop_event: threading.Event,
) -> None:
    """
    Run a closed-loop background workload for Task 7.

    `concurrency` means the number of persistent background clients.

    Each worker repeatedly performs:

        sample key
            ->
        begin transaction
            ->
        read
            ->
        simulated reasoning
            ->
        read
            ->
        simulated reasoning
            ->
        write
            ->
        commit/abort
            ->
        immediately start next transaction

    until stop_event is set by run_single_task().
    """

    # --------------------------------------------------------
    # Load candidate keys.
    # --------------------------------------------------------

    flight_keys, reservation_keys, user_keys = load_keys()

    # Task 7's important keys get Zipf rank 1.
    flight_keys = prioritize_key(
        flight_keys,
        ("HAT005", "2024-05-20"),
    )

    reservation_keys = prioritize_key(
        reservation_keys,
        "59XX6W",
    )
    
    user_keys = prioritize_key(
        user_keys,
        "daiki_muller_1116"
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
    
    user_weights = make_zipf_weights(
        len(user_keys),
        theta,
    )

    start = time.monotonic()

    print(
        f"[interference] START "
        f"concurrency={concurrency}, "
        f"reasoning_delay={reasoning_delay}, "
        f"theta={theta}; "
        f"t={start:.6f}"
    )

    # ========================================================
    # Transaction implementations
    # ========================================================

    def make_remove_business_seats_operation(
        flight_number,
        flight_date,
    ):
        """
        Bind one sampled flight key to one logical transaction.

        If SERIALIZABLE causes a retry, the retry continues to use
        the same flight key.
        """

        def remove_business_seats(
            cursor,
            delay: float,
            tx_stop_event: threading.Event,
        ) -> None:

            # ------------------------------------------------
            # Read 1: inspect target flight.
            # ------------------------------------------------

            cursor.execute(
                """
                SELECT available_business, price_business
                FROM flight_dates
                WHERE flight_number = %s
                  AND date = %s
                """,
                (flight_number, flight_date),
            )

            flight = cursor.fetchone()

            print(
                f"[{threading.current_thread().name}] "
                f"flight_key=({flight_number}, {flight_date}); "
                f"flight={flight}"
            )

            # Simulated LLM inference.
            #
            # Unlike time.sleep(), wait() returns immediately
            # when Task 7 finishes and stop_event is set.
            if tx_stop_event.wait(timeout=delay):
                return

            # ------------------------------------------------
            # Read 2: inspect reservations using this flight.
            # ------------------------------------------------

            cursor.execute(
                """
                SELECT reservation_id, flight_number, date, price
                FROM reservation_flights
                WHERE flight_number = %s
                  AND date = %s
                """,
                (flight_number, flight_date),
            )

            reservations = cursor.fetchall()

            print(
                f"[{threading.current_thread().name}] "
                f"flight_key=({flight_number}, {flight_date}); "
                f"reservations={reservations}"
            )

            # Simulated LLM inference.
            if tx_stop_event.wait(timeout=delay):
                return

            # ------------------------------------------------
            # Write.
            # ------------------------------------------------

            cursor.execute(
                """
                UPDATE flight_dates
                SET available_business = 0
                WHERE flight_number = %s
                  AND date = %s
                """,
                (flight_number, flight_date),
            )

        return remove_business_seats

    def make_remove_insurance_operation(
        reservation_id,
    ):
        """
        Bind one sampled reservation key to one logical transaction.
        """

        def remove_insurance(
            cursor,
            delay: float,
            tx_stop_event: threading.Event,
        ) -> None:

            # ------------------------------------------------
            # Read 1: inspect reservation state.
            # ------------------------------------------------

            cursor.execute(
                """
                SELECT reservation_id, insurance, status
                FROM reservations
                WHERE reservation_id = %s
                """,
                (reservation_id,),
            )

            reservation = cursor.fetchone()

            print(
                f"[{threading.current_thread().name}] "
                f"reservation_key={reservation_id}; "
                f"reservation={reservation}"
            )

            # Simulated LLM inference.
            if tx_stop_event.wait(timeout=delay):
                return

            # ------------------------------------------------
            # Read 2: inspect flights in this reservation.
            # ------------------------------------------------

            cursor.execute(
                """
                SELECT flight_number, date, price
                FROM reservation_flights
                WHERE reservation_id = %s
                """,
                (reservation_id,),
            )

            flights = cursor.fetchall()

            print(
                f"[{threading.current_thread().name}] "
                f"reservation_key={reservation_id}; "
                f"flights={flights}"
            )

            # Simulated LLM inference.
            if tx_stop_event.wait(timeout=delay):
                return

            # ------------------------------------------------
            # Write.
            # ------------------------------------------------

            cursor.execute(
                """
                UPDATE reservations
                SET insurance = 'no'
                WHERE reservation_id = %s
                """,
                (reservation_id,),
            )

        return remove_insurance



    # ========================================================
    # Persistent closed-loop worker
    # ========================================================

    def worker_loop(worker_id: int) -> None:
        """
        One persistent closed-loop background client.

        It has at most ONE outstanding transaction at a time:

            TX1 -> TX2 -> TX3 -> ...

        There is intentionally no think time between transactions.
        Therefore this is a back-to-back closed-loop workload.
        """

        logical_tx_id = 0

        while not stop_event.is_set():

            logical_tx_id += 1

            # ------------------------------------------------
            # Preserve the original round-robin assignment:
            #
            # even worker -> flight workload
            # odd worker  -> reservation workload
            #
            # But EACH logical transaction samples a NEW key.
            # ------------------------------------------------
            
            if worker_id % 2 == 0:

                flight_number, flight_date = sample_key(
                    flight_keys,
                    flight_weights,
                )

                operation = make_remove_business_seats_operation(
                    flight_number,
                    flight_date,
                )

                name = (
                    f"remove business seats "
                    f"{flight_number}/{flight_date}; "
                    f"logical_tx={logical_tx_id}"
                )
                
                
                
                
               

            else:

                reservation_id = sample_key(
                    reservation_keys,
                    reservation_weights,
                )

                operation = make_remove_insurance_operation(
                    reservation_id,
                )

                name = (
                    f"remove insurance {reservation_id}; "
                    f"logical_tx={logical_tx_id}"
                )
                
                
                

            # ------------------------------------------------
            # Execute one logical transaction.
            #
            # run_transaction() may internally retry the SAME
            # logical transaction.
            #
            # When it returns, immediately generate the next TX.
            # ------------------------------------------------

            run_transaction(
                name=name,
                operation=operation,
                reasoning_delay=reasoning_delay,
                stats=stats,
                stats_lock=stats_lock,
                stop_event=stop_event,
            )

        print(
            f"[interference] WORKER STOP "
            f"worker={worker_id}; "
            f"transactions_generated={logical_tx_id}"
        )

    # ========================================================
    # Start N persistent closed-loop clients
    # ========================================================

    threads: list[threading.Thread] = []

    for index in range(concurrency):

        thread = threading.Thread(
            target=worker_loop,
            args=(index,),
            name=f"task7-worker-{index}",
        )

        threads.append(thread)
        thread.start()

    # task7_interference() remains alive for the entire Task 7
    # execution. run_single_task() will eventually call:
    #
    #     stop_event.set()
    #
    # which wakes sleeping workers and makes them exit.
    for thread in threads:
        thread.join()

    end = time.monotonic()
    elapsed = end - start

    print(
        f"[interference] ALL WORKERS FINISHED "
        f"concurrency={concurrency}, "
        f"reasoning_delay={reasoning_delay}, "
        f"elapsed={elapsed:.3f}s; "
        f"t={end:.6f}"
    )