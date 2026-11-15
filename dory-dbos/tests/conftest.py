"""Tests of Dory in DBOS.

They need a disposable PostgreSQL 16 database. Set DORY_TEST_DATABASE_URL to
its SQLAlchemy URL (postgresql+psycopg://user:password@host:port/database);
without it the tests that need PostgreSQL are skipped. Each test works in a
schema of its own, dropped afterwards.

The DBOS system database is a SQLite file per test. To run the same tests
with the system database on another server, set
DORY_TEST_SYSTEM_DATABASE_URL to its SQLAlchemy URL (a SQL Server URL, for
dbos/_sys_db_mssql.py): each test then gets a system schema of its own in
that database, which DBOS creates if it is missing and the test session
drops at its end.
"""

from __future__ import annotations

import logging
import os
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
import sqlalchemy as sa

from dbos import DBOS

DATABASE_URL = os.environ.get("DORY_TEST_DATABASE_URL")
SYSTEM_DATABASE_URL = os.environ.get("DORY_TEST_SYSTEM_DATABASE_URL")


def system_database(tmp_path: Path) -> dict[str, str]:
    """The DBOSConfig entries for a test's system database."""
    if SYSTEM_DATABASE_URL:
        return {
            "system_database_url": SYSTEM_DATABASE_URL,
            "dbos_system_schema": f"dbos_{uuid.uuid4().hex[:12]}",
        }
    return {"system_database_url": f"sqlite:///{tmp_path / 'system.sqlite'}"}


@pytest.fixture(scope="session", autouse=True)
def _drop_the_system_database() -> Iterator[None]:
    yield
    if SYSTEM_DATABASE_URL:
        from dbos._sys_db import SystemDatabase

        SystemDatabase.reset_system_database(SYSTEM_DATABASE_URL)


@pytest.fixture
def database_url() -> str:
    if not DATABASE_URL:
        pytest.skip("DORY_TEST_DATABASE_URL is not set")
    return DATABASE_URL


@pytest.fixture
def engine(database_url: str) -> Iterator[sa.Engine]:
    e = sa.create_engine(database_url)
    try:
        yield e
    finally:
        e.dispose()


@pytest.fixture
def schema(engine: sa.Engine) -> Iterator[str]:
    """A fresh schema for the test's business tables."""
    name = f"dory_test_{uuid.uuid4().hex[:12]}"
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {name}")
    try:
        yield name
    finally:
        with engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {name} CASCADE")


# --- a Dory application: DBOS with a business database ------------------------


@dataclass
class Business:
    """The business database of one test run."""

    backend: str
    url: str
    engine: sa.Engine
    prefix: str  # schema prefix of the business tables


def _business(request: pytest.FixtureRequest, tmp_path: Path, backend: str) -> Iterator[Business]:
    if backend == "sqlite":
        url = f"sqlite:///{tmp_path / 'business.sqlite'}"
        engine = sa.create_engine(url)
        try:
            yield Business("sqlite", url, engine, "")
        finally:
            engine.dispose()
    else:
        url = request.getfixturevalue("database_url")  # skips without DORY_TEST_DATABASE_URL
        schema = request.getfixturevalue("schema")
        yield Business("postgresql", url, request.getfixturevalue("engine"), f"{schema}.")


@pytest.fixture(params=["sqlite", "postgresql"])
def business(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Business]:
    """SQLite, where the workflow status is in memory, and PostgreSQL."""
    yield from _business(request, tmp_path, request.param)


@pytest.fixture
def pg_business(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Business]:
    """PostgreSQL only."""
    yield from _business(request, tmp_path, "postgresql")


@pytest.fixture
def tenant() -> str:
    return f"tenant-{uuid.uuid4().hex[:8]}"


def start_dbos(business: Business, tenant: str, tmp_path: Path, **dory: object) -> None:
    """Configure DBOS with Dory on the business database. The test launches
    DBOS once its datasource and functions exist."""
    DBOS.destroy(destroy_registry=True)
    DBOS(
        config={
            "name": "dory-test",
            **system_database(tmp_path),  # type: ignore[typeddict-item]
            "log_level": os.environ.get("DORY_LOG_LEVEL", "INFO"),  # DEBUG shows what each attempt does
            "dory": {"database_url": business.url, "tenant_id": tenant, **dory},  # type: ignore[typeddict-item]
        }
    )


@pytest.fixture
def dbos(business: Business, tenant: str, tmp_path: Path) -> Iterator[None]:
    start_dbos(business, tenant, tmp_path)
    try:
        yield
    finally:
        DBOS.destroy(destroy_registry=True)


@pytest.fixture
def pg_dbos(pg_business: Business, tenant: str, tmp_path: Path) -> Iterator[None]:
    start_dbos(pg_business, tenant, tmp_path)
    try:
        yield
    finally:
        DBOS.destroy(destroy_registry=True)


# --- Dory's DEBUG events --------------------------------------------------------


class Events(logging.Handler):
    """The DEBUG events Dory logged ("Dory <workflow ID> <event>")."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())

    def of(self, workflow_id: str, strip: str = "") -> list[str]:
        """The events of one workflow, without the prefix and without
        `strip` (such as the qualified name of the test's functions)."""
        prefix = f"Dory {workflow_id} "
        return [x[len(prefix) :].replace(strip, "") for x in self.lines if x.startswith(prefix)]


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
