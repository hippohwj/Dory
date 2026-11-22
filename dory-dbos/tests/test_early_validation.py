"""Early validation and early repair (dory/_attempt.py, design §4.5), on
PostgreSQL.

Each transaction outside V re-executes the run's earlier db steps; with
early_validation on, their results are compared with the memo. "observe"
logs a mismatch and changes nothing else: V still finds it and repair runs
as before. "repair" ends the run at the first mismatch and repairs from
that step at once, without V; repair reuses what lineage allows, also the
entries past the run's end. A value that changes and changes back is no
deviation for V, but early repair restarts on it, here twice before the
one validate that commits. A result that changed with nothing committed
fails with NONDETERMINISTIC_STEP at the early check, before any V. Early
repairs that keep reusing every compute step end at the deadline. A
conflict while the earlier steps are re-executed still ends the run early.

The workflows change the database themselves, once, from a model call:
each change commits between two db steps of the run.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from conftest import Business, Events, in_order, start_dbos
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from dory._binding import DatabaseBinding
from dory._errors import DoryError, Reason, RetryableDbError


@pytest.fixture
def start(pg_business: Business, tenant: str, tmp_path: Path) -> Iterator[Callable[..., None]]:
    """Start DBOS on PostgreSQL with the test's own Dory settings."""
    yield lambda **dory: start_dbos(pg_business, tenant, tmp_path, **dory)
    DBOS.destroy(destroy_registry=True)


def trip_table(business: Business, **values: int) -> str:
    """A table of named integers (the fare, the seats, ...); its qualified name."""
    table = f"{business.prefix}trip"
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {table} (k text PRIMARY KEY, v int NOT NULL)")
        for k, v in values.items():
            conn.exec_driver_sql(f"INSERT INTO {table} VALUES ('{k}', {v})")
    return table


def put(business: Business, table: str, k: str, v: int) -> None:
    """A write of someone else, committed outside Dory."""
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"UPDATE {table} SET v = {v} WHERE k = '{k}'")


def run(workflow: Any) -> tuple[str, Any]:
    wid = f"early-{uuid.uuid4().hex[:8]}"
    with SetWorkflowID(wid):
        return wid, workflow()


def count(story: list[str], text: str) -> int:
    return sum(text in e for e in story)


def define_trip(business: Business, ds: SQLAlchemyDatasource, table: str, change: Callable[[str, int], None]) -> Any:
    """search, two reviews each followed by a db step, then the decision on
    the fare. change(review, its execution number) may write to the table:
    the db step after the review re-executes search in its transaction."""
    calls: Counter[str] = Counter()

    def value(k: str) -> int:
        return int(ds.sql_session().execute(sa.text(f"SELECT v FROM {table} WHERE k = :k"), {"k": k}).scalar_one())

    @ds.transaction()
    def search() -> int:
        return value("fare")

    @ds.transaction()
    def read_trip(n: int) -> int:
        return value("seats") + n

    @DBOS.step(dory=True)
    def review(n: int) -> str:
        calls[f"review {n}"] += 1
        change(f"review {n}", calls[f"review {n}"])
        return f"review {n}"

    @DBOS.step(dory=True)
    def decide(fare: int) -> str:
        calls["decide"] += 1
        return f"book at {fare}"

    @DBOS.workflow(dory=True)
    def trip() -> str:
        fare = search()  # 0
        review(1)  # 1
        read_trip(1)  # 2: its transaction re-executes search
        review(2)  # 3
        read_trip(2)  # 4
        return decide(fare)  # 5

    return trip, calls


@pytest.mark.parametrize("mode", ["observe", "repair"])
def test_a_fare_change_between_two_db_steps(
    mode: str, start: Callable[..., None], pg_business: Business, events: Events
) -> None:
    start(early_validation=mode)
    table = trip_table(pg_business, fare=174, seats=400)
    ds = SQLAlchemyDatasource.create(pg_business.url)

    def change(review: str, n: int) -> None:
        if (review, n) == ("review 1", 1):
            put(pg_business, table, "fare", 180)  # after search read 174

    trip, calls = define_trip(pg_business, ds, table, change)
    DBOS.launch()
    wid, answer = run(trip)
    assert answer == "book at 180"
    story = events.of(wid, strip="define_trip.<locals>.")
    if mode == "observe":  # logged, and then everything as without it
        assert calls == {"review 1": 1, "review 2": 1, "decide": 2}
        assert in_order(
            story,
            [
                "a1 PREPARE early check 2:read_trip: 0 steps match",
                "a1 PREPARE early miss 0:search: recorded 174, now 180",
                "a1 PREPARE early check 4:read_trip: 1 steps match",
                "a1 PREPARE early miss 0:search: recorded 174, now 180",
                "a1 VALIDATE miss 0:search",
                "a1 REPAIR run the function, deviations at steps 0",
                "a1 VALIDATE commit",
            ],
        ), story
        assert count(story, "VALIDATE begin V") == 2
        assert count(story, "early repair") == 0
    else:  # repaired before V: one validate, decide called once
        assert calls == {"review 1": 1, "review 2": 1, "decide": 1}
        assert in_order(
            story,
            [
                "a1 PREPARE early check 2:read_trip: 0 steps match",
                "a1 PREPARE early miss 0:search: recorded 174, now 180",
                "a1 PREPARE others committed since it read 0:search",
                "a1 PREPARE early repair: deviation at step 0",
                "a1 REPAIR run the function, deviations at steps 0",
                "a1 REPAIR affected 0:search: it deviated",
                "a1 REPAIR claim 1:review: not affected",
                "a1 REPAIR early check 2:read_trip: 1 steps match",
                "a1 VALIDATE begin V",
                "a1 VALIDATE commit",
            ],
        ), story
        assert count(story, "VALIDATE begin V") == 1


def test_early_repair_reuses_the_entries_past_the_end(
    start: Callable[..., None], pg_business: Business, events: Events
) -> None:
    """V misses on read_a; the repair that follows executes note again,
    which changes the fare, and the early check of read_b ends that run
    at step 3. The early repair from search then reuses note, claims
    review and reuses summarize: the last two from the entries past the
    end, which the first run of the function wrote."""
    start(early_validation="repair")
    table = trip_table(pg_business, fare=174, a=0, b=0)
    ds = SQLAlchemyDatasource.create(pg_business.url)
    calls: Counter[str] = Counter()

    def value(k: str) -> int:
        return int(ds.sql_session().execute(sa.text(f"SELECT v FROM {table} WHERE k = :k"), {"k": k}).scalar_one())

    @ds.transaction()
    def search() -> int:
        return value("fare")

    @ds.transaction()
    def read(k: str) -> int:
        return value(k)

    @DBOS.step(dory=True)
    def note(a: int) -> str:
        calls["note"] += 1
        if calls["note"] == 2:  # in the repair after V's miss
            put(pg_business, table, "fare", 180)
        return f"note {a}"

    @DBOS.step(dory=True)
    def review(what: str) -> str:
        calls["review"] += 1
        return f"review {what}"

    @DBOS.step(dory=True)
    def summarize(b: int) -> str:
        calls["summarize"] += 1
        if calls["summarize"] == 1:  # in prepare: V misses on read_a
            put(pg_business, table, "a", 1)
        return f"summary {b}"

    @DBOS.workflow(dory=True)
    def wf() -> list[Any]:
        fare = search()  # 0
        a = read("a")  # 1
        n = note(a)  # 2
        b = read("b")  # 3: its transaction re-executes search
        r = review("the trip")  # 4
        s = summarize(b)  # 5
        return [fare, n, r, s]

    DBOS.launch()
    wid, answer = run(wf)
    assert answer == [180, "note 1", "review the trip", "summary 0"]
    assert calls == {"note": 2, "review": 1, "summarize": 1}
    story = events.of(wid, strip="test_early_repair_reuses_the_entries_past_the_end.<locals>.")
    assert in_order(
        story,
        [
            "a1 VALIDATE miss 1:read",
            "a1 REPAIR run the function, deviations at steps 1",
            "a1 REPAIR execute 2:note",
            "a1 REPAIR early miss 0:search: recorded 174, now 180",
            "a1 REPAIR early repair: deviation at step 0",
            "a1 REPAIR run the function, deviations at steps 0",
            "a1 REPAIR reuse 2:note: input unchanged",
            "a1 REPAIR claim 4:review: not affected",
            "a1 REPAIR reuse 5:summarize: input unchanged",
            "a1 VALIDATE commit",
        ],
    ), story
    assert count(story, "VALIDATE begin V") == 2


@pytest.mark.parametrize("mode", ["observe", "repair"])
def test_a_fare_that_changes_and_changes_back(
    mode: str, start: Callable[..., None], pg_business: Business, events: Events
) -> None:
    """The fare moves to 180 during review 1 and back to 174 during review
    2. V never sees the change: in observe mode the run commits at its
    first validate. Early repair restarts on the intermediate value, and
    once more when the fare comes back: two early repairs, then one
    validate, which commits."""
    start(early_validation=mode)
    table = trip_table(pg_business, fare=174, seats=400)
    ds = SQLAlchemyDatasource.create(pg_business.url)

    def change(review: str, n: int) -> None:
        if n == 1:
            put(pg_business, table, "fare", 180 if review == "review 1" else 174)

    trip, calls = define_trip(pg_business, ds, table, change)
    DBOS.launch()
    wid, answer = run(trip)
    assert answer == "book at 174"
    story = events.of(wid, strip="define_trip.<locals>.")
    assert count(story, "VALIDATE begin V") == 1
    assert calls == {"review 1": 1, "review 2": 1, "decide": 1}
    if mode == "observe":
        assert count(story, "early miss") == 1
        assert count(story, "REPAIR") == 0
        assert in_order(story, ["a1 PREPARE early check 4:read_trip: 2 steps match", "a1 VALIDATE commit"])
    else:
        assert count(story, "early repair: deviation at step 0") == 2
        assert in_order(
            story,
            [
                "a1 PREPARE early miss 0:search: recorded 174, now 180",
                "a1 PREPARE early repair: deviation at step 0",
                "a1 REPAIR early miss 0:search: recorded 180, now 174",
                "a1 REPAIR early repair: deviation at step 0",
                "a1 REPAIR claim 3:review: not affected",
                "a1 VALIDATE begin V",
                "a1 VALIDATE commit",
            ],
        ), story


@pytest.mark.parametrize("mode", ["observe", "repair"])
def test_a_result_that_changes_with_nothing_committed(
    mode: str, start: Callable[..., None], pg_business: Business, events: Events
) -> None:
    """random() is not deterministic. In repair mode the early check fails
    it, before any V; in observe mode it only logs the miss, and V fails
    it as it does without early validation."""
    start(early_validation=mode)
    ds = SQLAlchemyDatasource.create(pg_business.url)

    @ds.transaction()
    def roll() -> float:
        return float(ds.sql_session().execute(sa.text("SELECT random()")).scalar_one())

    @ds.transaction()
    def one() -> int:
        return int(ds.sql_session().execute(sa.text("SELECT 1")).scalar_one())

    @DBOS.workflow(dory=True)
    def wf() -> float:
        x = roll()  # 0
        one()  # 1: its transaction re-executes roll
        return x

    DBOS.launch()
    wid = f"early-{uuid.uuid4().hex[:8]}"
    with pytest.raises(DoryError) as info, SetWorkflowID(wid):
        wf()
    assert info.value.reason is Reason.NONDETERMINISTIC_STEP
    assert "nothing was committed" in str(info.value)
    story = events.of(wid, strip="test_a_result_that_changes_with_nothing_committed.<locals>.")
    assert in_order(story, ["a1 PREPARE early miss 0:roll"]), story
    if mode == "repair":
        assert count(story, "VALIDATE begin V") == 0
    else:
        assert count(story, "VALIDATE begin V") >= 1


def test_early_repairs_that_reuse_every_result_end_at_the_deadline(
    start: Callable[..., None], pg_business: Business, events: Events, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The search reads a sequence, which a rollback does not undo, so
    every early check finds it changed; others commit all the time, so
    that is contention; and every early repair claims the one model call.
    No step execution reserves budget and no validate runs: the deadline
    check before each early repair ends it."""
    start(early_validation="repair", deadline_seconds=1.5)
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
    wid = f"early-{uuid.uuid4().hex[:8]}"
    raised: list[BaseException] = []

    def go() -> None:
        try:
            with SetWorkflowID(wid):
                trip()
        except BaseException as exc:
            raised.append(exc)

    started = time.monotonic()
    worker = threading.Thread(target=go, daemon=True)
    worker.start()
    worker.join(15)
    if worker.is_alive():
        pytest.fail(f"{wid} still runs 15 s later, past its deadline")
    assert time.monotonic() - started >= 1.5
    assert isinstance(raised[0], DoryError) and raised[0].reason is Reason.DEADLINE_EXCEEDED, raised
    story = events.of(wid)
    assert count(story, "early repair: deviation at step 0") >= 3, story[:20]
    assert count(story, "VALIDATE begin V") == 0
    assert thoughts == ["ORD to PHL"]  # every early repair claimed it
    with pg_business.engine.connect() as conn:
        assert conn.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar_one() == 0
        status = conn.execute(
            sa.text("SELECT status, error_reason FROM dory_meta.workflow_status WHERE workflow_id = :w"),
            {"w": wid},
        ).one()
    assert tuple(status) == ("ERROR", "DEADLINE_EXCEEDED")


def test_a_conflict_while_re_executing_still_ends_the_run_early(
    start: Callable[..., None], pg_business: Business, events: Events, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The transaction of read_trip fails twice with 40001: the run ends
    early as without early validation (§4.5), validate finds the memo
    incomplete, and repair runs read_trip again. Nothing changed, so there
    is no early repair."""
    start(early_validation="repair", outside_v_lock_backoff_seconds=0)
    table = trip_table(pg_business, fare=174, seats=400)
    ds = SQLAlchemyDatasource.create(pg_business.url)
    trip, calls = define_trip(pg_business, ds, table, lambda review, n: None)
    run_outside_v = DatabaseBinding.run_outside_v
    tries: Counter[str] = Counter()

    def conflicted_twice(self: DatabaseBinding, *args: Any) -> Any:
        tries["tx"] += 1
        if tries["tx"] in (2, 3):  # search's own transaction is the first
            raise RetryableDbError("40001")
        return run_outside_v(self, *args)

    monkeypatch.setattr(DatabaseBinding, "run_outside_v", conflicted_twice)
    DBOS.launch()
    wid, answer = run(trip)
    assert answer == "book at 174"
    story = events.of(wid, strip="define_trip.<locals>.")
    assert in_order(
        story,
        [
            "a1 PREPARE early end",
            "a1 VALIDATE the memo ends early at step 2",
            "a1 REPAIR run the function, deviations at steps 2",
            "a1 REPAIR early check 2:read_trip: 1 steps match",
            "a1 VALIDATE commit",
        ],
    ), story
    assert count(story, "early repair") == 0
    assert calls == {"review 1": 1, "review 2": 1, "decide": 1}
