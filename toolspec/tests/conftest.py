"""Fixtures for the tests that run tools through Dory (test_pushdown.py).

They need a disposable PostgreSQL database: set DORY_TEST_DATABASE_URL to
its SQLAlchemy URL (postgresql+psycopg://user:password@host:port/database);
without it they are skipped. Each test gets a schema of its own for its
business tables, dropped afterwards. The tests import dory-core's dory, so
run them with it on the path:

    PYTHONPATH=$PWD:../dory-core python -m pytest -q tests
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
import sqlalchemy as sa

from dory import Dory

DATABASE_URL = os.environ.get("DORY_TEST_DATABASE_URL")


@dataclass
class Business:
    url: str
    engine: sa.Engine
    prefix: str  # the schema of the test's business tables, with its dot


@pytest.fixture
def business() -> Iterator[Business]:
    if not DATABASE_URL:
        pytest.skip("DORY_TEST_DATABASE_URL is not set")
    engine = sa.create_engine(DATABASE_URL)
    schema = f"toolspec_test_{uuid.uuid4().hex[:12]}"
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    try:
        yield Business(DATABASE_URL, engine, f"{schema}.")
    finally:
        with engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        engine.dispose()


@pytest.fixture
def dory(business: Business) -> Iterator[Dory]:
    """Dory on the business database."""

    dory = Dory(business.engine)
    try:
        yield dory
    finally:
        dory.close()
