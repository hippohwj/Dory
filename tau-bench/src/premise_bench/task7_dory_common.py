"""
What the two Dory versions of task 7 share: task7_dory.py (dory-dbos) and
task7_langgraph.py (dory-langgraph). Neither DBOS nor LangGraph is imported
here.

The workload is that of task7_isos.py and task7_dbos_cc.py: the same
candidates, the same three reasoning pauses, the same interference
(task7_interference, unchanged) and the same output. The tool calls run
AirlineTools' SQL on the session Dory gives a Data call; each pause is a
Reason call whose request is what the decision depends on.

The airline database is the one connect_db() uses (TAU2_POSTGRES_*), here
through SQLAlchemy and psycopg; TASK7_DORY_DATABASE_URL overrides it.
TASK7_REASONING_SECONDS sets the pause (20, as in the other two).
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import (
    ThreadPoolExecutor,
    as_completed,
)
from typing import Any, Callable

import sqlalchemy as sa

from tau2.domains.airline.data_model import (
    FlightDB,
    FlightInfo,
)
from tau2.domains.airline.tools import AirlineTools
from tau2.environment.toolkit import ToolKitBase
from tau2.utils.utils import DATA_DIR

from premise_bench.db_connect import (
    connect_db,
    materialize_airline_db,
)
from premise_bench.odbc_db_connect import (
    POSTGRES_ODBC_CONFIG,
)
from premise_bench.task7_transactions import (
    task7_interference,
)


# ============================================================
# Configuration
# ============================================================

def server_url(database: str) -> str:
    """A database on the server connect_db() uses."""

    return sa.URL.create(
        "postgresql+psycopg",
        username=POSTGRES_ODBC_CONFIG["user"] or None,
        password=POSTGRES_ODBC_CONFIG["password"] or None,
        host=POSTGRES_ODBC_CONFIG["server"],
        port=POSTGRES_ODBC_CONFIG["port"],
        database=database,
    ).render_as_string(hide_password=False)


DORY_DATABASE_URL = os.environ.get(
    "TASK7_DORY_DATABASE_URL"
) or server_url(POSTGRES_ODBC_CONFIG["database"])

TENANT_ID = "tau2-task7"

# Dory's settings: its deadline ends a workflow that others keep from
# committing, not K; a repair takes a pause whose facts did not change from
# the trace. TASK7_DORY_POOL_SIZE sizes Dory's pool of business connections
# (20 by default) for more concurrent workflows.
DORY_SETTINGS: dict[str, Any] = {
    "K": 1000,
    "repair_mode": "selective_reuse",
}
if os.environ.get("TASK7_DORY_POOL_SIZE"):
    DORY_SETTINGS["engine_kwargs"] = {
        "pool_size": int(os.environ["TASK7_DORY_POOL_SIZE"]),
    }

REASONING_SECONDS = float(
    os.environ.get("TASK7_REASONING_SECONDS", "20")
)

AIRLINE_DB_PATH = (
    DATA_DIR
    / "tau2"
    / "domains"
    / "airline"
    / "db.json"
)

source_db = FlightDB.load(
    AIRLINE_DB_PATH
)


def ensure_database(url: str) -> None:
    """
    Dory migrates its tables when it starts, before
    prepare_airline_database() could create the database.
    """

    url = sa.make_url(url)
    engine = sa.create_engine(
        url.set(database=POSTGRES_ODBC_CONFIG["maintenance_database"]),
        isolation_level="AUTOCOMMIT",
    )
    try:
        with engine.connect() as conn:
            exists = conn.scalar(
                sa.text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": url.database},
            )
            if not exists:
                conn.execute(sa.text(f'CREATE DATABASE "{url.database}"'))
    finally:
        engine.dispose()


def prepare_airline_database() -> None:
    """
    Materialize db.json into the configured SQL database.
    """

    connection = materialize_airline_db(
        source_db
    )

    connection.close()


def reset_from_template(template: str) -> None:
    """
    The configured database as db.json has it, faster than
    prepare_airline_database(): a copy of template, which is
    materialized the first time. Nothing may be connected to the
    database: run it before Dory or DBOS connects.
    """

    database = POSTGRES_ODBC_CONFIG["database"]
    engine = sa.create_engine(
        server_url(POSTGRES_ODBC_CONFIG["maintenance_database"]),
        isolation_level="AUTOCOMMIT",
    )
    try:
        with engine.connect() as conn:
            def drop_connections(name: str) -> None:
                # Client sessions only: a role that is not a superuser may not
                # terminate an autovacuum worker, and CREATE/DROP DATABASE
                # stop those themselves.
                conn.execute(
                    sa.text(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = :name AND pid <> pg_backend_pid() "
                        "AND backend_type = 'client backend'"
                    ),
                    {"name": name},
                )

            has_template = conn.scalar(
                sa.text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": template},
            )
            if not has_template:
                prepare_airline_database()
                # The closed ODBC session may not have ended on the server yet.
                drop_connections(database)
                conn.execute(sa.text(f'CREATE DATABASE "{template}" TEMPLATE "{database}"'))
            conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)'))
            drop_connections(template)
            conn.execute(sa.text(f'CREATE DATABASE "{database}" TEMPLATE "{template}"'))
    finally:
        engine.dispose()


# ============================================================
# Serialization (as in task7_isos.py)
# ============================================================

def to_json_value(value: Any) -> Any:
    """
    Convert Pydantic objects returned by AirlineTools into
    plain values: Dory records and compares step results.
    """

    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")

    if hasattr(value, "dict"):
        return value.dict()

    if isinstance(value, (list, tuple)):
        return [to_json_value(item) for item in value]

    if isinstance(value, dict):
        return {
            key: to_json_value(item)
            for key, item in value.items()
        }

    return value


# ============================================================
# AirlineTools on Dory's session
# ============================================================

class _SessionCursor:
    """
    The part of a DB-API cursor AirlineTools uses, on the db
    step's connection. The SQL and its %s parameters go to the
    driver unchanged (as ? to a driver that marks them so).
    """

    def __init__(self, connection: Any) -> None:
        self._connection = connection
        self._rows: list[dict[str, Any]] = []

    def execute(self, query: str, params: Any = ()) -> None:
        if self._connection.dialect.paramstyle == "qmark":
            # pyodbc (SQL Server) marks parameters with ?, not %s.
            query = query.replace("%s", "?")
        result = self._connection.exec_driver_sql(
            query,
            tuple(params),
        )
        self._rows = (
            [dict(row) for row in result.mappings()]
            if result.returns_rows
            else []
        )

    def fetchone(self) -> dict[str, Any] | None:
        return self._rows.pop(0) if self._rows else None

    def fetchall(self) -> list[dict[str, Any]]:
        rows, self._rows = self._rows, []
        return rows

    def close(self) -> None:
        self._rows = []


class _SessionConnection:
    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def cursor(self, dictionary: bool = False) -> _SessionCursor:
        return _SessionCursor(self._connection)


class SessionAirlineTools(AirlineTools):
    """
    AirlineTools with the same SQL, on the session Dory gives a
    db step. Dory begins and ends the transaction, so there is
    no connect_db(), commit or close.
    """

    def __init__(self, db: FlightDB, session: Any) -> None:
        ToolKitBase.__init__(self, db)
        self.conn = _SessionConnection(session.connection())


def run_airline_method(
    session: Any,
    method: Callable[[AirlineTools], Any],
) -> Any:
    return to_json_value(
        method(SessionAirlineTools(source_db, session))
    )


# The three tool calls of the workflow, each run as a db step.

def get_reservation_details(
    session: Any,
    reservation_id: str,
) -> dict[str, Any]:
    return run_airline_method(
        session,
        lambda tools: tools.get_reservation_details(
            reservation_id
        ),
    )


def update_reservation_flights(
    session: Any,
    reservation_id: str,
    cabin: str,
    flights: list[dict[str, str]],
    payment_id: str,
) -> dict[str, Any]:
    flight_infos = [
        FlightInfo(
            flight_number=flight["flight_number"],
            date=flight["date"],
        )
        for flight in flights
    ]

    return run_airline_method(
        session,
        lambda tools: tools.update_reservation_flights(
            reservation_id=reservation_id,
            cabin=cabin,
            flights=flight_infos,
            payment_id=payment_id,
        ),
    )


def cancel_reservation(
    session: Any,
    reservation_id: str,
) -> dict[str, Any]:
    return run_airline_method(
        session,
        lambda tools: tools.cancel_reservation(
            reservation_id
        ),
    )


# ============================================================
# Reasoning
# ============================================================

# The reasoning pauses each workflow made: its model calls, as the
# experiment has no model. run_experiment() names the workflow its
# thread runs.
reasoning_calls: Counter[str] = Counter()
_calls_lock = threading.Lock()
_current = threading.local()


def counted(pause: Callable[[float], None]) -> Callable[[float], None]:
    """pause, counting each call for the workflow of the calling thread."""

    def sleep(seconds: float) -> None:
        workflow_id = getattr(_current, "workflow_id", None)
        if workflow_id is not None:
            with _calls_lock:
                reasoning_calls[workflow_id] += 1
        pause(seconds)

    return sleep


sleep = counted(time.sleep)


def reasoning(stage: str) -> dict[str, Any]:
    """
    The model's reasoning before the next tool calls: the pause
    the other two versions sleep. Run as a Reason call whose
    request is what the decision depends on, so a repair reuses it
    while that is unchanged.
    """

    sleep(REASONING_SECONDS)

    return {"stage": stage}


def plan_facts(
    reservation: dict[str, Any],
) -> dict[str, Any]:
    """
    What an upgrade decision depends on: not the price, baggage
    or insurance.
    """

    return {
        "reservation_id": reservation["reservation_id"],
        "cabin": reservation["cabin"],
        "flights": flights_of(reservation),
        "passengers": reservation["passengers"],
    }


def flights_of(
    reservation: dict[str, Any],
) -> list[dict[str, str]]:
    return [
        {
            "flight_number": flight["flight_number"],
            "date": flight["date"],
        }
        for flight in reservation["flights"]
    ]


def candidate_output(
    user_id: str,
    reservation_ids: list[str],
    payment_id: str,
    before: tuple[dict[str, Any], dict[str, Any]],
    after: tuple[dict[str, Any], dict[str, Any]],
) -> dict[str, Any]:
    """What task7_isos.run_candidate returns."""

    first_reservation_id, second_reservation_id = reservation_ids
    return {
        "user_id": user_id,
        "payment_id": payment_id,
        "reservation_ids": reservation_ids,
        "before": {
            first_reservation_id: before[0],
            second_reservation_id: before[1],
        },
        "after": {
            first_reservation_id: after[0],
            second_reservation_id: after[1],
        },
    }


def load_update_candidates(
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """
    Find users with at least two active economy reservations
    and at least one credit card.

    Return exactly two reservations per user.

    Copied from task7_isos.py, which configures DBOS when it is
    imported.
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
                "payment_id": row["payment_id"],
            }
            for row in rows
        ]

        if limit is not None:
            candidates = candidates[:limit]

        return candidates

    finally:
        cursor.close()
        conn.close()


# ============================================================
# What Dory did
# ============================================================

class DoryEvents(logging.Handler):
    """
    Counts Dory's DEBUG events per workflow: validates, commits,
    conflicts, deviations, repairs, and the Reason calls executed or
    reused.
    """

    PATTERNS = {
        "validates": r" VALIDATE begin V$",
        "commits": r" committed in attempt \d+$",
        "conflicts": r" VALIDATE (40001|40P01): validate again",
        "deviations": r" VALIDATE deviation at call \d+: roll back V$",
        "repairs": r" REPAIR run the function",
        "attempts": r" SPECULATE run the function$",
        "reasoning_runs": r" (SPECULATE|REPAIR) execute \d+:\S*reason\S*$",
        "reasoning_reused": r" REPAIR reuse \d+:\S*reason\S*:",
        # Task 8: a booking the tool refused, which ends its workflow in V.
        "rejections": r" fails: BookingRejected: ",
    }

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.counts: dict[str, Counter[str]] = {}
        self.patterns = {
            name: re.compile(pattern)
            for name, pattern in self.PATTERNS.items()
        }

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if not message.startswith("Dory "):
            return
        workflow_id = message.split(" ", 2)[1]
        # handle() holds the handler's lock while emit() runs.
        counts = self.counts.setdefault(workflow_id, Counter())
        for name, pattern in self.patterns.items():
            if pattern.search(message):
                counts[name] += 1

    def of(self, workflow_id: str) -> dict[str, int]:
        with self.lock:
            counts = self.counts.get(workflow_id, Counter())
            return {name: counts[name] for name in self.PATTERNS}


def workflow_statuses(database_url: str, tenant_id: str) -> dict[str, str]:
    """
    Each workflow's status in dory_meta.completion: SUCCESS, or CANCELLED.
    A workflow that failed, or timed out, has no row.
    """

    engine = sa.create_engine(database_url)
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                sa.text("SELECT workflow_id, status FROM dory_meta.completion WHERE tenant_id = :tenant"),
                {"tenant": tenant_id},
            )
            return {workflow_id: status for workflow_id, status in rows}
    finally:
        engine.dispose()


def count_dory_events() -> DoryEvents:
    """
    Once Dory runs (after DBOS.launch() for dory-dbos): the "dory"
    logger at DEBUG for the counts. A host's own handlers still
    show Dory's records at DORY_LOG_LEVEL (INFO by default).
    """

    dory_logger = logging.getLogger("dory")
    # Again each time: DBOS.destroy() puts the level back.
    dory_logger.setLevel(logging.DEBUG)
    for handler in dory_logger.handlers:
        if isinstance(handler, DoryEvents):
            return handler
    for handler in dory_logger.handlers:  # DBOS's, added at launch
        handler.setLevel(
            os.environ.get("DORY_LOG_LEVEL", "INFO").upper()
        )
    events = DoryEvents()
    dory_logger.addHandler(events)
    return events


# ============================================================
# Entry point (as in task7_isos.py)
# ============================================================

N = 6
INTERFERENCE_CONCURRENCY = 4
INTERFERENCE_REASONING_DELAY = 10


def run_experiment(
    run_candidate: Callable[[str, dict[str, Any]], dict[str, Any]],
    launch: Callable[[], None],
    destroy: Callable[[], None],
    *,
    candidate_count: int = 5,
    workers: int = N,
    interference_concurrency: int = INTERFERENCE_CONCURRENCY,
    interference_delay: float = INTERFERENCE_REASONING_DELAY,
    prepare: Callable[[], None] | None = prepare_airline_database,
) -> None:
    """
    task7_isos.py's main: reset the database, load the candidates,
    start the interference, run every candidate's workflow
    (run_candidate(workflow_id, candidate)) in a pool of workers
    and print the results. The defaults are task7_isos.py's.
    """

    # Reset the SQL database to the db.json baseline.
    if prepare is not None:
        prepare()

    # Run the candidate query after materialization.
    candidates = load_update_candidates(candidate_count)

    print(
        f"Loaded {len(candidates)} candidates",
        flush=True,
    )

    interference_stop_event = threading.Event()

    interference_stats = {
        "attempts": 0,
        "commits": 0,
        "aborts": 0,
        "giveups": 0,
    }

    interference_thread = threading.Thread(
        target=task7_interference,
        kwargs={
            "reasoning_delay": interference_delay,
            "concurrency": interference_concurrency,
            "stats": interference_stats,
            "stats_lock": threading.Lock(),
            "stop_event": interference_stop_event,
        },
        name="task7-interference-controller",
        daemon=False,
    )
    interference_thread.start()

    launch()
    dory_events = count_dory_events()

    results = []
    failures = []

    try:
        def worker(candidate):
            user_id = candidate["user_id"]
            workflow_id = (
                f"tau2-task7-{user_id}-{uuid.uuid4()}"
            )
            reservation_ids = candidate["reservation_ids"]
            print(
                f"START user={user_id} "
                f"reservations={reservation_ids}",
                flush=True,
            )
            _current.workflow_id = workflow_id
            try:
                result = run_candidate(workflow_id, candidate)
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
                    "dory": dory_events.of(workflow_id),
                    "reasoning_calls": reasoning_calls[workflow_id],
                }
            except Exception as e:
                # A business error's own error is in DoryError.detail.
                error = str(e)
                if getattr(e, "detail", None) is not None:
                    error = f"{error}: {e.detail}"
                print(
                    f"FAILED user={user_id}: "
                    f"{type(e).__name__}: {error}",
                    flush=True,
                )

                return {
                    "status": "FAILED",
                    "workflow_id": workflow_id,
                    "user_id": user_id,
                    "reservation_ids": reservation_ids,
                    "error_type": type(e).__name__,
                    "error": error,
                    "dory": dory_events.of(workflow_id),
                    "reasoning_calls": reasoning_calls[workflow_id],
                }

        future_executor = []
        with ThreadPoolExecutor(max_workers=workers) as executor:
            for candidate in candidates:
                future_executor.append(executor.submit(worker, candidate))
        for future in as_completed(future_executor):
            execution = future.result()
            if execution["status"] == "SUCCESS":
                results.append(execution)
            else:
                failures.append(execution)
        print(
            json.dumps(
                {
                    "candidate_count": len(candidates),
                    "success_count": len(results),
                    "failure_count": len(failures),
                    "results": results,
                    "failures": failures,
                },
                indent=2,
                default=str,
            )
        )

    finally:
        destroy()
        interference_stop_event.set()
        print("[INTERFERENCE] waiting for all transactions...")
        interference_thread.join()
