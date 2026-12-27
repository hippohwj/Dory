"""The rows a Data call locks (SELECT ... FOR UPDATE) on PostgreSQL: a
transaction that is to execute the call again locks them first, before the
Data calls that come before it (dory/_postgresql.py).

A SERIALIZABLE transaction reads as of its first statement, so a row that
another transaction changes while the earlier calls run can be neither locked
nor updated any more (40001). In these tests another transaction tries just
that, in every run of an earlier call.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from dory import DataCallError, DoryError, Reason
from dory._postgresql import _ARM_GUARD, _V, _locks_rows
from support import ALGORITHM_1, Calls, Db, data, reason, run

NO_WAITS = {"conflict_backoff_seconds": 0, "outside_v_lock_backoff_seconds": 0}


@pytest.fixture
def pg(db: Db) -> Db:
    if db.backend != "postgresql":
        pytest.skip("the snapshot of PostgreSQL's SERIALIZABLE transactions")
    return db


def add_one(db: Db, locks: bool = True) -> Callable[..., int]:
    def fn(session: Session, name: str) -> int:
        if locks:
            session.execute(sa.text(f"SELECT 1 FROM {db.t('counter')} WHERE name = :name FOR UPDATE"), {"name": name})
        session.execute(sa.text(f"UPDATE {db.t('counter')} SET n = n + 1 WHERE name = :name"), {"name": name})
        return db.read(session, name)

    return fn


class Other:
    """A Data call that reads another row; while it runs, another transaction
    adds 100 to the row 'order', unless that is locked."""

    def __init__(self, db: Db) -> None:
        self.db, self.committed, self.kept_out = db, 0, 0

    def __call__(self, session: Session, name: str) -> int:
        n = self.db.read(session, name)
        thread = threading.Thread(target=self.add)  # a Data call may not open connections
        thread.start()
        thread.join()
        return n

    def add(self) -> None:
        with self.db.engine.connect() as conn:
            conn.exec_driver_sql("SET LOCAL lock_timeout = '50ms'")
            try:
                conn.exec_driver_sql(f"UPDATE {self.db.t('counter')} SET n = n + 100 WHERE name = 'order'")
                conn.commit()
                self.committed += 1
            except sa.exc.OperationalError:
                conn.rollback()
                self.kept_out += 1


@pytest.mark.parametrize("settings", [ALGORITHM_1, {}], ids=["algorithm 1", "defaults"])
@pytest.mark.parametrize("locks", [False, True], ids=["no lock", "lock"])
def test_a_row_that_others_write_all_the_time(pg: Db, locks: bool, settings: dict[str, Any]) -> None:
    pg.put("b", 5)
    other, model = Other(pg), Calls()

    def workflow() -> int:
        n = data("read_b", other, "b")
        reason("think", model, n)
        return int(data("add_one", add_one(pg, locks), "order"))

    if not locks:
        # add_one fails outside V until the deadline, or in V K times.
        with pytest.raises(DoryError) as failed:
            run(pg.dory(K=3, deadline_seconds=1, **NO_WAITS, **settings), workflow)
        assert failed.value.reason in (Reason.DEADLINE_EXCEEDED, Reason.ATTEMPTS_EXHAUSTED)
        assert other.kept_out == 0
        return
    assert run(pg.dory(K=3, **NO_WAITS, **settings), workflow) == 242
    assert pg.value("order") == 242
    # The other gets in when read_b runs alone, and when it is replayed before
    # the first add_one, whose locks are not known yet; in no later transaction.
    assert (other.committed, model.n) == (2, 1) and other.kept_out >= 1


def test_the_locks_come_before_everything_else(pg: Db) -> None:
    pg.put("b", 5)
    statements: list[str] = []

    def heard(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        statements.append(statement)

    def workflow() -> int:
        b = data("read_b", pg.read, "b")
        reason("think", Calls(), b)
        return int(data("add_one", add_one(pg), "order"))

    d = pg.dory(**ALGORITHM_1)
    assert run(d, workflow) == 42  # the connection has its guard table now
    sa.event.listen(sa.engine.Engine, "before_cursor_execute", heard)
    try:
        assert run(d, workflow) == 43
    finally:
        sa.event.remove(sa.engine.Engine, "before_cursor_execute", heard)
    [v] = [n for n, statement in enumerate(statements) if statement == _V]
    assert statements[v - 2].endswith("FOR UPDATE") and statements[v - 1] == _ARM_GUARD
    kinds = [statement.split()[0] for statement in statements[v:] if pg.t("counter") in statement]
    assert kinds == ["SELECT", "SELECT", "UPDATE", "SELECT"]  # read_b, then add_one with its lock again


def test_a_conflict_at_the_first_lock_of_v(pg: Db) -> None:
    """The row changes while V waits for it: V is begun again."""
    changing = threading.Event()

    def change() -> None:
        with pg.engine.begin() as conn:
            conn.exec_driver_sql(f"UPDATE {pg.t('counter')} SET n = n + 100 WHERE name = 'order'")
            changing.set()
            time.sleep(0.3)

    other = threading.Thread(target=change)

    def think() -> str:
        other.start()
        changing.wait()
        return "ok"

    def workflow() -> int:
        n = int(data("add_one", add_one(pg), "order"))
        reason("think", think)
        return n

    assert run(pg.dory(**NO_WAITS), workflow) == 142
    other.join()
    assert pg.value("order") == 142


def test_a_lock_that_cannot_be_taken_any_more(pg: Db) -> None:
    """The table is gone when V begins: V goes on without the lock, and the
    error is the call's."""
    extra = pg.t("extra")
    pg.execute(f"CREATE TABLE {extra} (id INT PRIMARY KEY)")
    pg.execute(f"INSERT INTO {extra} VALUES (1)")

    def lock_extra(session: Session) -> int:
        return int(session.execute(sa.text(f"SELECT id FROM {extra} FOR UPDATE")).scalar_one())

    def workflow() -> str:
        try:
            found = str(data("lock_extra", lock_extra))
        except DataCallError as exc:
            found = str(exc.error.sqlstate)
        reason("think", Calls(lambda: pg.execute(f"DROP TABLE {extra}")))
        data("add_one", add_one(pg), "order")
        return found

    assert run(pg.dory(early_validation="off"), workflow) == "42P01"
    assert pg.value("order") == 42


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT 1 FROM flights WHERE id = %(id)s FOR UPDATE",
        "select n\n  from a.counter where name in (%(a)s, %(b)s) for no key update of counter skip locked;",
        "SELECT * FROM t WHERE id = ANY(%(ids)s::INTEGER[]) AND (a = 1 OR b = 2) ORDER BY id LIMIT 1 FOR UPDATE NOWAIT",
    ],
)
def test_a_statement_that_locks_rows(statement: str) -> None:
    assert _locks_rows(statement)


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT 1 FROM flights WHERE id = 1",
        "UPDATE flights SET seats = 1",
        "SELECT 'x FOR UPDATE'",
        "SELECT write_it(id) FROM flights FOR UPDATE",
        'SELECT "write_it"(id) FROM flights FOR UPDATE',
        "WITH w AS (UPDATE t SET n = 1 RETURNING id) SELECT * FROM u FOR UPDATE",
        "SELECT 1 FROM t FOR UPDATE; COMMIT; SELECT 1 FROM t FOR UPDATE",
        "SELECT id INTO copy FROM t FOR UPDATE",
    ],
)
def test_a_statement_that_is_not_executed_twice(statement: str) -> None:
    """It locks no rows, or it might write or end the transaction."""
    assert not _locks_rows(statement)
