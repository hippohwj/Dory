"""Progress (dory/_progress.py): on PostgreSQL Dory tells contention from a
step that is not deterministic by whether anyone committed on the database.

A hot counter that another session keeps incrementing makes a workflow's
read deviate again and again; the workflow validates past the old limits (5
validates, 3 deviations of a step) for as long as the other session commits,
then commits on top of its increments. A step whose result changes though
nothing was committed fails at once with NONDETERMINISTIC_STEP. A validate
that keeps failing while nothing is committed ends with STALLED, but not
when others commit during repairs that call a model, between the Vs, and an
explicit max_validations still caps an attempt. On SQLite, which has no
snapshots, Dory counts as before.

While others commit, nothing above ends a round of validate and repair
that reuses every compute step: such a round reserves no budget. Dory
checks the deadline on every round, so the workflow fails with
DEADLINE_EXCEEDED there, with nothing committed.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from conftest import Business, Events, in_order, start_dbos
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from dory._attempt import Attempt
from dory._binding import DatabaseBinding
from dory._errors import DoryError, Reason, ValidationConflict


@pytest.fixture
def pg_start(pg_business: Business, tenant: str, tmp_path: Path) -> Iterator[Callable[..., None]]:
    """Start DBOS on PostgreSQL with the test's own Dory settings."""
    yield lambda **dory: start_dbos(pg_business, tenant, tmp_path, **dory)
    DBOS.destroy(destroy_registry=True)


def conflicted(self: Attempt, memo: Any) -> Any:
    """validate as if V began and then failed with a serialization failure."""
    self.v_snapshot = "taken"
    raise ValidationConflict("40001")


def run(workflow: Any, *args: Any) -> tuple[str, Any]:
    wid = f"progress-{uuid.uuid4().hex[:8]}"
    with SetWorkflowID(wid):
        return wid, workflow(*args)


def test_others_committing_is_contention(
    pg_start: Callable[..., None], pg_business: Business, events: Events
) -> None:
    # No wait after a conflict outside V (test_lock_backoff.py has it): the
    # other session's two seconds are to hold more validates than the old limits.
    pg_start(outside_v_lock_backoff_seconds=0)
    table = f"{pg_business.prefix}counter"
    with pg_business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {table} (id int PRIMARY KEY, n int NOT NULL)")
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES (1, 0)")
    ds = SQLAlchemyDatasource.create(pg_business.url)

    @ds.transaction()
    def read() -> int:
        return int(ds.sql_session().execute(sa.text(f"SELECT n FROM {table} WHERE id = 1")).scalar_one())

    @ds.transaction()
    def write(n: int) -> None:
        ds.sql_session().execute(sa.text(f"UPDATE {table} SET n = :n WHERE id = 1"), {"n": n})

    @DBOS.workflow(dory=True)
    def bump() -> int:
        n = read()
        write(n + 1)
        return n + 1

    DBOS.launch()
    stop, others = threading.Event(), [0]

    def increment() -> None:  # another session, committing all the time
        while not stop.is_set():
            with pg_business.engine.begin() as conn:
                conn.exec_driver_sql(f"UPDATE {table} SET n = n + 1 WHERE id = 1")
            others[0] += 1
            time.sleep(0.01)

    other = threading.Thread(target=increment)
    other.start()
    threading.Timer(2.0, stop.set).start()
    try:
        wid, value = run(bump)
    finally:
        stop.set()
        other.join()
    story = events.of(wid)
    validates = sum(e.endswith("VALIDATE begin V") for e in story)
    deviations = sum("roll back V" in e for e in story)
    assert deviations > 3 and validates > 5, story  # past both old limits
    assert any("others committed since it read" in e for e in story)
    with pg_business.engine.connect() as conn:
        final = conn.exec_driver_sql(f"SELECT n FROM {table} WHERE id = 1").scalar_one()
    assert final == others[0] + 1 == value  # on top of every other increment


def test_a_step_that_changes_with_nothing_committed_fails_at_once(
    pg_dbos: None, pg_business: Business, events: Events
) -> None:
    ds = SQLAlchemyDatasource.create(pg_business.url)

    @ds.transaction()
    def roll() -> float:
        return float(ds.sql_session().execute(sa.text("SELECT random()")).scalar_one())

    @DBOS.workflow(dory=True)
    def wf() -> float:
        return roll()

    DBOS.launch()
    wid = f"progress-{uuid.uuid4().hex[:8]}"
    with pytest.raises(DoryError) as info, SetWorkflowID(wid):
        wf()
    assert info.value.reason is Reason.NONDETERMINISTIC_STEP
    assert "nothing was committed" in str(info.value)
    # Unrelated commits elsewhere on the database (autovacuum, other users)
    # could explain a deviation or two; without them it fails on the first.
    assert sum(e.endswith("VALIDATE begin V") for e in events.of(wid)) <= 3


def test_slow_repairs_while_others_commit_do_not_stall(
    pg_start: Callable[..., None], pg_business: Business
) -> None:
    # Another session commits every 0.2 s and each repair calls a model for
    # 0.5 s, so few of its commits land while a V is open; it still makes
    # progress, for 4 s, four times the stall time.
    pg_start(progress_stall_seconds=1.0)
    table = f"{pg_business.prefix}slow"
    with pg_business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {table} (id int PRIMARY KEY, n int NOT NULL)")
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES (1, 0)")
    ds = SQLAlchemyDatasource.create(pg_business.url)

    @ds.transaction()
    def read() -> int:
        return int(ds.sql_session().execute(sa.text(f"SELECT n FROM {table} WHERE id = 1")).scalar_one())

    @DBOS.step(dory=True)
    def model(n: int) -> int:  # its input changes with every commit of the other session
        time.sleep(0.5)
        return n

    @DBOS.workflow(dory=True)
    def wf() -> int:
        return model(read())

    DBOS.launch()
    stop = threading.Event()

    def increment() -> None:
        while not stop.wait(0.2):
            with pg_business.engine.begin() as conn:
                conn.exec_driver_sql(f"UPDATE {table} SET n = n + 1 WHERE id = 1")

    other = threading.Thread(target=increment)
    other.start()
    threading.Timer(4.0, stop.set).start()
    started = time.monotonic()
    try:
        _, value = run(wf)
    finally:
        stop.set()
        other.join()
    assert time.monotonic() - started > 3.0
    with pg_business.engine.connect() as conn:
        assert conn.exec_driver_sql(f"SELECT n FROM {table} WHERE id = 1").scalar_one() == value


def test_failing_validates_with_nothing_committed_stall(
    pg_start: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    pg_start(progress_stall_seconds=0.3, conflict_backoff_seconds=0.01)
    monkeypatch.setattr(Attempt, "validate", conflicted)
    monkeypatch.setattr(DatabaseBinding, "committed_since", lambda self, snapshot: False)

    @DBOS.workflow(dory=True)
    def wf() -> int:
        return 1

    DBOS.launch()
    start = time.monotonic()
    with pytest.raises(DoryError) as info:
        run(wf)
    assert info.value.reason is Reason.STALLED
    assert 0.3 <= time.monotonic() - start < 10


def test_max_validations_still_caps_an_attempt(
    pg_start: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    pg_start(max_validations=2, max_attempts=1, conflict_backoff_seconds=0.01)
    monkeypatch.setattr(Attempt, "validate", conflicted)
    monkeypatch.setattr(DatabaseBinding, "committed_since", lambda self, snapshot: True)

    @DBOS.workflow(dory=True)
    def wf() -> int:
        return 1

    DBOS.launch()
    with pytest.raises(DoryError) as info:
        run(wf)
    assert info.value.reason is Reason.BUDGET_EXHAUSTED


def run_within(workflow: Any, seconds: float) -> tuple[str, BaseException | None, float]:
    """Run the workflow in a thread and wait for it at most `seconds`; one
    that is still running then fails the test. Returns its ID, what it
    raised and how long it ran."""
    wid = f"progress-{uuid.uuid4().hex[:8]}"
    raised: list[BaseException | None] = []

    def go() -> None:
        try:
            with SetWorkflowID(wid):
                workflow()
            raised.append(None)
        except BaseException as exc:
            raised.append(exc)

    started = time.monotonic()
    thread = threading.Thread(target=go, daemon=True)
    thread.start()
    thread.join(seconds)
    if thread.is_alive():
        pytest.fail(f"{wid} still runs {seconds} s later, past its deadline")
    return wid, raised[0], time.monotonic() - started


def status_row(business: Business, workflow_id: str) -> Any:
    with business.engine.connect() as conn:
        return conn.execute(
            sa.text("SELECT status, error_reason FROM dory_meta.workflow_status WHERE workflow_id = :w"),
            {"w": workflow_id},
        ).one()


def test_a_repair_loop_that_reuses_every_result_ends_at_its_deadline(
    pg_start: Callable[..., None], pg_business: Business, events: Events, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The search reads a sequence, which a rollback does not undo, so V never
    # sees what the run read; others commit all the time, so that is
    # contention and validate goes on; and the model call's input never
    # changes, so every repair claims it. No step execution reserves budget.
    pg_start(deadline_seconds=1.5)
    monkeypatch.setattr(DatabaseBinding, "committed_since", lambda self, snapshot: True)
    sequence, table = f"{pg_business.prefix}fares", f"{pg_business.prefix}booked"
    with pg_business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE SEQUENCE {sequence}")
        conn.exec_driver_sql(f"CREATE TABLE {table} (plan text NOT NULL)")
    ds = SQLAlchemyDatasource.create(pg_business.url)
    thoughts: list[str] = []

    @ds.transaction()
    def search() -> int:
        return int(ds.sql_session().execute(sa.text(f"SELECT nextval('{sequence}')")).scalar_one())

    @DBOS.step(dory=True)
    def think(trip: str) -> str:
        thoughts.append(trip)
        return f"book {trip}"

    @ds.transaction()
    def book(plan: str) -> None:
        ds.sql_session().execute(sa.text(f"INSERT INTO {table} VALUES (:plan)"), {"plan": plan})

    @DBOS.workflow(dory=True)
    def trip() -> int:
        fare = search()
        book(think("ORD to PHL"))
        return fare

    DBOS.launch()
    wid, raised, seconds = run_within(trip, 15)
    assert isinstance(raised, DoryError) and raised.reason is Reason.DEADLINE_EXCEEDED, raised
    assert seconds >= 1.5
    story = events.of(wid)
    assert sum("REPAIR run the function" in e for e in story) >= 3, story[:20]
    assert thoughts == ["ORD to PHL"]  # every repair claimed the model call
    with pg_business.engine.connect() as conn:
        assert conn.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar_one() == 0
    assert tuple(status_row(pg_business, wid)) == ("ERROR", "DEADLINE_EXCEEDED")


def test_validating_again_after_conflicts_ends_at_the_deadline(
    pg_start: Callable[..., None], pg_business: Business, monkeypatch: pytest.MonkeyPatch
) -> None:
    pg_start(deadline_seconds=1.0, conflict_backoff_seconds=0.01)
    monkeypatch.setattr(Attempt, "validate", conflicted)
    monkeypatch.setattr(DatabaseBinding, "committed_since", lambda self, snapshot: True)

    @DBOS.workflow(dory=True)
    def wf() -> int:
        return 1

    DBOS.launch()
    wid, raised, seconds = run_within(wf, 15)
    assert isinstance(raised, DoryError) and raised.reason is Reason.DEADLINE_EXCEEDED, raised
    assert seconds >= 1.0
    assert tuple(status_row(pg_business, wid)) == ("ERROR", "DEADLINE_EXCEEDED")


def test_sqlite_counts_deviations(dbos: None, business: Business, events: Events) -> None:
    if business.backend != "sqlite":
        pytest.skip("PostgreSQL tells progress instead (above)")
    ds = SQLAlchemyDatasource.create(business.url)

    @ds.transaction()
    def roll() -> int:
        return int(ds.sql_session().execute(sa.text("SELECT random()")).scalar_one())

    @DBOS.workflow(dory=True)
    def wf() -> int:
        return roll()

    DBOS.launch()
    wid = f"progress-{uuid.uuid4().hex[:8]}"
    with pytest.raises(DoryError) as info, SetWorkflowID(wid):
        wf()
    assert info.value.reason is Reason.NONDETERMINISTIC_STEP
    assert "3 times" in str(info.value)
    assert in_order(events.of(wid), ["a1 VALIDATE begin V", "a1 VALIDATE begin V", "a1 VALIDATE begin V"])
