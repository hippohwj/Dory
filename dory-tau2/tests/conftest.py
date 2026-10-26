"""Shared fixtures: the airline database on SQLite, and on PostgreSQL when
DORY_TEST_DATABASE_URL names a disposable database (those tests skip
otherwise). Each PostgreSQL test gets schemas and a tenant of its own."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator

import pytest
import sqlalchemy as sa
from tau2.domains.airline.data_model import FlightDB
from tau2.domains.airline.utils import AIRLINE_DB_PATH

from dory_tau2 import airline

PG_URL = os.environ.get("DORY_TEST_DATABASE_URL")


@pytest.fixture(scope="session")
def airline_db() -> FlightDB:
    return FlightDB.load(AIRLINE_DB_PATH)


@pytest.fixture
def sqlite_airline(airline_db: FlightDB) -> Iterator[tuple[sa.Engine, airline.AirlineTables]]:
    """A new in-memory SQLite database with the airline tables."""
    engine = sa.create_engine("sqlite://")
    t = airline.tables()
    with engine.begin() as conn:
        airline.materialize(conn, t, airline_db)
    yield engine, t
    engine.dispose()


@pytest.fixture
def pg_url() -> str:
    if not PG_URL:
        pytest.skip("DORY_TEST_DATABASE_URL is not set")
    return PG_URL


@pytest.fixture
def pg_schema(pg_url: str) -> Iterator[str]:
    """A schema name of the test's own, dropped afterwards with every
    schema that starts with it."""
    name = f"t_{uuid.uuid4().hex[:10]}"
    yield name
    engine = sa.create_engine(pg_url)
    with engine.begin() as conn:
        for (schema,) in conn.execute(
            sa.text("SELECT nspname FROM pg_namespace WHERE nspname LIKE :p"), {"p": f"{name}%"}
        ):
            conn.execute(sa.text(f'DROP SCHEMA "{schema}" CASCADE'))
    engine.dispose()
