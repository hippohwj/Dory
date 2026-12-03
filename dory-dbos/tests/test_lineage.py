"""Step lineage (design §3.1, §4.3, §4.4): step calls return plain values,
Dory records which step each result object came from, and the steps the
objects in a call's arguments came from are its parents; a db step also has
the db step before it as a parent. The deviations validate finds affect only
their descendants.

validate skips affected steps and goes on. repair claims the steps that are
not affected, even after the deviation; an affected db step runs again
outside V, and an affected compute step reuses its old output when its input
is unchanged, also after a run that ended early, which leaves the old
entries past its end. A value computed from results carries no lineage, unless a
step computed it; a call whose input changed counts as affected whatever
its parents say. Small integers and one-character strings are tracked
too, and step functions get plain values. The tests run on SQLite and PostgreSQL.

With repair_mode "prefix", the base protocol that lineage improves on,
repair runs every step from the first deviation on again and reuses
nothing, also after a run that ended early (PostgreSQL only).
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import uuid
from collections import Counter, OrderedDict
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from conftest import Business, Events, in_order, start_dbos
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from dory import _runtime
from dory._binding import DatabaseBinding
from dory._errors import RetryableDbError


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
    def read_refunds() -> dict[str, Any]:
        return {"count": count(refunds), "label": "refunds"}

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
    def summarize(label: str) -> str:
        calls["summarize"] += 1
        return f"summary {label}"

    @DBOS.step(dory=True)
    def combine(parts: list[Any]) -> int:
        calls["combine"] += 1
        return len(parts)

    @DBOS.workflow(dory=True)
    def wf() -> list[Any]:
        o = read_orders()  # 0
        r = read_refunds()  # 1: deviates
        d = draft(o)  # 2: parent 0, not affected
        n = read_notes()  # 3: a db step after step 1: affected
        v = review(r["count"])  # 4: parent 1, input changed
        s = summarize(r["label"])  # 5: parent 1, through a part of its result; input unchanged
        c = combine([d, {"notes": n}])  # 6: parents 2 and 3, input unchanged
        return [d, n, v, s, c]

    DBOS.launch()
    wid = new_id()
    with SetWorkflowID(wid):
        assert wf() == ["draft 1", 1, "review 1", "summary refunds", 2]
    assert calls == {"draft": 1, "review": 2, "summarize": 1, "combine": 1}
    story = events.of(wid, strip="test_repair_runs_again_only_the_affected_steps.<locals>.")
    assert in_order(
        story,
        [
            'a1 VALIDATE miss 1:read_refunds: recorded {"count":0,"label":"refunds"}, now {"count":1,"label":"refunds"}',
            "a1 VALIDATE take recorded output 2:draft",
            "a1 VALIDATE skip 3:read_notes: a parent is affected",
            "a1 VALIDATE skip 4:review: a parent is affected",
            "a1 VALIDATE skip 5:summarize: a parent is affected",
            "a1 VALIDATE skip 6:combine: a parent is affected",
            "a1 VALIDATE deviation at step 1: roll back V",
            "a1 REPAIR run the function, deviations at steps 1",
            "a1 REPAIR claim 0:read_orders",
            "a1 REPAIR affected 1:read_refunds: it deviated",
            "a1 REPAIR run outside V 1:read_refunds",
            "a1 REPAIR claim 2:draft: not affected",
            "a1 REPAIR affected 3:read_notes: a parent is affected",
            "a1 REPAIR run outside V 3:read_notes: 1",
            "a1 REPAIR affected 4:review: a parent is affected",
            "a1 REPAIR execute 4:review",
            "a1 REPAIR affected 5:summarize: a parent is affected",
            "a1 REPAIR reuse 5:summarize: input unchanged",
            "a1 REPAIR affected 6:combine: a parent is affected",
            "a1 REPAIR reuse 6:combine: input unchanged",
            "a1 VALIDATE commit",
        ],
    ), story


def test_a_db_step_follows_the_one_before_it(
    dbos: None, business: Business, events: Events
) -> None:
    """read_right shares nothing with read_left in the workflow code, but a
    db step may read what the one before it wrote: when read_left deviates,
    validate skips read_right, and repair runs it again."""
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
        a = read_left()
        b = read_right()
        return [a, b, note()]

    DBOS.launch()
    wid = new_id()
    with SetWorkflowID(wid):
        assert wf() == [1, 1, "noted"]
    assert calls == {"note": 1}
    story = events.of(wid, strip="test_a_db_step_follows_the_one_before_it.<locals>.")
    assert in_order(
        story,
        [
            "a1 VALIDATE miss 0:read_left",
            "a1 VALIDATE skip 1:read_right: a parent is affected",
            "a1 VALIDATE deviation at step 0: roll back V",
            "a1 REPAIR affected 1:read_right: a parent is affected",
            "a1 REPAIR run outside V 1:read_right: 1",
            "a1 REPAIR claim 2:note: not affected",
            "a1 VALIDATE commit",
        ],
    ), story
    assert sum("REPAIR run the function" in line for line in story) == 1, story


def test_a_step_keeps_the_lineage_plain_code_loses_it(
    dbos: None, business: Business, events: Events
) -> None:
    """The same bucket of the refunds count, computed by the step bucket and
    by plain code. bucketed's input comes from the deviated step through
    bucket: it is affected and reuses its output, since the bucket is still
    0. plain's input has no lineage and did not change: claimed."""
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
    def bucket(n: int) -> int:
        calls["bucket"] += 1
        return n // 1000

    @DBOS.step(dory=True)
    def bucketed(b: int) -> str:
        calls["bucketed"] += 1
        return f"bucket {b}"

    @DBOS.step(dory=True)
    def plain(b: int) -> str:
        calls["plain"] += 1
        return f"bucket {b}"

    @DBOS.workflow(dory=True)
    def wf() -> list[Any]:
        n = read_refunds()  # 0: deviates, 0 then 1
        note()  # 1
        return [bucketed(bucket(n)), plain(n // 1000)]  # 2 and 3, 4

    DBOS.launch()
    wid = new_id()
    with SetWorkflowID(wid):
        assert wf() == ["bucket 0", "bucket 0"]
    assert calls == {"note": 1, "bucket": 2, "bucketed": 1, "plain": 1}
    story = events.of(wid, strip="test_a_step_keeps_the_lineage_plain_code_loses_it.<locals>.")
    assert in_order(
        story,
        [
            "a1 VALIDATE miss 0:read_refunds",
            "a1 VALIDATE skip 2:bucket: a parent is affected",
            "a1 VALIDATE skip 3:bucketed: a parent is affected",
            "a1 VALIDATE take recorded output 4:plain",
            "a1 REPAIR claim 1:note: not affected",
            "a1 REPAIR affected 2:bucket: a parent is affected",
            "a1 REPAIR execute 2:bucket",
            "a1 REPAIR affected 3:bucketed: a parent is affected",
            "a1 REPAIR reuse 3:bucketed: input unchanged",
            "a1 REPAIR claim 4:plain: not affected",
            "a1 VALIDATE commit",
        ],
    ), story


def test_a_run_that_ends_early_keeps_the_entries_past_its_end(
    dbos: None, business: Business, events: Events, monkeypatch: Any
) -> None:
    """The first repair's read fails twice outside V (40001) and the run
    ends early, writing no entry (§4.5). The old entries past its end stay
    in the memo, so the next repair still reuses model, whose input did not
    change; validate checks only the run's own entries."""
    (refunds,) = tables(business, "refunds")
    ds = SQLAlchemyDatasource.create(business.url)
    calls: Counter[str] = Counter()

    @ds.transaction()
    def read_refunds() -> int:
        return int(ds.sql_session().execute(sa.text(f"SELECT count(*) FROM {refunds}")).scalar_one())

    @DBOS.step(dory=True)
    def bucket(n: int) -> int:
        calls["bucket"] += 1
        return n // 1000

    @DBOS.step(dory=True)
    def model(b: int) -> str:
        calls["model"] += 1
        if calls["model"] == 1:
            insert(business, refunds, "other")
        return f"bucket {b}"

    @DBOS.workflow(dory=True)
    def wf() -> str:
        return model(bucket(read_refunds()))  # 0: deviates, 0 then 1; 1; 2

    run_outside_v = DatabaseBinding.run_outside_v
    tries: Counter[str] = Counter()

    def conflicted_in_the_first_repair(self: DatabaseBinding, *args: Any) -> Any:
        tries["read"] += 1
        if tries["read"] in (2, 3):  # prepare's read is the first
            raise RetryableDbError("40001")
        return run_outside_v(self, *args)

    monkeypatch.setattr(DatabaseBinding, "run_outside_v", conflicted_in_the_first_repair)
    DBOS.launch()
    wid = new_id()
    with SetWorkflowID(wid):
        assert wf() == "bucket 0"
    assert calls == {"bucket": 2, "model": 1}
    story = events.of(wid, strip="test_a_run_that_ends_early_keeps_the_entries_past_its_end.<locals>.")
    assert in_order(
        story,
        [
            "a1 VALIDATE miss 0:read_refunds",
            "a1 REPAIR early end",
            "a1 VALIDATE the memo ends early at step 0",
            "a1 REPAIR run outside V 0:read_refunds",
            "a1 REPAIR execute 1:bucket",
            "a1 REPAIR reuse 2:model: input unchanged",
            "a1 VALIDATE commit",
        ],
    ), story


def test_a_changed_input_counts_as_affected(dbos: None, business: Business, events: Events) -> None:
    """review gets a number computed by plain code: no parent, but its input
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
        r = read_refunds()
        note()
        return [r, review(r * 10)]

    DBOS.launch()
    wid = new_id()
    with SetWorkflowID(wid):
        assert wf() == [1, "review 10"]
    assert calls == {"note": 1, "review": 2}
    story = events.of(wid, strip="test_a_changed_input_counts_as_affected.<locals>.")
    assert in_order(
        story,
        ["a1 REPAIR claim 1:note: not affected", "a1 REPAIR affected 2:review: its input changed"],
    ), story


def test_results_and_the_values_in_them_record_their_steps(dbos: None, business: Business) -> None:
    seen: list[Any] = []

    def steps(value: Any) -> set[str]:
        return {k.function_name.rsplit(".", 1)[-1] for k in _runtime.sources_of(value)}

    @DBOS.step(dory=True)
    def low() -> int:
        return 40000

    @DBOS.step(dory=True)
    def high() -> dict[str, Any]:
        return {"amount": 50000, "count": 3, "code": "x"}

    @DBOS.step(dory=True)
    def spread(a: int, b: dict[str, Any]) -> dict[str, int]:
        return {"spread": b["amount"] - a}

    @DBOS.workflow(dory=True)
    def wf() -> int:
        a, b = low(), high()
        s = spread(a, b)
        seen.append([steps(a), steps(b["count"]), steps(b["code"]), steps(s["spread"]), steps(a - 1)])
        seen.append([isinstance(b["count"], int), b["count"] == 3])
        return s["spread"]

    DBOS.launch()
    with SetWorkflowID(new_id()):
        assert wf() == 10000
    assert seen[0] == [{"low"}, {"high"}, {"high"}, {"spread"}, set()]
    assert seen[1] == [True, True]


def test_lineage_in_async_workflows(dbos: None, business: Business) -> None:
    seen: list[Any] = []

    def steps(value: Any) -> set[str]:
        return {k.function_name.rsplit(".", 1)[-1] for k in _runtime.sources_of(value)}

    @DBOS.step(dory=True)
    async def low() -> int:
        await asyncio.sleep(0.01)
        return 40000

    @DBOS.step(dory=True)
    async def high() -> int:
        return 50000

    @DBOS.step(dory=True)
    def halve(a: int, b: int) -> float:
        return (a + b) / 2

    @DBOS.workflow(dory=True)
    async def wf() -> list[Any]:
        a, b = await asyncio.gather(low(), high())
        h = halve(a, b)
        seen.append([steps(a), steps(b), steps([a, b]), steps(h), steps(a + b)])
        return [a + b, h]

    DBOS.launch()

    async def main() -> Any:
        with SetWorkflowID(new_id()):
            return await wf()

    assert asyncio.run(main()) == [90000, 45000.0]
    assert seen == [[{"low"}, {"high"}, {"low", "high"}, {"halve"}, set()]]


def test_results_stay_plain_values(dbos: None, business: Business) -> None:
    """Workflow code uses results as it would without Dory; step functions
    get plain values of their own types, tracked ints and strs included."""
    got: list[Any] = []

    @DBOS.step(dory=True)
    def fetch() -> dict[str, Any]:
        return {"amount": 40000, "count": 1, "code": "a", "flag": None, "ok": True}

    @dataclasses.dataclass(frozen=True)
    class Req:
        count: int

    @DBOS.step(dory=True)
    def check(count: int, code: str, both: dict[str, Any], req: Req, od: OrderedDict[str, str]) -> list[str]:
        return [
            type(count).__name__,
            type(code).__name__,
            type(both["count"]).__name__,
            type(req.count).__name__,
            type(od["code"]).__name__,
        ]

    @DBOS.workflow(dory=True)
    def wf() -> list[Any]:
        r = fetch()
        got.append(
            [
                r["amount"] - 1,
                r["flag"] is None,
                r["ok"] is True,
                isinstance(r, dict),
                f"{r['amount']} {r['count']}",
                json.loads(json.dumps(r)) == r,
                r["count"] + 1,
            ]
        )
        return check(r["count"], r["code"], r, Req(r["count"]), OrderedDict(code=r["code"]))

    DBOS.launch()
    with SetWorkflowID(new_id()):
        assert wf() == ["int", "str", "int", "int", "str"]
    assert got == [[39999, True, True, True, "40000 1", True, 2]]


def test_steps_return_plain_values_outside_a_dory_workflow(dbos: None, business: Business) -> None:
    ds = SQLAlchemyDatasource.create(business.url)

    @ds.transaction()
    def one() -> int:
        return int(ds.sql_session().execute(sa.text("SELECT 1")).scalar_one())

    @DBOS.step()
    def two(x: int) -> int:
        return x + 1

    @DBOS.workflow()
    def plain() -> int:
        return two(one())

    DBOS.launch()
    with SetWorkflowID(new_id()):
        assert plain() == 2
    assert two(1) == 2


# --- repair_mode "prefix" ------------------------------------------------------


@pytest.fixture
def prefix_dbos(pg_business: Business, tenant: str, tmp_path: Path) -> Iterator[None]:
    start_dbos(pg_business, tenant, tmp_path, repair_mode="prefix")
    try:
        yield
    finally:
        DBOS.destroy(destroy_registry=True)


def test_prefix_mode_runs_every_step_after_the_deviation_again(
    prefix_dbos: None, pg_business: Business, events: Events
) -> None:
    """The workflow of test_repair_runs_again_only_the_affected_steps: there
    repair claims draft and reuses summarize and combine; here it executes
    all of them again."""
    orders, refunds, notes = tables(pg_business, "orders", "refunds", "notes")
    insert(pg_business, orders, "o-42")
    insert(pg_business, notes, "vip")
    ds = SQLAlchemyDatasource.create(pg_business.url)
    calls: Counter[str] = Counter()

    def count(table: str) -> int:
        return int(ds.sql_session().execute(sa.text(f"SELECT count(*) FROM {table}")).scalar_one())

    @ds.transaction()
    def read_orders() -> int:
        return count(orders)

    @ds.transaction()
    def read_refunds() -> dict[str, Any]:
        return {"count": count(refunds), "label": "refunds"}

    @ds.transaction()
    def read_notes() -> int:
        return count(notes)

    @DBOS.step(dory=True)
    def draft(orders_n: int) -> str:
        calls["draft"] += 1
        if calls["draft"] == 1:
            insert(pg_business, refunds, "other")  # validate misses at step 1
        return f"draft {orders_n}"

    @DBOS.step(dory=True)
    def review(refunds_n: int) -> str:
        calls["review"] += 1
        return f"review {refunds_n}"

    @DBOS.step(dory=True)
    def summarize(label: str) -> str:
        calls["summarize"] += 1
        return f"summary {label}"

    @DBOS.step(dory=True)
    def combine(parts: list[Any]) -> int:
        calls["combine"] += 1
        return len(parts)

    @DBOS.workflow(dory=True)
    def wf() -> list[Any]:
        o = read_orders()  # 0
        r = read_refunds()  # 1: deviates
        d = draft(o)  # 2
        n = read_notes()  # 3
        v = review(r["count"])  # 4
        s = summarize(r["label"])  # 5
        c = combine([d, {"notes": n}])  # 6
        return [d, n, v, s, c]

    DBOS.launch()
    wid = new_id()
    with SetWorkflowID(wid):
        assert wf() == ["draft 1", 1, "review 1", "summary refunds", 2]
    assert calls == {"draft": 2, "review": 2, "summarize": 2, "combine": 2}
    story = events.of(wid, strip="test_prefix_mode_runs_every_step_after_the_deviation_again.<locals>.")
    assert in_order(
        story,
        [
            "a1 VALIDATE deviation at step 1: roll back V",
            "a1 REPAIR run the function, deviations at steps 1",
            "a1 REPAIR claim 0:read_orders",
            "a1 REPAIR affected 1:read_refunds: it deviated",
            "a1 REPAIR run outside V 1:read_refunds",
            "a1 REPAIR affected 2:draft: at or after the first deviation",
            "a1 REPAIR execute 2:draft",
            "a1 REPAIR affected 3:read_notes: at or after the first deviation",
            "a1 REPAIR run outside V 3:read_notes",
            "a1 REPAIR affected 4:review: at or after the first deviation",
            "a1 REPAIR execute 4:review",
            "a1 REPAIR affected 5:summarize: at or after the first deviation",
            "a1 REPAIR execute 5:summarize",
            "a1 REPAIR affected 6:combine: at or after the first deviation",
            "a1 REPAIR execute 6:combine",
            "a1 VALIDATE commit",
        ],
    ), story
    assert not any(" reuse " in e or "not affected" in e for e in story), story


def test_prefix_mode_claims_nothing_past_an_early_end(
    prefix_dbos: None, pg_business: Business, events: Events, monkeypatch: Any
) -> None:
    """The run of test_a_run_that_ends_early_keeps_the_entries_past_its_end:
    the entries past the early end stay in the memo, but in prefix mode the
    next repair does not reuse model; it calls it again."""
    (refunds,) = tables(pg_business, "refunds")
    ds = SQLAlchemyDatasource.create(pg_business.url)
    calls: Counter[str] = Counter()

    @ds.transaction()
    def read_refunds() -> int:
        return int(ds.sql_session().execute(sa.text(f"SELECT count(*) FROM {refunds}")).scalar_one())

    @DBOS.step(dory=True)
    def bucket(n: int) -> int:
        calls["bucket"] += 1
        return n // 1000

    @DBOS.step(dory=True)
    def model(b: int) -> str:
        calls["model"] += 1
        if calls["model"] == 1:
            insert(pg_business, refunds, "other")
        return f"bucket {b}"

    @DBOS.workflow(dory=True)
    def wf() -> str:
        return model(bucket(read_refunds()))

    run_outside_v = DatabaseBinding.run_outside_v
    tries: Counter[str] = Counter()

    def conflicted_in_the_first_repair(self: DatabaseBinding, *args: Any) -> Any:
        tries["read"] += 1
        if tries["read"] in (2, 3):  # prepare's read is the first
            raise RetryableDbError("40001")
        return run_outside_v(self, *args)

    monkeypatch.setattr(DatabaseBinding, "run_outside_v", conflicted_in_the_first_repair)
    DBOS.launch()
    wid = new_id()
    with SetWorkflowID(wid):
        assert wf() == "bucket 0"
    assert calls == {"bucket": 2, "model": 2}
    story = events.of(wid, strip="test_prefix_mode_claims_nothing_past_an_early_end.<locals>.")
    assert in_order(
        story,
        [
            "a1 VALIDATE miss 0:read_refunds",
            "a1 REPAIR early end",
            "a1 VALIDATE the memo ends early at step 0",
            "a1 REPAIR run outside V 0:read_refunds",
            "a1 REPAIR execute 1:bucket",
            "a1 REPAIR affected 2:model: at or after the first deviation",
            "a1 REPAIR execute 2:model",
            "a1 VALIDATE commit",
        ],
    ), story
    assert not any(" reuse " in e for e in story), story
