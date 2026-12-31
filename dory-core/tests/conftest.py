"""Tests of the Dory core without an agent framework:

    test_protocol.py    Algorithm 1: what decides whether V commits, repair,
                        K, errors, parallel calls, early validation
    test_step.py        a durable framework's step, and going on after a crash
    test_once.py        a workflow ID that commits at most once, and cancel
    test_private.py     which Data calls a private execution replays
    test_row_locks.py   on PostgreSQL, the rows a Data call locks, locked first
    test_savepoints.py  on PostgreSQL, savepoints and checks in few messages
    test_unchanged_run.py
                        a V without the function when nothing changed
    test_waits.py       the waits after conflicts, the places for an open V,
                        the deadline
    test_lost_connection.py
                        V's connection goes, before its COMMIT or at it
    test_savepoint_ssi.py
                        on PostgreSQL, what a failed call read still counts
    test_fake_llm.py    the chat completions server of tests and examples
    test_variables.py   values kept inside a transaction
    test_interface.py   the three operations, and the application's own sessions
                        in a Data call
    test_codec.py       the form in which requests and results are kept
    test_mssql.py       what only SQL Server shows (dory/_mssql.py)

They run on PostgreSQL with DORY_TEST_DATABASE_URL, the SQLAlchemy URL of a
disposable database, and on SQL Server with DORY_TEST_MSSQL_URL, for example

    mssql+pyodbc://user:password@host:port/database?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=yes

Without a URL that backend's tests are skipped. SQLite needs no setup; its
runs do not count as tests of the core. Each test works in a schema of its
own. Some SQL Server tests create and drop a database (one with a
memory-optimized filegroup), so the login needs the rights for that.
"""

from __future__ import annotations

import logging
import os
import uuid
from collections.abc import Callable, Iterator
from typing import Any, Optional

import pytest
import sqlalchemy as sa

from dory import Dory
from support import Db, Events

PG_URL = os.environ.get("DORY_TEST_DATABASE_URL")
MSSQL_URL = os.environ.get("DORY_TEST_MSSQL_URL")


@pytest.fixture(scope="session")
def mssql_url() -> str:
    if not MSSQL_URL:
        pytest.skip("DORY_TEST_MSSQL_URL is not set")
    return MSSQL_URL


@pytest.fixture(scope="session")
def engine(mssql_url: str) -> Iterator[sa.Engine]:
    """An engine of the test's own."""
    e = sa.create_engine(mssql_url)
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
    """A table with the rows a = 1 and b = 5."""
    table = f"{schema}.counters"
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {table} (name NVARCHAR(32) NOT NULL PRIMARY KEY, n INT NOT NULL)")
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES ('a', 1), ('b', 5)")
    return table


Dories = Callable[..., Dory]


@pytest.fixture
def dories(mssql_url: str) -> Iterator[Dories]:
    """Dory on the SQL Server test database, with the settings the test gives."""
    made: list[Dory] = []

    def make(url: str = mssql_url, **settings: Any) -> Dory:
        made.append(Dory(url, **settings))
        return made[-1]

    try:
        yield make
    finally:
        for d in made:
            d.close()


@pytest.fixture(params=["postgresql", "mssql", "sqlite"])
def db(request: pytest.FixtureRequest, tmp_path: Any) -> Iterator[Db]:
    backend = request.param
    schema: Optional[str] = None
    text = "VARCHAR(32)"
    if backend == "postgresql":
        if not PG_URL:
            pytest.skip("DORY_TEST_DATABASE_URL is not set")
        url, engine = PG_URL, sa.create_engine(PG_URL)
        schema = f"dory_core_{uuid.uuid4().hex[:10]}"
        with engine.begin() as conn:
            conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    elif backend == "mssql":
        url = request.getfixturevalue("mssql_url")
        engine = request.getfixturevalue("engine")
        schema = request.getfixturevalue("schema")
        text = "NVARCHAR(32)"
    else:
        url = f"sqlite:///{tmp_path}/business.db"
        engine = sa.create_engine(url)
    d = Db(backend, url, engine, schema)
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {d.t('counter')} (name {text} NOT NULL PRIMARY KEY, n INT NOT NULL)")
        conn.exec_driver_sql(f"CREATE TABLE {d.t('orders')} (id INT NOT NULL PRIMARY KEY, note {text})")
        conn.exec_driver_sql(f"INSERT INTO {d.t('counter')} (name, n) VALUES ('order', 41)")
    try:
        yield d
    finally:
        for made in d.made:
            made.close()
        if backend == "postgresql":
            with engine.begin() as conn:
                conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
            engine.dispose()
        elif backend == "sqlite":
            engine.dispose()
        # SQL Server: the schema fixture drops the schema and its tables


@pytest.fixture
def events(caplog: pytest.LogCaptureFixture) -> Events:
    caplog.set_level(logging.DEBUG, logger="dory")
    return Events(caplog)
