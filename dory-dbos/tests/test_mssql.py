"""DBOS with SQL Server as the business database (dbos/_datasource_mssql.py):
the datasource by itself, DBOS workflows whose transactions it runs, and
Dory workflows on it. The DBOS system database is SQLite here.

For the datasource: its table and migrations; recording a step and finding
it recorded; a deadlock victim that DBOS runs again (the shape of a long
SERIALIZABLE transaction on SQL Server, where conflicts are deadlocks); a
function that went on after an error ended its transaction, which is not
committed; a statement timeout, which is not retried. For Dory: a workflow
that commits once, and one that repairs after a concurrent commit.

Set DORY_TEST_MSSQL_URL to the SQLAlchemy URL of a disposable SQL Server
database (see dory-core/tests/conftest.py); without it these are skipped.
The tests turn Change Tracking on in that database and leave it on.
"""

from __future__ import annotations

import os
import threading
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy import text

from conftest import Business, Events, in_order, start_dbos
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from dbos._datasource import _StepAlreadyRecorded
from dbos._error import DBOSException

MSSQL_URL = os.environ.get("DORY_TEST_MSSQL_URL")
pytestmark = pytest.mark.skipif(not MSSQL_URL, reason="DORY_TEST_MSSQL_URL is not set")


@pytest.fixture(scope="module")
def engine() -> Iterator[sa.Engine]:
    assert MSSQL_URL
    e = sa.create_engine(MSSQL_URL)
    with e.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        on = conn.exec_driver_sql(
            "SELECT COUNT(*) FROM sys.change_tracking_databases WHERE database_id = DB_ID()"
        ).scalar()
        if not on:
            conn.exec_driver_sql(
                "ALTER DATABASE CURRENT SET CHANGE_TRACKING = ON"
                " (CHANGE_RETENTION = 2 DAYS, AUTO_CLEANUP = ON)"
            )
    try:
        yield e
    finally:
        e.dispose()


def drop_schema(engine: sa.Engine, schema: str) -> None:
    with engine.begin() as conn:
        tables = conn.execute(
            text("SELECT name FROM sys.tables WHERE schema_id = SCHEMA_ID(:schema)"), {"schema": schema}
        ).scalars().all()
        for table in tables:
            conn.exec_driver_sql(f"DROP TABLE {schema}.{table}")
        conn.exec_driver_sql(f"DROP SCHEMA {schema}")


@pytest.fixture
def business(engine: sa.Engine) -> Iterator[Business]:
    """The SQL Server test database, with a schema of the test's own."""
    assert MSSQL_URL
    schema = f"dory_test_{uuid.uuid4().hex[:12]}"
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    try:
        yield Business("mssql", MSSQL_URL, engine, f"{schema}.")
    finally:
        drop_schema(engine, schema)


@pytest.fixture
def counters(business: Business) -> str:
    """A tracked table with a = 1 and b = 5."""
    table = f"{business.prefix}counters"
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {table} (name NVARCHAR(32) NOT NULL PRIMARY KEY, n INT NOT NULL)")
        conn.exec_driver_sql(f"ALTER TABLE {table} ENABLE CHANGE_TRACKING")
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES ('a', 1), ('b', 5)")
    return table


@pytest.fixture
def started(business: Business, tenant: str, tmp_path: Path) -> Iterator[None]:
    """DBOS configured with Dory on the business database; the test launches it."""
    start_dbos(business, tenant, tmp_path)
    try:
        yield
    finally:
        DBOS.destroy(destroy_registry=True)


def n_of(business: Business, table: str, name: str) -> int:
    with business.engine.connect() as conn:
        return int(conn.execute(text(f"SELECT n FROM {table} WHERE name = :name"), {"name": name}).scalar_one())


def recorded(business: Business, workflow_id: str) -> int:
    with business.engine.connect() as conn:
        return int(
            conn.execute(
                text("SELECT COUNT(*) FROM dbos.datasource_outputs WHERE workflow_id = :wid"), {"wid": workflow_id}
            ).scalar_one()
        )


def wid() -> str:
    return f"mssql-{uuid.uuid4().hex[:10]}"


# --- the datasource by itself -------------------------------------------------


def test_the_datasource_creates_its_table_once(started: None, business: Business) -> None:
    schema = f"dbos_test_{uuid.uuid4().hex[:8]}"
    try:
        SQLAlchemyDatasource.create(business.url, schema=schema)
        SQLAlchemyDatasource.create(business.url, schema=schema)  # nothing left to do
        SQLAlchemyDatasource.create(business.url, schema=schema, run_migrations=False)  # verifies only
        with business.engine.connect() as conn:
            version = conn.exec_driver_sql(f"SELECT version FROM {schema}.dbos_datasource_migrations").scalars().all()
            columns = dict(
                conn.execute(
                    text(
                        "SELECT c.name, t.name FROM sys.columns c JOIN sys.types t ON t.user_type_id = c.user_type_id"
                        " WHERE c.object_id = OBJECT_ID(:table)"
                    ),
                    {"table": f"{schema}.datasource_outputs"},
                ).all()
            )
        assert version == [1]
        assert columns == {
            "workflow_id": "nvarchar", "step_id": "int", "output": "nvarchar", "error": "nvarchar",
            "serialization": "nvarchar", "created_at": "bigint",
        }
    finally:
        drop_schema(business.engine, schema)


def test_a_step_is_recorded_once(started: None, business: Business) -> None:
    ds = SQLAlchemyDatasource.create(business.url)
    workflow, other_case = wid(), None
    with ds.engine.begin() as conn:
        ds._record_result(conn, workflow, 1, "收到 ✓", None, "json")
    assert ds._check_execution(workflow, 1) == {"output": "收到 ✓", "error": None, "serialization": "json"}
    assert ds._check_execution(workflow, 2) is other_case
    assert ds._check_execution(workflow.upper(), 1) is None  # the key is compared exactly
    with pytest.raises(_StepAlreadyRecorded):
        with ds.engine.begin() as conn:
            ds._record_result(conn, workflow, 1, "again", None, "json")
    assert ds._check_execution(workflow, 1) == {"output": "收到 ✓", "error": None, "serialization": "json"}
    with ds.engine.begin() as conn:
        ds._record_result(conn, workflow, 2, None, "failed", "json")
    ds._delete_checkpoints(workflow, 2)
    assert (recorded(business, workflow), ds._check_execution(workflow, 2)) == (1, None)
    ds._delete_checkpoints(workflow, 1)
    assert recorded(business, workflow) == 0
    with pytest.raises(DBOSException):
        with ds.engine.begin() as conn:
            ds._record_result(conn, "w" * 256, 1, "x", None, "json")


# --- DBOS workflows -----------------------------------------------------------


def test_a_workflows_transaction_commits_with_its_checkpoint(
    started: None, business: Business, counters: str
) -> None:
    ds = SQLAlchemyDatasource.create(business.url)
    calls: list[str] = []
    seen: list[int] = []

    @ds.transaction()
    def bump(name: str) -> int:
        calls.append(name)
        session = ds.sql_session()
        session.execute(text(f"UPDATE {counters} SET n = n + 1 WHERE name = :name"), {"name": name})
        return int(session.execute(text(f"SELECT n FROM {counters} WHERE name = :name"), {"name": name}).scalar_one())

    @DBOS.step()
    def checkpoints() -> int:
        return recorded(business, DBOS.workflow_id or "")

    @DBOS.workflow()
    def wf(name: str) -> int:
        n = bump(name)
        seen.append(checkpoints())
        return n

    DBOS.launch()
    workflow = wid()
    with SetWorkflowID(workflow):
        assert wf("a") == 2
    assert n_of(business, counters, "a") == 2
    assert seen == [1]  # the transaction's checkpoint committed with its write
    with SetWorkflowID(workflow):
        assert wf("a") == 2  # the workflow's recorded result
    assert calls == ["a"] and n_of(business, counters, "a") == 2


def test_an_error_in_a_transaction_commits_nothing(started: None, business: Business, counters: str) -> None:
    ds = SQLAlchemyDatasource.create(business.url)

    @ds.transaction()
    def collide() -> None:
        session = ds.sql_session()
        session.execute(text(f"UPDATE {counters} SET n = 100 WHERE name = 'b'"))
        session.execute(text(f"INSERT INTO {counters} VALUES ('a', 0)"))

    @DBOS.workflow()
    def wf() -> None:
        collide()

    DBOS.launch()
    with pytest.raises(sa.exc.IntegrityError), SetWorkflowID(wid()):
        wf()
    assert (n_of(business, counters, "a"), n_of(business, counters, "b")) == (1, 5)


def test_a_deadlock_victim_runs_again(started: None, business: Business, counters: str) -> None:
    """Two SERIALIZABLE transactions read the row, wait, and write it. On
    SQL Server both hold a read lock and want the write lock: a deadlock.
    SQL Server rolls one back (1205) and DBOS runs it again, on the new
    value. No increment is lost."""
    ds = SQLAlchemyDatasource.create(business.url)
    runs: list[int] = []
    both_read = threading.Barrier(2, timeout=10)

    @ds.transaction()
    def add_one(who: int) -> int:
        runs.append(who)
        session = ds.sql_session()
        n = int(session.execute(text(f"SELECT n FROM {counters} WHERE name = 'a'")).scalar_one())
        if len(runs) <= 2:
            both_read.wait()  # the first run of each has read before either writes
        session.execute(text(f"UPDATE {counters} SET n = :n WHERE name = 'a'"), {"n": n + 1})
        return n + 1

    @DBOS.workflow()
    def wf(who: int) -> int:
        return add_one(who)

    DBOS.launch()
    results: list[Any] = []

    def run(who: int) -> None:
        try:
            with SetWorkflowID(wid()):
                results.append(wf(who))
        except BaseException as exc:
            results.append(exc)

    threads = [threading.Thread(target=run, args=(who,)) for who in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert sorted(results) == [2, 3], results
    assert n_of(business, counters, "a") == 3
    assert len(runs) == 3  # the victim ran twice


def test_a_function_that_went_on_after_losing_its_transaction_is_not_committed(
    started: None, business: Business, counters: str
) -> None:
    """A failed conversion ends the whole transaction on SQL Server, and the
    driver begins another for the next statement. Without the check the
    second update alone would be committed."""
    ds = SQLAlchemyDatasource.create(business.url)

    @ds.transaction()
    def goes_on() -> str:
        session = ds.sql_session()
        session.execute(text(f"UPDATE {counters} SET n = n + 1 WHERE name = 'a'"))
        try:
            session.execute(text("SELECT CAST('abc' AS INT)"))
        except sa.exc.DBAPIError:
            pass
        session.execute(text(f"UPDATE {counters} SET n = 100 WHERE name = 'b'"))
        return "fine"

    DBOS.launch()
    with pytest.raises(DBOSException, match="ended by an error inside it"):
        goes_on()
    assert (n_of(business, counters, "a"), n_of(business, counters, "b")) == (1, 5)


def test_a_statement_timeout_is_not_retried(started: None, business: Business) -> None:
    """The driver's query timeout cancels the statement. It is the
    transaction's error, raised once, and the connection stays in the pool."""
    ds = SQLAlchemyDatasource.create(business.url, engine_kwargs={"pool_size": 1, "max_overflow": 0})
    runs: list[int] = []

    @ds.transaction()
    def slow() -> None:
        runs.append(1)
        connection = ds.sql_session().connection()
        driver = connection.connection.dbapi_connection
        assert driver is not None
        driver.timeout = 1
        try:
            connection.exec_driver_sql("WAITFOR DELAY '00:00:05'")
        finally:
            driver.timeout = 0

    @ds.transaction()
    def session_id() -> int:
        return int(ds.sql_session().execute(text("SELECT @@SPID")).scalar_one())

    DBOS.launch()
    before = session_id()
    started_at = time.monotonic()
    with pytest.raises(sa.exc.OperationalError):
        slow()
    assert time.monotonic() - started_at < 4
    assert runs == [1]
    assert session_id() == before


# --- Dory workflows -----------------------------------------------------------


def test_a_dory_workflow_commits_once(started: None, business: Business, counters: str, events: Events) -> None:
    ds = SQLAlchemyDatasource.create(business.url)

    @ds.transaction()
    def read(name: str) -> int:
        return int(ds.sql_session().execute(text(f"SELECT n FROM {counters} WHERE name = :name"), {"name": name}).scalar_one())

    @DBOS.step(dory=True)
    def double(n: int) -> int:
        return n * 2

    @ds.transaction()
    def write(name: str, n: int) -> None:
        ds.sql_session().execute(text(f"UPDATE {counters} SET n = :n WHERE name = :name"), {"n": n, "name": name})

    @DBOS.workflow(dory=True)
    def wf(name: str) -> int:
        doubled = double(read(name))
        write(name, doubled)
        return doubled

    DBOS.launch()
    workflow = wid()
    with SetWorkflowID(workflow):
        assert wf("b") == 10
    assert n_of(business, counters, "b") == 10
    story = [line.split(":", 1)[0] + ":" + line.rsplit(".", 1)[-1] if "<locals>" in line else line for line in events.of(workflow)]
    assert in_order(
        story,
        [
            "SPECULATE run outside V 0:read",
            "SPECULATE execute 1:double",
            "SPECULATE run outside V 2:write",
            "VALIDATE run in V 0:read",
            "VALIDATE take recorded output 1:double",
            "VALIDATE run in V 2:write",
            "VALIDATE commit",
            "committed in attempt 1",
        ],
    ), story
    assert recorded(business, workflow) == 0  # the datasource writes no checkpoints inside a Dory workflow
    with business.engine.connect() as conn:
        status = conn.execute(
            text("SELECT status FROM dory_meta.completion WHERE workflow_id = :wid"), {"wid": workflow}
        ).scalar_one()
    assert status == "SUCCESS"


def test_a_dory_workflow_repairs_after_a_concurrent_commit(
    started: None, business: Business, counters: str, events: Events
) -> None:
    ds = SQLAlchemyDatasource.create(business.url)
    computed: list[int] = []

    @ds.transaction()
    def read() -> int:
        return int(ds.sql_session().execute(text(f"SELECT n FROM {counters} WHERE name = 'a'")).scalar_one())

    @DBOS.step(dory=True)
    def double(n: int) -> int:
        computed.append(n)
        if len(computed) == 1:  # meanwhile another session commits
            with business.engine.begin() as conn:
                conn.exec_driver_sql(f"UPDATE {counters} SET n = 10 WHERE name = 'a'")
        return n * 2

    @ds.transaction()
    def write(n: int) -> None:
        ds.sql_session().execute(text(f"UPDATE {counters} SET n = :n WHERE name = 'a'"), {"n": n})

    @DBOS.workflow(dory=True)
    def wf() -> int:
        doubled = double(read())
        write(doubled)
        return doubled

    DBOS.launch()
    workflow = wid()
    with SetWorkflowID(workflow):
        assert wf() == 20
    assert n_of(business, counters, "a") == 20
    assert computed == [1, 10]
    story = events.of(workflow)
    assert any(line.startswith("VALIDATE changed 0:") for line in story), story
    assert any(line.startswith("VALIDATE deviation at call 1") for line in story), story
    assert story[-1].startswith("committed in attempt 2"), story
