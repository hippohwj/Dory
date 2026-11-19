"""The wait after a conflict or a lock wait given up outside V (design §4.5).

A transaction outside V that met a conflict (40001) or gave up a lock wait
(55P03) is not run again at once: the attempt waits first,
outside_v_lock_backoff_seconds after its first such error and twice as long
after each further one, up to outside_v_lock_backoff_max_seconds, at a
random point of the second half of that time. The count is the attempt's:
it goes on through the validates of a run that ended early, and a
transaction outside V that runs through does not start it again. A deadlock
victim (40P01) outside V is tried again at once, as before, and a wait of 0
turns the wait off. The tests run on SQLite and PostgreSQL.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from conftest import Business, Events, start_dbos
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from dory._binding import DatabaseBinding
from dory._errors import RetryableDbError


def new_id() -> str:
    return f"wf-{uuid.uuid4().hex[:8]}"


def two_reads(business: Business) -> Any:
    """A workflow of two db steps on a new table of one row."""
    table = f"{business.prefix}refunds"
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {table} (v text)")
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES ('r-1')")
    ds = SQLAlchemyDatasource.create(business.url)

    @ds.transaction()
    def count() -> int:
        return int(ds.sql_session().execute(sa.text(f"SELECT count(*) FROM {table}")).scalar_one())

    @ds.transaction()
    def first() -> str:
        return str(ds.sql_session().execute(sa.text(f"SELECT min(v) FROM {table}")).scalar_one())

    @DBOS.workflow(dory=True)
    def wf() -> str:
        return f"{count()} {first()}"

    return wf


def fail_outside_v(monkeypatch: Any, sqlstate: str, failing: set[int]) -> None:
    """The transactions outside V whose numbers are in `failing`, counted
    from 1, fail with sqlstate before they run anything."""
    run_outside_v = DatabaseBinding.run_outside_v
    seen = 0

    def failing_run(self: DatabaseBinding, *args: Any) -> Any:
        nonlocal seen
        seen += 1
        if seen in failing:
            raise RetryableDbError(sqlstate)
        return run_outside_v(self, *args)

    monkeypatch.setattr(DatabaseBinding, "run_outside_v", failing_run)


def waits(story: list[str], sqlstate: str = "55P03") -> list[int]:
    """The waits after errors of this SQLSTATE outside V, in milliseconds."""
    found = (re.search(rf"{sqlstate} outside V, wait (\d+) ms", x) for x in story)
    return [int(m.group(1)) for m in found if m]


def test_a_lock_wait_given_up_outside_v_is_followed_by_a_growing_wait(
    business: Business, tenant: str, tmp_path: Path, events: Events, monkeypatch: Any
) -> None:
    """count's transaction outside V gives up its lock wait five times: two
    in prepare, which ends early, two in the first repair, which ends early
    too, one in the second. The waits double from 20 ms up to the maximum of
    80 ms, each taken from the second half of its time. Then count runs,
    which does not start the count again: first's one lock timeout waits the
    maximum too."""
    start_dbos(
        business, tenant, tmp_path,
        outside_v_lock_backoff_seconds=0.02, outside_v_lock_backoff_max_seconds=0.08,
    )
    try:
        wf = two_reads(business)
        fail_outside_v(monkeypatch, "55P03", {1, 2, 3, 4, 5, 7})
        DBOS.launch()
        wid = new_id()
        with SetWorkflowID(wid):
            assert wf() == "1 r-1"
        story = events.of(wid)
        assert sum("early end" in x for x in story) == 2, story
        found = waits(story)
        longest = [20, 40, 80, 80, 80, 80]
        assert len(found) == len(longest), story
        for wait, limit in zip(found, longest):
            assert limit // 2 - 1 <= wait <= limit + 1, (found, story)
    finally:
        DBOS.destroy(destroy_registry=True)


def test_a_conflict_outside_v_is_followed_by_a_wait_too(
    business: Business, tenant: str, tmp_path: Path, events: Events, monkeypatch: Any
) -> None:
    """Conflicts and lock timeouts are counted together: count's conflict
    waits as a first error, its lock timeout as a second, twice as long;
    then count runs, and first's conflict waits as a third, twice as long
    again."""
    start_dbos(
        business, tenant, tmp_path,
        outside_v_lock_backoff_seconds=0.02, outside_v_lock_backoff_max_seconds=0.08,
    )
    try:
        wf = two_reads(business)
        run_outside_v = DatabaseBinding.run_outside_v
        errors = {1: "40001", 2: "55P03", 4: "40001"}
        seen = 0

        def failing_run(self: DatabaseBinding, *args: Any) -> Any:
            nonlocal seen
            seen += 1
            if seen in errors:
                raise RetryableDbError(errors[seen])
            return run_outside_v(self, *args)

        monkeypatch.setattr(DatabaseBinding, "run_outside_v", failing_run)
        DBOS.launch()
        wid = new_id()
        with SetWorkflowID(wid):
            assert wf() == "1 r-1"
        story = events.of(wid)
        assert any("40001 outside V, try again" in x for x in story), story
        found = [
            (m.group(1), int(m.group(2)))
            for m in (re.search(r"(\w{5}) outside V, wait (\d+) ms", x) for x in story) if m
        ]
        assert [state for state, _ in found] == ["40001", "55P03", "40001"], story
        for (_, wait), limit in zip(found, [20, 40, 80]):
            assert limit // 2 - 1 <= wait <= limit + 1, (found, story)
    finally:
        DBOS.destroy(destroy_registry=True)


def test_a_deadlock_victim_outside_v_is_tried_again_at_once(
    dbos: None, business: Business, events: Events, monkeypatch: Any
) -> None:
    wf = two_reads(business)
    fail_outside_v(monkeypatch, "40P01", {1})
    DBOS.launch()
    wid = new_id()
    with SetWorkflowID(wid):
        assert wf() == "1 r-1"
    story = events.of(wid)
    assert any("40P01 outside V, try again" in x for x in story), story
    assert not any("wait" in x for x in story), story


def test_no_wait_when_the_backoff_is_zero(
    business: Business, tenant: str, tmp_path: Path, events: Events, monkeypatch: Any
) -> None:
    start_dbos(business, tenant, tmp_path, outside_v_lock_backoff_seconds=0)
    try:
        wf = two_reads(business)
        fail_outside_v(monkeypatch, "55P03", {1, 3})
        DBOS.launch()
        wid = new_id()
        with SetWorkflowID(wid):
            assert wf() == "1 r-1"
        story = events.of(wid)
        assert any("55P03 outside V, try again" in x for x in story), story
        assert not any("wait" in x for x in story), story
    finally:
        DBOS.destroy(destroy_registry=True)
