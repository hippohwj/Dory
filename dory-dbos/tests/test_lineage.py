"""Step lineage (design §3.1, §4.3, §4.4): a step call names its parents with
dory_parents, and the deviations validate finds affect only their
descendants.

validate rolls a deviated step back to its savepoint, skips its descendants
and goes on, so one validate finds every deviation. repair claims the steps
that are not affected, even after the deviation; an affected db step runs
again outside V, and an affected compute step reuses its old output when
its input is unchanged. A call whose input changed counts as affected
whatever its parents say; a parent that has not been called is refused.
DBOS takes dory_parents out of the call in plain DBOS code too. The tests
run on SQLite and PostgreSQL.
"""

from __future__ import annotations

import uuid
from collections import Counter
from typing import Any

import pytest
import sqlalchemy as sa

from conftest import Business, Events, in_order
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from dory._errors import DoryError, Reason


def new_id() -> str:
    return f"wf-{uuid.uuid4().hex[:8]}"


def tables(business: Business, *names: str) -> list[str]:
    """New tables of a single text column; returns their qualified names."""
    qualified = [f"{business.prefix}{n}" for n in names]
    with business.engine.begin() as conn:
        for t in qualified:
            conn.exec_driver_sql(f"CREATE TABLE {t} (v text)")
    return qualified


def insert(business: Business, table: str, value: str) -> None:
    """A write of another workflow: committed outside Dory."""
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {table} VALUES ('{value}')")


def test_repair_runs_again_only_the_affected_steps(
    dbos: None, business: Business, events: Events
) -> None:
    orders, refunds, notes = tables(business, "orders", "refunds", "notes")
    insert(business, orders, "o-42")
    insert(business, notes, "vip")
    ds = SQLAlchemyDatasource.create(business.url)
    calls: Counter[str] = Counter()

    def count(table: str) -> int:
        return int(ds.sql_session().execute(sa.text(f"SELECT count(*) FROM {table}")).scalar_one())

    @ds.transaction()
    def read_orders() -> int:
        return count(orders)

    @ds.transaction()
    def read_refunds() -> int:
        return count(refunds)

    @ds.transaction()
    def read_notes() -> int:
        return count(notes)

    @DBOS.step(dory=True)
    def draft(orders_n: int) -> str:
        calls["draft"] += 1
        if calls["draft"] == 1:
            insert(business, refunds, "other")  # after step 1 read it: validate misses there
        return f"draft {orders_n}"

    @DBOS.step(dory=True)
    def review(refunds_n: int) -> str:
        calls["review"] += 1
        return f"review {refunds_n}"

    @DBOS.step(dory=True)
    def summarize(orders_n: int) -> str:
        calls["summarize"] += 1
        return f"summary {orders_n}"

    @DBOS.workflow(dory=True)
    def wf() -> list[Any]:
        o = read_orders(dory_parents=[])  # 0
        r = read_refunds(dory_parents=[])  # 1: deviates
        d = draft(o, dory_parents=[read_orders])  # 2: not affected
        n = read_notes(dory_parents=[])  # 3: not affected
        v = review(r, dory_parents=[read_refunds])  # 4: affected, input changed
        s = summarize(o, dory_parents=[read_refunds])  # 5: affected, input unchanged
        again = read_orders()  # 6: no parents named: depends on every earlier step
        return [d, n, v, s, again]

    DBOS.launch()
    wid = new_id()
    with SetWorkflowID(wid):
        assert wf() == ["draft 1", 1, "review 1", "summary 1", 1]
    assert calls == {"draft": 1, "review": 2, "summarize": 1}
    story = events.of(wid, strip="test_repair_runs_again_only_the_affected_steps.<locals>.")
    assert in_order(
        story,
        [
            "a1 VALIDATE miss 1:read_refunds: recorded 0, now 1",
            "a1 VALIDATE take recorded output 2:draft",
            "a1 VALIDATE replay 3:read_notes",
            "a1 VALIDATE skip 4:review: a parent is affected",
            "a1 VALIDATE skip 5:summarize: a parent is affected",
            "a1 VALIDATE skip 6:read_orders: a parent is affected",
            "a1 VALIDATE deviation at step 1: roll back V",
            "a1 REPAIR run the function, deviations at steps 1",
            "a1 REPAIR claim 0:read_orders",
            "a1 REPAIR affected 1:read_refunds: it deviated",
            "a1 REPAIR run outside V 1:read_refunds: 1",
            "a1 REPAIR claim 2:draft: not affected",
            "a1 REPAIR claim 3:read_notes: not affected",
            "a1 REPAIR affected 4:review: a parent is affected",
            "a1 REPAIR execute 4:review",
            "a1 REPAIR affected 5:summarize: a parent is affected",
            "a1 REPAIR reuse 5:summarize: input unchanged",
            "a1 REPAIR affected 6:read_orders: a parent is affected",
            "a1 REPAIR run outside V 6:read_orders",
            "a1 VALIDATE commit",
        ],
    ), story
    assert not any("REPAIR run outside V 3:read_notes" in line for line in story), story


def test_validate_finds_every_independent_deviation(
    dbos: None, business: Business, events: Events
) -> None:
    left, right = tables(business, "left_side", "right_side")
    ds = SQLAlchemyDatasource.create(business.url)
    calls: Counter[str] = Counter()

    @ds.transaction()
    def read_left() -> int:
        return int(ds.sql_session().execute(sa.text(f"SELECT count(*) FROM {left}")).scalar_one())

    @ds.transaction()
    def read_right() -> int:
        return int(ds.sql_session().execute(sa.text(f"SELECT count(*) FROM {right}")).scalar_one())

    @DBOS.step(dory=True)
    def note() -> str:
        calls["note"] += 1
        if calls["note"] == 1:
            insert(business, left, "x")
            insert(business, right, "y")
        return "noted"

    @DBOS.workflow(dory=True)
    def wf() -> list[Any]:
        a = read_left(dory_parents=[])
        b = read_right(dory_parents=[])
        return [a, b, note(dory_parents=[])]

    DBOS.launch()
    wid = new_id()
    with SetWorkflowID(wid):
        assert wf() == [1, 1, "noted"]
    assert calls == {"note": 1}
    story = events.of(wid, strip="test_validate_finds_every_independent_deviation.<locals>.")
    assert in_order(
        story,
        [
            "a1 VALIDATE miss 0:read_left",
            "a1 VALIDATE miss 1:read_right",
            "a1 VALIDATE deviations at steps 0, 1: roll back V",
            "a1 REPAIR claim 2:note: not affected",
            "a1 VALIDATE commit",
        ],
    ), story
    assert sum("REPAIR run the function" in line for line in story) == 1, story


def test_validate_rolls_back_a_deviated_step_before_going_on(
    dbos: None, business: Business, events: Events
) -> None:
    """write_and_read writes a row and deviates; count_rows reads that row but
    does not name the step as a parent. validate undoes the deviated step's
    write before it replays count_rows, which therefore misses too: a parent
    left out costs a repair, never a wrong commit."""
    rows, flags = tables(business, "rows_t", "flags")
    ds = SQLAlchemyDatasource.create(business.url)
    calls: Counter[str] = Counter()

    @ds.transaction()
    def write_and_read() -> int:
        session = ds.sql_session()
        session.execute(sa.text(f"INSERT INTO {rows} VALUES ('mine')"))
        return int(session.execute(sa.text(f"SELECT count(*) FROM {flags}")).scalar_one())

    @ds.transaction()
    def count_rows() -> int:
        return int(ds.sql_session().execute(sa.text(f"SELECT count(*) FROM {rows}")).scalar_one())

    @DBOS.step(dory=True)
    def flag() -> str:
        calls["flag"] += 1
        if calls["flag"] == 1:
            insert(business, flags, "on")
        return "flagged"

    @DBOS.workflow(dory=True)
    def wf() -> list[Any]:
        f = write_and_read(dory_parents=[])
        n = count_rows(dory_parents=[])  # reads write_and_read's row: the parent is left out
        return [f, n, flag(dory_parents=[])]

    DBOS.launch()
    wid = new_id()
    with SetWorkflowID(wid):
        assert wf() == [1, 1, "flagged"]
    story = events.of(wid, strip="test_validate_rolls_back_a_deviated_step_before_going_on.<locals>.")
    assert in_order(
        story,
        [
            "a1 VALIDATE miss 0:write_and_read: recorded 0, now 1",
            "a1 VALIDATE miss 1:count_rows: recorded 1, now 0",
            "a1 VALIDATE deviations at steps 0, 1: roll back V",
            "a1 VALIDATE commit",
        ],
    ), story
    with business.engine.connect() as conn:
        assert conn.exec_driver_sql(f"SELECT count(*) FROM {rows}").scalar_one() == 1


def test_a_changed_input_counts_as_affected(dbos: None, business: Business, events: Events) -> None:
    """review reads the refunds count but names no parent: its input
    changed, so repair executes it again instead of claiming it."""
    (refunds,) = tables(business, "refunds")
    ds = SQLAlchemyDatasource.create(business.url)
    calls: Counter[str] = Counter()

    @ds.transaction()
    def read_refunds() -> int:
        return int(ds.sql_session().execute(sa.text(f"SELECT count(*) FROM {refunds}")).scalar_one())

    @DBOS.step(dory=True)
    def note() -> str:
        calls["note"] += 1
        if calls["note"] == 1:
            insert(business, refunds, "other")
        return "noted"

    @DBOS.step(dory=True)
    def review(n: int) -> str:
        calls["review"] += 1
        return f"review {n}"

    @DBOS.workflow(dory=True)
    def wf() -> list[Any]:
        r = read_refunds(dory_parents=[])
        note(dory_parents=[])
        return [r, review(r, dory_parents=[])]

    DBOS.launch()
    wid = new_id()
    with SetWorkflowID(wid):
        assert wf() == [1, "review 1"]
    assert calls == {"note": 1, "review": 2}
    story = events.of(wid, strip="test_a_changed_input_counts_as_affected.<locals>.")
    assert in_order(
        story,
        ["a1 REPAIR claim 1:note: not affected", "a1 REPAIR affected 2:review: its input changed"],
    ), story


def test_a_parent_not_called_yet_is_refused(dbos: None, business: Business) -> None:
    ds = SQLAlchemyDatasource.create(business.url)

    @ds.transaction()
    def later() -> int:
        return 1

    @DBOS.step(dory=True)
    def first() -> int:
        return 0

    @DBOS.workflow(dory=True)
    def wf() -> int:
        return first(dory_parents=[later]) + later(dory_parents=[first])

    DBOS.launch()
    with SetWorkflowID(new_id()), pytest.raises(DoryError) as info:
        wf()
    assert info.value.reason is Reason.UNSUPPORTED
    assert "parent" in str(info.value) and "later" in str(info.value)


def test_dory_parents_outside_a_dory_workflow(dbos: None, business: Business) -> None:
    """Plain DBOS code may name parents too: DBOS takes the keyword out."""
    ds = SQLAlchemyDatasource.create(business.url)

    @ds.transaction()
    def one() -> int:
        return int(ds.sql_session().execute(sa.text("SELECT 1")).scalar_one())

    @DBOS.step()
    def two(x: int) -> int:
        return x + 1

    @DBOS.workflow()
    def plain() -> int:
        return two(one(dory_parents=[]), dory_parents=[one])

    DBOS.launch()
    with SetWorkflowID(new_id()):
        assert plain() == 2
    assert two(1, dory_parents=[one]) == 2
    assert DBOS.run_step(None, two, 2, dory_parents=[]) == 3
