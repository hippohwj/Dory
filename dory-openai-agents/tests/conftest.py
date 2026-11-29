"""Tests of Dory in the OpenAI Agents SDK.

The applications in them are written for the SDK alone: agents, tools of
@function_tool and the SDK's results, with SQLAlchemy's own sessions in the
tools' database code. The tools that use the database are marked @db_step,
and a run that Dory runs is made with a DoryRunner (from the dory_runner
fixture) in place of the SDK's Runner; the tests make no Dory runtime.

Each test runs on PostgreSQL, on SQL Server and on SQLite. For PostgreSQL
set DORY_TEST_DATABASE_URL to the SQLAlchemy URL of a disposable PostgreSQL
16 database (postgresql+psycopg://user:password@host:port/database), for SQL
Server DORY_TEST_MSSQL_URL to that of a disposable SQL Server database
(mssql+pyodbc://..., see dory-core/tests/conftest.py); without a URL those
cases are skipped. SQLite needs no setup; there the workflow status is in
memory. Each test works in a schema and tenant of its own. On SQL Server the
tests turn Change Tracking on in the database and leave it on.
"""

from __future__ import annotations

import logging
import os
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

DATABASE_URL = os.environ.get("DORY_TEST_DATABASE_URL")
MSSQL_URL = os.environ.get("DORY_TEST_MSSQL_URL")


@dataclass
class Business:
    """The business database of one test run."""

    backend: str
    url: str
    engine: sa.Engine
    prefix: str  # schema prefix of the business tables
    scoped_url: str  # url, with the test's schema first on PostgreSQL's search_path

    def create(self, name: str, columns: str) -> str:
        """Create a business table and return its name with the schema.
        {key} in columns is the type of a text key: on SQL Server NVARCHAR,
        as pyodbc sends a str, and the table is tracked, so that Dory sees
        what others commit to it (it needs a primary key for that)."""
        table = f"{self.prefix}{name}"
        key = "NVARCHAR(64) NOT NULL" if self.backend == "mssql" else "text"
        with self.engine.begin() as conn:
            conn.exec_driver_sql(f"CREATE TABLE {table} ({columns.format(key=key)})")
            if self.backend == "mssql":
                conn.exec_driver_sql(f"ALTER TABLE {table} ENABLE CHANGE_TRACKING")
        return table


@pytest.fixture(params=["postgresql", "mssql", "sqlite"])
def business(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Business]:
    """PostgreSQL, SQL Server, and SQLite, where the workflow status is in memory."""
    if request.param == "mssql":
        yield from _mssql()
        return
    if request.param == "sqlite":
        url = f"sqlite:///{tmp_path / 'business.sqlite'}"
        engine = sa.create_engine(url)
        try:
            yield Business("sqlite", url, engine, "", url)
        finally:
            engine.dispose()
        return
    if not DATABASE_URL:
        pytest.skip("DORY_TEST_DATABASE_URL is not set")
    engine = sa.create_engine(DATABASE_URL)
    schema = f"dory_test_{uuid.uuid4().hex[:12]}"
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    scoped = sa.make_url(DATABASE_URL).update_query_dict({"options": f"-csearch_path={schema}"})
    try:
        yield Business(
            "postgresql", DATABASE_URL, engine, f"{schema}.", scoped.render_as_string(hide_password=False)
        )
    finally:
        with engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        engine.dispose()


def _mssql() -> Iterator[Business]:
    if not MSSQL_URL:
        pytest.skip("DORY_TEST_MSSQL_URL is not set")
    engine = sa.create_engine(MSSQL_URL)
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        tracked = conn.exec_driver_sql(
            "SELECT COUNT(*) FROM sys.change_tracking_databases WHERE database_id = DB_ID()"
        ).scalar()
        if not tracked:
            conn.exec_driver_sql(
                "ALTER DATABASE CURRENT SET CHANGE_TRACKING = ON"
                " (CHANGE_RETENTION = 2 DAYS, AUTO_CLEANUP = ON)"
            )
    schema = f"dory_test_{uuid.uuid4().hex[:12]}"
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    try:
        yield Business("mssql", MSSQL_URL, engine, f"{schema}.", MSSQL_URL)
    finally:
        with engine.begin() as conn:
            tables = conn.exec_driver_sql(
                "SELECT t.name FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id"
                f" WHERE s.name = '{schema}'"
            ).scalars()
            for table in list(tables):
                conn.exec_driver_sql(f"DROP TABLE {schema}.{table}")
            conn.exec_driver_sql(f"DROP SCHEMA {schema}")
        engine.dispose()


Runners = Callable[..., "DoryRunner"]


@pytest.fixture
def dory_runner(business: Business) -> Iterator[Runners]:
    """Makes the runner of the runs that Dory runs: a DoryRunner for the
    test's database with what the test adds (business errors, Dory's
    settings), under a tenant of the test's own. The same settings give the
    same runner."""
    tenant = f"tenant-{uuid.uuid4().hex[:8]}"
    made: dict[str, DoryRunner] = {}

    def make(**settings: Any) -> DoryRunner:
        key = repr(sorted(settings.items()))
        if key not in made:
            made[key] = DoryRunner(business.engine, **{"tenant_id": tenant, **settings})
        return made[key]

    try:
        yield make
    finally:
        for runner in made.values():
            runner.close()  # the connections Dory kept


# --- Dory's DEBUG events --------------------------------------------------------


class Events(logging.Handler):
    """The DEBUG events Dory logged ("Dory <workflow ID> <event>")."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())

    def of(self, workflow_id: str) -> list[str]:
        """The events of one workflow, without the prefix."""
        prefix = f"Dory {workflow_id} "
        return [x[len(prefix) :] for x in self.lines if x.startswith(prefix)]

    def workflows(self) -> list[str]:
        """The workflow IDs that were taken by an execution, in order."""
        return [x.split(" ")[1] for x in self.lines if " taken by execution " in x]


def in_order(events: list[str], expected: list[str]) -> bool:
    """Whether events has events that start with each expected text, in order."""
    found = iter(events)
    return all(any(e.startswith(x) for e in found) for x in expected)


@pytest.fixture
def events() -> Iterator[Events]:
    logger = logging.getLogger("dory")
    handler, level = Events(), logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    try:
        yield handler
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)


# --- the model ---------------------------------------------------------------------

import agents  # noqa: E402
from agents import OpenAIChatCompletionsModel  # noqa: E402
from openai import AsyncOpenAI  # noqa: E402

import dory  # noqa: E402

agents.set_tracing_disabled(True)  # no trace export from the tests


@dataclass
class FakeModel:
    """A fake model server and the SDK model that calls it."""

    server: dory.FakeLLMServer
    model: OpenAIChatCompletionsModel

    def named(self, name: str) -> OpenAIChatCompletionsModel:
        """The same server under another model name: steps are named after the model."""
        return OpenAIChatCompletionsModel(model=name, openai_client=self.model._client)


@pytest.fixture
def fake_model() -> Iterator[Callable[..., FakeModel]]:
    """Makes a model whose answers come from respond(request), over HTTP."""
    servers: list[dory.FakeLLMServer] = []

    def make(respond: Callable[[dory.ChatRequest], Any], name: str = "m1") -> FakeModel:
        server = dory.FakeLLMServer(respond, latency_seconds=(0.0, 0.01)).start()
        servers.append(server)
        client = AsyncOpenAI(base_url=server.base_url, api_key="fake", max_retries=0)
        return FakeModel(server, OpenAIChatCompletionsModel(model=name, openai_client=client))

    try:
        yield make
    finally:
        for server in servers:
            server.stop()


def tool_results(request: dory.ChatRequest) -> list[str]:
    """The tool results the model has been sent so far, in order."""
    return [str(m.get("content")) for m in request.messages if m.get("role") == "tool"]


# --- an application --------------------------------------------------------------------

import threading  # noqa: E402

from agents import Agent, function_tool  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from dory_openai_agents import DoryRunner, db_step  # noqa: E402


@dataclass
class Counters:
    """A counters table and an application's tools on it, as the SDK's
    function tools: read and write use the database, each in a transaction
    of its own, and are marked @db_step; double only computes (the model
    asks for it in some tests only)."""

    business: Business
    sessions: Any
    table: str
    read: Any
    double: Any
    write: Any
    doubled: list[int]  # the threads double ran on

    def agent(self, model: Any, name: str = "counter") -> Agent[Any]:
        return Agent(
            name=name, instructions="Double the counter.", model=model, tools=[self.read, self.double, self.write]
        )

    def value(self, key: str) -> int:
        with self.business.engine.connect() as conn:
            return int(conn.exec_driver_sql(f"SELECT n FROM {self.table} WHERE name = '{key}'").scalar_one())


def counters(business: Business) -> Counters:
    table = business.create("counters", "name {key} PRIMARY KEY, n INT NOT NULL")
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES ('a', 1), ('b', 5)")
    sessions = sessionmaker(business.engine)
    doubled: list[int] = []

    @function_tool
    @db_step
    def read(key: str) -> int:
        """The counter's value."""
        with sessions.begin() as session:
            return int(session.execute(text(f"SELECT n FROM {table} WHERE name = :k"), {"k": key}).scalar_one())

    @function_tool
    def double(value: int) -> int:
        """Twice the value."""
        doubled.append(threading.get_ident())
        return value * 2

    @function_tool
    @db_step
    def write(key: str, value: int) -> str:
        """Set the counter."""
        with sessions() as session, session.begin():
            session.execute(text(f"UPDATE {table} SET n = :v WHERE name = :k"), {"v": value, "k": key})
        return "ok"

    return Counters(business, sessions, table, read, double, write, doubled)


def counter_script(request: dory.ChatRequest, skip: int = 0) -> Any:
    """The model of the counter agent: read the counter, write twice its
    value, then answer. skip leaves out the first tool results (a
    handoff's)."""
    key = request.last("user")
    results = tool_results(request)[skip:]
    if len(results) == 0:
        return dory.ChatReply(tool_calls=(dory.ToolCallReply("read", {"key": key}),))
    twice = int(results[0]) * 2
    if len(results) == 1:
        return dory.ChatReply(tool_calls=(dory.ToolCallReply("write", {"key": key, "value": twice}),))
    return f"{key} is now {twice}"


def doubling_script(request: dory.ChatRequest) -> Any:
    """The counter agent's model when it also asks for the tool that
    computes: read, then double and write in one turn, then answer."""
    key = request.last("user")
    results = tool_results(request)
    if len(results) == 0:
        return dory.ChatReply(tool_calls=(dory.ToolCallReply("read", {"key": key}),))
    twice = int(results[0]) * 2
    if len(results) == 1:
        calls = (
            dory.ToolCallReply("double", {"value": int(results[0])}),
            dory.ToolCallReply("write", {"key": key, "value": twice}),
        )
        return dory.ChatReply(tool_calls=calls)
    return f"{key} is now {twice}"
