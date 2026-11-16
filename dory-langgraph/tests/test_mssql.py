"""Dory workflows on SQL Server, end to end, with LangGraph as the host
(which needs no DBOS): an invoke that commits; a concurrent commit that
validate notices through Change Tracking and repair answers; a step that is
not deterministic; several workflows that update one row at once, where SQL
Server's lock-based SERIALIZABLE answers with deadlocks instead of
PostgreSQL's serialization failures.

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
from typing import Any, TypedDict

import pytest
import sqlalchemy as sa
from sqlalchemy import text

import dory_langgraph
from conftest import Events, in_order
from dory import DoryError, DoryRuntime, Reason
from dory_langgraph import sql_session
from langgraph.graph import END, START, StateGraph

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


@pytest.fixture
def counters(engine: sa.Engine) -> Iterator[str]:
    """A tracked table in a schema of the test's own, with a = 1 and b = 5."""
    schema = f"dory_test_{uuid.uuid4().hex[:12]}"
    table = f"{schema}.counters"
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
        conn.exec_driver_sql(f"CREATE TABLE {table} (name NVARCHAR(32) NOT NULL PRIMARY KEY, n INT NOT NULL)")
        conn.exec_driver_sql(f"ALTER TABLE {table} ENABLE CHANGE_TRACKING")
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES ('a', 1), ('b', 5)")
    try:
        yield table
    finally:
        with engine.begin() as conn:
            conn.exec_driver_sql(f"DROP TABLE {table}")
            conn.exec_driver_sql(f"DROP SCHEMA {schema}")


@pytest.fixture
def runtime(engine: sa.Engine) -> Iterator[DoryRuntime]:
    assert MSSQL_URL
    rt = DoryRuntime({"database_url": MSSQL_URL, "tenant_id": f"tenant-{uuid.uuid4().hex[:8]}"})
    rt.migrate()
    try:
        yield rt
    finally:
        rt.destroy()


class Counter(TypedDict, total=False):
    name: str
    n: int
    doubled: int


def n_of(engine: sa.Engine, table: str, name: str) -> int:
    with engine.connect() as conn:
        return int(conn.execute(text(f"SELECT n FROM {table} WHERE name = :name"), {"name": name}).scalar_one())


def counter_graph(table: str, between: Any = None) -> StateGraph:
    """read (db) → double (compute) → write (db). `between` runs in the
    compute step, where no transaction is open."""

    def read(state: Counter) -> Counter:
        n = sql_session().execute(text(f"SELECT n FROM {table} WHERE name = :name"), {"name": state["name"]})
        return {"n": n.scalar_one()}

    def double(state: Counter) -> Counter:
        if between is not None:
            between()
        return {"doubled": state["n"] * 2}

    def write(state: Counter) -> Counter:
        sql_session().execute(
            text(f"UPDATE {table} SET n = :n WHERE name = :name"), {"n": state["doubled"], "name": state["name"]}
        )
        return {}

    builder = StateGraph(Counter)
    builder.add_node("read", read, metadata={"dory": "db"})
    builder.add_node("double", double, metadata={"dory": "compute"})
    builder.add_node("write", write, metadata={"dory": "db"})
    builder.add_edge(START, "read")
    builder.add_edge("read", "double")
    builder.add_edge("double", "write")
    builder.add_edge("write", END)
    return builder


def test_an_invoke_commits_once(engine: sa.Engine, counters: str, runtime: DoryRuntime, events: Events) -> None:
    agent = dory_langgraph.graph(counter_graph(counters).compile(), runtime)
    assert agent.invoke({"name": "a"}) == {"name": "a", "n": 1, "doubled": 2}
    assert (n_of(engine, counters, "a"), n_of(engine, counters, "b")) == (2, 5)
    [wid] = events.workflows()
    assert in_order(
        events.of(wid),
        [
            "a1 PREPARE run outside V 0:read",
            "a1 PREPARE execute 1:double",
            "a1 PREPARE run outside V 2:write",
            "a1 VALIDATE replay 0:read",
            "a1 VALIDATE take recorded output 1:double",
            "a1 VALIDATE replay 2:write",
            "a1 VALIDATE commit",
            "committed SUCCESS",
        ],
    ), events.of(wid)
    with engine.connect() as conn:
        status = conn.execute(
            text("SELECT status FROM dory_meta.workflow_status WHERE workflow_id = :wid"), {"wid": wid}
        ).scalar_one()
    assert status == "SUCCESS"


def test_a_concurrent_commit_is_contention_and_repaired(
    engine: sa.Engine, counters: str, runtime: DoryRuntime, events: Events
) -> None:
    """While the workflow computes, another session commits a change to the
    row it read. Validate misses at the read, Change Tracking shows that
    someone committed since, so it is contention: repair runs the read and
    what depends on it again, and the workflow commits on the new value."""
    calls: list[int] = []

    def another_commits() -> None:
        calls.append(1)
        if len(calls) == 1:
            with engine.begin() as conn:
                conn.exec_driver_sql(f"UPDATE {counters} SET n = 10 WHERE name = 'a'")

    agent = dory_langgraph.graph(counter_graph(counters, another_commits).compile(), runtime)
    assert agent.invoke({"name": "a"}) == {"name": "a", "n": 10, "doubled": 20}
    assert n_of(engine, counters, "a") == 20
    assert len(calls) == 2  # prepare, and repair after the read changed
    [wid] = events.workflows()
    assert in_order(
        events.of(wid),
        [
            "a1 VALIDATE miss 0:read",
            "a1 VALIDATE others committed since it read 0:read",
            "a1 REPAIR",
            "a1 VALIDATE commit",
            "committed SUCCESS",
        ],
    ), events.of(wid)


def test_a_result_that_changes_with_nothing_committed_is_not_deterministic(
    counters: str, runtime: DoryRuntime
) -> None:
    """NEWID() differs between prepare and validate while nobody commits:
    the progress rule tells that from contention, as on PostgreSQL."""

    class State(TypedDict, total=False):
        token: str

    def draw(state: State) -> State:
        return {"token": sql_session().execute(text("SELECT CAST(NEWID() AS NVARCHAR(36))")).scalar_one()}

    builder = StateGraph(State)
    builder.add_node("draw", draw, metadata={"dory": "db"})
    builder.add_edge(START, "draw")
    builder.add_edge("draw", END)
    agent = dory_langgraph.graph(builder.compile(), runtime)
    with pytest.raises(DoryError) as failed:
        agent.invoke({})
    assert failed.value.reason is Reason.NONDETERMINISTIC_STEP


def test_workflows_that_update_one_row_at_once_all_commit(
    engine: sa.Engine, counters: str, runtime: DoryRuntime, events: Events
) -> None:
    """Four workflows each add one to the same row. Their Vs read the row
    and then write it, so under SQL Server's locks two of them can deadlock;
    the victim validates again, finds the row changed, repairs and commits.
    No increment is lost."""

    class Add(TypedDict, total=False):
        who: int
        n: int

    def read(state: Add) -> Add:
        n = sql_session().execute(text(f"SELECT n FROM {counters} WHERE name = 'a'")).scalar_one()
        time.sleep(0.05)  # hold the read lock a little, so that the Vs overlap
        return {"n": n}

    def add(state: Add) -> Add:
        return {"n": state["n"] + 1}

    def write(state: Add) -> Add:
        sql_session().execute(text(f"UPDATE {counters} SET n = :n WHERE name = 'a'"), {"n": state["n"]})
        return {}

    builder = StateGraph(Add)
    builder.add_node("read", read, metadata={"dory": "db"})
    builder.add_node("add", add, metadata={"dory": "compute"})
    builder.add_node("write", write, metadata={"dory": "db"})
    builder.add_edge(START, "read")
    builder.add_edge("read", "add")
    builder.add_edge("add", "write")
    builder.add_edge("write", END)
    agent = dory_langgraph.graph(builder.compile(), runtime, name="add")

    workers = 4
    barrier = threading.Barrier(workers)
    results: list[Any] = []

    def invoke(who: int) -> None:
        barrier.wait()
        try:
            results.append(agent.invoke({"who": who}))
        except BaseException as exc:
            results.append(exc)

    threads = [threading.Thread(target=invoke, args=(who,)) for who in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(120)
    assert all(isinstance(result, dict) for result in results), results
    assert sorted(result["n"] for result in results) == [2, 3, 4, 5]
    assert n_of(engine, counters, "a") == 1 + workers
    assert len([line for line in events.lines if " committed SUCCESS" in line]) == workers
