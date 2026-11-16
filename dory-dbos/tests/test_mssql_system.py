"""The DBOS system database on SQL Server (dbos/_sys_db_mssql.py).

The schema against what the code and the SQLite schema expect; workflows,
steps and datasource transactions with both databases on SQL Server (the
configuration of the task 8 runs); and the features whose SQL differs most
from PostgreSQL's: upserts (a workflow run again, events, a child workflow),
generated keys and foreign keys (messages), row claims that skip locked rows
(queues, timeouts), unique filtered indexes (deduplication), recovery.

Set DORY_TEST_MSSQL_URL to the SQLAlchemy URL of a disposable SQL Server
database (see dory-core/tests/conftest.py); without it these are skipped.
The system tables go to the database dory_test_sys on the same server, which
DBOS creates, each test in a schema of its own.

The whole DBOS-host suite also runs on a SQL Server system database: set
DORY_TEST_SYSTEM_DATABASE_URL (conftest.py).
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy import text

from dbos import DBOS, SetEnqueueOptions, SetWorkflowID, SetWorkflowTimeout, SQLAlchemyDatasource
from dbos._dbos import _get_dbos_instance
from dbos._error import (
    DBOSAwaitedWorkflowCancelledError,
    DBOSNonExistentWorkflowError,
    DBOSQueueDeduplicatedError,
)
from dbos._schemas.system_database import SystemSchema
from dbos._serialization import DBOSDefaultSerializer
from dbos._sys_db import SystemDatabase
from dbos._utils import GlobalParams

MSSQL_URL = os.environ.get("DORY_TEST_MSSQL_URL")
pytestmark = pytest.mark.skipif(not MSSQL_URL, reason="DORY_TEST_MSSQL_URL is not set")

SYSTEM_DATABASE = "dory_test_sys"
CHILDREN_FIRST = ("notifications", "workflow_events", "workflow_events_history", "streams")


def system_url() -> str:
    assert MSSQL_URL
    return sa.make_url(MSSQL_URL).set(database=SYSTEM_DATABASE).render_as_string(hide_password=False)


def drop_schema(engine: sa.Engine, schema: str) -> None:
    with engine.begin() as conn:
        tables = conn.execute(
            text("SELECT name FROM sys.tables WHERE schema_id = SCHEMA_ID(:schema)"), {"schema": schema}
        ).scalars().all()
        for table in sorted(tables, key=lambda name: name not in CHILDREN_FIRST):
            conn.exec_driver_sql(f"DROP TABLE {schema}.{table}")
        if conn.execute(text("SELECT SCHEMA_ID(:schema)"), {"schema": schema}).scalar() is not None:
            conn.exec_driver_sql(f"DROP SCHEMA {schema}")


@pytest.fixture
def system(tmp_path: Path) -> Iterator[str]:
    """DBOS configured with its system database on SQL Server, in a schema of
    the test's own, which is returned. The test launches DBOS."""
    schema = f"dbos_{uuid.uuid4().hex[:12]}"
    DBOS.destroy(destroy_registry=True)
    DBOS(
        config={
            "name": "dory-test",
            "system_database_url": system_url(),
            "dbos_system_schema": schema,
            "log_level": os.environ.get("DORY_LOG_LEVEL", "WARNING"),
        }
    )
    try:
        yield schema
    finally:
        DBOS.destroy(destroy_registry=True)
        engine = sa.create_engine(system_url())
        try:
            drop_schema(engine, schema)
        finally:
            engine.dispose()


def wid() -> str:
    return f"sys-{uuid.uuid4().hex[:10]}"


def rows(schema: str, table: str, where: str = "1 = 1") -> int:
    engine = _get_dbos_instance()._sys_db.engine
    with engine.connect() as conn:
        return int(conn.exec_driver_sql(f"SELECT COUNT(*) FROM {schema}.{table} WHERE {where}").scalar_one())


# --- the schema ---------------------------------------------------------------


def test_the_schema_matches_what_the_code_and_sqlite_have(system: str, tmp_path: Path) -> None:
    """Every column the code names exists, and every index of the SQLite
    schema, which is migrated in step with PostgreSQL's. A column or an
    index added there and not in get_mssql_migrations fails here."""
    DBOS.launch()
    sys_db = _get_dbos_instance()._sys_db
    with sys_db.engine.connect() as conn:
        for table in SystemSchema.metadata_obj.tables.values():
            have = set(
                conn.execute(
                    text("SELECT name FROM sys.columns WHERE object_id = OBJECT_ID(:name)"),
                    {"name": f"{system}.{table.name}"},
                ).scalars()
            )
            assert {column.name for column in table.columns} <= have, table.name
        indexes = set(
            conn.execute(
                text(
                    "SELECT i.name FROM sys.indexes i JOIN sys.tables t ON t.object_id = i.object_id"
                    " WHERE t.schema_id = SCHEMA_ID(:schema) AND i.name IS NOT NULL"
                ),
                {"schema": system},
            ).scalars()
        )
        version = conn.exec_driver_sql(f"SELECT version FROM {system}.dbos_migrations").scalars().all()
        snapshot = conn.exec_driver_sql(
            "SELECT is_read_committed_snapshot_on FROM sys.databases WHERE database_id = DB_ID()"
        ).scalar()
    reference = SystemDatabase.create(
        system_database_url=f"sqlite:///{tmp_path / 'reference.sqlite'}",
        engine_kwargs={},
        engine=None,
        schema=None,
        serializer=DBOSDefaultSerializer,
        executor_id=None,
    )
    reference.run_migrations()
    reference.destroy()
    with sqlite3.connect(tmp_path / "reference.sqlite") as sqlite:
        expected = {name for (name,) in sqlite.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL")}
    assert expected and expected <= indexes, expected - indexes
    assert version == [1]
    assert snapshot  # the database DBOS created lets readers pass writers
    sys_db.run_migrations()  # nothing left to do
    sys_db.verify_migrations()
    SystemDatabase.reset_system_database(system_url(), truncate=True, schema=system)
    assert rows(system, "application_versions") == 0 and rows(system, "dbos_migrations") == 1


# --- workflows ----------------------------------------------------------------


def test_workflows_steps_and_transactions_with_both_databases_on_sql_server(system: str) -> None:
    assert MSSQL_URL
    business = sa.create_engine(MSSQL_URL)
    schema = f"dory_test_{uuid.uuid4().hex[:12]}"
    table = f"{schema}.counters"
    with business.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
        conn.exec_driver_sql(f"CREATE TABLE {table} (name NVARCHAR(32) NOT NULL PRIMARY KEY, n INT NOT NULL)")
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES ('a', 1)")
    try:
        ds = SQLAlchemyDatasource.create(MSSQL_URL)
        ran: list[str] = []

        @ds.transaction()
        def bump() -> int:
            session = ds.sql_session()
            session.execute(text(f"UPDATE {table} SET n = n + 1 WHERE name = 'a'"))
            return int(session.execute(text(f"SELECT n FROM {table} WHERE name = 'a'")).scalar_one())

        @DBOS.step()
        def note(n: int, words: str) -> str:
            ran.append(words)
            return f"{words} {n}"

        @DBOS.workflow()
        def wf(words: str) -> str:
            return note(bump(), words) + f" / {bump()}"

        DBOS.launch()
        workflow = wid()
        with SetWorkflowID(workflow):
            assert wf("收到 ✓") == "收到 ✓ 2 / 3"
        with SetWorkflowID(workflow):
            assert wf("收到 ✓") == "收到 ✓ 2 / 3"  # recorded: nothing runs again
        assert ran == ["收到 ✓"]
        status = DBOS.get_workflow_status(workflow)
        assert status is not None and status.status == "SUCCESS"
        assert DBOS.retrieve_workflow(workflow).get_result() == "收到 ✓ 2 / 3"
        steps = DBOS.list_workflow_steps(workflow)
        assert [step["function_id"] for step in steps] == [1, 2, 3]
        assert steps[1]["output"] == "收到 ✓ 2"
        assert [w.workflow_id for w in DBOS.list_workflows(workflow_ids=[workflow])] == [workflow]
        handle = DBOS.start_workflow(wf, "again")
        assert handle.get_result() == "again 4 / 5"
        assert rows(system, "workflow_status", "status = 'SUCCESS'") == 2
        assert rows(system, "operation_outputs") == 6
    finally:
        DBOS.destroy(destroy_registry=True)
        with business.begin() as conn:
            conn.exec_driver_sql(f"DROP TABLE {table}")
            conn.exec_driver_sql(f"DROP SCHEMA {schema}")
        business.dispose()


def test_a_step_error_is_recorded_and_raised_again(system: str) -> None:
    calls: list[int] = []

    @DBOS.step()
    def fails() -> None:
        calls.append(1)
        raise ValueError("不行")

    @DBOS.workflow()
    def wf() -> str:
        try:
            fails()
        except ValueError as exc:
            return str(exc)
        return "no error"

    DBOS.launch()
    workflow = wid()
    for _ in range(2):
        with SetWorkflowID(workflow):
            assert wf() == "不行"
    assert calls == [1]


def test_events_and_a_child_workflow(system: str) -> None:
    @DBOS.workflow()
    def child(n: int) -> int:
        DBOS.set_event("progress", {"n": n, "说明": "一半"})
        DBOS.set_event("progress", {"n": n, "说明": "完成"})  # the same key again: an update
        return n * 2

    @DBOS.workflow()
    def parent(n: int) -> int:
        handle = DBOS.start_workflow(child, n)
        return int(handle.get_result()) + int(child(n + 1))

    DBOS.launch()
    workflow = wid()
    with SetWorkflowID(workflow):
        assert parent(5) == 22
    with SetWorkflowID(workflow):
        assert parent(5) == 22
    children = [w.workflow_id for w in DBOS.list_workflows() if w.workflow_id != workflow]
    assert len(children) == 2
    assert all(DBOS.get_event(c, "progress", timeout_seconds=5)["说明"] == "完成" for c in children)
    assert rows(system, "workflow_events") == 2 and rows(system, "workflow_events_history") == 4


def test_messages(system: str) -> None:
    @DBOS.workflow()
    def receiver() -> Any:
        return [DBOS.recv("greetings", timeout_seconds=20), DBOS.recv("greetings", timeout_seconds=20)]

    DBOS.launch()
    handle = DBOS.start_workflow(receiver)
    DBOS.send(handle.get_workflow_id(), "你好", topic="greetings")
    DBOS.send(handle.get_workflow_id(), {"n": 2}, topic="greetings")
    assert handle.get_result() == ["你好", {"n": 2}]
    with pytest.raises(DBOSNonExistentWorkflowError):
        DBOS.send("no-such-workflow", "x", topic="greetings")


def test_a_queue_runs_what_is_enqueued(system: str) -> None:
    @DBOS.workflow()
    def shout(word: str) -> str:
        return word.upper()

    DBOS.launch()
    queue = DBOS.register_queue("letters")
    assert DBOS.register_queue("letters").name == queue.name  # registered again: the same row
    handles = [queue.enqueue(shout, word) for word in ("a", "b", "c", "d", "e")]
    assert [h.get_result() for h in handles] == ["A", "B", "C", "D", "E"]
    assert rows(system, "workflow_status", "status = 'SUCCESS'") == 5
    assert rows(system, "queues", "name = 'letters'") == 1


def test_a_deduplication_id_admits_one_workflow(system: str) -> None:
    gate = threading.Event()

    @DBOS.workflow()
    def waits() -> str:
        gate.wait(20)
        return "done"

    DBOS.launch()
    queue = DBOS.register_queue("once")
    with SetEnqueueOptions(deduplication_id="same"):
        first = queue.enqueue(waits)
        with pytest.raises(DBOSQueueDeduplicatedError):
            queue.enqueue(waits)
    gate.set()
    assert first.get_result() == "done"
    with SetEnqueueOptions(deduplication_id="same"):
        assert queue.enqueue(waits).get_result() == "done"  # free again once the first finished


def test_sleep_and_a_workflow_timeout(system: str) -> None:
    @DBOS.workflow()
    def naps() -> str:
        DBOS.sleep(0.2)
        return "rested"

    @DBOS.workflow()
    def oversleeps() -> str:
        DBOS.sleep(4)
        return "never"

    def status_of(workflow: str) -> str:
        status = DBOS.get_workflow_status(workflow)
        assert status is not None
        return str(status.status)

    DBOS.launch()
    with SetWorkflowID(wid()):
        assert naps() == "rested"
    workflow = wid()
    started = time.monotonic()
    with SetWorkflowID(workflow), SetWorkflowTimeout(1.0):
        handle = DBOS.start_workflow(oversleeps)
    # The sweep that cancels timed-out workflows claims their rows and skips locked ones.
    while status_of(workflow) == "PENDING" and time.monotonic() - started < 10:
        time.sleep(0.1)
    assert status_of(workflow) == "CANCELLED" and time.monotonic() - started < 3.5
    with pytest.raises(DBOSAwaitedWorkflowCancelledError):
        handle.get_result()  # once its sleep, which nothing interrupts, is over


def test_cancel_and_resume(system: str) -> None:
    entered, gate = threading.Event(), threading.Event()
    runs: list[int] = []

    @DBOS.step()
    def first() -> int:
        runs.append(1)
        return 1

    @DBOS.workflow()
    def wf() -> int:
        n = first()
        entered.set()
        gate.wait(20)
        DBOS.sleep(0.01)  # a step: notices the cancellation
        return n + 1

    DBOS.launch()
    workflow = wid()
    with SetWorkflowID(workflow):
        handle = DBOS.start_workflow(wf)
    assert entered.wait(20)
    DBOS.cancel_workflow(workflow)
    gate.set()
    with pytest.raises(DBOSAwaitedWorkflowCancelledError):
        handle.get_result()
    status = DBOS.get_workflow_status(workflow)
    assert status is not None and status.status == "CANCELLED"
    assert DBOS.resume_workflow(workflow).get_result() == 2
    assert runs == [1]  # the step's recorded result was used


def test_a_pending_workflow_is_recovered(system: str) -> None:
    entered, gate = threading.Event(), threading.Event()
    runs: list[int] = []

    @DBOS.step()
    def record() -> int:
        runs.append(1)
        return len(runs)

    @DBOS.workflow()
    def wf() -> int:
        n = record()
        entered.set()
        gate.wait(20)
        return n

    DBOS.launch()
    workflow = wid()
    with SetWorkflowID(workflow):
        first = DBOS.start_workflow(wf)
    assert entered.wait(20)
    pending = _get_dbos_instance()._sys_db.get_pending_workflows(GlobalParams.executor_id, GlobalParams.app_version)
    assert [p.workflow_id for p in pending] == [workflow]
    handles = DBOS._recover_pending_workflows([GlobalParams.executor_id])
    gate.set()
    assert [h.get_result() for h in handles] == [1]
    assert runs == [1]
    try:
        first.get_result()
    except Exception:
        pass  # the first execution lost the workflow to the recovery
    status = DBOS.get_workflow_status(workflow)
    assert status is not None and status.status == "SUCCESS"
