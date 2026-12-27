"""What the tests of the core share: the business database of a test (Db) on
each backend, the three operations with plain functions (run, data, reason),
and Dory's DEBUG events.

Workflows are plain functions given to run. Reason calls stand for an
LLM and are counted; other transactions commit while they run (from inside
them, when no transaction of Dory's is open).
"""

from __future__ import annotations

import functools
import inspect
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

import dory
from dory import Dory
from dory._function import FunctionRun, current_run


# Algorithm 1 without the optimizations that are on by default.
ALGORITHM_1: dict[str, Any] = {"early_validation": "off", "skip_read_only": False}


@dataclass
class Db:
    """The business database of a test: its URL, an engine of the test's own
    (setup, the other transactions, checks), and the schema of its tables:
    counter, with the row 'order' (the next order ID, 41), and orders."""

    backend: str
    url: str
    engine: sa.Engine
    schema: Optional[str]
    made: list[Dory] = field(default_factory=list)

    def t(self, name: str) -> str:
        return f"{self.schema}.{name}" if self.schema else name

    def dory(self, **settings: Any) -> Dory:
        self.made.append(Dory(self.url, **settings))
        return self.made[-1]

    def execute(self, statement: str, **params: Any) -> None:
        with self.engine.begin() as conn:
            conn.execute(sa.text(statement), params)

    def scalar(self, statement: str, **params: Any) -> Any:
        with self.engine.connect() as conn:
            return conn.execute(sa.text(statement), params).scalar()

    def orders(self) -> list[int]:
        with self.engine.connect() as conn:
            return [int(r[0]) for r in conn.execute(sa.text(f"SELECT id FROM {self.t('orders')} ORDER BY id"))]

    def put(self, name: str, n: int) -> None:
        self.execute(f"INSERT INTO {self.t('counter')} (name, n) VALUES (:name, :n)", name=name, n=n)

    def add(self, name: str, n: int) -> None:
        """Another transaction adds n to a row of counter and commits."""
        self.execute(f"UPDATE {self.t('counter')} SET n = n + :n WHERE name = :name", name=name, n=n)

    def value(self, name: str) -> Optional[int]:
        return self.scalar(f"SELECT n FROM {self.t('counter')} WHERE name = :name", name=name)

    # SQL functions of Data calls

    def read(self, session: Session, name: str) -> int:
        text = sa.text(f"SELECT n FROM {self.t('counter')} WHERE name = :name")
        return int(session.execute(text, {"name": name}).scalar_one())

    def write(self, session: Session, name: str, n: int) -> None:
        text = sa.text(f"UPDATE {self.t('counter')} SET n = :n WHERE name = :name")
        session.execute(text, {"name": name, "n": n})

    def insert(self, session: Session, id_: int) -> None:
        session.execute(sa.text(f"INSERT INTO {self.t('orders')} (id, note) VALUES (:id, 'x')"), {"id": id_})

    def count(self, session: Session) -> int:
        return int(session.execute(sa.text(f"SELECT COUNT(*) FROM {self.t('orders')}")).scalar_one())


def run(on: Any, f: Callable[..., Any], *args: Any, **extra: Any) -> Any:
    """Run f(*args) as a workflow on a Dory; for an async f a coroutine."""
    return on.run(args, taking(f), **extra)


def run_once(once: dory.Once, workflow_id: str, f: Callable[..., Any], *args: Any, **extra: Any) -> Any:
    return once.run(workflow_id, args, taking(f), **{"name": getattr(f, "__name__", "f"), **extra})


def taking(f: Callable[..., Any]) -> Callable[[Any], Any]:
    """f as a workflow function: its one input is the tuple of its arguments."""
    if inspect.iscoroutinefunction(f):

        async def call_async(args: tuple[Any, ...]) -> Any:
            return await f(*args)

        return call_async
    return lambda args: f(*args)


def running(name: str) -> FunctionRun:
    """The run of the workflow function that makes the call. The tests' functions
    get no Dory, whose data_call and reason_call are these."""
    run = current_run()
    if run is None:
        dory.refuse(name)
    return run


def data(name: str, fn: Callable[..., Any], *args: Any) -> Any:
    """A Data call of fn(session, *args), session being the call's transaction."""
    return running(name).data_call(args, lambda: fn(dory.sql_session(), *args), name)


def reason(name: str, fn: Callable[..., Any], *args: Any) -> Any:
    """A Reason call of fn(*args), whose request is args."""
    return running(name).reason_call(args, functools.partial(fn, *args), name)


class Calls:
    """An LLM that counts its calls and answers its first argument; during the
    first call it may do something, such as let others commit."""

    def __init__(self, first: Optional[Callable[[], None]] = None) -> None:
        self.n = 0
        self._first = first

    def __call__(self, *values: Any) -> Any:
        self.n += 1
        if self.n == 1 and self._first is not None:
            self._first()
        return values[0] if values else None


class Events:
    """Dory's DEBUG events of the test's workflows, without their names."""

    def __init__(self, caplog: pytest.LogCaptureFixture) -> None:
        self._caplog = caplog

    def all(self) -> list[str]:
        texts = (r.getMessage() for r in self._caplog.records if r.name.startswith("dory"))
        return [m.group(1) for t in texts if (m := re.match(r"Dory \S+ (.*)", t))]

    def count(self, pattern: str) -> int:
        return sum(1 for e in self.all() if re.match(pattern, e))


def wid() -> str:
    return f"wf-{uuid.uuid4().hex[:10]}"
