"""Tests of the Dory core without a host: what validate and repair do with
each request (test_requests.py), handles with the export hook
(test_handles.py), and validates that wait for a turn
(test_validate_turns.py), on SQL Server and, with DORY_TEST_DATABASE_URL
set, on PostgreSQL; and the SQL Server binding (dory/_mssql.py,
test_mssql.py).

Set DORY_TEST_MSSQL_URL to the SQLAlchemy URL of a disposable SQL Server
database, for example

    mssql+pyodbc://user:password@host:port/database?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=yes

Without it every SQL Server test is skipped. The tests turn Change Tracking
on in that database and leave it on, and some create and drop a database of
their own (one with a memory-optimized filegroup), so the login needs the
rights for that. Each test works in a schema and a tenant of its own.

The core is also tested through its hosts (dory-dbos,
dory-langgraph, dory-openai-agents).
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Iterator

import pytest
import sqlalchemy as sa

from dory import DoryRuntime

MSSQL_URL = os.environ.get("DORY_TEST_MSSQL_URL")


@pytest.fixture(scope="session")
def mssql_url() -> str:
    if not MSSQL_URL:
        pytest.skip("DORY_TEST_MSSQL_URL is not set")
    return MSSQL_URL


@pytest.fixture(scope="session")
def engine(mssql_url: str) -> Iterator[sa.Engine]:
    """An engine of the test's own, with Change Tracking on in the database."""
    e = sa.create_engine(mssql_url)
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


def drop_schema(engine: sa.Engine, name: str) -> None:
    """SQL Server drops only an empty schema."""
    with engine.begin() as conn:
        tables = conn.execute(
            sa.text("SELECT name FROM sys.tables WHERE schema_id = SCHEMA_ID(:schema)"), {"schema": name}
        ).scalars().all()
        for table in tables:
            conn.exec_driver_sql(f"DROP TABLE {name}.{table}")
        conn.exec_driver_sql(f"DROP SCHEMA {name}")


@pytest.fixture
def schema(engine: sa.Engine) -> Iterator[str]:
    """A fresh schema for the test's business tables."""
    name = f"dory_test_{uuid.uuid4().hex[:12]}"
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {name}")
    try:
        yield name
    finally:
        drop_schema(engine, name)


@pytest.fixture
def counters(engine: sa.Engine, schema: str) -> str:
    """A tracked table with the rows a = 1 and b = 5."""
    table = f"{schema}.counters"
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {table} (name NVARCHAR(32) NOT NULL PRIMARY KEY, n INT NOT NULL)")
        conn.exec_driver_sql(f"ALTER TABLE {table} ENABLE CHANGE_TRACKING")
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES ('a', 1), ('b', 5)")
    return table


Runtimes = Callable[..., DoryRuntime]


@pytest.fixture
def runtimes(mssql_url: str, engine: sa.Engine) -> Iterator[Runtimes]:
    """Dory runtimes on the test database (Change Tracking is on there: the
    engine fixture), each with a tenant of its own unless the test names
    one, and with the settings the test gives."""
    made: list[DoryRuntime] = []

    def make(url: str = mssql_url, **settings: object) -> DoryRuntime:
        settings.setdefault("tenant_id", f"tenant-{uuid.uuid4().hex[:8]}")
        rt = DoryRuntime({"database_url": url, **settings})  # type: ignore[typeddict-item]
        rt.migrate()
        made.append(rt)
        return rt

    try:
        yield make
    finally:
        for rt in made:
            rt.destroy()


@pytest.fixture
def runtime(runtimes: Runtimes) -> DoryRuntime:
    return runtimes()
