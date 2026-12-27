"""The Dory core on SQL Server (dory/_mssql.py), called through the database
binding.

What is specific to SQL Server and tested here: a business transaction's
session settings, errors told apart by their number, a transaction that an
error or the call's own SQL ended (never committed, the workflow fails), and
memory-optimized tables, where the engine's optimistic protocol takes the
place of locks.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Iterator
from typing import Any, Callable, Optional

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

import dory
from conftest import Dories
from dory import Dory, DoryError, Once, Reason
from dory._errors import RetryableDbError, VAborted
from dory._mssql import SQLServerBinding, SQLServerTx
from dory._types import Call, CallKind, Result
from support import data, reason, run_once
from support import run as run_workflow

Step = Callable[[Session], Any]


def call(step: Step, position: int = 0) -> Call:
    return Call(position, "call", CallKind.DATA, b"", lambda: step(dory.sql_session()), position + 1)


def run(binding: SQLServerBinding, tx: SQLServerTx, step: Step) -> Result:
    return binding.run_in_savepoint(tx, call(step))


def run_private(binding: SQLServerBinding, step: Step, *earlier: Step) -> Result:
    return binding.run_private([call(s, n) for n, s in enumerate((*earlier, step))])[-1]


def sql(statement: str, **params: Any) -> Step:
    """A Data call that runs one statement and returns its rows, if any."""

    def step(session: Session) -> Any:
        result = session.execute(sa.text(statement), params)
        return [list(row) for row in result] if result.returns_rows else result.rowcount

    return step


def value_of(d: Dory, result: Result) -> Any:
    assert result.output is not None, result.error
    return d.canon.decode(result.output)


def n_of(engine: sa.Engine, table: str, name: str) -> Optional[int]:
    with engine.connect() as conn:
        return conn.execute(sa.text(f"SELECT n FROM {table} WHERE name = :name"), {"name": name}).scalar()


@pytest.fixture
def d(dories: Dories) -> Dory:
    return dories()


# --- a business transaction ---------------------------------------------------

SESSION = (
    "SELECT transaction_isolation_level, lock_timeout FROM sys.dm_exec_sessions"
    " WHERE session_id = @@SPID"
)


def test_a_business_transaction_sets_its_session_up(dories: Dories) -> None:
    """SERIALIZABLE; outside V the configured timeouts, in V none, also on
    a connection that a transaction outside V used before."""
    d = dories(
        engine_kwargs={"pool_size": 1, "max_overflow": 0},
        outside_v_lock_timeout_ms=1500,
        outside_v_statement_timeout_ms=2500,
    )
    binding = d._db
    assert binding.optimistic is False  # no memory-optimized tables here
    outside = binding.begin(private=True)
    level, lock_timeout = outside.connection.exec_driver_sql(SESSION).one()
    assert (level, lock_timeout) == (4, 1500)  # 4: serializable
    assert outside.connection.connection.dbapi_connection.timeout == 3  # whole seconds, rounded up
    assert outside.txid is not None
    session = outside.connection.exec_driver_sql("SELECT @@SPID").scalar()
    binding.rollback(outside)

    v = binding.begin()
    assert v.connection.exec_driver_sql("SELECT @@SPID").scalar() == session
    assert tuple(v.connection.exec_driver_sql(SESSION).one()) == (4, -1)
    assert v.connection.connection.dbapi_connection.timeout == 0
    binding.rollback(v)


def test_v_commits_what_its_calls_wrote(d: Dory, engine: sa.Engine, counters: str) -> None:
    binding = d._db
    v = binding.begin()
    assert run(binding, v, sql(f"UPDATE {counters} SET n = n + 1 WHERE name = 'a'")).output is not None
    assert value_of(d, run(binding, v, sql(f"SELECT n FROM {counters} WHERE name = 'a'"))) == [[2]]
    assert n_of(engine, counters, "b") == 5  # 'a' is locked by V until it ends
    binding.commit(v)
    assert n_of(engine, counters, "a") == 2


def test_outside_v_nothing_is_committed(d: Dory, engine: sa.Engine, counters: str) -> None:
    """A call outside V sees the earlier calls' writes, and all is rolled back."""
    binding = d._db
    earlier = sql(f"UPDATE {counters} SET n = n + 10 WHERE name = 'a'")
    result = run_private(binding, sql(f"SELECT n FROM {counters} WHERE name = 'a'"), earlier)
    assert value_of(d, result) == [[11]]
    assert n_of(engine, counters, "a") == 1


# --- errors -------------------------------------------------------------------


def test_a_statement_error_is_the_calls_result(d: Dory, engine: sa.Engine, counters: str) -> None:
    """A unique violation fails the statement only: the savepoint is rolled
    back, the result is the error, and the transaction goes on."""
    binding = d._db
    v = binding.begin()
    run(binding, v, sql(f"UPDATE {counters} SET n = n + 1 WHERE name = 'a'"))

    def write_then_collide(session: Session) -> None:
        session.execute(sa.text(f"UPDATE {counters} SET n = 100 WHERE name = 'b'"))
        session.execute(sa.text(f"INSERT INTO {counters} VALUES ('a', 0)"))

    first = run(binding, v, write_then_collide)
    assert first.error is not None
    assert (first.error.category, first.error.sqlstate) == ("IntegrityError", "23000")
    assert first.error.message.endswith("(2627)") and "Microsoft" not in first.error.message
    assert not v.lost
    # The call's own write went with its savepoint; the earlier call's stayed.
    assert value_of(d, run(binding, v, sql(f"SELECT name, n FROM {counters} ORDER BY name"))) == [
        ["a", 2], ["b", 5]
    ]
    # The same error again gives an equal result, which is what validate compares.
    assert run(binding, v, write_then_collide) == first
    binding.rollback(v)
    assert n_of(engine, counters, "a") == 1


def test_an_error_that_ends_the_transaction_fails_the_workflow(
    dories: Dories, engine: sa.Engine, counters: str
) -> None:
    """A failed conversion rolls back the whole transaction on SQL Server.
    The earlier call's write is gone, so the call's error cannot be a
    result: UNSUPPORTED. Nothing is committed and the connection is reused."""
    d = dories(engine_kwargs={"pool_size": 1, "max_overflow": 0})
    binding = d._db
    v = binding.begin()
    session = v.connection.exec_driver_sql("SELECT @@SPID").scalar()
    run(binding, v, sql(f"UPDATE {counters} SET n = n + 1 WHERE name = 'a'"))
    with pytest.raises(DoryError) as failed:
        run(binding, v, sql(f"SELECT n FROM {counters} WHERE name = 5"))
    assert failed.value.reason is Reason.UNSUPPORTED and failed.value.sqlstate == "22018"
    assert v.lost
    binding.rollback(v)
    assert n_of(engine, counters, "a") == 1

    again = binding.begin()
    assert again.connection.exec_driver_sql("SELECT @@SPID").scalar() == session
    assert value_of(d, run(binding, again, sql(f"SELECT n FROM {counters} WHERE name = 'a'"))) == [[1]]
    binding.rollback(again)


def test_a_call_cannot_hide_that_the_transaction_ended(
    d: Dory, engine: sa.Engine, counters: str
) -> None:
    """The call catches the error and writes on, in the transaction the
    driver began for it. The call's end notices, and so would commit."""
    binding = d._db
    v = binding.begin()
    run(binding, v, sql(f"UPDATE {counters} SET n = n + 1 WHERE name = 'a'"))

    def hides_it(session: Session) -> str:
        try:
            session.connection().exec_driver_sql("SELECT CAST('abc' AS INT)")
        except Exception:
            pass
        session.connection().exec_driver_sql(f"UPDATE {counters} SET n = 100 WHERE name = 'b'")
        return "fine"

    with pytest.raises(DoryError) as failed:
        run(binding, v, hides_it)
    assert failed.value.reason is Reason.UNSUPPORTED and v.lost
    with pytest.raises(DoryError) as refused:
        binding.commit(v)
    assert refused.value.reason is Reason.UNSUPPORTED
    assert (n_of(engine, counters, "a"), n_of(engine, counters, "b")) == (1, 5)


@pytest.mark.parametrize("statement", ["ROLLBACK", "COMMIT"])
def test_a_call_that_ends_the_transaction_in_sql_is_noticed(
    d: Dory, engine: sa.Engine, counters: str, statement: str
) -> None:
    """There is no commit guard on SQL Server: a COMMIT in a call's SQL
    commits what the transaction did so far. Dory notices at the call's end
    and fails the workflow, but cannot take the commit back."""
    binding = d._db
    v = binding.begin()
    run(binding, v, sql(f"UPDATE {counters} SET n = n + 1 WHERE name = 'a'"))
    with pytest.raises(DoryError) as failed:
        run(binding, v, lambda session: session.connection().exec_driver_sql(statement) and None)
    assert failed.value.reason is Reason.UNSUPPORTED and v.lost
    binding.rollback(v)
    assert n_of(engine, counters, "a") == (2 if statement == "COMMIT" else 1)


def test_a_lock_timeout_outside_v_is_retried(dories: Dories, engine: sa.Engine, counters: str) -> None:
    d = dories(outside_v_lock_timeout_ms=300)
    read = sql(f"SELECT n FROM {counters} WHERE name = 'a'")
    with engine.connect() as holder:
        holder.exec_driver_sql(f"UPDATE {counters} SET n = n + 1 WHERE name = 'a'")
        started = time.monotonic()
        with pytest.raises(RetryableDbError) as failed:
            run_private(d._db, read)
        assert failed.value.sqlstate == "55P03"  # native 1222, which ODBC reports as 42000
        assert time.monotonic() - started < 3
        holder.rollback()
    result = run_private(d._db, read)
    assert value_of(d, result) == [[1]]


def test_a_statement_timeout_outside_v_is_retried(dories: Dories) -> None:
    """The driver cancels the statement; the connection stays in the pool."""
    d = dories(outside_v_statement_timeout_ms=1000, engine_kwargs={"pool_size": 1, "max_overflow": 0})
    session = sql("SELECT @@SPID")
    before = run_private(d._db, session)
    started = time.monotonic()
    with pytest.raises(RetryableDbError) as failed:
        run_private(d._db, sql("WAITFOR DELAY '00:00:05'"))
    assert failed.value.sqlstate == "57014"  # the driver's HYT00
    assert time.monotonic() - started < 4
    after = run_private(d._db, session)
    assert value_of(d, after) == value_of(d, before)


def test_a_deadlock_victim_is_a_conflict(d: Dory, engine: sa.Engine, counters: str) -> None:
    """Two Vs read the row and then update it. SQL Server rolls one back
    with error 1205: a conflict to retry, 40P01. The other commits."""
    binding = d._db
    read = sql(f"SELECT n FROM {counters} WHERE name = 'a'")
    write = sql(f"UPDATE {counters} SET n = n + 1 WHERE name = 'a'")
    first, second = binding.begin(), binding.begin()
    run(binding, first, read), run(binding, second, read)
    outcome: dict[str, Any] = {}

    def update(name: str, tx: SQLServerTx) -> None:
        try:
            outcome[name] = run(binding, tx, write)
        except BaseException as exc:
            outcome[name] = exc

    threads = [threading.Thread(target=update, args=("first", first))]
    threads[0].start()
    time.sleep(0.3)
    threads.append(threading.Thread(target=update, args=("second", second)))
    threads[1].start()
    for thread in threads:
        thread.join(60)
    victims = [name for name, seen in outcome.items() if isinstance(seen, RetryableDbError)]
    assert len(victims) == 1, outcome
    assert outcome[victims[0]].sqlstate == "40P01"
    for name, tx in (("first", first), ("second", second)):
        if name in victims:
            binding.rollback(tx)
        else:
            assert isinstance(outcome[name], Result) and outcome[name].output is not None
            tx.transaction.commit()
            tx.connection.close()
    assert n_of(engine, counters, "a") == 2


# --- memory-optimized tables --------------------------------------------------

COUNTERS = "dbo.counters"


@pytest.fixture(scope="module")
def occ_url(mssql_url: str, engine: sa.Engine) -> Iterator[str]:
    """A database of its own whose table is memory-optimized, dbo.counters_m,
    read through the view dbo.counters, which carries the SERIALIZABLE hint."""
    name = f"dory_test_occ_{uuid.uuid4().hex[:8]}"
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.exec_driver_sql(f"CREATE DATABASE {name}")
        directory = conn.exec_driver_sql(
            "SELECT CAST(SERVERPROPERTY('InstanceDefaultDataPath') AS NVARCHAR(400))"
        ).scalar()
        conn.exec_driver_sql(f"ALTER DATABASE {name} ADD FILEGROUP {name}_mod CONTAINS MEMORY_OPTIMIZED_DATA")
        conn.exec_driver_sql(
            f"ALTER DATABASE {name} ADD FILE (NAME = N'{name}_mod', FILENAME = N'{directory}{name}_mod')"
            f" TO FILEGROUP {name}_mod"
        )
    url = sa.make_url(mssql_url).set(database=name).render_as_string(hide_password=False)
    own = sa.create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with own.connect() as conn:
            conn.exec_driver_sql(
                "CREATE TABLE dbo.counters_m (name NVARCHAR(32) COLLATE Latin1_General_100_BIN2 NOT NULL"
                " PRIMARY KEY NONCLUSTERED, n INT NOT NULL)"
                " WITH (MEMORY_OPTIMIZED = ON, DURABILITY = SCHEMA_AND_DATA)"
            )
            conn.exec_driver_sql("CREATE VIEW dbo.counters AS SELECT name, n FROM dbo.counters_m WITH (SERIALIZABLE)")
        own.dispose()
        yield url
    finally:
        own.dispose()
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.exec_driver_sql(f"ALTER DATABASE {name} SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
            conn.exec_driver_sql(f"DROP DATABASE {name}")


@pytest.fixture
def occ(occ_url: str, dories: Dories) -> Iterator[tuple[Dory, sa.Engine]]:
    """Dory on that database, with the rows a = 1 and b = 5, and an engine in
    autocommit to look at them from outside."""
    own = sa.create_engine(occ_url, isolation_level="AUTOCOMMIT")
    with own.connect() as conn:
        conn.exec_driver_sql("DELETE FROM dbo.counters_m")
        conn.exec_driver_sql("INSERT INTO dbo.counters_m VALUES (N'a', 1), (N'b', 5)")
    try:
        # Several Vs at once, so that they conflict with each other too.
        yield dories(occ_url, K=1000, max_concurrent_validates=4), own
    finally:
        own.dispose()


def test_memory_optimized_tables_leave_the_session_at_its_level(occ: tuple[Dory, sa.Engine]) -> None:
    """The binding notices the tables: it does not ask for SERIALIZABLE on
    the session, which SQL Server refuses for them."""
    d, _ = occ
    binding = d._db
    assert binding.optimistic is True
    v = binding.begin()
    assert v.connection.exec_driver_sql(SESSION).one()[0] == 2  # 2: read committed, the default
    assert value_of(d, run(binding, v, sql(f"SELECT n FROM {COUNTERS} WHERE name = 'a'"))) == [[1]]
    binding.rollback(v)


def test_v_commits_there_with_the_completion(occ: tuple[Dory, sa.Engine]) -> None:
    """The writes on memory-optimized tables and the workflow's row in
    dory_meta (once.py), a disk-based table, commit together. Others read
    the committed row meanwhile, and do not wait for V."""
    d, own = occ
    once, workflow_id = Once(d), f"wf-{uuid.uuid4().hex[:10]}"
    seen: list[Any] = []

    def workflow() -> str:
        data("write", sql(f"UPDATE {COUNTERS} SET n = n + 1 WHERE name = 'a'"))
        return "done"

    def look(output: str) -> str:  # in V, after its write
        seen.append(n_of(own, COUNTERS, "a"))
        return output

    for _ in range(2):
        assert run_once(once, workflow_id, workflow, finish=look) == "done"
    assert seen == [1] and n_of(own, COUNTERS, "a") == 2


def test_outside_v_nothing_is_committed_there(occ: tuple[Dory, sa.Engine]) -> None:
    d, own = occ
    binding = d._db
    earlier = sql(f"UPDATE {COUNTERS} SET n = n + 10 WHERE name = 'a'")
    result = run_private(binding, sql(f"SELECT n FROM {COUNTERS} WHERE name = 'a'"), earlier)
    assert value_of(d, result) == [[11]]
    assert n_of(own, COUNTERS, "a") == 1


def test_what_counts_as_a_write_there(occ: tuple[Dory, sa.Engine]) -> None:
    """Memory-optimized tables log only at commit: what a Data call changed is
    counted by the transaction's write set there (skip_read_only)."""
    d, own = occ

    def left(statement: str) -> object:
        return d._db.run_private([call(sql(statement))], {0})[-1].left

    assert left(f"SELECT n FROM {COUNTERS} WHERE name = 'a'") is False
    assert left(f"UPDATE {COUNTERS} SET n = 0 WHERE name = 'none'") is False
    assert left(f"UPDATE {COUNTERS} SET n = n + 1 WHERE name = 'a'") is True
    assert n_of(own, COUNTERS, "a") == 1


def test_the_optimistic_checks_are_conflicts(occ: tuple[Dory, sa.Engine]) -> None:
    """A row written since the transaction began fails the statement, at
    once (41302); a row read that another has changed since fails COMMIT
    (41305). Dory takes both as 40001."""
    d, own = occ
    binding = d._db
    first, second = binding.begin(), binding.begin()
    assert run(binding, first, sql(f"UPDATE {COUNTERS} SET n = n + 1 WHERE name = 'a'")).output is not None
    started = time.monotonic()
    with pytest.raises(RetryableDbError) as written:
        run(binding, second, sql(f"UPDATE {COUNTERS} SET n = n + 1 WHERE name = 'a'"))
    assert written.value.sqlstate == "40001" and time.monotonic() - started < 2  # no lock to wait for
    binding.rollback(first)
    binding.rollback(second)

    v = binding.begin()
    assert value_of(d, run(binding, v, sql(f"SELECT n FROM {COUNTERS} WHERE name = 'a'"))) == [[1]]
    with own.connect() as conn:
        conn.exec_driver_sql("UPDATE dbo.counters_m SET n = 100 WHERE name = 'a'")
    assert run(binding, v, sql(f"UPDATE {COUNTERS} SET n = n + 1 WHERE name = 'b'")).output is not None
    with pytest.raises(VAborted) as read:
        binding.commit(v)
    assert read.value.sqlstate == "40001"
    assert n_of(own, COUNTERS, "b") == 5


def test_a_statement_error_fails_the_workflow_there(occ: tuple[Dory, sa.Engine]) -> None:
    """There is no savepoint to undo the call alone, so its error is not a
    result as on disk-based tables: the whole transaction goes."""
    d, own = occ
    binding = d._db
    v = binding.begin()
    assert run(binding, v, sql(f"UPDATE {COUNTERS} SET n = 7 WHERE name = 'b'")).output is not None
    with pytest.raises(DoryError) as failed:
        run(binding, v, sql(f"INSERT INTO {COUNTERS} (name, n) VALUES (N'a', 9)"))
    assert failed.value.reason is Reason.UNSUPPORTED and "no savepoints" in str(failed.value)
    assert v.transaction.is_active is False
    binding.rollback(v)
    assert n_of(own, COUNTERS, "b") == 5


def test_a_handle_there_takes_effect_when_its_call_returns(occ: tuple[Dory, sa.Engine]) -> None:
    """There is no savepoint to release there: a call's bindings take effect
    when it returns. The first call keeps a's value under a handle, another
    transaction moves a from 1 to 11 while the LLM runs, and the second call
    writes the value its own transaction holds into b: 11 in the private
    transaction and in V, which commits at once."""
    d, own = occ
    seen: list[int] = []

    def read(session: Session) -> Any:
        n = int(session.execute(sa.text(f"SELECT n FROM {COUNTERS} WHERE name = 'a'")).scalar_one())
        seen.append(n)
        handle_id = f"a_{dory.data_call_number()}"
        dory.bind(handle_id, n)
        return {"a": {"$ref": handle_id}}

    def write(session: Session, ref: Any) -> Any:
        value = dory.bound(ref["$ref"])
        session.execute(sa.text(f"UPDATE {COUNTERS} SET n = :n WHERE name = 'b'"), {"n": value})
        return {}

    def model(ref: Any) -> Any:
        with own.connect() as conn:
            conn.exec_driver_sql("UPDATE dbo.counters_m SET n = n + 10 WHERE name = 'a'")
        return ref

    def workflow() -> str:
        a = data("read", read)
        data("write", write, reason("model", model, a["a"]))
        return "done"

    assert run_workflow(d, workflow) == "done"
    assert seen == [1, 11, 11]  # speculate, the write's private transaction, V
    assert n_of(own, COUNTERS, "b") == 11


def test_workflows_that_contend_there_lose_no_update(occ: tuple[Dory, sa.Engine]) -> None:
    """Four workflows read the counter in one Data call and write it plus one
    in the next. Validate and repair on the engine's optimistic checks give
    what four workflows one after another give."""
    d, own = occ

    def read(session: Session) -> int:
        return int(session.execute(sa.text(f"SELECT n FROM {COUNTERS} WHERE name = 'a'")).scalar_one())

    def write(session: Session, n: int) -> int:
        session.execute(sa.text(f"UPDATE {COUNTERS} SET n = :n WHERE name = 'a'"), {"n": n + 1})
        return n + 1

    def bump() -> int:
        return int(data("write", write, data("read", read)))

    results: list[Any] = []

    def one() -> None:
        try:
            results.append(run_workflow(d, bump))
        except BaseException as exc:  # shown by the assertion below
            results.append(exc)

    threads = [threading.Thread(target=one) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(120)
    assert sorted(results, key=str) == [2, 3, 4, 5]
    assert n_of(own, COUNTERS, "a") == 5
