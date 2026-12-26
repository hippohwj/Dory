"""skip_unchanged_run: a V executes the trace's Data calls without the function,
and commits when each returned what the trace has; otherwise Validate begins as
in Algorithm 1. The outcome is the one Algorithm 1 has. And finish, the
function's last part, which runs in every V either way.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import uuid
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy.orm import Session

import dory
from dory import DoryError, Once, Reason
from dory._binding import DatabaseBinding
from dory._codec import Canonicalizer, Projector, TaggedJsonCodec
from dory._errors import RetryableDbError
from support import Calls, Db, Events, data, reason

BOTH = pytest.mark.parametrize("skip", [False, True])


class Order:
    """Reads the next order ID, asks an LLM about something else, and places
    the order. While the LLM answers, others change what `meanwhile` does."""

    def __init__(self, db: Db, meanwhile: Any = None, asks: bool = False) -> None:
        self.db, self.asks = db, asks
        self.llm = Calls(meanwhile)
        self.runs: list[bool] = []

    def __call__(self) -> int:
        now = dory.current()
        assert now is not None
        self.runs.append(now.in_v)
        n = int(data("read", self.db.read, "order"))
        reason("llm", self.llm, n if self.asks else "the same")
        data("insert", self.db.insert, n)
        data("next", self.db.write, "order", n + 1)
        return n


def test_nothing_changed_and_v_runs_only_the_sql(db: Db, events: Events) -> None:
    order = Order(db)
    assert db.dory(skip_unchanged_run=True).run(order) == 41
    assert order.runs == [False] and order.llm.n == 1
    assert db.orders() == [41] and db.value("order") == 42
    assert events.count("VALIDATE begin V") == 1
    assert [e for e in events.all() if e.startswith("VALIDATE run in V")] == [
        "VALIDATE run in V 0:read", "VALIDATE run in V 2:insert", "VALIDATE run in V 3:next",
    ]


def test_it_is_off_by_default(db: Db) -> None:
    order = Order(db)
    assert db.dory().run(order) == 41 and order.runs == [False, True]


@BOTH
def test_another_result_and_the_function_runs_in_v(db: Db, events: Events, skip: bool) -> None:
    """The read returns 51 in V, and no request changes: the function runs in
    a V of its own, which commits. The V before it is no failed attempt."""
    order = Order(db, lambda: db.add("order", 10))
    assert db.dory(skip_unchanged_run=skip, K=1).run(order) == 51
    assert order.runs == [False, True] and order.llm.n == 1
    assert db.orders() == [51] and db.value("order") == 52
    assert events.count("VALIDATE begin V") == 1 + skip and events.count("REPAIR") == 0
    assert events.count("VALIDATE another result: roll back V") == skip
    assert events.count("committed in attempt 1") == 1


@BOTH
def test_a_changed_request_repairs(db: Db, events: Events, skip: bool) -> None:
    order = Order(db, lambda: db.add("order", 10), asks=True)
    assert db.dory(skip_unchanged_run=skip).run(order) == 51
    assert order.llm.n == 2 and db.orders() == [51] and db.value("order") == 52
    assert events.count("VALIDATE deviation at call 1: roll back V") == 1
    # Speculate, V up to the request, repair, and V: with the setting its SQL only.
    assert order.runs == [False, True, False] + ([] if skip else [True])


def test_a_conflict_in_v_and_v_again(db: Db, events: Events, monkeypatch: pytest.MonkeyPatch) -> None:
    real, failed = DatabaseBinding.run_in_savepoint, []

    def run(self: Any, tx: Any, call: Any, **kwargs: Any) -> Any:
        if call.name == "next" and not kwargs and not failed and events.count("VALIDATE begin V"):
            failed.append(call)
            raise RetryableDbError("40001", "injected")
        return real(self, tx, call, **kwargs)

    monkeypatch.setattr(DatabaseBinding, "run_in_savepoint", run)
    order = Order(db)
    assert db.dory(skip_unchanged_run=True).run(order) == 41
    assert failed and events.count("VALIDATE begin V") == 2
    assert order.runs == [False] and db.orders() == [41]


def test_an_error_that_stays_the_same_is_no_change(db: Db) -> None:
    db.execute(f"INSERT INTO {db.t('orders')} (id, note) VALUES (7, 'others')")
    runs = []

    def workflow() -> str:
        runs.append(1)
        try:
            data("insert", db.insert, 7)
        except dory.DataCallError:
            data("insert", db.insert, 8)
            return "taken"
        return "placed"

    if db.backend == "sqlite":
        pytest.skip("the core's backends")
    assert db.dory(skip_unchanged_run=True).run(workflow) == "taken"
    assert runs == [1] and db.orders() == [7, 8]


def test_the_function_raised_outside_v_and_v_runs_it(db: Db) -> None:
    """What it raised outside V is not final: V decides."""
    llm = Calls(lambda: db.add("order", 1))

    def workflow() -> int:
        n = int(data("read", db.read, "order"))
        reason("llm", llm, "the same")
        if n == 41:
            raise ValueError("no order 41")
        return n

    assert db.dory(skip_unchanged_run=True).run(workflow) == 42

    def always() -> None:
        data("insert", db.insert, 1)
        raise ValueError("always")

    with pytest.raises(ValueError, match="always"):
        db.dory(skip_unchanged_run=True).run(always)
    assert db.orders() == []


def test_what_v_wrote_before_the_difference_is_undone(db: Db) -> None:
    """The insert comes before the read that changed: the V without the
    function has executed it, and the function's V does it once."""
    llm, runs = Calls(lambda: db.add("order", 1)), []

    def workflow() -> int:
        runs.append(1)
        data("insert", db.insert, 7)
        n = int(data("read", db.read, "order"))
        reason("llm", llm, "the same")
        return n

    assert db.dory(skip_unchanged_run=True).run(workflow) == 42
    assert len(runs) == 2 and db.orders() == [7]


# --- finish ---------------------------------------------------------------------


@BOTH
@pytest.mark.parametrize("change", [0, 10])
@pytest.mark.parametrize("sync", [True, False])
def test_finish_runs_in_v_only(db: Db, skip: bool, change: int, sync: bool) -> None:
    order = Order(db, (lambda: db.add("order", change)) if change else None)
    seen = []

    async def later() -> int:
        return order()

    def finish(n: int) -> str:
        now = dory.current()
        assert now is not None and now.in_v
        seen.append(n)
        data("log", db.write, "order", 100 + n)
        return f"order {n}"

    d = db.dory(skip_unchanged_run=skip)
    if sync:
        output = d.execute(order, finish=finish)
    else:
        output = asyncio.run(d.execute(later, finish=finish))
    n = 41 + change
    assert output == f"order {n}" and seen == [n]
    assert db.value("order") == 100 + n and db.orders() == [n]


@BOTH
def test_finish_raises_and_nothing_is_committed(db: Db, skip: bool) -> None:
    def finish(_: int) -> None:
        raise ValueError("finish")

    with pytest.raises(ValueError, match="finish"):
        db.dory(skip_unchanged_run=skip).execute(Order(db), finish=finish)
    assert db.orders() == [] and db.value("order") == 41


def test_a_handle_is_vs_own(db: Db) -> None:
    """The second call reads the handle that the first bound in V; the value
    differs there, and no result shows it."""
    llm = Calls(lambda: db.add("order", 10))

    def take(session: Session) -> str:
        dory.bind("n", db.read(session, "order"))
        return "taken"

    def workflow() -> str:
        data("take", take)
        reason("llm", llm, "the same")
        data("insert", lambda session: db.insert(session, dory.bound("n")))
        return "placed"

    runs = []

    def counted() -> str:
        runs.append(1)
        return workflow()

    assert db.dory(skip_unchanged_run=True).run(counted) == "placed"
    assert runs == [1] and db.orders() == [51]


def test_once_records_the_completion(db: Db) -> None:
    once = Once(db.dory(skip_unchanged_run=True))
    order, wid = Order(db), f"wf-{uuid.uuid4().hex[:10]}"
    assert once.run(wid, order) == 41 and order.runs == [False]
    assert once.run(wid, order) == 41 and order.runs == [False]
    assert db.orders() == [41]
    assert once.cancel(wid) == "SUCCESS"


# --- plain JSON is encoded without copies ------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        {"b": [1, 2.5, None, True, "ä\n"], "a": {"z": {}, "y": []}},
        {"$t": "decimal", "v": "1"},
        [{"deep": [{"$t": 1}]}],
        (1, 2), {"t": (1,)}, [Decimal("1.10")], {"at": dt.datetime(2026, 1, 1)}, b"x",
        1e300, -0.0, 2**70, "", [], {},
    ],
)
def test_the_bytes_are_the_same(value: Any) -> None:
    codec, projector = TaggedJsonCodec(), Projector()
    canon = Canonicalizer(codec, projector, max_input_bytes=1 << 20, max_result_bytes=1 << 20)
    expected = json.dumps(
        codec._to_json(projector.project(value)),
        sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
    ).encode()
    assert canon.input_bytes(value) == canon.result_bytes(value) == expected


def test_what_it_refuses_and_a_rule_for_dicts() -> None:
    def canon(projector: Projector) -> Canonicalizer:
        return Canonicalizer(TaggedJsonCodec(), projector, max_input_bytes=99, max_result_bytes=99)

    for value in ({1: 2}, float("nan"), [float("inf")]):
        with pytest.raises(DoryError) as refused:
            canon(Projector()).input_bytes(value)
        assert refused.value.reason is Reason.UNSUPPORTED
    projector = Projector()
    projector.register(dict, lambda d: sorted(d))
    assert canon(projector).input_bytes({"b": 1, "a": 2}) == b'["a","b"]'
