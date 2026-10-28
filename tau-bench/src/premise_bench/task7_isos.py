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
) -> Any:
    """
    Create AirlineTools using the same database connection
    mechanism as tau2.domains.airline.tools.

    Each DBOS step receives a fresh connection. Successful
    calls commit before DBOS records the step result. Failed
    calls roll back.
    """

    tools = AirlineTools(
        source_db
    )

    try:
        result = method(tools)

        tools.conn.commit()

        return to_json_value(
            result
        )

    except BaseException:
        tools.conn.rollback()
        raise

    finally:
        tools.conn.close()


# ============================================================
# DBOS steps
# ============================================================

@DBOS.step()
def get_reservation_details_step(
    reservation_id: str,
) -> dict[str, Any]:
    return run_airline_method(
        lambda tools: (
            tools.get_reservation_details(
                reservation_id
            )
        )
    )


@DBOS.step()
def update_reservation_flights_step(
    reservation_id: str,
    cabin: str,
    flights: list[dict[str, str]],
    payment_id: str,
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
        )
    )


@DBOS.step()
def cancel_reservation_step(
    reservation_id: str,
) -> dict[str, Any]:
    return run_airline_method(
        lambda tools: (
            tools.cancel_reservation(
                reservation_id
            )
        )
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



@DBOS.workflow()
def main(
    user_id: str,
    reservation_ids: list[str],
    payment_id: str,
) -> dict[str, Any]:
    """
    Upgrade two reservations for one user back-to-back.
    """

    if len(reservation_ids) != 2:
        raise ValueError(
            "Exactly two reservation IDs are required"
        )

    first_reservation_id = (
        reservation_ids[0]
    )
    second_reservation_id = (
        reservation_ids[1]
    )

    # Read both reservations first.
    first_before = (
        get_reservation_details_step(
            first_reservation_id
        )
    )

    second_before = (
        get_reservation_details_step(
            second_reservation_id
        )
    )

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
        )
    )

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
        )
    )

    return {
        "user_id": user_id,
        "payment_id": payment_id,
        "reservation_ids": (
            reservation_ids
        ),
        "before": {
            first_reservation_id: (
                first_before
            ),
            second_reservation_id: (
                second_before
            ),
        },
        "after": {
            first_reservation_id: (
                first_after
            ),
            second_reservation_id: (
                second_after
            ),
        },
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


if __name__ == "__main__":
    # Reset the SQL database to the db.json baseline.
    prepare_airline_database()

    # Run the candidate query after materialization.
    candidates = load_update_candidates(5)

    print(
        f"Loaded {len(candidates)} candidates",
        flush=True,
    )

    DBOS.launch()

    results = []
    failures = []

    try:
        for index, candidate in enumerate(
            candidates,
            start=1,
        ):
            workflow_id = (
                "tau2-back-to-back-"
                f"{index}-"
                f"{uuid.uuid4()}"
            )

            print(
                f"[{index}/{len(candidates)}] "
                f"user={candidate['user_id']} "
                f"reservations="
                f"{candidate['reservation_ids']}",
                flush=True,
            )

            try:
                with SetWorkflowID(
                    workflow_id
                ):
                    result = main(
                        user_id=(
                            candidate["user_id"]
                        ),
                        reservation_ids=(
                            candidate[
                                "reservation_ids"
                            ]
                        ),
                        payment_id=(
                            candidate["payment_id"]
                        ),
                    )

                results.append(
                    {
                        "workflow_id": (
                            workflow_id
                        ),
                        "status": "SUCCESS",
                        "candidate": candidate,
                        "result": result,
                    }
                )

            except BaseException as exc:
                print(
                    f"FAILED user="
                    f"{candidate['user_id']}: "
                    f"{type(exc).__name__}: "
                    f"{exc}",
                    flush=True,
                )

                failures.append(
                    {
                        "workflow_id": (
                            workflow_id
                        ),
                        "status": "FAILED",
                        "candidate": candidate,
                        "error_type": (
                            type(exc).__name__
                        ),
                        "error": str(exc),
                    }
                )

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
