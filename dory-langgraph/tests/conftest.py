"""Tests of Dory in LangGraph.

They run on SQLite without any setup. For PostgreSQL set
DORY_TEST_DATABASE_URL to the SQLAlchemy URL of a disposable PostgreSQL 16
database (postgresql+psycopg://user:password@host:port/database); without it
those cases are skipped. Each test works in a schema and tenant of its own.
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

from dory import DoryRuntime

DATABASE_URL = os.environ.get("DORY_TEST_DATABASE_URL")


@dataclass
class Business:
    """The business database of one test run."""

    backend: str
    url: str
    engine: sa.Engine
    prefix: str  # schema prefix of the business tables
    scoped_url: str  # url, with the test's schema first on PostgreSQL's search_path


@pytest.fixture(params=["sqlite", "postgresql"])
def business(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Business]:
    """SQLite, where the workflow status is in memory, and PostgreSQL."""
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


@pytest.fixture
def runtime(business: Business) -> Iterator[DoryRuntime]:
    rt = DoryRuntime({"database_url": business.url, "tenant_id": f"tenant-{uuid.uuid4().hex[:8]}"})
    rt.migrate()
    try:
        yield rt
    finally:
        rt.destroy()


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
