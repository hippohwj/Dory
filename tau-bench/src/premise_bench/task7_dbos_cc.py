from __future__ import annotations

import json
import os
import uuid
from typing import Any, Callable

from dbos import DBOS, SetWorkflowID

from tau2.domains.airline.data_model import (
    FlightDB,
    FlightInfo,
)
from tau2.domains.airline.tools import AirlineTools
from tau2.utils.utils import DATA_DIR

from premise_bench.db_connect import (
    materialize_airline_db,
)

from premise_bench.db_connect import (
    connect_db,
    materialize_airline_db,
)
from concurrent.futures import (
    ThreadPoolExecutor,
    as_completed,
)

from premise_bench.task7_transactions import (
    task7_interference,
)

from time import sleep
import threading
# ============================================================
# Configuration
# ============================================================

DBOS_SYSTEM_DATABASE_URL ="postgresql://junhaohu@localhost:5432/dbos_system"
  
    


AIRLINE_DATA_DIR = (
    DATA_DIR
    / "tau2"
    / "domains"
    / "airline"
)

AIRLINE_DB_PATH = (
    AIRLINE_DATA_DIR
    / "db.json"
)


DBOS(
    config={
        "name": "tau2-task7-dbos",
        "system_database_url": (
            DBOS_SYSTEM_DATABASE_URL
        ),
        "log_level": os.environ.get(
            "DBOS_LOG_LEVEL",
            "INFO",
        ),
    }
)


# ============================================================
# Source data
# ============================================================

source_db = FlightDB.load(
    AIRLINE_DB_PATH
)


# ============================================================
# Serialization
# ============================================================

def to_json_value(value: Any) -> Any:
    """
    Convert Pydantic objects returned by AirlineTools into
    values that DBOS can safely checkpoint.
    """

    if hasattr(value, "model_dump"):
        return value.model_dump(
            mode="json"
        )

    if hasattr(value, "dict"):
        return value.dict()

    if isinstance(value, list):
        return [
            to_json_value(item)
            for item in value
        ]

    if isinstance(value, tuple):
        return [
            to_json_value(item)
            for item in value
        ]

    if isinstance(value, dict):
        return {
            key: to_json_value(item)
            for key, item in value.items()
        }

    return value


# ============================================================
# AirlineTools invocation
# ============================================================

def run_airline_method(
    method: Callable[[AirlineTools], Any],
    tools:AirlineTools
) -> Any:
    """
    Create AirlineTools using the same database connection
    mechanism as tau2.domains.airline.tools.

    Each DBOS step receives a fresh connection. Successful
    calls commit before DBOS records the step result. Failed
    calls roll back.
    """

    

    try:
        result = method(tools)


        return to_json_value(
            result
        )

    except BaseException:
        tools.conn.rollback()
        raise




# ============================================================
# DBOS steps
# ============================================================


def get_reservation_details_step(
    reservation_id: str,
    airline_tools: AirlineTools
) -> dict[str, Any]:
    return run_airline_method(
        lambda tools: (
            tools.get_reservation_details(
                reservation_id
            )
        ),
        airline_tools
    )



def update_reservation_flights_step(
    reservation_id: str,
    cabin: str,
    flights: list[dict[str, str]],
    payment_id: str,
    airline_tools: AirlineTools
) -> dict[str, Any]:
    flight_infos = [
        FlightInfo(
            flight_number=flight[
                "flight_number"
            ],
            date=flight["date"],
        )
        for flight in flights
    ]

    return run_airline_method(
        lambda tools: (
            tools.update_reservation_flights(
                reservation_id=reservation_id,
                cabin=cabin,
                flights=flight_infos,
                payment_id=payment_id,
            )
        ),
        airline_tools
    )



def cancel_reservation_step(
    reservation_id: str,
    airline_tools: AirlineTools
) -> dict[str, Any]:
    return run_airline_method(
        lambda tools: (
            tools.cancel_reservation(
                reservation_id
            )
        )
        ,airline_tools
    )




def load_update_candidates(
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """
    Find users with at least two active economy reservations
    and at least one credit card.

    Return exactly two reservations per user.
    """

    conn = connect_db()
    cursor = conn.cursor(
        dictionary=True
    )

    try:
        cursor.execute(
            """
            WITH eligible_reservations AS (
    SELECT
        r.user_id,
        r.reservation_id
    FROM reservations AS r
    WHERE r.cabin = 'economy'
      AND r.status IS NULL
      AND EXISTS (
          SELECT 1
          FROM reservation_flights AS rf
          WHERE rf.reservation_id = r.reservation_id
      )

      AND NOT EXISTS (
          SELECT 1
          FROM reservation_flights AS rf
          LEFT JOIN flight_dates AS fd
            ON fd.flight_number = rf.flight_number
           AND fd.date = rf.date
          WHERE rf.reservation_id = r.reservation_id
            AND (
                fd.flight_number IS NULL
                OR fd.status <> 'available'
                OR fd.price_business IS NULL
                OR fd.available_business IS NULL
                OR fd.available_business < (
                    SELECT COUNT(*)
                    FROM reservation_passengers AS rp
                    WHERE rp.reservation_id = r.reservation_id
                )
            )
      )
),

candidate_users AS (
    SELECT
        er.user_id,
        (
            ARRAY_AGG(
                er.reservation_id
                ORDER BY er.reservation_id
            )
        )[1] AS reservation_id_1,
        (
            ARRAY_AGG(
                er.reservation_id
                ORDER BY er.reservation_id
            )
        )[2] AS reservation_id_2,
        COUNT(*) AS eligible_reservation_count
    FROM eligible_reservations AS er
    GROUP BY er.user_id
    HAVING COUNT(*) >= 2
)

SELECT
    cu.user_id,
    cu.reservation_id_1,
    cu.reservation_id_2,
    (
        SELECT MIN(upm.payment_method_id)
        FROM user_payment_methods AS upm
        WHERE upm.user_id = cu.user_id
          AND upm.source = 'credit_card'
    ) AS payment_id
FROM candidate_users AS cu
WHERE EXISTS (
    SELECT 1
    FROM user_payment_methods AS upm
    WHERE upm.user_id = cu.user_id
      AND upm.source = 'credit_card'
)
ORDER BY
    cu.eligible_reservation_count DESC,
    cu.user_id;
            """
        )

        rows = cursor.fetchall()

        candidates = [
            {
                "user_id": row["user_id"],
                "reservation_ids": [
                    row["reservation_id_1"],
                    row["reservation_id_2"],
                ],
                "payment_id": (
                    row["payment_id"]
                ),
            }
            for row in rows
        ]

        if limit is not None:
            candidates = candidates[
                :limit
            ]

        return candidates

    finally:
        cursor.close()
        conn.close()

# ============================================================
# DBOS workflow
# ============================================================

# @DBOS.workflow()
# def main() -> dict[str, Any]:
#     """
#     Execute the Task 7 airline workflow.

#     Workflow order:

#     1. Read reservation XEHM4B.
#     2. Read reservation 59XX6W.
#     3. Upgrade XEHM4B to business class.
#     4. Cancel XEHM4B.
#     5. Cancel 59XX6W.
#     """

#     initial_xehm4b = (
#         get_reservation_details_step(
#             "XEHM4B"
#         )
#     )

#     initial_59xx6w = (
#         get_reservation_details_step(
#             "59XX6W"
#         )
#     )

#     upgraded_xehm4b = (
#         update_reservation_flights_step(
#             reservation_id="XEHM4B",
#             cabin="business",
#             flights=[
#                 {
#                     "flight_number": "HAT005",
#                     "date": "2024-05-20",
#                 },
#                 {
#                     "flight_number": "HAT178",
#                     "date": "2024-05-30",
#                 },
#             ],
#             payment_id=(
#                 "credit_card_2408938"
#             ),
#         )
#     )

#     cancelled_xehm4b = (
#         cancel_reservation_step(
#             "XEHM4B"
#         )
#     )

#     cancelled_59xx6w = (
#         cancel_reservation_step(
#             "59XX6W"
#         )
#     )

#     return {
#         "initial_reservations": {
#             "XEHM4B": initial_xehm4b,
#             "59XX6W": initial_59xx6w,
#         },
#         "upgraded_reservation": (
#             upgraded_xehm4b
#         ),
#         "cancelled_reservations": {
#             "XEHM4B": cancelled_xehm4b,
#             "59XX6W": cancelled_59xx6w,
#         },
#     }


@DBOS.step()
def step_func(first_reservation_id, second_reservation_id, payment_id):
    tools = AirlineTools(
                source_db
            )
    tools.conn.begin_serializable()
    sleep(20)
    # Read both reservations first.
    first_before = (
        get_reservation_details_step(
            first_reservation_id, tools
        )
    )

    second_before = (
        get_reservation_details_step(
            second_reservation_id, tools
        )
    )
    sleep(20)
    # First update.
    first_after = (
        update_reservation_flights_step(
            reservation_id=(
                first_reservation_id
            ),
            cabin="business",
            flights=[
                {
                    "flight_number": (
                        flight[
                            "flight_number"
                        ]
                    ),
                    "date": flight["date"],
                }
                for flight
                in first_before["flights"]
            ],
            
            payment_id=payment_id,
            
            airline_tools=tools
            
        )
    )
    
    sleep(20)

    # Second update immediately after the first.
    second_after = (
        update_reservation_flights_step(
            reservation_id=(
                second_reservation_id
            ),
            cabin="business",
            flights=[
                {
                    "flight_number": (
                        flight[
                            "flight_number"
                        ]
                    ),
                    "date": flight["date"],
                }
                for flight
                in second_before["flights"]
            ],
            payment_id=payment_id,
            airline_tools=tools
        )
    )
    cancel_reservation_step(first_reservation_id, tools)
    cancel_reservation_step(second_reservation_id, tools)
    tools.conn.commit()

@DBOS.workflow()
def run_candidate(
    user_id: str,
    reservation_ids: list[str],
    payment_id: str,
) -> dict[str, Any]:
    """
    Upgrade two reservations for one user back-to-back.
    """
    print("hello")
    if len(reservation_ids) != 2:
        print("Exactly two reservation IDs are required")
        raise ValueError(
            "Exactly two reservation IDs are required"
        )

        

    first_reservation_id = (
        reservation_ids[0]
    )
    second_reservation_id = (
        reservation_ids[1]
    )
    
    
    
    step_func(first_reservation_id, second_reservation_id, payment_id)
    
    return {
        "user_id": user_id,
        "payment_id": payment_id,
        "reservation_ids": (
            reservation_ids
        ),
    }


# ============================================================
# Bootstrap
# ============================================================

def prepare_airline_database() -> None:
    """
    Materialize db.json into the configured SQL database.
    """

    connection = materialize_airline_db(
        source_db
    )

    connection.close()


# ============================================================
# Entry point
# ============================================================

# if __name__ == "__main__":
#     prepare_airline_database()

#     DBOS.launch()

#     try:
#         workflow_id = (
#             f"tau2-task7-{uuid.uuid4()}"
#         )

#         with SetWorkflowID(workflow_id):
#             result = main()

#         print(
#             json.dumps(
#                 {
#                     "workflow_id": workflow_id,
#                     "result": result,
#                 },
#                 indent=2,
#                 default=str,
#             )
#         )

#     finally:
#         DBOS.destroy()

N = 6
INTERFERENCE_CONCURRENCY = 4
INTERFERENCE_REASONING_DELAY = 10
if __name__ == "__main__":
    # Reset the SQL database to the db.json baseline.
    prepare_airline_database()

    # Run the candidate query after materialization.
    candidates = load_update_candidates(5)

    print(
        f"Loaded {len(candidates)} candidates",
        flush=True,
    )
    interference_stop_event = (
        threading.Event()
    )

    interference_stats = {
        "attempts": 0,
        "commits": 0,
        "aborts": 0,
        "giveups": 0,
    }

    interference_stats_lock = (
        threading.Lock()
    )
    
    interference_thread = threading.Thread(
        target=task7_interference,
        kwargs={
            "reasoning_delay": (
                INTERFERENCE_REASONING_DELAY
            ),
            "concurrency": (
                INTERFERENCE_CONCURRENCY
            ),
            "stats": interference_stats,
            "stats_lock": (
                interference_stats_lock
            ),
            "stop_event": (
                interference_stop_event
            ),
        },
        name="task7-interference-controller",
        daemon=False,
    )
    interference_thread.start()

    DBOS.launch()

    results = []
    failures = []

    try:
        def worker(candidate):
            user_id = candidate["user_id"]
            workflow_id = (
            f"tau2-task7-{user_id}-{uuid.uuid4()}"
            )
            reservation_ids = candidate["reservation_ids"]
            payment_id = candidate["payment_id"]
            print(
                f"START user={user_id} "
                f"reservations={reservation_ids}",
                flush=True,
            )
            try:
                with SetWorkflowID(workflow_id):
                    result = run_candidate(
                        user_id=candidate["user_id"],
                        reservation_ids=candidate["reservation_ids"],
                        payment_id=candidate["payment_id"],
                    )
                    print(
                    f"SUCCESS user={user_id}",
                    flush=True,
                    )

                    return {
                        "status": "SUCCESS",
                        "workflow_id": workflow_id,
                        "user_id": user_id,
                        "reservation_ids": reservation_ids,
                        "result": result,
                    }
            except Exception as e:
                print(
                    f"FAILED user={user_id}: "
                    f"{type(e).__name__}: {e}",
                    flush=True,
                )

                return {
                    "status": "FAILED",
                    "workflow_id": workflow_id,
                    "user_id": user_id,
                    "reservation_ids": reservation_ids,
                    "error_type": type(e).__name__,
                    "error": str(e),
                }
                        
        print("hello1")
        future_executor = []
        with ThreadPoolExecutor(max_workers=N) as executor:
            for candidate in candidates:
                future_executor.append(executor.submit(worker, candidate))
        for future in as_completed(future_executor):
            execution = future.result()
            if (execution["status"] == "SUCCESS"):
                results.append(execution)
            else:
                failures.append(execution)
        print(
            json.dumps(
                {
                    "candidate_count": (
                        len(candidates)
                    ),
                    "success_count": (
                        len(results)
                    ),
                    "failure_count": (
                        len(failures)
                    ),
                    "results": results,
                    "failures": failures,
                },
                indent=2,
                default=str,
            )
        )

    finally:
        DBOS.destroy()
        if interference_thread is not None:
            interference_stop_event.set()
        if interference_thread is not None:
            print("[INTERFERENCE] waiting for all transactions...")
            interference_thread.join()

