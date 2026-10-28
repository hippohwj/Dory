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


# ============================================================
# DBOS workflow
# ============================================================

@DBOS.workflow()
def main() -> dict[str, Any]:
    """
    Execute the Task 7 airline workflow.

    Workflow order:

    1. Read reservation XEHM4B.
    2. Read reservation 59XX6W.
    3. Upgrade XEHM4B to business class.
    4. Cancel XEHM4B.
    5. Cancel 59XX6W.
    """

    initial_xehm4b = (
        get_reservation_details_step(
            "XEHM4B"
        )
    )

    initial_59xx6w = (
        get_reservation_details_step(
            "59XX6W"
        )
    )

    upgraded_xehm4b = (
        update_reservation_flights_step(
            reservation_id="XEHM4B",
            cabin="business",
            flights=[
                {
                    "flight_number": "HAT005",
                    "date": "2024-05-20",
                },
                {
                    "flight_number": "HAT178",
                    "date": "2024-05-30",
                },
            ],
            payment_id=(
                "credit_card_2408938"
            ),
        )
    )

    cancelled_xehm4b = (
        cancel_reservation_step(
            "XEHM4B"
        )
    )

    cancelled_59xx6w = (
        cancel_reservation_step(
            "59XX6W"
        )
    )

    return {
        "initial_reservations": {
            "XEHM4B": initial_xehm4b,
            "59XX6W": initial_59xx6w,
        },
        "upgraded_reservation": (
            upgraded_xehm4b
        ),
        "cancelled_reservations": {
            "XEHM4B": cancelled_xehm4b,
            "59XX6W": cancelled_59xx6w,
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

if __name__ == "__main__":
    prepare_airline_database()

    DBOS.launch()

    try:
        workflow_id = (
            f"tau2-task7-{uuid.uuid4()}"
        )

        with SetWorkflowID(workflow_id):
            result = main()

        print(
            json.dumps(
                {
                    "workflow_id": workflow_id,
                    "result": result,
                },
                indent=2,
                default=str,
            )
        )

    finally:
        DBOS.destroy()
