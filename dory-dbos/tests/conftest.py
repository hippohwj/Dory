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

import pytest
import sqlalchemy as sa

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
