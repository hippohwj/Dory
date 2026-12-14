"""Which earlier db steps a db step depends on, through DoryRuntime.run
without a host: a db step's parents include the run's latest earlier db step
that changed rows or bound handles (its effect, StepResult.effect), and a
transaction outside V re-executes only the earlier db steps with an effect.
A db step that read and left nothing is a parent only of the steps its
results reach, and is not executed again before later db steps.

The tables are items (x = 1, y = 5) and log (ids). The step functions count
their executions, so a test can tell how often Dory ran each: once in prepare
and once in each V, plus once more before each later db step outside V if it
has an effect, plus once in each repair that runs it again.

Each test runs on PostgreSQL (DORY_TEST_DATABASE_URL) and on SQL Server
(DORY_TEST_MSSQL_URL, see conftest.py), each skipped without its URL, and on
SQLite, which needs no setup and does not count as a test of the feature.
"""

from __future__ import annotations

import logging
import os
import uuid
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from dory import DoryRuntime
from dory import _runtime as dory
from dory._types import RetryPolicy

PG_URL = os.environ.get("DORY_TEST_DATABASE_URL")


@dataclass
class Db:
    backend: str
    url: str
    engine: sa.Engine
    schema: Optional[str]
    runs: Counter[str] = field(default_factory=Counter)  # executions of each step function
    runtimes: list[DoryRuntime] = field(default_factory=list)

    def t(self, name: str) -> str:
        return f"{self.schema}.{name}" if self.schema else name

    def runtime(self) -> DoryRuntime:
        rt = DoryRuntime({"database_url": self.url, "tenant_id": f"tenant-{uuid.uuid4().hex[:8]}"})  # type: ignore[typeddict-item]
        rt.migrate()
        self.runtimes.append(rt)
        return rt

    def execute(self, statement: str) -> None:
        """Another transaction, committed."""
        with self.engine.begin() as conn:
            conn.execute(sa.text(statement))

    def log(self) -> list[int]:
        with self.engine.connect() as conn:
            return [int(r[0]) for r in conn.execute(sa.text(f"SELECT id FROM {self.t('log')} ORDER BY id"))]

    # The db steps: (session, args, kwargs) -> result, each counting its runs.

    def step(self, name: str, fn: Callable[..., Any], *args: Any) -> Any:
        def invoke(session: Session, a: tuple[Any, ...], kw: dict[str, Any]) -> Any:
            self.runs[name] += 1
            return fn(session, *a)

        return dory.run_db_step(name, invoke, args, {}, self.url)

    def read(self, session: Session, name: str) -> int:
        return int(session.execute(sa.text(f"SELECT n FROM {self.t('items')} WHERE name = :name"), {"name": name}).scalar_one())

    def bump(self, session: Session, name: str) -> int:
        session.execute(sa.text(f"UPDATE {self.t('items')} SET n = n + 1 WHERE name = :name"), {"name": name})
        return self.read(session, name)

    def add_log(self, session: Session, id_: int) -> int:
        session.execute(sa.text(f"INSERT INTO {self.t('log')} (id) VALUES (:id)"), {"id": id_})
        return id_

    def count_log(self, session: Session) -> int:
        return int(session.execute(sa.text(f"SELECT COUNT(*) FROM {self.t('log')}")).scalar_one())


@pytest.fixture(params=["postgresql", "mssql", "sqlite"])
def db(request: pytest.FixtureRequest, tmp_path: Any) -> Iterator[Db]:
    backend = request.param
    schema: Optional[str] = None
    if backend == "postgresql":
        if not PG_URL:
            pytest.skip("DORY_TEST_DATABASE_URL is not set")
        url, engine = PG_URL, sa.create_engine(PG_URL)
        schema = f"dory_effects_{uuid.uuid4().hex[:10]}"
        with engine.begin() as conn:
            conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
        text = "VARCHAR(32)"
    elif backend == "mssql":
        url = request.getfixturevalue("mssql_url")
        engine = request.getfixturevalue("engine")  # Change Tracking on in the database
        schema = request.getfixturevalue("schema")
        text = "NVARCHAR(32)"
    else:
        url = f"sqlite:///{tmp_path}/business.db"
        engine = sa.create_engine(url)
        text = "VARCHAR(32)"
    d = Db(backend, url, engine, schema)
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {d.t('items')} (name {text} NOT NULL PRIMARY KEY, n INT NOT NULL)")
        conn.exec_driver_sql(f"CREATE TABLE {d.t('log')} (id INT NOT NULL PRIMARY KEY)")
        if backend == "mssql":  # progress on SQL Server reads Change Tracking
            for table in ("items", "log"):
                conn.exec_driver_sql(f"ALTER TABLE {d.t(table)} ENABLE CHANGE_TRACKING")
        conn.exec_driver_sql(f"INSERT INTO {d.t('items')} (name, n) VALUES ('x', 1), ('y', 5)")
    try:
        yield d
    finally:
        for rt in d.runtimes:
            rt.destroy()
        if backend == "postgresql":
            with engine.begin() as conn:
                conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
            engine.dispose()
        elif backend == "sqlite":
            engine.dispose()


def run(rt: DoryRuntime, fn: Callable[[], Any]) -> Any:
    return rt.run(f"wf-{uuid.uuid4().hex[:10]}", uuid.uuid4().hex, "wf", fn, (), {}, None)  # type: ignore[arg-type]


def compute(name: str, fn: Callable[..., Any], *args: Any) -> Any:
    return dory.run_compute_step(name, {}, fn, args, {}, RetryPolicy())


@pytest.fixture
def events(caplog: pytest.LogCaptureFixture) -> Callable[[], list[str]]:
    """Dory's DEBUG events, without the workflow ID and the attempt: "REPAIR claim 1:read"."""
    caplog.set_level(logging.DEBUG, logger="dory")

    def lines() -> list[str]:
        return [" ".join(r.getMessage().split(" ")[3:]) for r in caplog.records if r.getMessage().startswith("Dory ")]

    return lines


def test_reads_are_not_executed_again_before_later_db_steps(db: Db) -> None:
    """Two reads, a write, a read: outside V only the write is executed again,
    before the last read, which sees its row."""

    def wf() -> Any:
        x = db.step("read_x", db.read, "x")
        y = db.step("read_y", db.read, "y")
        w = db.step("add_log", db.add_log, 7)
        c = db.step("count_log", db.count_log)
        return [x, y, w, c]

    assert run(db.runtime(), wf) == [1, 5, 7, 1]
    assert db.runs == {"read_x": 2, "read_y": 2, "add_log": 3, "count_log": 2}
    assert db.log() == [7]


def test_reads_in_savepoints_of_their_own_change_nothing(db: Db) -> None:
    """Steps whose functions read in a savepoint of their own, as an
    application session that joins the step does (released, or rolled
    back), leave nothing: no later db step executes them again."""

    def read_in_savepoint(session: Session, name: str, rollback: bool) -> int:
        savepoint = session.begin_nested()
        n = db.read(session, name)
        savepoint.rollback() if rollback else savepoint.commit()
        return n

    def wf() -> Any:
        x = db.step("read_x", read_in_savepoint, "x", False)
        y = db.step("read_y", read_in_savepoint, "y", True)
        c = db.step("count_log", db.count_log)
        return [x, y, c]

    assert run(db.runtime(), wf) == [1, 5, 0]
    assert db.runs == {"read_x": 2, "read_y": 2, "count_log": 2}


def test_a_step_that_binds_a_handle_is_executed_again(db: Db) -> None:
    """A read that binds a handle has an effect: the later db step that reads
    the handle gets it from its own transaction. A read without one is not
    executed again."""

    def produce(session: Session) -> str:
        handle = f"x_{dory.db_step_number()}"
        dory.bind(handle, db.read(session, "x"))
        return handle

    def consume(session: Session, handle: str) -> int:
        return int(dory.bound(handle)) + 1

    def wf() -> Any:
        h = db.step("produce", produce)
        y = db.step("read_y", db.read, "y")
        v = db.step("consume", consume, h)
        return [h, y, v]

    assert run(db.runtime(), wf) == ["x_1", 5, 2]
    assert db.runs == {"produce": 4, "read_y": 2, "consume": 2}


def test_a_changed_read_reaches_only_the_steps_its_result_reaches(
    db: Db, events: Callable[[], list[str]]
) -> None:
    """x changes after the workflow read it. validate goes on past the read
    that missed: the read of y, the model call on y and the write after it
    do not descend from it, hit in V and are claimed in repair; only the read
    of x runs again."""
    thoughts: Counter[str] = Counter()

    def think(y: int) -> int:
        thoughts["think"] += 1
        if thoughts["think"] == 1:
            db.execute(f"UPDATE {db.t('items')} SET n = n + 10 WHERE name = 'x'")
        return y * 2

    def wf() -> Any:
        x = db.step("read_x", db.read, "x")
        y = db.step("read_y", db.read, "y")
        t = compute("think", think, y)
        w = db.step("add_log", db.add_log, t)
        return [x, t, w]

    assert run(db.runtime(), wf) == [11, 10, 10]
    lines = events()
    assert "VALIDATE miss 0:read_x" in [line.split(": recorded")[0] for line in lines]
    for claimed in ("1:read_y", "2:think", "3:add_log"):
        assert f"REPAIR claim {claimed}: not affected" in lines
    assert not any(line.startswith("VALIDATE skip") for line in lines)
    assert thoughts["think"] == 1
    assert db.runs == {"read_x": 4, "read_y": 3, "add_log": 3}  # read_x: prepare, V, repair, V
    assert db.log() == [10]


def test_a_changed_write_reaches_every_later_db_step(db: Db, events: Callable[[], list[str]]) -> None:
    """A write whose result changed: the later read may read its row, so it is
    skipped in V and runs again in repair, after the write."""
    thoughts: Counter[str] = Counter()

    def think() -> str:
        thoughts["think"] += 1
        if thoughts["think"] == 1:
            db.execute(f"UPDATE {db.t('items')} SET n = n + 10 WHERE name = 'x'")
        return "go on"

    def wf() -> Any:
        b = db.step("bump_x", db.bump, "x")
        t = compute("think", think)
        y = db.step("read_y", db.read, "y")
        return [b, t, y]

    assert run(db.runtime(), wf) == [12, "go on", 5]
    lines = events()
    assert "VALIDATE skip 2:read_y: a parent is affected" in lines
    assert "REPAIR affected 2:read_y: a parent is affected" in lines
    assert "REPAIR claim 1:think: not affected" in lines
    # bump_x: prepare, again before read_y, V, repair, again before read_y, V
    assert db.runs == {"bump_x": 6, "read_y": 3}


def test_a_step_that_writes_only_in_v_is_still_checked(db: Db, events: Callable[[], list[str]]) -> None:
    """A step that wrote nothing outside V writes in V, because x changed: the
    later count, which did not descend from it, sees the row in V and misses
    too. That is no sign of a step that is not deterministic. Repair runs both
    again, the count after the write, and the workflow commits what V saw."""
    thoughts: Counter[str] = Counter()

    def maybe_log(session: Session) -> str:
        if db.read(session, "x") > 5:
            db.add_log(session, 1)
            return "logged"
        return "skipped"

    def think() -> str:
        thoughts["think"] += 1
        if thoughts["think"] == 1:
            db.execute(f"UPDATE {db.t('items')} SET n = n + 10 WHERE name = 'x'")
        return "go on"

    def wf() -> Any:
        m = db.step("maybe_log", maybe_log)
        compute("think", think)
        c = db.step("count_log", db.count_log)
        return [m, c]

    assert run(db.runtime(), wf) == ["logged", 1]
    lines = [line.split(": recorded")[0] for line in events()]
    assert "VALIDATE miss 0:maybe_log" in lines and "VALIDATE miss 2:count_log" in lines
    assert "REPAIR affected 2:count_log: it deviated" in lines  # and its parent writes now
    assert db.runs["maybe_log"] == 5  # prepare, V, repair, again before count_log, V
    assert db.log() == [1]
