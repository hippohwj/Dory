"""V skips the glue code, the function's own code between its calls, while every
Data call returns what the trace has: it executes the Data calls, takes the
Reason calls' recorded results, and commits. At another result V begins again
and runs the function. The outcome is the one Algorithm 1 has.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest
from sqlalchemy.orm import Session

import dory
from dory import Once
from dory._binding import DatabaseBinding
from dory._errors import RetryableDbError
from support import ALGORITHM_1, Calls, Db, Events, data, reason, run, run_once


def made(db: Db, **settings: Any) -> dory.Dory:
    """Without early validation, which would find a change before V."""
    return db.dory(**ALGORITHM_1, **settings)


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


@pytest.mark.parametrize("settings", [{}, ALGORITHM_1])
def test_nothing_changed_and_v_skips_the_glue_code(db: Db, events: Events, settings: dict[str, Any]) -> None:
    """V still goes through every call: the SQL runs, the LLM's answer is taken."""
    order = Order(db)
    assert run(db.dory(**settings), order) == 41
    assert order.runs == [False] and order.llm.n == 1
    assert db.orders() == [41] and db.value("order") == 42
    assert events.count("VALIDATE begin V") == 1
    assert [e for e in events.all() if e.startswith("VALIDATE")] == [
        "VALIDATE begin V",
        "VALIDATE run in V 0:read",
        "VALIDATE take recorded output 1:llm",
        "VALIDATE run in V 2:insert",
        "VALIDATE run in V 3:next",
        "VALIDATE every Data call returned the same, the glue code is skipped",
        "VALIDATE commit",
    ]


def test_another_result_and_the_function_runs_in_v(db: Db, events: Events) -> None:
    """The read returns 51 in V, and no request changes: the function runs in
    a V of its own, which commits. The V before it is no failed attempt."""
    order = Order(db, lambda: db.add("order", 10))
    assert run(made(db, K=1), order) == 51
    assert order.runs == [False, True] and order.llm.n == 1
    assert db.orders() == [51] and db.value("order") == 52
    assert events.count("VALIDATE begin V") == 2 and events.count("REPAIR") == 0
    assert events.count("VALIDATE another result: roll back V") == 1
    assert events.count("committed in attempt 1") == 1


def test_a_changed_request_repairs(db: Db, events: Events) -> None:
    order = Order(db, lambda: db.add("order", 10), asks=True)
    assert run(made(db), order) == 51
    assert order.llm.n == 2 and db.orders() == [51] and db.value("order") == 52
    assert events.count("VALIDATE deviation at call 1: roll back V") == 1
    # Speculate, V up to the request, repair. The last V skips the glue code.
    assert order.runs == [False, True, False]


def test_a_conflict_in_v_and_v_again(db: Db, events: Events, monkeypatch: pytest.MonkeyPatch) -> None:
    real, failed = DatabaseBinding.run_in_savepoint, []

    def conflicts_once(self: Any, tx: Any, call: Any, **kwargs: Any) -> Any:
        if call.name == "next" and not kwargs and not failed and events.count("VALIDATE begin V"):
            failed.append(call)
            raise RetryableDbError("40001", "injected")
        return real(self, tx, call, **kwargs)

    monkeypatch.setattr(DatabaseBinding, "run_in_savepoint", conflicts_once)
    order = Order(db)
    assert run(made(db), order) == 41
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

    assert run(made(db), workflow) == "taken"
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

    assert run(made(db), workflow) == 42

    def always() -> None:
        data("insert", db.insert, 1)
        raise ValueError("always")

    with pytest.raises(ValueError, match="always"):
        run(made(db), always)
    assert db.orders() == []


def test_what_v_wrote_before_the_difference_is_undone(db: Db) -> None:
    """The insert comes before the read that changed: the V that
    skipped the glue code has executed it, and the V that commits does it once."""
    llm, runs = Calls(lambda: db.add("order", 1)), []

    def workflow() -> int:
        runs.append(1)
        data("insert", db.insert, 7)
        n = int(data("read", db.read, "order"))
        reason("llm", llm, "the same")
        return n

    assert run(made(db), workflow) == 42
    assert len(runs) == 2 and db.orders() == [7]


# --- finish, variables, a workflow ID, a durable framework ----------------------


@pytest.mark.parametrize("change", [0, 10])
@pytest.mark.parametrize("sync", [True, False])
def test_finish_gets_what_the_function_returned(db: Db, change: int, sync: bool) -> None:
    """It runs in V, also in the V in which the function did not run."""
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

    d = made(db)
    output = run(d, order, finish=finish) if sync else asyncio.run(run(d, later, finish=finish))
    n = 41 + change
    assert output == f"order {n}" and seen == [n]
    assert order.runs == [False] + ([True] if change else [])
    assert db.value("order") == 100 + n and db.orders() == [n]


def test_finish_raises_and_nothing_is_committed(db: Db) -> None:
    def finish(_: int) -> None:
        raise ValueError("finish")

    with pytest.raises(ValueError, match="finish"):
        run(made(db), Order(db), finish=finish)
    assert db.orders() == [] and db.value("order") == 41


@pytest.mark.parametrize("change", [0, 10])
def test_what_a_step_recorded_is_checked_in_v(db: Db, change: int) -> None:
    """After a crash the trace has the results of the execution before it. V
    executes the Data calls all the same, and finds the one that is out of date."""
    records: dict[int, Any] = {}

    def step(call: dory.Call, execute: Any) -> Any:
        if call.position not in records:
            if call.position == 2 and crash:
                raise KeyboardInterrupt
            records[call.position] = execute()
        return records[call.position]

    order, crash = Order(db), True
    with pytest.raises(KeyboardInterrupt):
        run(made(db), order, step=step)
    assert sorted(records) == [0, 1] and db.orders() == []
    db.add("order", change)
    crash = False
    assert run(made(db), order, step=step) == 41 + change
    assert order.runs == [False, False] + ([True] if change else []) and order.llm.n == 1
    assert db.orders() == [41 + change]


def test_a_variable_is_vs_own(db: Db) -> None:
    """The second call reads the variable that the first bound in V; the value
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

    assert run(made(db), counted) == "placed"
    assert runs == [1] and db.orders() == [51]


def test_once_records_the_completion(db: Db) -> None:
    once = Once(made(db))
    order, wid = Order(db), f"wf-{uuid.uuid4().hex[:10]}"
    assert run_once(once, wid, order) == 41 and order.runs == [False]
    assert run_once(once, wid, order) == 41 and order.runs == [False]
    assert db.orders() == [41]
    assert once.cancel(wid) == "SUCCESS"
