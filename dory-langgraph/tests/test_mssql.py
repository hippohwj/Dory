"""Dory workflows on SQL Server, end to end, in LangGraph: an invoke that
commits; a concurrent commit that V notices and repair answers; several
workflows that update one row at once, where SQL Server's lock-based
SERIALIZABLE answers with deadlocks instead of PostgreSQL's serialization
failures.

Set DORY_TEST_MSSQL_URL to the SQLAlchemy URL of a disposable SQL Server
database (see dory-core/tests/conftest.py); without it these are skipped.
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
from conftest import Events, Scripted, in_order
from dory import Dory
from dory_langgraph import db_step, sql_session
from langgraph.graph import END, START, StateGraph

MSSQL_URL = os.environ.get("DORY_TEST_MSSQL_URL")
pytestmark = pytest.mark.skipif(not MSSQL_URL, reason="DORY_TEST_MSSQL_URL is not set")


@pytest.fixture(scope="module")
def engine() -> Iterator[sa.Engine]:
    assert MSSQL_URL
    e = sa.create_engine(MSSQL_URL)
    try:
        yield e
    finally:
        e.dispose()


@pytest.fixture
def counters(engine: sa.Engine) -> Iterator[str]:
    """A table in a schema of the test's own, with a = 1 and b = 5."""
    schema = f"dory_test_{uuid.uuid4().hex[:12]}"
    table = f"{schema}.counters"
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
        conn.exec_driver_sql(f"CREATE TABLE {table} (name NVARCHAR(32) NOT NULL PRIMARY KEY, n INT NOT NULL)")
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES ('a', 1), ('b', 5)")
    try:
        yield table
    finally:
        with engine.begin() as conn:
            conn.exec_driver_sql(f"DROP TABLE {table}")
            conn.exec_driver_sql(f"DROP SCHEMA {schema}")


@pytest.fixture
def core(engine: sa.Engine) -> Iterator[Dory]:
    assert MSSQL_URL
    d = Dory(MSSQL_URL)
    try:
        yield d
    finally:
        d.close()


class Counter(TypedDict, total=False):
    name: str
    n: int
    doubled: int


def n_of(engine: sa.Engine, table: str, name: str) -> int:
    with engine.connect() as conn:
        return int(conn.execute(text(f"SELECT n FROM {table} WHERE name = :name"), {"name": name}).scalar_one())


def counter_graph(table: str, between: Any = None) -> StateGraph:
    """read → double → write: the first and the last use the database, the second
    asks the model, during which `between` runs: no transaction is open then."""

    def answer(messages: Any) -> str:
        if between is not None:
            between()
        return str(int(messages[-1].content) * 2)

    llm = dory_langgraph.model(Scripted(answer=answer))

    @db_step
    def read(state: Counter) -> Counter:
        n = sql_session().execute(text(f"SELECT n FROM {table} WHERE name = :name"), {"name": state["name"]})
        return {"n": n.scalar_one()}

    def double(state: Counter) -> Counter:
        return {"doubled": int(llm.invoke(str(state["n"])).content)}

    @db_step
    def write(state: Counter) -> Counter:
        sql_session().execute(
            text(f"UPDATE {table} SET n = :n WHERE name = :name"), {"n": state["doubled"], "name": state["name"]}
        )
        return {}

    builder = StateGraph(Counter)
    builder.add_node("read", read)
    builder.add_node("double", double)
    builder.add_node("write", write)
    builder.add_edge(START, "read")
    builder.add_edge("read", "double")
    builder.add_edge("double", "write")
    builder.add_edge("write", END)
    return builder


def test_an_invoke_commits_once(engine: sa.Engine, counters: str, core: Dory, events: Events) -> None:
    agent = dory_langgraph.graph(counter_graph(counters).compile(), core)
    config = {"configurable": {"dory_workflow_id": f"w-{uuid.uuid4().hex}"}}
    assert agent.invoke({"name": "a"}, config) == {"name": "a", "n": 1, "doubled": 2}
    assert (n_of(engine, counters, "a"), n_of(engine, counters, "b")) == (2, 5)
    [wid] = events.workflows()
    assert in_order(
        events.of(wid),
        [
            "SPECULATE run outside V 0:read",
            "SPECULATE execute 1:double",
            "SPECULATE run outside V 2:write",
            "VALIDATE run in V 0:read",
            "VALIDATE take recorded output 1:double",
            "VALIDATE run in V 2:write",
            "VALIDATE commit",
            "committed in attempt",
        ],
    ), events.of(wid)
    with engine.connect() as conn:
        status = conn.execute(
            text("SELECT status FROM dory_meta.completion WHERE workflow_id = :wid"), {"wid": wid}
        ).scalar_one()
    assert status == "SUCCESS"


def test_a_concurrent_commit_is_repaired(engine: sa.Engine, counters: str, events: Events) -> None:
    """While the workflow computes, another session commits a change to the
    row it read. V reads the new value, so the computation's request changed:
    repair runs it again, and the workflow commits on the new value."""
    calls: list[int] = []

    def another_commits() -> None:
        calls.append(1)
        if len(calls) == 1:
            with engine.begin() as conn:
                conn.exec_driver_sql(f"UPDATE {counters} SET n = 10 WHERE name = 'a'")

    # Without early validation, which would find the change before V.
    agent = dory_langgraph.graph(counter_graph(counters, another_commits).compile(), engine, early_validation="off")
    assert agent.invoke({"name": "a"}) == {"name": "a", "n": 10, "doubled": 20}
    agent.close()
    assert n_of(engine, counters, "a") == 20
    assert len(calls) == 2  # outside V, and in the repair
    [wid] = events.workflows()
    assert in_order(
        events.of(wid),
        [
            "VALIDATE changed 0:read",
            "VALIDATE deviation at call 1",
            "REPAIR",
            "VALIDATE commit",
            "committed in attempt",
        ],
    ), events.of(wid)


def test_workflows_that_update_one_row_at_once_all_commit(
    engine: sa.Engine, counters: str, core: Dory, events: Events
) -> None:
    """Four workflows each add one to the same row. Their Vs read the row
    and then write it, so under SQL Server's locks two of them can deadlock;
    the victim validates again, finds the row changed, repairs and commits.
    No increment is lost."""

    class Add(TypedDict, total=False):
        who: int
        n: int

    llm = dory_langgraph.model(Scripted(answer=lambda messages: str(int(messages[-1].content) + 1)))

    @db_step
    def read(state: Add) -> Add:
        n = sql_session().execute(text(f"SELECT n FROM {counters} WHERE name = 'a'")).scalar_one()
        time.sleep(0.05)  # hold the read lock a little, so that the Vs overlap
        return {"n": n}

    def add(state: Add) -> Add:
        return {"n": int(llm.invoke(str(state["n"])).content)}

    @db_step
    def write(state: Add) -> Add:
        sql_session().execute(text(f"UPDATE {counters} SET n = :n WHERE name = 'a'"), {"n": state["n"]})
        return {}

    builder = StateGraph(Add)
    builder.add_node("read", read)
    builder.add_node("add", add)
    builder.add_node("write", write)
    builder.add_edge(START, "read")
    builder.add_edge("read", "add")
    builder.add_edge("add", "write")
    builder.add_edge("write", END)
    agent = dory_langgraph.graph(builder.compile(), core, name="add")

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
    assert len([line for line in events.lines if " committed in attempt" in line]) == workers
