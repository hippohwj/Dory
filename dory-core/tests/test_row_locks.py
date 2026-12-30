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
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from dory import DataCallError, DoryError, Reason, _postgresql
from dory._errors import RetryableDbError
from dory._postgresql import _ARM_AND_READ, _LOCK_TRIES, _locks_rows
from dory._turns import Turns
from dory._types import Call, CallKind
from support import ALGORITHM_1, Calls, Db, Events, data, reason, run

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


@pytest.fixture(params=[True, False], ids=["one round trip", "one by one"])
def begins(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """The statements each transaction began with; also for a driver that has
    no pipeline to send them in."""
    if not request.param:
        monkeypatch.setattr(_postgresql, "_has_pipeline", lambda driver: False)
    begun: list[list[str]] = []
    execute_all = _postgresql._execute_all

    def heard(conn: Any, statements: Any) -> Any:
        begun.append([statement for statement, _ in statements])
        return execute_all(conn, statements)

    monkeypatch.setattr(_postgresql, "_execute_all", heard)
    return begun


def test_the_locks_come_before_everything_else(pg: Db, begins: list[list[str]]) -> None:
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
    lock, arm = begins[-1]  # V's
    assert lock.endswith("FOR UPDATE") and arm == _ARM_AND_READ
    kinds = [statement.split()[0] for statement in statements if pg.t("counter") in statement][-4:]
    assert kinds == ["SELECT", "SELECT", "UPDATE", "SELECT"]  # read_b, then add_one with its lock again


def test_the_beginning_is_one_round_trip(pg: Db, tmp_path: Path) -> None:
    """As libpq tells it: the settings, the locks and the guard go out
    together, and the server is asked once to answer."""
    call = Call(0, "a", CallKind.DATA, b"", lambda: None)
    for name in ("order", "b"):
        call.row_locks.append((f"SELECT n FROM {pg.t('counter')} WHERE name = %(n)s FOR UPDATE", {"n": name}))
    binding = pg.dory()._db
    binding.rollback(binding.begin(calls=[call]))  # the connection has its guard table now
    with binding.engine.connect() as conn:
        pgconn = conn.connection.dbapi_connection.pgconn  # type: ignore[union-attr]
    with open(tmp_path / "trace", "w+b") as file:
        pgconn.trace(file.fileno())
        tx = binding.begin(private=True, calls=[call])
        pgconn.untrace()
        binding.rollback(tx)
        file.seek(0)
        lines = [line.split(b"\t") for line in file.read().split(b"\n") if b"\tF\t" in line]
    sent = [word for line in lines for word in (b"Execute", b"Sync", b"Query") if any(f.startswith(word) for f in line)]
    # Before it the pool's ping, and BEGIN, which the driver ends with a Sync: nothing is locked yet then.
    assert sent[-7:] == [b"Sync", *[b"Execute"] * 5, b"Sync"] and sent.count(b"Execute") == 6


def test_a_connection_lost_at_the_first_lock(pg: Db) -> None:
    """A lost connection, which the pool does not hand out again."""
    call = Call(0, "a", CallKind.DATA, b"", lambda: None)
    call.row_locks.append(("SELECT pg_terminate_backend(pg_backend_pid())", None))
    binding = pg.dory()._db
    with pytest.raises(RetryableDbError):
        binding.begin(calls=[call])
    assert binding.engine.pool.checkedout() == 0 and binding._turns.take(["any"], first=False, timeout=0)
    call.row_locks.clear()
    tx = binding.begin(calls=[call])
    assert tx.connection.exec_driver_sql("SELECT 1").scalar() == 1
    binding.rollback(tx)


@pytest.mark.usefixtures("begins")
def test_a_conflict_at_the_first_lock_of_v(pg: Db, events: Events) -> None:
    """The row changes while V waits for it: V is begun again at once, which
    is no failed attempt."""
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

    assert run(pg.dory(K=1), workflow) == 142
    other.join()
    assert pg.value("order") == 142
    assert events.count(".*40001") == 0


def test_the_first_lock_meets_a_conflict_every_time(pg: Db, monkeypatch: pytest.MonkeyPatch) -> None:
    """Then the conflict goes the usual way, and V waits."""
    call = Call(0, "a", CallKind.DATA, b"", lambda: None)
    call.row_locks.append((f"SELECT n FROM {pg.t('counter')} WHERE name = 'order' FOR UPDATE", {}))
    binding, tries = pg.dory()._db, []

    execute_all = _postgresql._execute_all

    def write_behind_the_snapshot(conn: Any, statements: Any) -> Any:
        tries.append(statements)
        conn.exec_driver_sql("SELECT 1 FROM pg_catalog.pg_class LIMIT 1").close()  # the snapshot
        pg.add("order", 1)
        return execute_all(conn, statements)

    monkeypatch.setattr(_postgresql, "_execute_all", write_behind_the_snapshot)
    with pytest.raises(RetryableDbError) as failed:
        binding.begin(calls=[call])
    assert failed.value.sqlstate == "40001" and len(tries) == _LOCK_TRIES
    assert binding.engine.pool.checkedout() == 0
    assert binding._turns.take(["any"], first=False, timeout=0)


def test_transactions_that_begin_with_the_same_lock_take_turns(pg: Db) -> None:
    """While one has the row the other has not begun, and no session of the
    server waits for a lock."""
    call = Call(0, "a", CallKind.DATA, b"", lambda: None)
    call.row_locks.append((f"SELECT n FROM {pg.t('counter')} WHERE name = 'order' FOR UPDATE", {}))
    binding = pg.dory(outside_v_lock_timeout_ms=100)._db
    v = binding.begin(calls=[call])
    with pytest.raises(RetryableDbError) as failed:
        binding.begin(private=True, calls=[call])
    assert failed.value.sqlstate == "55P03" and binding.engine.pool.checkedout() == 1
    began: list[float] = []

    def second() -> None:
        tx = binding.begin(calls=[call])
        began.append(time.monotonic())
        binding.rollback(tx)

    thread = threading.Thread(target=second)
    thread.start()
    time.sleep(0.2)
    assert pg.scalar("SELECT count(*) FROM pg_locks WHERE NOT granted") == 0 and began == []
    ended = time.monotonic()
    binding.commit(v)
    thread.join(5)
    assert began and began[0] >= ended


def test_turns() -> None:
    turns = Turns()
    assert turns.take([], first=False, timeout=0)
    assert turns.take(["a", "b"], first=False, timeout=0)
    assert not turns.take(["b", "c"], first=False, timeout=0.01)
    assert turns.take(["c"], first=False, timeout=0)  # nothing of a failed take is kept
    order: list[str] = []

    def wait(who: str, first: bool) -> None:
        assert turns.take(["a"], first=first, timeout=5)
        order.append(who)
        turns.give_back(["a"])

    threads = [threading.Thread(target=wait, args=args) for args in (("private", False), ("V", True))]
    for thread in threads:
        thread.start()
        time.sleep(0.05)
    turns.give_back(["a", "b"])
    for thread in threads:
        thread.join(5)
    assert order == ["V", "private"]  # a V goes first, whoever came first
    assert turns.take(["a", "b"], first=False, timeout=0)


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
