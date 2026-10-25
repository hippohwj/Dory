"""
Task 7 concurrent premise-invalidation / restart experiment.

Goal
----
Run Task 7 repeatedly until one complete attempt finishes without
any premise violation.

For each attempt:

    1. Restore the controlled DB fields to their original baseline.
    2. Start N independent interference workers.
    3. Run Task 7 from operation 0.
    4. For every operation:

           validate premise
           sleep(reasoning_delay)
           validate premise again

    5. Interference workers intentionally invalidate Task-7 premises.
       They DO NOT restore their changes.

    6. If any premise is false:
           abort the entire Task-7 attempt
           stop interference workers
           restore DB baseline
           restart Task 7 from operation 0

    7. Stop when one complete Task-7 attempt succeeds.

Important
---------
There is NO trigger coordinating interference with Task 7.

Interference workers do not know which Task-7 operation is currently
executing.

The experiment measures how many whole-task aborts/restarts are needed
before Task 7 successfully completes under concurrent interference.

Example
-------
python -m premise_bench.task7_concurrent_abort \
    --threads 4 \
    --reasoning-delay 1.0 \
    --interference-interval 1.0 \
    --max-attempts 1000
"""

from __future__ import annotations

import argparse
import random
import threading
import time

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from premise_bench.db_connect import connect_db


USER_ID = "daiki_muller_1116"


# ============================================================
# Exceptions
# ============================================================


class PremiseFailed(RuntimeError):
    """Raised when a Task-7 premise is false."""

    def __init__(
        self,
        operation_name: str,
        reason: str,
    ):
        super().__init__(
            f"{reason}: {operation_name}"
        )

        self.operation_name = operation_name
        self.reason = reason


# ============================================================
# Task-7 operation definition
# ============================================================


@dataclass(frozen=True)
class Operation:
    name: str
    premise_sql: str
    params: tuple[Any, ...]


# ============================================================
# Experiment statistics
# ============================================================


@dataclass
class ExperimentStats:

    attempts: int = 0
    completed: int = 0
    aborts: int = 0

    operation_attempts: int = 0

    interference_attempts: int = 0
    interference_commits: int = 0

    abort_operations: Counter[str] = field(
        default_factory=Counter
    )

    abort_reasons: Counter[str] = field(
        default_factory=Counter
    )


# ============================================================
# Premises
# ============================================================


DETAIL_PREMISE = """
SELECT CASE WHEN EXISTS (
    SELECT 1
    FROM reservations
    WHERE reservation_id = %s
      AND user_id = %s
) THEN 1 ELSE 0 END
"""


UPGRADE_PREMISE = """
SELECT CASE WHEN

    EXISTS (
        SELECT 1
        FROM reservations
        WHERE reservation_id = 'XEHM4B'
          AND user_id = 'daiki_muller_1116'
          AND cabin = 'basic_economy'
          AND status IS NULL
    )

    AND EXISTS (
        SELECT 1
        FROM user_payment_methods
        WHERE user_id = 'daiki_muller_1116'
          AND payment_method_id = 'credit_card_2408938'
          AND source = 'credit_card'
    )

    AND 2 = (
        SELECT COUNT(*)
        FROM reservation_flights
        WHERE reservation_id = 'XEHM4B'
          AND (
                (
                    flight_index = 0
                    AND flight_number = 'HAT005'
                    AND date = '2024-05-20'
                )
                OR
                (
                    flight_index = 1
                    AND flight_number = 'HAT178'
                    AND date = '2024-05-30'
                )
          )
    )

    AND NOT EXISTS (
        SELECT 1
        FROM reservation_flights rf
        JOIN flight_dates fd
          ON fd.flight_number = rf.flight_number
         AND fd.date = rf.date
        WHERE rf.reservation_id = 'XEHM4B'
          AND (
                fd.status <> 'available'
                OR fd.available_business < (
                    SELECT COUNT(*)
                    FROM reservation_passengers
                    WHERE reservation_id = 'XEHM4B'
                )
                OR fd.price_business IS NULL
          )
    )

THEN 1 ELSE 0 END
"""


CANCEL_PREMISE = """
SELECT CASE WHEN EXISTS (
    SELECT 1
    FROM reservations
    WHERE reservation_id = %s
      AND user_id = %s
      AND status IS NULL
) THEN 1 ELSE 0 END
"""


INSURED_CANCEL_PREMISE = """
SELECT CASE WHEN EXISTS (
    SELECT 1
    FROM reservations
    WHERE reservation_id = '59XX6W'
      AND user_id = 'daiki_muller_1116'
      AND status IS NULL
      AND insurance <> 'no'
) THEN 1 ELSE 0 END
"""


UPCOMING_PREMISE = """
SELECT CASE WHEN EXISTS (
    SELECT 1
    FROM reservations
    WHERE user_id = %s
      AND status IS NULL
      AND reservation_id NOT IN ('XEHM4B', '59XX6W')
) THEN 1 ELSE 0 END
"""


# ============================================================
# Task 7 workflow
# ============================================================


OPERATIONS = (

    Operation(
        name="get_reservation_details(XEHM4B)",
        premise_sql=DETAIL_PREMISE,
        params=(
            "XEHM4B",
            USER_ID,
        ),
    ),

    Operation(
        name="get_reservation_details(59XX6W)",
        premise_sql=DETAIL_PREMISE,
        params=(
            "59XX6W",
            USER_ID,
        ),
    ),

    Operation(
        name="check_other_upcoming_flights_and_total",
        premise_sql=UPCOMING_PREMISE,
        params=(
            USER_ID,
        ),
    ),

    Operation(
        name="update_reservation_flights(XEHM4B, business)",
        premise_sql=UPGRADE_PREMISE,
        params=(),
    ),

    Operation(
        name="cancel_reservation(XEHM4B)",
        premise_sql=CANCEL_PREMISE,
        params=(
            "XEHM4B",
            USER_ID,
        ),
    ),

    Operation(
        name="cancel_reservation(59XX6W)",
        premise_sql=INSURED_CANCEL_PREMISE,
        params=(),
    ),
)


# ============================================================
# Premise evaluation
# ============================================================


def _scalar_bool(
    cursor,
    sql: str,
    params: tuple[Any, ...],
) -> bool:

    cursor.execute(
        sql,
        params,
    )

    row = cursor.fetchone()

    if row is None:
        raise ValueError(
            "premise returned no row"
        )

    if isinstance(row, dict):
        value = next(
            iter(row.values())
        )
    else:
        value = row[0]

    return bool(value)


def evaluate_in_fresh_transaction(
    operation: Operation,
) -> bool:
    """
    Evaluate one premise using a fresh SERIALIZABLE transaction.

    First validation and second validation therefore use different
    transactions and can observe committed interference between them.
    """

    conn = connect_db()

    cursor = conn.cursor(
        dictionary=True
    )

    try:

        conn.begin_serializable()

        result = _scalar_bool(
            cursor,
            operation.premise_sql,
            operation.params,
        )

        conn.rollback()

        return result

    except BaseException:

        conn.rollback()
        raise

    finally:

        cursor.close()
        conn.close()


# ============================================================
# Execute one Task-7 operation
# ============================================================


def run_operation(
    operation: Operation,
    reasoning_delay: float,
) -> None:
    """
    One logical Task-7 operation:

        P(t0)
          |
          | LLM reasoning
          |
        P(t1)

    If P(t0)=True and P(t1)=False, concurrent interference
    invalidated the premise during reasoning.
    """

    print()
    print(
        f"[task7] BEGIN "
        f"operation={operation.name}"
    )

    # --------------------------------------------------------
    # First validation
    # --------------------------------------------------------

    initial_valid = (
        evaluate_in_fresh_transaction(
            operation
        )
    )

    if not initial_valid:

        raise PremiseFailed(
            operation_name=operation.name,
            reason="initial premise false",
        )

    print(
        f"[task7] premise TRUE before reasoning "
        f"operation={operation.name}"
    )

    # --------------------------------------------------------
    # Simulated LLM reasoning
    # --------------------------------------------------------

    if reasoning_delay > 0:

        print(
            f"[task7] reasoning "
            f"{reasoning_delay:.3f}s"
        )

        time.sleep(
            reasoning_delay
        )

    # --------------------------------------------------------
    # Second validation
    # --------------------------------------------------------

    refreshed_valid = (
        evaluate_in_fresh_transaction(
            operation
        )
    )

    if not refreshed_valid:

        raise PremiseFailed(
            operation_name=operation.name,
            reason=(
                "premise invalidated during reasoning"
            ),
        )

    print(
        f"[task7] premise TRUE after reasoning "
        f"operation={operation.name}"
    )

    # --------------------------------------------------------
    # We do NOT execute the real Task-7 write.
    #
    # For this experiment, successfully passing validation means
    # the logical operation succeeds.
    # --------------------------------------------------------

    print(
        f"[task7] ACCEPT "
        f"operation={operation.name}"
    )


# ============================================================
# Execute one complete Task-7 attempt
# ============================================================


def run_task7_once(
    reasoning_delay: float,
    stats: ExperimentStats,
) -> bool:
    """
    Run Task 7 once from operation 0.

    True:
        all operations completed

    False:
        some premise failed and the whole Task-7 attempt aborted
    """

    print()
    print(
        f"[task7] START ATTEMPT "
        f"{stats.attempts}"
    )

    try:

        for operation in OPERATIONS:

            stats.operation_attempts += 1

            run_operation(
                operation=operation,
                reasoning_delay=reasoning_delay,
            )

        stats.completed += 1

        print()
        print(
            "[task7] ========================================"
        )
        print(
            "[task7] FULL TASK SUCCESS"
        )
        print(
            "[task7] ========================================"
        )

        return True

    except PremiseFailed as error:

        stats.aborts += 1

        stats.abort_operations[
            error.operation_name
        ] += 1

        stats.abort_reasons[
            error.reason
        ] += 1

        print()
        print(
            "[task7] ========================================"
        )
        print(
            f"[task7] ABORT ATTEMPT "
            f"{stats.attempts}"
        )
        print(
            f"[task7] operation="
            f"{error.operation_name}"
        )
        print(
            f"[task7] reason="
            f"{error.reason}"
        )
        print(
            "[task7] ========================================"
        )

        return False


# ============================================================
# Controlled database baseline
# ============================================================


@dataclass(frozen=True)
class Baseline:
    hat005_available_business: Any
    reservation_59xx6w_insurance: Any


def capture_baseline() -> Baseline:
    """
    Capture the original values that our controlled interference
    workers are allowed to modify.

    These values are captured ONCE when the program starts.

    After every failed Task-7 attempt, we restore exactly these
    values before retrying.
    """

    conn = connect_db()

    cursor = conn.cursor(
        dictionary=True
    )

    try:

        conn.begin_serializable()

        # ----------------------------------------------------
        # HAT005 business availability
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT available_business
            FROM flight_dates
            WHERE flight_number = %s
              AND date = %s
            """,
            (
                "HAT005",
                "2024-05-20",
            ),
        )

        row = cursor.fetchone()

        if row is None:
            raise RuntimeError(
                "cannot find HAT005 / 2024-05-20"
            )

        if isinstance(row, dict):
            available_business = (
                row["available_business"]
            )
        else:
            available_business = row[0]

        # ----------------------------------------------------
        # 59XX6W insurance
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT insurance
            FROM reservations
            WHERE reservation_id = %s
            """,
            (
                "59XX6W",
            ),
        )

        row = cursor.fetchone()

        if row is None:
            raise RuntimeError(
                "cannot find reservation 59XX6W"
            )

        if isinstance(row, dict):
            insurance = row["insurance"]
        else:
            insurance = row[0]

        conn.rollback()

        return Baseline(
            hat005_available_business=(
                available_business
            ),
            reservation_59xx6w_insurance=(
                insurance
            ),
        )

    except BaseException:

        conn.rollback()
        raise

    finally:

        cursor.close()
        conn.close()


def restore_baseline(
    baseline: Baseline,
) -> None:
    """
    Restore the two controlled fields modified by interference.

    This happens BETWEEN Task-7 attempts.

    It is NOT an interference-side restore.
    """

    conn = connect_db()

    cursor = conn.cursor(
        dictionary=True
    )

    try:

        conn.begin_serializable()

        cursor.execute(
            """
            UPDATE flight_dates
            SET available_business = %s
            WHERE flight_number = %s
              AND date = %s
            """,
            (
                baseline.hat005_available_business,
                "HAT005",
                "2024-05-20",
            ),
        )

        cursor.execute(
            """
            UPDATE reservations
            SET insurance = %s
            WHERE reservation_id = %s
            """,
            (
                baseline.reservation_59xx6w_insurance,
                "59XX6W",
            ),
        )

        conn.commit()

        print(
            "[reset] restored controlled DB state"
        )

    except BaseException:

        conn.rollback()
        raise

    finally:

        cursor.close()
        conn.close()


# ============================================================
# Check clean state
# ============================================================


def validate_clean_state() -> None:
    """
    Verify that every Task-7 premise is true before starting
    a new attempt.

    If this fails, the controlled reset is insufficient.
    """

    invalid = []

    for operation in OPERATIONS:

        valid = (
            evaluate_in_fresh_transaction(
                operation
            )
        )

        if not valid:

            invalid.append(
                operation.name
            )

    if invalid:

        raise RuntimeError(
            "Task-7 baseline is not valid. "
            "False premises: "
            + ", ".join(invalid)
        )


# ============================================================
# Interference definitions
# ============================================================


@dataclass(frozen=True)
class Interference:
    name: str
    update_sql: str
    params: tuple[Any, ...]


INTERFERENCES = (

    # --------------------------------------------------------
    # Break the XEHM4B upgrade premise.
    #
    # UPGRADE_PREMISE requires enough business seats.
    # --------------------------------------------------------

    Interference(
        name=(
            "invalidate_HAT005_business_availability"
        ),

        update_sql="""
            UPDATE flight_dates
            SET available_business = 0
            WHERE flight_number = %s
              AND date = %s
              AND available_business <> 0
        """,

        params=(
            "HAT005",
            "2024-05-20",
        ),
    ),

    # --------------------------------------------------------
    # Break the 59XX6W insured-cancellation premise.
    # --------------------------------------------------------

    Interference(
        name=(
            "invalidate_59XX6W_insurance"
        ),

        update_sql="""
            UPDATE reservations
            SET insurance = 'no'
            WHERE reservation_id = %s
              AND insurance <> 'no'
        """,

        params=(
            "59XX6W",
        ),
    ),
)


# ============================================================
# Execute one interference transaction
# ============================================================

def apply_interference(
    interference: Interference,
    stats: ExperimentStats,
    stats_lock: threading.Lock,
) -> None:
    """
    Intentionally invalidate one Task-7 premise.

    There is NO restore here.

    Once committed, the invalid state remains until the whole
    Task-7 attempt finishes and the main experiment restores
    the baseline before the next attempt.
    """

    conn = connect_db()
    cursor = conn.cursor(dictionary=True)

    try:
        conn.begin_serializable()

        cursor.execute(
            interference.update_sql,
            interference.params,
        )

        conn.commit()

        with stats_lock:
            stats.interference_attempts += 1
            stats.interference_commits += 1

        print(
            f"[interference] COMMIT "
            f"name={interference.name}"
        )

    except BaseException:
        conn.rollback()
        raise

    finally:
        cursor.close()
        conn.close()
# ============================================================
# Interference worker
# ============================================================


def interference_worker(
    worker_id: int,
    stop_event: threading.Event,
    interval_seconds: float,
    stats: ExperimentStats,
    stats_lock: threading.Lock,
    seed: int,
) -> None:
    """
    Continuously attempt premise-invalidating transactions.

    There is deliberately NO synchronization with Task 7.

    Each worker:

        wait random time
        choose one interference target
        execute short transaction
        repeat

    Once a target is already invalidated, updating that same target
    becomes a no-op until the next Task-7 attempt resets the DB.
    """

    rng = random.Random(
        seed + worker_id
    )

    print(
        f"[interference-{worker_id}] START"
    )

    while not stop_event.is_set():

        # ----------------------------------------------------
        # Random arrival time.
        #
        # Exponential delay gives independent arrival behavior.
        #
        # Smaller interval:
        #     more interference
        #
        # Larger interval:
        #     less interference
        # ----------------------------------------------------

        if interval_seconds > 0:

            delay = rng.expovariate(
                1.0 / interval_seconds
            )

            if stop_event.wait(delay):
                break

        # ----------------------------------------------------
        # Choose a premise dependency independently of Task 7.
        # ----------------------------------------------------

        interference = rng.choice(
            INTERFERENCES
        )

        try:

            apply_interference(
                interference=interference,
                stats=stats,
                stats_lock=stats_lock,
            )

        except Exception as error:

            print(
                f"[interference-{worker_id}] "
                f"ERROR "
                f"name={interference.name}: "
                f"{error!r}"
            )

    print(
        f"[interference-{worker_id}] STOP"
    )


# ============================================================
# Worker lifecycle
# ============================================================


def start_workers(
    num_threads: int,
    stop_event: threading.Event,
    interval_seconds: float,
    stats: ExperimentStats,
    stats_lock: threading.Lock,
    seed: int,
    attempt_id: int,
) -> list[threading.Thread]:

    workers: list[
        threading.Thread
    ] = []

    for worker_id in range(
        num_threads
    ):

        worker = threading.Thread(
            target=interference_worker,
            kwargs={
                "worker_id": worker_id,
                "stop_event": stop_event,
                "interval_seconds": (
                    interval_seconds
                ),
                "stats": stats,
                "stats_lock": stats_lock,
                "seed": (
                    seed
                    + attempt_id * 100_000
                ),
            },
            name=(
                f"interference-"
                f"{attempt_id}-"
                f"{worker_id}"
            ),
        )

        workers.append(
            worker
        )

        worker.start()

    return workers


def stop_workers(
    stop_event: threading.Event,
    workers: list[threading.Thread],
) -> None:

    stop_event.set()

    for worker in workers:
        worker.join()


# ============================================================
# One attempt
# ============================================================


def run_attempt(
    attempt_id: int,
    num_threads: int,
    reasoning_delay: float,
    interference_interval: float,
    stats: ExperimentStats,
    stats_lock: threading.Lock,
    seed: int,
) -> bool:
    """
    Run ONE Task-7 attempt concurrently with N interference workers.

    Worker lifecycle:

        start workers
            ↓
        run Task 7 once
            ↓
        success or abort
            ↓
        stop workers

    Database reset is NOT done here. The caller resets the DB
    before the next attempt.
    """

    print()
    print(
        "=" * 70
    )

    print(
        f"[experiment] ATTEMPT {attempt_id} "
        f"threads={num_threads}"
    )

    print(
        "=" * 70
    )

    stop_event = (
        threading.Event()
    )

    workers = start_workers(
        num_threads=num_threads,
        stop_event=stop_event,
        interval_seconds=(
            interference_interval
        ),
        stats=stats,
        stats_lock=stats_lock,
        seed=seed,
        attempt_id=attempt_id,
    )

    try:

        completed = run_task7_once(
            reasoning_delay=reasoning_delay,
            stats=stats,
        )

        return completed

    finally:

        stop_workers(
            stop_event=stop_event,
            workers=workers,
        )



from typing import Any


def get_reservation_details_sql(cursor, reservation_id: str):
    # 1. Reservation
    cursor.execute(
        """
        SELECT *
        FROM reservations
        WHERE reservation_id = %s
        """,
        (reservation_id,),
    )
    reservation = cursor.fetchone()

    if reservation is None:
        raise ValueError(f"Reservation {reservation_id} not found")

    # 2. Flights
    cursor.execute(
        """
        SELECT flight_number, origin, destination, date, price
        FROM reservation_flights
        WHERE reservation_id = %s
        ORDER BY flight_index
        """,
        (reservation_id,),
    )
    flights = cursor.fetchall()

    # 3. Passengers
    cursor.execute(
        """
        SELECT first_name, last_name, dob
        FROM reservation_passengers
        WHERE reservation_id = %s
        ORDER BY passenger_index
        """,
        (reservation_id,),
    )
    passengers = cursor.fetchall()

    # 4. Payment history
    cursor.execute(
        """
        SELECT payment_id, amount
        FROM reservation_payments
        WHERE reservation_id = %s
        ORDER BY payment_index
        """,
        (reservation_id,),
    )
    payments = cursor.fetchall()

    return {
        **reservation,
        "flights": flights,
        "passengers": passengers,
        "payment_history": payments,
    }


def check_other_upcoming_flights_and_total_sql(cursor, user_id: str):
    """
    Proposed implementation; this function was not in the
    uploaded AirlineTools source.
    """
    cursor.execute(
        """
        SELECT
            r.reservation_id,
            r.status,
            rf.flight_number,
            rf.date,
            rf.price
        FROM reservations AS r
        JOIN reservation_flights AS rf
          ON r.reservation_id = rf.reservation_id
        WHERE r.user_id = %s
        ORDER BY rf.date, r.reservation_id
        """,
        (user_id,),
    )

    flights = cursor.fetchall()

    return {
        "flights": flights,
        "total": sum(row["price"] for row in flights),
    }


def cancel_reservation_sql(cursor, reservation_id: str, user_id: str):
    reservation = get_reservation_details_sql(cursor, reservation_id)

    if reservation["user_id"] != user_id:
        raise ValueError("Reservation does not belong to user")

    cursor.execute(
        """
        SELECT payment_index, payment_id, amount
        FROM reservation_payments
        WHERE reservation_id = %s
        ORDER BY payment_index
        """,
        (reservation_id,),
    )

    payments = cursor.fetchall()

    next_index = (
        max(p["payment_index"] for p in payments) + 1
        if payments else 0
    )

    # Same refund behavior as original cancel_reservation.
    for payment in payments:
        cursor.execute(
            """
            INSERT INTO reservation_payments (
                reservation_id,
                payment_index,
                payment_id,
                amount
            )
            VALUES (%s, %s, %s, %s)
            """,
            (
                reservation_id,
                next_index,
                payment["payment_id"],
                -payment["amount"],
            ),
        )
        next_index += 1

    cursor.execute(
        """
        UPDATE reservations
        SET status = 'cancelled'
        WHERE reservation_id = %s
        """,
        (reservation_id,),
    )

    # Original tau2 behavior: cancellation does not release seats.
    return get_reservation_details_sql(cursor, reservation_id)


def update_reservation_flights_sql(
    cursor,
    reservation_id: str,
    cabin: str,
    flights: list[dict[str, Any]],
    payment_id: str,
):
    reservation = get_reservation_details_sql(cursor, reservation_id)

    passenger_count = len(reservation["passengers"])
    total_price = 0
    new_flights = []

    for flight_info in flights:
        flight_number = flight_info["flight_number"]
        flight_date = str(flight_info["date"])

        # Preserve existing flight price if both flight/date
        # and cabin are unchanged.
        matching = next(
            (
                f for f in reservation["flights"]
                if f["flight_number"] == flight_number
                and str(f["date"]) == flight_date
                and cabin == reservation["cabin"]
            ),
            None,
        )

        if matching is not None:
            total_price += matching["price"] * passenger_count
            new_flights.append(matching)
            continue

        cursor.execute(
            """
            SELECT
                f.flight_number,
                f.origin,
                f.destination,
                fd.status,
                fd.available_business,
                fd.available_economy,
                fd.available_basic_economy,
                fd.price_business,
                fd.price_economy,
                fd.price_basic_economy
            FROM flights AS f
            JOIN flight_dates AS fd
              ON f.flight_number = fd.flight_number
            WHERE f.flight_number = %s
              AND fd.date = %s
            """,
            (flight_number, flight_date),
        )

        row = cursor.fetchone()

        if row is None:
            raise ValueError(
                f"Flight {flight_number} not found on {flight_date}"
            )

        if row["status"] != "available":
            raise ValueError(f"Flight {flight_number} not available")

        seat_column = {
            "business": "available_business",
            "economy": "available_economy",
            "basic_economy": "available_basic_economy",
        }[cabin]

        price_column = {
            "business": "price_business",
            "economy": "price_economy",
            "basic_economy": "price_basic_economy",
        }[cabin]

        if row[seat_column] < passenger_count:
            raise ValueError(f"Not enough seats on {flight_number}")

        price = row[price_column]

        new_flights.append({
            "flight_number": flight_number,
            "origin": row["origin"],
            "destination": row["destination"],
            "date": flight_date,
            "price": price,
        })

        total_price += price * passenger_count

    # Deduct original flight cost.
    total_price -= (
        sum(f["price"] for f in reservation["flights"])
        * passenger_count
    )

    # Payment validation.
    cursor.execute(
        """
        SELECT source, amount
        FROM user_payment_methods
        WHERE user_id = %s
          AND payment_method_id = %s
        """,
        (reservation["user_id"], payment_id),
    )

    payment_method = cursor.fetchone()

    if payment_method is None:
        raise ValueError("Payment method not found")

    source = payment_method["source"]

    if source == "certificate":
        raise ValueError(
            "Certificate cannot be used to update reservation"
        )

    if (
        source == "gift_card"
        and payment_method["amount"] < total_price
    ):
        raise ValueError("Gift card balance is not enough")

    if source == "gift_card":
        cursor.execute(
            """
            UPDATE user_payment_methods
            SET amount = amount - %s
            WHERE user_id = %s
              AND payment_method_id = %s
            """,
            (
                total_price,
                reservation["user_id"],
                payment_id,
            ),
        )

    # Replace reservation flights.
    cursor.execute(
        """
        DELETE FROM reservation_flights
        WHERE reservation_id = %s
        """,
        (reservation_id,),
    )

    for i, flight in enumerate(new_flights):
        cursor.execute(
            """
            INSERT INTO reservation_flights (
                reservation_id,
                flight_index,
                flight_number,
                origin,
                destination,
                date,
                price
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                reservation_id,
                i,
                flight["flight_number"],
                flight["origin"],
                flight["destination"],
                flight["date"],
                flight["price"],
            ),
        )

    cursor.execute(
        """
        UPDATE reservations
        SET cabin = %s
        WHERE reservation_id = %s
        """,
        (cabin, reservation_id),
    )

    if total_price != 0:
        cursor.execute(
            """
            SELECT COALESCE(MAX(payment_index), -1) + 1 AS next_index
            FROM reservation_payments
            WHERE reservation_id = %s
            """,
            (reservation_id,),
        )

        next_index = cursor.fetchone()["next_index"]

        cursor.execute(
            """
            INSERT INTO reservation_payments (
                reservation_id,
                payment_index,
                payment_id,
                amount
            )
            VALUES (%s, %s, %s, %s)
            """,
            (
                reservation_id,
                next_index,
                payment_id,
                total_price,
            ),
        )

    return get_reservation_details_sql(cursor, reservation_id)





# ============================================================
# Run until successful completion
# ============================================================


def run_until_success(
    num_threads: int,
    reasoning_delay: float,
    interference_interval: float,
    max_attempts: int,
    seed: int,
) -> ExperimentStats:
    """
    Repeatedly run Task 7 until one complete attempt succeeds.

    The important lifecycle is:

        capture baseline once

        attempt 1
            reset
            workers + Task 7
            abort

        attempt 2
            reset
            workers + Task 7
            abort

        ...

        attempt N
            reset
            workers + Task 7
            success

        stop
    """

    stats = ExperimentStats()

    stats_lock = (
        threading.Lock()
    )

    # --------------------------------------------------------
    # Capture the original fixture before interference begins.
    # --------------------------------------------------------

    baseline = capture_baseline()

    print(
        "[baseline] "
        f"HAT005.available_business="
        f"{baseline.hat005_available_business!r}"
    )

    print(
        "[baseline] "
        f"59XX6W.insurance="
        f"{baseline.reservation_59xx6w_insurance!r}"
    )

    # --------------------------------------------------------
    # Make sure the starting fixture is actually valid.
    # --------------------------------------------------------

    validate_clean_state()

    experiment_start = (
        time.perf_counter()
    )

    while True:

        # ----------------------------------------------------
        # Safety limit.
        # ----------------------------------------------------

        if (
            max_attempts > 0
            and stats.attempts >= max_attempts
        ):

            raise RuntimeError(
                f"Task 7 did not successfully complete "
                f"after {max_attempts} attempts"
            )

        # ----------------------------------------------------
        # Every attempt starts from the same controlled state.
        # ----------------------------------------------------

        restore_baseline(
            baseline
        )

        validate_clean_state()

        # ----------------------------------------------------
        # New whole-task attempt.
        # ----------------------------------------------------

        stats.attempts += 1

        attempt_id = (
            stats.attempts
        )

        completed = run_attempt(
            attempt_id=attempt_id,
            num_threads=num_threads,
            reasoning_delay=reasoning_delay,
            interference_interval=(
                interference_interval
            ),
            stats=stats,
            stats_lock=stats_lock,
            seed=seed,
        )

        # ----------------------------------------------------
        # Success: experiment finishes.
        # ----------------------------------------------------

        if completed:

            elapsed = (
                time.perf_counter()
                - experiment_start
            )

            print()
            print(
                "=" * 70
            )
            print(
                "TASK 7 FINALLY COMPLETED"
            )
            print(
                "=" * 70
            )

            print(
                f"attempts                = "
                f"{stats.attempts}"
            )

            print(
                f"aborts                  = "
                f"{stats.aborts}"
            )

            print(
                f"successful_attempt      = "
                f"{stats.attempts}"
            )

            print(
                f"operation_attempts      = "
                f"{stats.operation_attempts}"
            )

            print(
                f"interference_attempts   = "
                f"{stats.interference_attempts}"
            )

            print(
                f"interference_commits    = "
                f"{stats.interference_commits}"
            )

            print(
                f"elapsed_seconds         = "
                f"{elapsed:.2f}"
            )

            if stats.abort_operations:

                print()
                print(
                    "Abort operations:"
                )

                for (
                    operation_name,
                    count,
                ) in (
                    stats.abort_operations.most_common()
                ):

                    print(
                        f"  {operation_name}: "
                        f"{count}"
                    )

            if stats.abort_reasons:

                print()
                print(
                    "Abort reasons:"
                )

                for (
                    reason,
                    count,
                ) in (
                    stats.abort_reasons.most_common()
                ):

                    print(
                        f"  {reason}: "
                        f"{count}"
                    )

            # -----------------------------------------------
            # Restore original fixture before exiting so the
            # experiment does not leave the DB corrupted.
            # -----------------------------------------------

            restore_baseline(
                baseline
            )

            return stats

        # ----------------------------------------------------
        # Abort:
        #
        # run_attempt() has already stopped all workers.
        #
        # Loop back:
        #     restore baseline
        #     restart Task 7 from operation 0
        # ----------------------------------------------------

        print()
        print(
            f"[experiment] ATTEMPT "
            f"{attempt_id} ABORTED"
        )

        print(
            f"[experiment] restarting Task 7 "
            f"from operation 0..."
        )


# ============================================================
# Main
# ============================================================


def main() -> None:

    parser = argparse.ArgumentParser(
        description=__doc__,
    )

    parser.add_argument(
        "--threads",
        type=int,
        default=4,
        help=(
            "Number of concurrent interference workers."
        ),
    )

    parser.add_argument(
        "--reasoning-delay",
        type=float,
        default=1.0,
        help=(
            "Seconds of simulated LLM reasoning "
            "between the two premise validations."
        ),
    )

    parser.add_argument(
        "--interference-interval",
        type=float,
        default=1.0,
        help=(
            "Mean seconds between interference attempts "
            "for each worker. "
            "Smaller means more interference."
        ),
    )

    parser.add_argument(
        "--max-attempts",
        type=int,
        default=1000,
        help=(
            "Safety limit on whole-task attempts. "
            "0 means unlimited."
        ),
    )

    parser.add_argument(
        "--seed",
        type=int,
        default=7,
        help="Base random seed.",
    )

    args = parser.parse_args()

    if args.threads < 0:

        raise ValueError(
            "--threads must be >= 0"
        )

    if args.reasoning_delay < 0:

        raise ValueError(
            "--reasoning-delay must be >= 0"
        )

    if args.interference_interval < 0:

        raise ValueError(
            "--interference-interval must be >= 0"
        )

    if args.max_attempts < 0:

        raise ValueError(
            "--max-attempts must be >= 0"
        )

    print()
    print(
        "=" * 70
    )
    print(
        "TASK 7 CONCURRENT PREMISE INVALIDATION EXPERIMENT"
    )
    print(
        "=" * 70
    )

    print(
        f"threads                 = "
        f"{args.threads}"
    )

    print(
        f"reasoning_delay         = "
        f"{args.reasoning_delay:.3f}s"
    )

    print(
        f"interference_interval   = "
        f"{args.interference_interval:.3f}s"
    )

    print(
        f"max_attempts            = "
        f"{args.max_attempts}"
    )

    run_until_success(
        num_threads=args.threads,
        reasoning_delay=args.reasoning_delay,
        interference_interval=(
            args.interference_interval
        ),
        max_attempts=args.max_attempts,
        seed=args.seed,
    )




if __name__ == "__main__":
    main()