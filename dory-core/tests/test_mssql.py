"""The Dory core on SQL Server (dory/_mssql.py): the database binding and
the workflow status, called directly.

What is specific to SQL Server and tested here: a business transaction's
session settings, errors told apart by their number, a transaction that an
error or the step's own SQL ended (never committed, the workflow fails),
progress read from Change Tracking, dory_meta.workflow_status in T-SQL, and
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

from conftest import Runtimes, drop_schema
from dory import DoryRuntime
from dory import _mssql as mssql
from dory import _runtime as dory
from dory._binding import BusinessTx, DatabaseBinding
from dory._errors import DoryError, Reason, RetryableDbError, ValidationConflict
from dory._status import BudgetKind
from dory._types import (
    Invocation,
    Outcome,
    RetryPolicy,
    StepCall,
    StepKey,
    StepKind,
    StepResult,
    WorkflowStatus,
)

Step = Callable[[Session], Any]


def call(step_id: int = 0) -> StepCall:
    return StepCall(
        StepKey(step_id, "step"), StepKind.DB, "step", None, b"", Invocation(lambda: None, (), {})
    )


def run(binding: DatabaseBinding, tx: BusinessTx, step: Step) -> StepResult:
    return binding.run_in_savepoint(tx, call(), step)


def sql(statement: str, **params: Any) -> Step:
    """A db step that runs one statement and returns its rows, if any."""

    def step(session: Session) -> Any:
        result = session.execute(sa.text(statement), params)
        return [list(row) for row in result] if result.returns_rows else result.rowcount

    return step


def value_of(runtime: DoryRuntime, result: StepResult) -> Any:
    assert result.output is not None, result.error
    return runtime._canon.decode(result.output)


def n_of(engine: sa.Engine, table: str, name: str) -> Optional[int]:
    with engine.connect() as conn:
        return conn.execute(sa.text(f"SELECT n FROM {table} WHERE name = :name"), {"name": name}).scalar()


def wid() -> str:
    return f"wf-{uuid.uuid4().hex[:10]}"


# --- a business transaction ---------------------------------------------------

SESSION = (
    "SELECT transaction_isolation_level, lock_timeout FROM sys.dm_exec_sessions"
    " WHERE session_id = @@SPID"
)


def test_a_business_transaction_sets_its_session_up(runtimes: Runtimes) -> None:
    """SERIALIZABLE; outside V the configured timeouts, in V none, also on
    a connection that a transaction outside V used before."""
    runtime = runtimes(
        engine_kwargs={"pool_size": 1, "max_overflow": 0},
        outside_v_lock_timeout_ms=1500,
        outside_v_statement_timeout_ms=2500,
    )
    binding = runtime._binding
    assert binding.optimistic is False  # no memory-optimized tables here
    outside = binding.begin(outside_v=True)
    level, lock_timeout = outside.connection.exec_driver_sql(SESSION).one()
    assert (level, lock_timeout) == (4, 1500)  # 4: serializable
    assert outside.connection.connection.dbapi_connection.timeout == 3  # whole seconds, rounded up
    assert outside.txid is not None and outside.snapshot is not None
    session = outside.connection.exec_driver_sql("SELECT @@SPID").scalar()
    binding.rollback(outside)

    v = binding.begin()
    assert v.connection.exec_driver_sql("SELECT @@SPID").scalar() == session
    assert tuple(v.connection.exec_driver_sql(SESSION).one()) == (4, -1)
    assert v.connection.connection.dbapi_connection.timeout == 0
    binding.rollback(v)


def test_commit_writes_the_outcome_with_the_business_writes(
    runtime: DoryRuntime, engine: sa.Engine, counters: str
) -> None:
    binding, status = runtime._binding, runtime._status
    execution = status.init_workflow(wid(), "wf", b"input", "e1").execution
    assert execution is not None
    v = binding.begin()
    assert run(binding, v, sql(f"UPDATE {counters} SET n = n + 1 WHERE name = 'a'")).output is not None
    assert value_of(runtime, run(binding, v, sql(f"SELECT n FROM {counters} WHERE name = 'a'"))) == [[2]]
    assert n_of(engine, counters, "b") == 5  # 'a' is locked by V until it ends
    binding.commit(v, execution, WorkflowStatus.SUCCESS, Outcome("output", b"done"))
    assert n_of(engine, counters, "a") == 2
    again = status.init_workflow(execution.workflow_id, "wf", b"input", "e2")
    assert again.status is WorkflowStatus.SUCCESS and again.outcome == Outcome("output", b"done")


def test_outside_v_nothing_is_committed(runtime: DoryRuntime, engine: sa.Engine, counters: str) -> None:
    """A step outside V sees the earlier steps' writes, and all is rolled back."""
    binding = runtime._binding
    earlier = sql(f"UPDATE {counters} SET n = n + 10 WHERE name = 'a'")
    result, snapshot = binding.run_outside_v(
        [call(0)], call(1), lambda c: earlier if c.key.step_id == 0 else sql(f"SELECT n FROM {counters} WHERE name = 'a'")
    )
    assert value_of(runtime, result) == [[11]]
    assert snapshot is not None
    assert n_of(engine, counters, "a") == 1


def test_a_step_outside_v_says_whether_it_changed_rows(
    runtime: DoryRuntime, engine: sa.Engine, counters: str
) -> None:
    """The binding counts the transaction's log records around the step,
    after its savepoint is set: a read under an update lock and an update of
    no row change nothing, an update does (StepResult.effect)."""
    binding = runtime._binding

    def effect(statement: str) -> object:
        return binding.run_outside_v([], call(0), lambda c: sql(statement)).result.effect

    assert effect(f"SELECT n FROM {counters} WITH (UPDLOCK) WHERE name = 'a'") is False
    assert effect(f"UPDATE {counters} SET n = 0 WHERE name = 'none'") is False
    assert effect(f"UPDATE {counters} SET n = n + 1 WHERE name = 'a'") is True

    def nested(statement: str, rollback: bool = False) -> Step:
        """The statement in a savepoint of the step's own, as an application
        session that joins the step sets: SQL Server logs a record for
        SAVE TRANSACTION, and for a rollback to it, which do not count."""

        def step(session: Session) -> Any:
            savepoint = session.begin_nested()
            session.execute(sa.text(statement))
            savepoint.rollback() if rollback else savepoint.commit()
            return "done"

        return step

    def effect_of(step: Step) -> object:
        return binding.run_outside_v([], call(0), lambda c: step).result.effect

    read = f"SELECT n FROM {counters} WHERE name = 'a'"
    assert effect_of(nested(read)) is False
    assert effect_of(nested(read, rollback=True)) is False
    assert effect_of(nested(f"UPDATE {counters} SET n = n + 1 WHERE name = 'a'")) is True
    assert n_of(engine, counters, "a") == 1


# --- errors -------------------------------------------------------------------


def test_a_statement_error_is_the_steps_result(runtime: DoryRuntime, engine: sa.Engine, counters: str) -> None:
    """A unique violation fails the statement only: the savepoint is rolled
    back, the result is the error, and the transaction goes on."""
    binding = runtime._binding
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
    # The step's own write went with its savepoint; the earlier step's stayed.
    assert value_of(runtime, run(binding, v, sql(f"SELECT name, n FROM {counters} ORDER BY name"))) == [
        ["a", 2], ["b", 5]
    ]
    # The same error again gives an equal result, which is what validate compares.
    assert run(binding, v, write_then_collide).same_as(first)
    binding.rollback(v)
    assert n_of(engine, counters, "a") == 1


def test_an_error_that_ends_the_transaction_fails_the_workflow(
    runtimes: Runtimes, engine: sa.Engine, counters: str
) -> None:
    """A failed conversion rolls back the whole transaction on SQL Server.
    The earlier step's write is gone, so the step's error cannot be a
    result: UNSUPPORTED. Nothing is committed and the connection is reused."""
    runtime = runtimes(engine_kwargs={"pool_size": 1, "max_overflow": 0})
    binding = runtime._binding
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
    assert value_of(runtime, run(binding, again, sql(f"SELECT n FROM {counters} WHERE name = 'a'"))) == [[1]]
    binding.rollback(again)


def test_a_step_cannot_hide_that_the_transaction_ended(
    runtime: DoryRuntime, engine: sa.Engine, counters: str
) -> None:
    """The step catches the error and writes on, in the transaction the
    driver began for it. The step's end notices, and so would commit."""
    binding, status = runtime._binding, runtime._status
    execution = status.init_workflow(wid(), "wf", b"input", "e1").execution
    assert execution is not None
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
        binding.commit(v, execution, WorkflowStatus.SUCCESS, Outcome("output", b"done"))
    assert refused.value.reason is Reason.UNSUPPORTED
    assert (n_of(engine, counters, "a"), n_of(engine, counters, "b")) == (1, 5)
    assert status.init_workflow(execution.workflow_id, "wf", b"input", "e2").status is WorkflowStatus.PENDING


@pytest.mark.parametrize("statement", ["ROLLBACK", "COMMIT"])
def test_a_step_that_ends_the_transaction_in_sql_is_noticed(
    runtime: DoryRuntime, engine: sa.Engine, counters: str, statement: str
) -> None:
    """There is no commit guard on SQL Server: a COMMIT in a step's SQL
    commits what the transaction did so far. Dory notices at the step's end
    and fails the workflow, but cannot take the commit back."""
    binding = runtime._binding
    v = binding.begin()
    run(binding, v, sql(f"UPDATE {counters} SET n = n + 1 WHERE name = 'a'"))
    with pytest.raises(DoryError) as failed:
        run(binding, v, lambda session: session.connection().exec_driver_sql(statement) and None)
    assert failed.value.reason is Reason.UNSUPPORTED and v.lost
    binding.rollback(v)
    assert n_of(engine, counters, "a") == (2 if statement == "COMMIT" else 1)


def test_a_lock_timeout_outside_v_is_retried(runtimes: Runtimes, engine: sa.Engine, counters: str) -> None:
    runtime = runtimes(outside_v_lock_timeout_ms=300)
    read = sql(f"SELECT n FROM {counters} WHERE name = 'a'")
    with engine.connect() as holder:
        holder.exec_driver_sql(f"UPDATE {counters} SET n = n + 1 WHERE name = 'a'")
        started = time.monotonic()
        with pytest.raises(RetryableDbError) as failed:
            runtime._binding.run_outside_v([], call(), lambda c: read)
        assert failed.value.sqlstate == "55P03"  # native 1222, which ODBC reports as 42000
        assert time.monotonic() - started < 3
        holder.rollback()
    result, _ = runtime._binding.run_outside_v([], call(), lambda c: read)
    assert value_of(runtime, result) == [[1]]


def test_a_statement_timeout_outside_v_is_retried(runtimes: Runtimes) -> None:
    """The driver cancels the statement; the connection stays in the pool."""
    runtime = runtimes(outside_v_statement_timeout_ms=1000, engine_kwargs={"pool_size": 1, "max_overflow": 0})
    session = sql("SELECT @@SPID")
    before, _ = runtime._binding.run_outside_v([], call(), lambda c: session)
    started = time.monotonic()
    with pytest.raises(RetryableDbError) as failed:
        runtime._binding.run_outside_v([], call(), lambda c: sql("WAITFOR DELAY '00:00:05'"))
    assert failed.value.sqlstate == "57014"  # the driver's HYT00
    assert time.monotonic() - started < 4
    after, _ = runtime._binding.run_outside_v([], call(), lambda c: session)
    assert value_of(runtime, after) == value_of(runtime, before)


def test_a_deadlock_victim_is_a_conflict(runtime: DoryRuntime, engine: sa.Engine, counters: str) -> None:
    """Two Vs read the row and then update it. SQL Server rolls one back
    with error 1205: a conflict to retry, 40P01. The other commits."""
    binding = runtime._binding
    read = sql(f"SELECT n FROM {counters} WHERE name = 'a'")
    write = sql(f"UPDATE {counters} SET n = n + 1 WHERE name = 'a'")
    first, second = binding.begin(), binding.begin()
    run(binding, first, read), run(binding, second, read)
    outcome: dict[str, Any] = {}

    def update(name: str, tx: BusinessTx) -> None:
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
            assert isinstance(outcome[name], StepResult) and outcome[name].output is not None
            tx.transaction.commit()
            tx.connection.close()
    assert n_of(engine, counters, "a") == 2


# --- progress -----------------------------------------------------------------


def test_progress_is_a_commit_on_a_tracked_table(
    runtime: DoryRuntime, engine: sa.Engine, schema: str, counters: str
) -> None:
    binding, status = runtime._binding, runtime._status
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {schema}.untracked (id INT NOT NULL PRIMARY KEY, n INT NOT NULL)")
        conn.exec_driver_sql(f"INSERT INTO {schema}.untracked VALUES (1, 0)")
    assert binding.tracks_progress
    v = binding.begin()
    snapshot = v.snapshot
    assert snapshot is not None
    assert binding.committed_since(snapshot) is False

    run(binding, v, sql(f"UPDATE {counters} SET n = n + 1 WHERE name = 'a'"))
    assert binding.committed_since(snapshot) is False  # V's own, uncommitted
    binding.rollback(v)
    assert binding.committed_since(snapshot) is False  # rolled back

    with engine.begin() as conn:
        conn.exec_driver_sql(f"UPDATE {schema}.untracked SET n = n + 1")
    assert binding.committed_since(snapshot) is False  # a table Change Tracking does not see

    execution = status.init_workflow(wid(), "wf", b"input", "e1").execution
    assert execution is not None
    status.reserve(execution, BudgetKind.ATTEMPT)
    assert binding.committed_since(snapshot) is False  # Dory's own status updates

    with engine.begin() as conn:
        conn.exec_driver_sql(f"UPDATE {counters} SET n = n + 1 WHERE name = 'b'")
    assert binding.committed_since(snapshot) is True
    later = binding.begin()
    assert later.snapshot is not None and int(later.snapshot) > int(snapshot)
    assert binding.committed_since(later.snapshot) is False
    binding.rollback(later)


def test_without_change_tracking_dory_counts(mssql_url: str, engine: sa.Engine, runtimes: Runtimes) -> None:
    """A database with Change Tracking off: no snapshots, so the lifecycle
    falls back to its limits, as on SQLite."""
    name = f"dory_test_plain_{uuid.uuid4().hex[:8]}"
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.exec_driver_sql(f"CREATE DATABASE {name}")
    try:
        runtime = runtimes(sa.make_url(mssql_url).set(database=name).render_as_string(hide_password=False))
        binding = runtime._binding
        assert binding.tracks_progress is False
        v = binding.begin()
        assert v.snapshot is None and v.txid is not None
        assert binding.committed_since(v.snapshot) is None
        binding.rollback(v)
        runtime.destroy()
    finally:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.exec_driver_sql(f"ALTER DATABASE {name} SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
            conn.exec_driver_sql(f"DROP DATABASE {name}")


# --- dory_meta.workflow_status ------------------------------------------------


def test_a_workflow_is_taken_over_by_its_newest_execution(runtime: DoryRuntime) -> None:
    status = runtime._status
    workflow = wid()
    first = status.init_workflow(workflow, "wf", b"input", "e1")
    assert first.status is WorkflowStatus.PENDING and first.execution is not None
    status.check_owner(first.execution)
    second = status.init_workflow(workflow, "wf", b"input", "e2")
    assert second.execution is not None
    status.check_owner(second.execution)
    with pytest.raises(DoryError) as lost:
        status.check_owner(first.execution)
    assert lost.value.reason is Reason.LOST_OWNERSHIP
    with pytest.raises(DoryError) as mismatch:
        status.init_workflow(workflow, "wf", b"another input", "e3")
    assert mismatch.value.reason is Reason.INPUT_MISMATCH
    assert status.resolve_commit(second.execution) is None  # PENDING and owned: V did not commit


def test_workflow_ids_are_compared_exactly(runtime: DoryRuntime) -> None:
    """The database's default collation ignores case; these keys do not."""
    status = runtime._status
    base = wid()
    lower = status.init_workflow(base + "-a", "wf", b"one", "e1")
    upper = status.init_workflow(base + "-A", "wf", b"two", "e1")  # INPUT_MISMATCH if they were one row
    assert lower.execution is not None and upper.execution is not None
    status.check_owner(lower.execution), status.check_owner(upper.execution)
    with pytest.raises(DoryError) as too_long:
        status.init_workflow("w" * (mssql.MAX_WORKFLOW_ID + 1), "wf", b"input", "e1")
    assert too_long.value.reason is Reason.UNSUPPORTED


def test_budgets_and_the_deadline(runtimes: Runtimes) -> None:
    status = runtimes(max_attempts=2, max_step_executions=1)._status
    execution = status.init_workflow(wid(), "wf", b"input", "e1").execution
    assert execution is not None
    status.reserve(execution, BudgetKind.ATTEMPT)
    status.reserve(execution, BudgetKind.ATTEMPT)
    status.reserve(execution, BudgetKind.STEP_EXECUTION)
    for kind in (BudgetKind.ATTEMPT, BudgetKind.STEP_EXECUTION):
        with pytest.raises(DoryError) as exhausted:
            status.reserve(execution, kind)
        assert exhausted.value.reason is Reason.BUDGET_EXHAUSTED

    late = runtimes(deadline_seconds=0.4)._status
    execution = late.init_workflow(wid(), "wf", b"input", "e1").execution
    assert execution is not None
    late.reserve(execution, BudgetKind.ATTEMPT)
    time.sleep(0.6)
    with pytest.raises(DoryError) as expired:
        late.reserve(execution, BudgetKind.ATTEMPT)
    assert expired.value.reason is Reason.DEADLINE_EXCEEDED


def test_cancel_and_recorded_errors(runtime: DoryRuntime) -> None:
    status = runtime._status
    cancelled = status.init_workflow(wid(), "wf", b"input", "e1").execution
    assert cancelled is not None
    assert runtime.cancel(cancelled.workflow_id) is WorkflowStatus.CANCELLED
    with pytest.raises(DoryError) as refused:
        status.reserve(cancelled, BudgetKind.ATTEMPT)
    assert refused.value.reason is Reason.CANCELLED
    assert status.init_workflow(cancelled.workflow_id, "wf", b"input", "e2").status is WorkflowStatus.CANCELLED

    failed = status.init_workflow(wid(), "wf", b"input", "e1").execution
    assert failed is not None
    status.record_error(failed, Reason.BUDGET_EXHAUSTED)
    again = status.init_workflow(failed.workflow_id, "wf", b"input", "e2")
    assert (again.status, again.error_reason, again.outcome) == (
        WorkflowStatus.ERROR, Reason.BUDGET_EXHAUSTED, None
    )
    assert runtime.cancel(failed.workflow_id) is WorkflowStatus.ERROR  # finished: left as it is


def test_executions_that_start_together_take_the_row_one_at_a_time(runtime: DoryRuntime, engine: sa.Engine) -> None:
    status = runtime._status
    workflow = wid()
    barrier = threading.Barrier(8)
    seen: list[Any] = []

    def start(n: int) -> None:
        barrier.wait()
        try:
            seen.append(status.init_workflow(workflow, "wf", b"input", f"e{n}"))
        except BaseException as exc:
            seen.append(exc)

    threads = [threading.Thread(target=start, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert all(getattr(result, "status", None) is WorkflowStatus.PENDING for result in seen), seen
    with engine.connect() as conn:
        rows = conn.execute(
            sa.text("SELECT COUNT(*) FROM dory_meta.workflow_status WHERE workflow_id = :workflow"),
            {"workflow": workflow},
        ).scalar()
    assert rows == 1


def test_a_row_that_stays_locked_leaves_the_outcome_unknown(runtimes: Runtimes, engine: sa.Engine) -> None:
    """Another session holds the workflow's row, as a V would whose COMMIT
    acknowledgement was lost. A new execution waits resolve_timeout_seconds
    for it and then gives up with UNKNOWN_OUTCOME."""
    runtime = runtimes(resolve_timeout_seconds=0.5)
    status = runtime._status
    workflow = wid()
    execution = status.init_workflow(workflow, "wf", b"input", "e1").execution
    assert execution is not None
    with engine.connect() as holder:
        holder.execute(
            sa.text(
                "UPDATE dory_meta.workflow_status SET attempts_used = attempts_used"
                " WHERE workflow_id = :workflow"
            ),
            {"workflow": workflow},
        )
        for attempt in (
            lambda: status.init_workflow(workflow, "wf", b"input", "e2"),
            lambda: status.resolve_commit(execution),
        ):
            started = time.monotonic()
            with pytest.raises(DoryError) as unknown:
                attempt()
            assert unknown.value.reason is Reason.UNKNOWN_OUTCOME
            assert time.monotonic() - started < 5
        holder.rollback()
    status.check_owner(execution)  # the row is free again, and still e1's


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
def occ(occ_url: str, runtimes: Runtimes) -> Iterator[tuple[DoryRuntime, sa.Engine]]:
    """A runtime on that database, with the rows a = 1 and b = 5, and an
    engine in autocommit to look at them from outside. Dory counts there, so
    the limits are set out of the tests' way."""
    own = sa.create_engine(occ_url, isolation_level="AUTOCOMMIT")
    with own.connect() as conn:
        conn.exec_driver_sql("DELETE FROM dbo.counters_m")
        conn.exec_driver_sql("INSERT INTO dbo.counters_m VALUES (N'a', 1), (N'b', 5)")
    try:
        yield runtimes(occ_url, max_validations=1000, max_step_deviations=1000, max_step_executions=1000), own
    finally:
        own.dispose()


def test_memory_optimized_tables_leave_the_session_at_its_level(occ: tuple[DoryRuntime, sa.Engine]) -> None:
    """The binding notices the tables: it does not ask for SERIALIZABLE on
    the session, which SQL Server refuses for them, and does not read
    progress from Change Tracking, which does not see them."""
    runtime, _ = occ
    binding = runtime._binding
    assert binding.optimistic is True and binding.tracks_progress is False
    v = binding.begin()
    assert v.connection.exec_driver_sql(SESSION).one()[0] == 2  # 2: read committed, the default
    assert value_of(runtime, run(binding, v, sql(f"SELECT n FROM {COUNTERS} WHERE name = 'a'"))) == [[1]]
    assert binding.committed_since(v.snapshot) is None
    binding.rollback(v)


def test_v_commits_there_with_the_outcome(occ: tuple[DoryRuntime, sa.Engine]) -> None:
    """The business writes on memory-optimized tables and the outcome in
    dory_meta, a disk-based table, commit together."""
    runtime, own = occ
    binding, status = runtime._binding, runtime._status
    execution = status.init_workflow(wid(), "wf", b"input", "e1").execution
    assert execution is not None
    v = binding.begin()
    assert run(binding, v, sql(f"UPDATE {COUNTERS} SET n = n + 1 WHERE name = 'a'")).output is not None
    assert value_of(runtime, run(binding, v, sql(f"SELECT n FROM {COUNTERS} WHERE name = 'a'"))) == [[2]]
    assert n_of(own, COUNTERS, "a") == 1  # others read the committed row, and do not wait for V
    binding.commit(v, execution, WorkflowStatus.SUCCESS, Outcome("output", b"done"))
    assert n_of(own, COUNTERS, "a") == 2
    again = status.init_workflow(execution.workflow_id, "wf", b"input", "e2")
    assert again.status is WorkflowStatus.SUCCESS and again.outcome == Outcome("output", b"done")


def test_outside_v_nothing_is_committed_there(occ: tuple[DoryRuntime, sa.Engine]) -> None:
    runtime, own = occ
    binding = runtime._binding
    earlier = sql(f"UPDATE {COUNTERS} SET n = n + 10 WHERE name = 'a'")
    result, _ = binding.run_outside_v(
        [call(0)], call(1), lambda c: earlier if c.key.step_id == 0 else sql(f"SELECT n FROM {COUNTERS} WHERE name = 'a'")
    )
    assert value_of(runtime, result) == [[11]]
    assert n_of(own, COUNTERS, "a") == 1


def test_a_step_outside_v_says_whether_it_changed_rows_there(occ: tuple[DoryRuntime, sa.Engine]) -> None:
    """Memory-optimized tables log only at commit: the binding counts the
    transaction's write set there."""
    runtime, own = occ
    binding = runtime._binding

    def effect(statement: str) -> object:
        return binding.run_outside_v([], call(0), lambda c: sql(statement)).result.effect

    assert effect(f"SELECT n FROM {COUNTERS} WHERE name = 'a'") is False
    assert effect(f"UPDATE {COUNTERS} SET n = 0 WHERE name = 'none'") is False
    assert effect(f"UPDATE {COUNTERS} SET n = n + 1 WHERE name = 'a'") is True
    assert n_of(own, COUNTERS, "a") == 1


def test_the_optimistic_checks_are_conflicts(occ: tuple[DoryRuntime, sa.Engine]) -> None:
    """A row written since the transaction began fails the statement, at
    once (41302); a row read that another has changed since fails COMMIT
    (41305). Dory takes both as 40001."""
    runtime, own = occ
    binding, status = runtime._binding, runtime._status
    first, second = binding.begin(), binding.begin()
    assert run(binding, first, sql(f"UPDATE {COUNTERS} SET n = n + 1 WHERE name = 'a'")).output is not None
    started = time.monotonic()
    with pytest.raises(RetryableDbError) as written:
        run(binding, second, sql(f"UPDATE {COUNTERS} SET n = n + 1 WHERE name = 'a'"))
    assert written.value.sqlstate == "40001" and time.monotonic() - started < 2  # no lock to wait for
    binding.rollback(first)
    binding.rollback(second)

    execution = status.init_workflow(wid(), "wf", b"input", "e1").execution
    assert execution is not None
    v = binding.begin()
    assert value_of(runtime, run(binding, v, sql(f"SELECT n FROM {COUNTERS} WHERE name = 'a'"))) == [[1]]
    with own.connect() as conn:
        conn.exec_driver_sql("UPDATE dbo.counters_m SET n = 100 WHERE name = 'a'")
    assert run(binding, v, sql(f"UPDATE {COUNTERS} SET n = n + 1 WHERE name = 'b'")).output is not None
    with pytest.raises(ValidationConflict) as read:
        binding.commit(v, execution, WorkflowStatus.SUCCESS, Outcome("output", b"done"))
    assert read.value.sqlstate == "40001"
    assert n_of(own, COUNTERS, "b") == 5


def test_a_statement_error_fails_the_workflow_there(occ: tuple[DoryRuntime, sa.Engine]) -> None:
    """There is no savepoint to undo the step alone, so its error is not a
    result as on disk-based tables: the whole transaction goes."""
    runtime, own = occ
    binding = runtime._binding
    v = binding.begin()
    assert run(binding, v, sql(f"UPDATE {COUNTERS} SET n = 7 WHERE name = 'b'")).output is not None
    with pytest.raises(DoryError) as failed:
        run(binding, v, sql(f"INSERT INTO {COUNTERS} (name, n) VALUES (N'a', 9)"))
    assert failed.value.reason is Reason.UNSUPPORTED and "no savepoints" in str(failed.value)
    assert v.transaction.is_active is False
    binding.rollback(v)
    assert n_of(own, COUNTERS, "b") == 5


def test_a_business_error_cannot_be_committed_there(occ: tuple[DoryRuntime, sa.Engine]) -> None:
    """A business error undoes the workflow's writes with a savepoint (§8.4)."""
    runtime, _ = occ
    binding = runtime._binding
    v = binding.begin()
    binding.savepoint(v, "start")
    assert v.savepoints == {}
    with pytest.raises(DoryError) as failed:
        binding.rollback_to_savepoint(v, "start")
    assert failed.value.reason is Reason.UNSUPPORTED and v.active is False


def test_a_handle_there_takes_effect_when_its_step_returns(
    occ_url: str, occ: tuple[DoryRuntime, sa.Engine]
) -> None:
    """There is no savepoint to release there: a step's bindings take
    effect when it returns. The first step keeps a's value under a handle,
    another transaction moves a from 1 to 11 while the model runs, and the
    second step writes the value its own transaction holds into b: 11 in
    the transaction outside V and in V, which commits at once; the export
    gives the caller V's value."""
    runtime, own = occ
    seen: list[int] = []

    def read(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        n = int(session.execute(sa.text(f"SELECT n FROM {COUNTERS} WHERE name = 'a'")).scalar_one())
        seen.append(n)
        handle_id = f"a_{dory.db_step_number()}"
        dory.bind(handle_id, n)
        return {"a": {"$ref": handle_id}}

    def write(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        value = dory.bound(args[0]["$ref"])
        session.execute(sa.text(f"UPDATE {COUNTERS} SET n = :n WHERE name = 'b'"), {"n": value})
        return {}

    def model(ref: Any) -> Any:
        if not seen[1:]:
            with own.connect() as conn:
                conn.exec_driver_sql("UPDATE dbo.counters_m SET n = n + 10 WHERE name = 'a'")
        return ref

    def workflow() -> str:
        a = dory.run_db_step("read", read, (), {}, occ_url)
        ref = dory.run_compute_step("model", {}, model, (a["a"],), {}, RetryPolicy())
        dory.run_db_step("write", write, (ref,), {}, occ_url)
        return "b is {{a_1}}"

    def export(output: Any, env: Any) -> Any:
        return output.replace("{{a_1}}", str(env["a_1"]))

    assert runtime.run(wid(), uuid.uuid4().hex, "wf", workflow, (), {}, {"export": export}) == "b is 11"
    assert seen == [1, 11, 11]  # prepare, the write's transaction, V
    assert n_of(own, COUNTERS, "b") == 11


def test_workflows_that_contend_there_lose_no_update(occ_url: str, occ: tuple[DoryRuntime, sa.Engine]) -> None:
    """Four workflows read the counter in one db step and write it plus one
    in the next. Validate and repair on the engine's optimistic checks give
    what four workflows one after another give."""
    runtime, own = occ

    def read(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> int:
        return int(session.execute(sa.text(f"SELECT n FROM {COUNTERS} WHERE name = 'a'")).scalar_one())

    def write(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> int:
        session.execute(sa.text(f"UPDATE {COUNTERS} SET n = :n WHERE name = 'a'"), {"n": args[0] + 1})
        return int(args[0] + 1)

    def bump() -> int:
        n = dory.run_db_step("read", read, (), {}, occ_url)
        return int(dory.run_db_step("write", write, (n,), {}, occ_url))

    results: list[Any] = []

    def one() -> None:
        try:
            results.append(runtime.run(wid(), uuid.uuid4().hex, "bump", bump, (), {}))
        except BaseException as exc:  # shown by the assertion below
            results.append(exc)

    threads = [threading.Thread(target=one) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(120)
    assert sorted(results, key=str) == [2, 3, 4, 5]
    assert n_of(own, COUNTERS, "a") == 5
