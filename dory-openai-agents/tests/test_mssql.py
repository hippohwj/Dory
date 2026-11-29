"""What only SQL Server shows, with the OpenAI Agents SDK as the host: a
tool whose result changes while nobody commits, which Change Tracking tells
from contention, and several runs that update one row at once, where SQL
Server's lock-based SERIALIZABLE answers with deadlocks instead of
PostgreSQL's serialization failures; and the same on memory-optimized
tables, which have no savepoints, so that a tool's own transaction is the
step's. test_runner.py runs every other case on SQL Server too.

Set DORY_TEST_MSSQL_URL to the SQLAlchemy URL of a disposable SQL Server
database (see dory-core/tests/conftest.py); without it these are skipped.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
import sqlalchemy as sa
from agents import Agent, OpenAIChatCompletionsModel, function_tool
from openai import AsyncOpenAI
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

import dory
from conftest import Business, Events, Runners, tool_results
from dory import DoryError, Reason
from dory_openai_agents import DoryRunner, db_step

pytestmark = pytest.mark.parametrize("business", ["mssql"], indirect=True)


def model_on(server: dory.FakeLLMServer) -> OpenAIChatCompletionsModel:
    """A model of the calling thread's own: its client lives on one event loop."""
    client = AsyncOpenAI(base_url=server.base_url, api_key="fake", max_retries=0)
    return OpenAIChatCompletionsModel(model="m1", openai_client=client)


def test_a_result_that_changes_with_nothing_committed_is_not_deterministic(
    business: Business, dory_runner: Runners
) -> None:
    """NEWID() differs between prepare and validate while nobody commits:
    the progress rule tells that from contention, as on PostgreSQL."""

    sessions = sessionmaker(business.engine)

    @function_tool
    @db_step
    def draw() -> str:
        """A token."""
        with sessions.begin() as session:
            return str(session.execute(text("SELECT CAST(NEWID() AS NVARCHAR(36))")).scalar_one())

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        return results[0] if results else dory.ChatReply(tool_calls=(dory.ToolCallReply("draw", {}),))

    with dory.FakeLLMServer(script, latency_seconds=(0.0, 0.01)) as server:
        agent = Agent(name="a", instructions="Draw.", model=model_on(server), tools=[draw])
        with pytest.raises(DoryError) as failed:
            dory_runner().run_sync(agent, "go")
    assert failed.value.reason is Reason.NONDETERMINISTIC_STEP


def test_runs_that_update_one_row_at_once_all_commit(
    business: Business, dory_runner: Runners, events: Events
) -> None:
    """Four runs each add one to the same row. Their Vs read the row and
    then write it, so under SQL Server's locks two of them can deadlock; the
    victim validates again, finds the row changed, repairs and commits. No
    increment is lost."""
    table = business.create("counters", "name {key} PRIMARY KEY, n INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES ('a', 1)")

    sessions = sessionmaker(business.engine)

    @function_tool
    @db_step
    def read() -> int:
        """The counter."""
        with sessions.begin() as session:
            n = session.execute(text(f"SELECT n FROM {table} WHERE name = 'a'")).scalar_one()
            time.sleep(0.05)  # hold the read lock a little, so that the Vs overlap
            return int(n)

    @function_tool
    @db_step
    def write(n: int) -> str:
        """Set the counter."""
        with sessions.begin() as session:
            session.execute(text(f"UPDATE {table} SET n = :n WHERE name = 'a'"), {"n": n})
        return "ok"

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("read", {}),))
        if len(results) == 1:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("write", {"n": int(results[0]) + 1}),))
        return str(int(results[0]) + 1)

    workers = 4
    barrier = threading.Barrier(workers)
    results: list[Any] = []

    runner = dory_runner()  # the application's one runner, for every thread

    def run(who: int) -> None:
        # Each thread makes its own agent, on a model client of its own.
        agent = Agent(name="add", instructions="Add one.", model=model_on(server), tools=[read, write])
        barrier.wait()
        try:
            results.append(runner.run_sync(agent, f"add one for {who}").final_output)
        except BaseException as exc:
            results.append(exc)

    with dory.FakeLLMServer(script, latency_seconds=(0.0, 0.01)) as server:
        threads = [threading.Thread(target=run, args=(who,)) for who in range(workers)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(120)
    assert all(isinstance(result, str) for result in results), results
    assert sorted(int(result) for result in results) == [2, 3, 4, 5]
    with business.engine.connect() as conn:
        assert conn.exec_driver_sql(f"SELECT n FROM {table} WHERE name = 'a'").scalar_one() == 1 + workers
    assert len([line for line in events.lines if " committed SUCCESS" in line]) == workers


# --- memory-optimized tables --------------------------------------------------


@pytest.fixture
def occ(business: Business) -> Iterator[sa.Engine]:
    """An engine on a database of its own whose counter is memory-optimized:
    dbo.counters_m with the row a = 1, read and written through the view
    dbo.counters, which carries the SERIALIZABLE hint. Such tables run under
    SQL Server's optimistic protocol and have no savepoints."""
    name = f"dory_test_occ_{uuid.uuid4().hex[:8]}"
    with business.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.exec_driver_sql(f"CREATE DATABASE {name}")
        directory = conn.exec_driver_sql(
            "SELECT CAST(SERVERPROPERTY('InstanceDefaultDataPath') AS NVARCHAR(400))"
        ).scalar()
        conn.exec_driver_sql(f"ALTER DATABASE {name} ADD FILEGROUP {name}_mod CONTAINS MEMORY_OPTIMIZED_DATA")
        conn.exec_driver_sql(
            f"ALTER DATABASE {name} ADD FILE (NAME = N'{name}_mod', FILENAME = N'{directory}{name}_mod')"
            f" TO FILEGROUP {name}_mod"
        )
    engine = sa.create_engine(sa.make_url(business.url).set(database=name))
    try:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.exec_driver_sql(
                "CREATE TABLE dbo.counters_m (name NVARCHAR(32) COLLATE Latin1_General_100_BIN2 NOT NULL"
                " PRIMARY KEY NONCLUSTERED, n INT NOT NULL)"
                " WITH (MEMORY_OPTIMIZED = ON, DURABILITY = SCHEMA_AND_DATA)"
            )
            conn.exec_driver_sql("CREATE VIEW dbo.counters AS SELECT name, n FROM dbo.counters_m WITH (SERIALIZABLE)")
            conn.exec_driver_sql("INSERT INTO dbo.counters_m VALUES (N'a', 1)")
        yield engine
    finally:
        engine.dispose()
        with business.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.exec_driver_sql(f"ALTER DATABASE {name} SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
            conn.exec_driver_sql(f"DROP DATABASE {name}")


def test_a_conflict_in_a_tool_s_own_transaction_goes_to_dory_without_savepoints(
    business: Business, occ: sa.Engine, events: Events
) -> None:
    """Four runs each add one to the same row of a memory-optimized table.
    There an update of a row that another transaction is writing fails at
    once, and without savepoints the tool's own transaction is the step's:
    the tool's code rolls it back on its way out. That rollback follows the
    database's conflict and is not refused: Dory tries again, as on any
    database, and no increment is lost."""
    sessions = sessionmaker(occ)

    @function_tool
    @db_step
    def read() -> int:
        """The counter."""
        with sessions.begin() as session:
            return int(session.execute(text("SELECT n FROM dbo.counters WHERE name = 'a'")).scalar_one())

    @function_tool
    @db_step
    def write(n: int) -> str:
        """Set the counter."""
        with sessions.begin() as session:
            session.execute(text("UPDATE dbo.counters SET n = :n WHERE name = 'a'"), {"n": n})
            time.sleep(0.05)  # keep the row written a little, so that the runs overlap
        return "ok"

    def script(request: dory.ChatRequest) -> Any:
        results = tool_results(request)
        if not results:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("read", {}),))
        if len(results) == 1:
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("write", {"n": int(results[0]) + 1}),))
        return str(int(results[0]) + 1)

    workers = 4
    barrier = threading.Barrier(workers)
    results: list[Any] = []
    # Dory counts on such tables (Change Tracking does not see them): its
    # limits are set out of the test's way.
    runner = DoryRunner(
        occ,
        tenant_id=f"tenant-{uuid.uuid4().hex[:8]}",
        max_validations=1000,
        max_step_deviations=1000,
        max_step_executions=1000,
    )

    def run(who: int) -> None:
        agent = Agent(name="add", instructions="Add one.", model=model_on(server), tools=[read, write])
        barrier.wait()
        try:
            results.append(runner.run_sync(agent, f"add one for {who}").final_output)
        except BaseException as exc:
            results.append(exc)

    try:
        with dory.FakeLLMServer(script, latency_seconds=(0.0, 0.01)) as server:
            threads = [threading.Thread(target=run, args=(who,)) for who in range(workers)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(120)
    finally:
        runner.close()
    assert all(isinstance(result, str) for result in results), results
    assert sorted(int(result) for result in results) == [2, 3, 4, 5]
    with occ.connect() as conn:
        assert conn.exec_driver_sql("SELECT n FROM dbo.counters WHERE name = 'a'").scalar_one() == 1 + workers
    assert len([line for line in events.lines if " committed SUCCESS" in line]) == workers
    assert any("40001" in line for line in events.lines), "no run met a conflict"

