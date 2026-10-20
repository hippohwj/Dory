"""Tests of Dory in DBOS.

They need a disposable PostgreSQL 16 database. Set DORY_TEST_DATABASE_URL to
its SQLAlchemy URL (postgresql+psycopg://user:password@host:port/database);
without it the tests that need PostgreSQL are skipped. Each test works in a
schema of its own, dropped afterwards.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
import sqlalchemy as sa

from dbos import DBOS

DATABASE_URL = os.environ.get("DORY_TEST_DATABASE_URL")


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
            "system_database_url": f"sqlite:///{tmp_path / 'system.sqlite'}",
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
