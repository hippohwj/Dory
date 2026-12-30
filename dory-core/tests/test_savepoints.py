"""The savepoints and checks of Data calls on PostgreSQL, sent in few messages
(dory/_savepoints.py): the same happens as with every one sent by itself."""

from __future__ import annotations

import random
from collections.abc import Callable, Iterator
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

import dory
from dory import DataCallError, DoryError, Reason, _postgresql
from dory._postgresql import _only_reads
from dory._savepoints import Savepoints, install
from support import ALGORITHM_1, Calls, Db, data, reason, run


@pytest.fixture
def pg(db: Db) -> Db:
    if db.backend != "postgresql":
        pytest.skip("PostgreSQL's binding")
    return db


class Messages(list[str]):
    """What is sent to the server on Dory's connections, a transaction's
    beginning as "BEGIN"."""

    def __init__(self, d: dory.Dory, monkeypatch: pytest.MonkeyPatch) -> None:
        sa.event.listen(d.engine, "before_cursor_execute", lambda c, cur, statement, *_: self.append(statement))
        execute_all = _postgresql._execute_all

        def begin(conn: Connection, statements: Any) -> Any:
            self.append("BEGIN")
            return execute_all(conn, statements)

        monkeypatch.setattr(_postgresql, "_execute_all", begin)

    def about(self, *words: str) -> list[str]:
        return [m for m in self if any(w in m for w in words)]


def in_a_session(db: Db, work: Callable[[Session], Any]) -> Callable[..., Any]:
    """The application's own function: a transaction of a session of its own."""
    Own = sessionmaker(db.engine)

    def fn(_: Session, *__: Any) -> Any:
        with Own.begin() as session:
            return work(session)

    return fn


def messages_of_v(sent: Messages) -> list[str]:
    """After the last transaction's begin, by their first words."""
    return [m.split()[0] for m in sent[max(n for n, m in enumerate(sent) if m == "BEGIN") + 1 :]]


def test_a_call_that_writes_ends_in_one_message(pg: Db, monkeypatch: pytest.MonkeyPatch) -> None:
    def workflow() -> int:
        for n in range(4):
            data(f"insert_{n}", in_a_session(pg, lambda session, n=n: pg.insert(session, n)))
        return 1

    d = pg.dory(**ALGORITHM_1)
    sent = Messages(d, monkeypatch)
    assert run(d, workflow) == 1 and pg.orders() == [0, 1, 2, 3]
    # The first savepoint; four times the statement and the call's end; the guard, before COMMIT.
    assert messages_of_v(sent) == ["SAVEPOINT", *["INSERT", "DELETE"] * 4, "DELETE"]
    end = [m.split("; ") for m in sent if "SET CONSTRAINTS" in m][-1]
    assert len(end) == 6 and end[1] == "SET CONSTRAINTS ALL IMMEDIATE" and end[4].startswith("RELEASE")


def test_a_call_that_only_reads_ends_without_a_message(pg: Db, monkeypatch: pytest.MonkeyPatch) -> None:
    read = in_a_session(pg, lambda session: pg.read(session, "order"))
    write = in_a_session(pg, lambda session: pg.insert(session, 7))

    def workflow() -> int:
        n = int(data("read_1", read, 1)) + int(data("read_2", read, 2))
        data("write", write)
        return n + int(data("read_3", read, 3))

    d = pg.dory(**ALGORITHM_1)
    sent = Messages(d, monkeypatch)
    assert run(d, workflow) == 123 and pg.orders() == [7]
    assert messages_of_v(sent) == ["SAVEPOINT", "SELECT", "SELECT", "INSERT", "DELETE", "SELECT", "DELETE"]


def test_an_error_after_calls_that_only_read(pg: Db) -> None:
    """The savepoint is the first read's: what the failed call wrote is undone,
    and what a call before the reads wrote stays."""
    read = in_a_session(pg, lambda session: pg.read(session, "order"))

    def fails(session: Session) -> None:
        pg.insert(session, 2)
        session.execute(sa.text("SELECT 1 / 0"))

    def workflow() -> int:
        data("first", in_a_session(pg, lambda session: pg.insert(session, 1)))
        n = int(data("read_1", read, 1)) + int(data("read_2", read, 2))
        with pytest.raises(DataCallError) as failed:
            data("fails", in_a_session(pg, fails))
        assert failed.value.error.sqlstate == "22012"
        data("last", in_a_session(pg, lambda session: pg.insert(session, 3)))
        return n

    assert run(pg.dory(), workflow) == 82 and pg.orders() == [1, 3]


def test_a_read_whose_error_the_application_ignores(pg: Db) -> None:
    """It only read, but its transaction has failed: no result, and the calls
    after it are not lost with it."""

    def ignores(session: Session) -> str:
        try:
            session.connection().exec_driver_sql("SELECT 1 / 0")
        except sa.exc.DBAPIError:
            pass
        return "fine"

    def workflow() -> str:
        with pytest.raises(DataCallError) as failed:
            data("ignores", ignores)
        data("insert", pg.insert, 3)
        return str(failed.value.error.sqlstate)

    assert run(pg.dory(), workflow) == "25P02" and pg.orders() == [3]


def test_a_call_that_wrote_before_a_savepoint_it_returned_to(pg: Db) -> None:
    """Nothing was executed since that savepoint, but the call did write: its
    deferred constraint is checked at its end."""
    child = pg.t("child")
    pg.execute(f"CREATE TABLE {child} (n INT, CONSTRAINT one_of_each UNIQUE (n) DEFERRABLE INITIALLY DEFERRED)")

    def twice(session: Session) -> None:
        session.execute(sa.text(f"INSERT INTO {child} VALUES (2), (2)"))
        with pytest.raises(sa.exc.DBAPIError), session.begin_nested():
            session.execute(sa.text("SELECT 1 / 0"))

    def workflow() -> str:
        try:
            data("twice", in_a_session(pg, twice))
        except DataCallError as exc:
            return str(exc.error.constraint)
        return "nothing"

    assert run(pg.dory(), workflow) == "one_of_each" and pg.scalar(f"SELECT count(*) FROM {child}") == 0


def test_a_server_side_cursor_is_no_plain_read(pg: Db) -> None:
    """Its error comes with its rows."""

    def ignores(session: Session) -> str:
        rows = session.execute(
            sa.text("SELECT 1 / (3 - n) FROM (VALUES (1), (2), (3)) AS v (n)"),
            execution_options={"stream_results": True, "yield_per": 1},
        )
        try:
            rows.all()
        except sa.exc.DBAPIError:
            pass
        return "fine"

    def workflow() -> str:
        with pytest.raises(DataCallError) as failed:
            data("ignores", ignores)
        return str(failed.value.error.sqlstate)

    assert run(pg.dory(), workflow) == "25P02"


@pytest.fixture
def engines(pg: Db) -> Iterator[list[sa.Engine]]:
    """One as SQLAlchemy has it, one with Dory's savepoints."""
    made = [sa.create_engine(pg.url), sa.create_engine(pg.url)]
    install(made[1])
    yield made
    for engine in made:
        engine.dispose()


def at_random(rng: random.Random, conn: Connection, insert: Callable[[int], None], depth: int = 0) -> None:
    """Savepoints in savepoints, with and without statements, released or
    returned to, and errors that are caught by returning to one."""
    for _ in range(rng.randint(0, 4)):
        what = rng.random()
        if what < 0.4 or depth == 4:
            if what < 0.15:
                conn.exec_driver_sql("SELECT 1 WHERE 1 = 1").scalar()
            else:
                insert(rng.randint(1, 10**9))
            continue
        nested = conn.begin_nested()
        at_random(rng, conn, insert, depth + 1)
        if what < 0.5:
            with pytest.raises(sa.exc.DBAPIError):
                conn.exec_driver_sql("SELECT 1 / 0")
            nested.rollback()
        elif what < 0.75:
            nested.rollback()
        else:
            nested.commit()


@pytest.mark.parametrize("seed", range(40))
def test_the_same_as_sent_one_by_one(pg: Db, engines: list[sa.Engine], seed: int) -> None:
    kept, statements = [], []
    for ours, engine in enumerate(engines):
        with engine.connect() as conn:
            conn.begin()
            if ours:
                savepoints = Savepoints(conn, _only_reads)
            rng, count = random.Random(seed), [0]
            sa.event.listen(conn, "before_cursor_execute", lambda *_: count.__setitem__(0, count[0] + 1))

            def insert(n: int) -> None:
                conn.exec_driver_sql(f"INSERT INTO {pg.t('orders')} (id, note) VALUES ({n}, 'x')")

            for _ in range(3):  # calls
                nested = conn.begin_nested()
                at_random(rng, conn, insert)
                if rng.random() < 0.3:
                    nested.rollback()
                    continue
                if ours:
                    savepoints.end_call(["SELECT 1"])
                nested.commit()
            kept.append(conn.exec_driver_sql(f"SELECT id FROM {pg.t('orders')} ORDER BY id").scalars().all())
            statements.append(count[0])
    assert kept[0] == kept[1]
    assert statements[1] <= statements[0] + 4  # not more than one by one, but for the calls' ends


def test_a_deferred_constraint_is_checked_at_the_calls_end(pg: Db) -> None:
    child = pg.t("child")
    pg.execute(f"CREATE TABLE {child} (n INT, CONSTRAINT one_of_each UNIQUE (n) DEFERRABLE INITIALLY DEFERRED)")

    def insert(*numbers: int) -> Callable[..., None]:
        def work(session: Session) -> None:
            for n in numbers:
                session.execute(sa.text(f"INSERT INTO {child} VALUES (:n)"), {"n": n})

        return in_a_session(pg, work)

    def workflow() -> str:
        data("one", insert(1))
        try:
            data("twice", insert(2, 2))
            found = "nothing"
        except DataCallError as exc:
            found = str(exc.error.constraint)
        reason("think", Calls(), found)
        data("three", insert(3))
        return found

    assert run(pg.dory(), workflow) == "one_of_each"
    with pg.engine.connect() as conn:
        assert conn.exec_driver_sql(f"SELECT n FROM {child} ORDER BY n").scalars().all() == [1, 3]


@pytest.mark.parametrize(
    "ending", ["ROLLBACK", "COMMIT", "ROLLBACK; BEGIN ISOLATION LEVEL SERIALIZABLE", "RELEASE SAVEPOINT sa_savepoint_1"]
)
def test_sql_that_ends_the_savepoint(pg: Db, ending: str) -> None:
    def end(session: Session) -> None:
        pg.insert(session, 7)
        session.connection().exec_driver_sql(ending)

    with pytest.raises(DoryError) as failed:
        run(pg.dory(), lambda: data("end", end))
    assert failed.value.reason is Reason.UNSUPPORTED
    assert pg.orders() == []


def test_a_result_that_cannot_be_kept(pg: Db) -> None:
    def write(session: Session) -> object:
        pg.insert(session, 7)
        return object()

    with pytest.raises(DoryError) as failed:
        run(pg.dory(), lambda: data("write", write))
    assert failed.value.reason is Reason.UNSUPPORTED and pg.orders() == []


def test_a_call_whose_session_does_nothing(pg: Db) -> None:
    def workflow() -> int:
        data("nothing", in_a_session(pg, lambda session: None))
        data("nothing", lambda session: None)
        data("insert", pg.insert, 8)
        return 1

    assert run(pg.dory(), workflow) == 1 and pg.orders() == [8]


def test_an_error_the_application_handles(pg: Db) -> None:
    """In its session's transaction, and in a savepoint of its own; what it did
    before stays."""

    def write(session: Session) -> str:
        pg.insert(session, 1)
        try:
            with session.begin_nested():
                pg.insert(session, 2)
                session.execute(sa.text("SELECT 1 / 0"))
        except sa.exc.DBAPIError:
            pg.insert(session, 3)
        return "ok"

    def fails(session: Session) -> None:
        pg.insert(session, 4)
        session.execute(sa.text("SELECT 1 / 0"))

    def workflow() -> int:
        data("write", in_a_session(pg, lambda s: write(s)))
        with pytest.raises(DataCallError):
            data("fails", in_a_session(pg, fails))
        data("insert", pg.insert, 5)
        return 1

    assert run(pg.dory(), workflow) == 1
    assert pg.orders() == [1, 3, 5]


def test_an_error_the_application_ignores(pg: Db) -> None:
    """It goes on in a transaction that has failed, with a savepoint. That
    fails with the transaction's error (25P02), which is the call's."""

    def ignores(session: Session) -> None:
        pg.insert(session, 1)
        try:
            session.connection().exec_driver_sql("SELECT 1 / 0")
        except sa.exc.DBAPIError:
            pass
        with session.begin_nested():
            pg.insert(session, 2)

    def workflow() -> str:
        try:
            data("ignores", ignores)
        except DataCallError as exc:
            found = str(exc.error.sqlstate)
        data("insert", pg.insert, 3)
        return found

    assert run(pg.dory(), workflow) == "25P02" and pg.orders() == [3]


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT w_tax FROM warehouse WHERE w_id = %(w)s",
        "\n  select o.id as order_id from orders as o where o.id in (%(a)s, %(b)s) order by o.id desc limit 1;",
        "SELECT * FROM a.t WHERE EXISTS (SELECT 1 FROM u WHERE u.id = t.id) AND id = ANY(%(ids)s::INTEGER[])",
    ],
)
def test_a_statement_that_only_reads(statement: str) -> None:
    assert _only_reads(statement)


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT 1 FROM t FOR UPDATE",
        "SELECT 1 FROM t FOR  no key update",
        "SELECT 1 FROM t FOR SHARE",
        "SELECT 1 FROM t FOR KEY SHARE",
        "SELECT nextval('s')",
        'SELECT "write_it"(id) FROM t',
        "SELECT id INTO copy FROM t",
        "SELECT 1; DELETE FROM t",
        "WITH w AS (DELETE FROM t RETURNING id) SELECT * FROM w",
        "UPDATE t SET n = 1",
        "SET LOCAL lock_timeout = 1",
        "TABLE t",
        "COMMIT",
    ],
)
def test_a_statement_that_may_do_more(statement: str) -> None:
    assert not _only_reads(statement)
