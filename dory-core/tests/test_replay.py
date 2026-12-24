"""Which earlier db steps a transaction outside V executes again
(DatabaseBinding.run_outside_v, Attempt._run_outside_v). Every one by
default; with the setting replay_writers_only only those that left something
in their transaction: rows they changed or handles they bound.

Plain workflow functions through DoryRuntime.run, without a host. The step
functions count their executions: once when the workflow function calls them
outside V, once in each V, and once more before each later db step outside V
that executes them again.

Every test runs on PostgreSQL (DORY_TEST_DATABASE_URL) and on SQL Server
(DORY_TEST_MSSQL_URL); the SQLite case needs no setup and does not count.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Callable

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from dory import _runtime as dory
from dory._types import StepCall, StepKey, StepKind, Invocation
from test_handles import Calls, Db, DbStep, compute, db, db_step, run  # noqa: F401  (db is a fixture)
from test_requests import Events, add, events, put, value  # noqa: F401  (events is a fixture)


class Steps:
    """The db steps of a workflow, each counted under its name."""

    def __init__(self, db: Db) -> None:  # noqa: F811
        self.db = db
        self.runs: Counter[str] = Counter()

    def __call__(self, name: str, fn: Callable[..., Any], *args: Any) -> Any:
        def step(session: Session, a: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
            self.runs[name] += 1
            return fn(session, *a)

        return db_step(self.db, name, step, *args)

    def read(self, session: Session, name: str) -> int:
        text = sa.text(f"SELECT n FROM {self.db.t('counter')} WHERE name = :name")
        return int(session.execute(text, {"name": name}).scalar_one())

    def insert(self, session: Session, id_: int) -> None:
        session.execute(sa.text(f"INSERT INTO {self.db.t('orders')} (id, note) VALUES (:id, 'x')"), {"id": id_})

    def count(self, session: Session) -> int:
        return int(session.execute(sa.text(f"SELECT COUNT(*) FROM {self.db.t('orders')}")).scalar_one())


@pytest.mark.parametrize("on", [False, True], ids=["default", "writers only"])
def test_reads_are_left_out(db: Db, on: bool) -> None:  # noqa: F811
    """Two reads, a write, a read. With the setting only the write is
    executed again, before the last read, which sees its row."""
    put(db, "b", 5)
    step = Steps(db)

    def workflow() -> list[int]:
        a, b = step("read_a", step.read, "order"), step("read_b", step.read, "b")
        step("insert", step.insert, 7)
        return [a, b, step("count", step.count)]

    settings = {"replay_writers_only": True} if on else {}
    assert run(db.runtime(**settings), workflow) == [41, 5, 1]
    if on:
        assert step.runs == {"read_a": 2, "read_b": 2, "insert": 3, "count": 2}
    else:
        assert step.runs == {"read_a": 5, "read_b": 4, "insert": 3, "count": 2}
    assert db.orders() == [7]


def test_a_step_that_bound_a_handle_is_executed_again(db: Db) -> None:  # noqa: F811
    """It changed no row, but the later steps may read the handle: each
    finds the value its own transaction read."""
    step = Steps(db)
    later = Calls(lambda: add(db, "order", 9))

    def bind(session: Session) -> str:
        dory.bind("n_1", step.read(session, "order"))
        return "n_1"

    def workflow() -> int:
        step("bind", bind)
        step("count", step.count)
        compute("later", later)
        return int(step("use", lambda session: dory.bound("n_1")))

    assert run(db.runtime(replay_writers_only=True), workflow) == 50
    assert step.runs == {"bind": 4, "count": 2, "use": 2}


def test_what_counts_as_a_write(db: Db) -> None:  # noqa: F811
    """What a step leaves (StepResult.left), measured in a transaction
    outside V. A read in a savepoint of the step's own, a row lock, an
    update of no row and an error leave nothing; a change of rows does,
    also one in such a savepoint."""
    rt = db.runtime(replay_writers_only=True)
    counter = db.t("counter")
    ran: list[Any] = []

    def left(statement: str, how: str = "") -> Any:
        def step(session: Session) -> str:
            if how:
                savepoint = session.begin_nested()
                session.execute(sa.text(statement))
                savepoint.rollback() if how == "rollback" else savepoint.commit()
            else:
                session.execute(sa.text(statement))
            return "done"

        call = StepCall(StepKey(0, "step"), StepKind.DB, "step", None, b"", Invocation(step, (), {}))
        result = rt._binding.run_outside_v([], call, lambda c: step, None, {0}).result
        assert result is not None
        ran.append(result.is_error)
        return result.left

    read, update = f"SELECT n FROM {counter}", f"UPDATE {counter} SET n = n + 1 WHERE name = 'order'"
    assert left(read) is False
    assert left(read, "commit") is False
    assert left(read, "rollback") is False
    assert left(update.replace("'order'", "'none'")) is False
    assert left(update) is True
    assert left(update, "commit") is True
    assert left(f"DELETE FROM {counter}") is True
    assert not any(ran)
    if db.backend == "postgresql":
        assert left(f"{read} WHERE name = 'order' FOR UPDATE") is False
        assert left(f"TRUNCATE {counter}") is True
        assert left("CREATE TEMP TABLE made_by_a_step (n INT)") is True
    if db.backend == "mssql":
        assert left(f"SELECT n FROM {counter} WITH (UPDLOCK) WHERE name = 'order'") is False
    if db.backend != "mssql":  # there an error of this kind ends the transaction
        assert left("SELECT nothing FROM nowhere") is False and ran[-1]
    assert value(db, "order") == 41


def test_after_a_deviation_v_s_steps_are_measured_once(db: Db, events: Events) -> None:  # noqa: F811
    """Repair takes the results V gave, and V does not measure. The first
    db step it executes runs all the earlier ones again and learns that they
    only read; the next one leaves them out."""
    put(db, "b", 5)
    step = Steps(db)
    model = Calls(lambda: add(db, "order", 1))

    def workflow() -> list[int]:
        a, b = step("read_a", step.read, "order"), step("read_b", step.read, "b")
        compute("model", model, a)
        c, d = step("count", step.count), step("again", step.count)
        step("insert", step.insert, 7)
        return [a, b, c, d]

    assert run(db.runtime(replay_writers_only=True), workflow) == [42, 5, 0, 0]
    assert model.n == 2 and events.count("REPAIR claim") == 2
    # read_a, read_b: prepare, the first V, once in repair before count, V
    # count, again: prepare, repair, V. insert the same.
    assert step.runs == {"read_a": 4, "read_b": 4, "count": 3, "again": 3, "insert": 3}


def test_a_step_that_writes_only_in_v(db: Db) -> None:  # noqa: F811
    """It read only when it was measured, so the count after it did not see
    a row; in V it writes one, since the data changed. No request holds
    either, and V commits what it saw."""
    step = Steps(db)
    model = Calls(lambda: add(db, "order", 100))

    def maybe(session: Session) -> bool:
        if step.read(session, "order") < 100:
            return False
        step.insert(session, 1)
        return True

    def workflow() -> list[Any]:
        wrote = step("maybe", maybe)
        compute("model", model, "x")
        return [wrote, step("count", step.count)]

    assert run(db.runtime(replay_writers_only=True), workflow) == [True, 1]
    assert model.n == 1 and db.orders() == [1]


@pytest.mark.parametrize("early", ["observe", "repair"])
def test_early_validation_leaves_nothing_out(  # noqa: F811
    db: Db, events: Events, early: str
) -> None:
    """Early validation finds a change by executing the reads again, so with
    it every earlier step is executed again: the change is found before V
    although the step only read."""
    if db.backend == "sqlite":
        pytest.skip("PostgreSQL and SQL Server only")
    step = Steps(db)
    model = Calls(lambda: add(db, "order", 1))

    def workflow() -> int:
        n = step("read", step.read, "order")
        compute("model", model, n)
        step("insert", step.insert, 7)
        return n

    assert run(db.runtime(replay_writers_only=True, early_validation=early), workflow) == 42
    assert events.count(r"PREPARE early miss 0:read: recorded 41, now 42") == 1
    assert model.n == 2
    # "repair" asks the model again before any V; "observe" leaves it to V.
    assert events.count("VALIDATE begin V") == (1 if early == "repair" else 2)


def test_without_counts_nothing_is_left_out(db: Db) -> None:  # noqa: F811
    """Where the database cannot be asked what a step wrote, every step
    counts as one that did."""
    step = Steps(db)
    rt = db.runtime(replay_writers_only=True)
    rt._binding._writes_asked = True  # asked, and the answer was no

    def workflow() -> int:
        step("read", step.read, "order")
        return int(step("count", step.count))

    assert run(rt, workflow) == 0
    assert step.runs == {"read": 3, "count": 2}


def test_track_counts_off(db: Db) -> None:  # noqa: F811
    """PostgreSQL with track_counts off counts 0 for every step: Dory
    notices and leaves nothing out."""
    if db.backend != "postgresql":
        pytest.skip("PostgreSQL only")
    if not db.scalar("SELECT rolsuper FROM pg_roles WHERE rolname = current_user"):
        pytest.skip("only a superuser may set track_counts")
    rt = db.runtime(
        replay_writers_only=True, engine_kwargs={"connect_args": {"options": "-c track_counts=off"}}
    )
    step = Steps(db)

    def workflow() -> int:
        step("insert", step.insert, 7)
        return int(step("count", step.count))

    assert run(rt, workflow) == 1
    assert rt._binding.writes_query() is None and step.runs["insert"] == 3
