"""A workflow ID that commits at most once, and cancelling (dory/once.py)."""

from __future__ import annotations

import asyncio
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

import dory
from dory import DoryError, Once, Reason
from dory._binding import DatabaseBinding
from dory._errors import CommitOutcomeUnknown
from support import Calls, Db, data, reason, run_once, wid


def make(db: Db, **settings: Any) -> Once:
    return Once(db.dory(**settings), tenant_id=f"tenant-{uuid.uuid4().hex[:8]}")


def refused(once: Once, workflow_id: str, f: Any, *args: Any) -> Reason:
    with pytest.raises(DoryError) as failed:
        run_once(once, workflow_id, f, *args)
    assert failed.value.workflow_id == workflow_id
    return failed.value.reason


def test_the_second_run_returns_the_first_ones_output(db: Db) -> None:
    """The row commits with the workflow's writes; another run of the ID runs
    nothing. The output comes back as the canonical encoding keeps it, both
    times. Another input, or another name, is refused."""
    once, model, workflow_id = make(db), Calls(), wid()

    def workflow(note: str) -> Any:
        n = data("read", db.read, "order")
        data("insert", db.insert, n)
        reason("model", model, note)
        return (n, {"note": note})

    assert run_once(once, workflow_id, workflow, "x") == (41, {"note": "x"})
    db.add("order", 1)
    assert run_once(once, workflow_id, workflow, "x") == (41, {"note": "x"})
    assert db.orders() == [41] and model.n == 1
    assert refused(once, workflow_id, workflow, "y") is Reason.INPUT_MISMATCH
    row = once.find(workflow_id)
    assert (row.status, row.name) == ("SUCCESS", "workflow")
    # Another tenant's workflow of the same ID is another workflow.
    assert make(db).find(workflow_id) is None


def test_a_failure_is_not_recorded(db: Db) -> None:
    """The workflow raises, so nothing commits and there is no row: the same
    ID may run again."""
    once, workflow_id, fails = make(db), wid(), [True]

    def workflow() -> str:
        data("insert", db.insert, 7)
        if fails[0]:
            raise ValueError("not today")
        return "done"

    with pytest.raises(ValueError, match="not today"):
        run_once(once, workflow_id, workflow)
    assert once.find(workflow_id) is None and db.orders() == []
    fails.clear()
    fails.append(False)
    assert run_once(once, workflow_id, workflow) == "done" and db.orders() == [7]


def test_two_executions_at_once(db: Db) -> None:
    """Both get as far as their LLM call before either commits. One commits;
    the other's insert of the row fails in V, and it returns the output of
    the first."""
    if db.backend == "sqlite":
        pytest.skip("PostgreSQL and SQL Server only")
    once, workflow_id, both = make(db), wid(), threading.Barrier(2)
    made: list[str] = []

    def workflow() -> str:
        answer = reason("model", llm)
        data("add", add)
        return str(answer)

    def llm() -> str:
        both.wait(10)
        made.append(uuid.uuid4().hex)
        return made[-1]

    def add(session: Session) -> None:
        session.execute(sa.text(f"UPDATE {db.t('counter')} SET n = n + 1 WHERE name = 'order'"))

    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda _: run_once(once, workflow_id, workflow), range(2))
    assert a == b and len(made) == 2 and db.value("order") == 42


def test_cancel(db: Db) -> None:
    """Before the workflow begins, it never runs; while its LLM is called, the
    next LLM call is not made; after that, V cannot commit; once it has
    committed, that stays."""
    once = make(db)
    model = Calls()

    before = wid()
    assert once.cancel(before) == "CANCELLED" and once.cancel(before) == "CANCELLED"
    assert refused(once, before, lambda: reason("model", model)) is Reason.CANCELLED
    assert model.n == 0

    during, second = wid(), Calls()

    def two_calls() -> None:
        reason("first", lambda: once.cancel(during))
        reason("second", second)

    assert refused(once, during, two_calls) is Reason.CANCELLED and second.n == 0

    late = wid()

    def writes() -> None:
        data("insert", db.insert, 7)
        reason("last", lambda: once.cancel(late))

    assert refused(once, late, writes) is Reason.CANCELLED and db.orders() == []

    done = wid()
    assert run_once(once, done, lambda: "done") == "done"
    assert once.cancel(done) == "SUCCESS" and run_once(once, done, lambda: "done") == "done"


def test_an_acknowledgement_lost_at_commit(db: Db, monkeypatch: pytest.MonkeyPatch) -> None:
    """V committed and the connection was lost before the answer. PostgreSQL
    says what became of V. On the others the core cannot tell, and the row
    does: the caller gets the output either way."""
    once, workflow_id, commit = make(db), wid(), DatabaseBinding.commit

    def lost(self: DatabaseBinding, v: Any) -> None:
        commit(self, v)
        raise CommitOutcomeUnknown("gone")

    monkeypatch.setattr(DatabaseBinding, "commit", lost)

    def workflow() -> str:
        data("insert", db.insert, 7)
        return "done"

    assert run_once(once, workflow_id, workflow) == "done"
    assert db.orders() == [7]


def test_async(db: Db) -> None:
    once, workflow_id, model = make(db), wid(), Calls()

    async def llm(prompt: str) -> str:
        await asyncio.sleep(0)
        model()
        return prompt + "!"

    async def workflow(prompt: str) -> str:
        data("insert", db.insert, 7)
        assert dory.current_workflow_id() == workflow_id
        return str(await reason("model", llm, prompt))

    async def main() -> list[Any]:
        return [await run_once(once, workflow_id, workflow, "hi") for _ in range(2)]

    assert asyncio.run(main()) == ["hi!", "hi!"]
    assert model.n == 1 and db.orders() == [7]


def test_an_async_function_is_an_async_def(db: Db) -> None:
    """A lambda that returns a coroutine is refused: from a recorded output
    nobody could tell that the caller awaits it."""
    once, workflow_id = make(db), wid()

    async def workflow(_: None) -> str:
        return "done"

    with pytest.raises(TypeError, match="async def"):
        once.run(workflow_id, None, lambda x: workflow(x))
    assert once.find(workflow_id) is None
    assert asyncio.run(once.run(workflow_id, None, workflow)) == "done"


def test_stable_id(db: Db) -> None:
    """The same in every execution of the call and of the workflow; another
    for another label, call or workflow."""
    once, seen = make(db), {}

    def workflow() -> None:
        for name in ("a", "b"):
            data(name, lambda session, call: seen.setdefault(
                (dory.current_workflow_id(), call), []).append((dory.stable_id("x"), dory.stable_id("y"))), name)
        reason("model", Calls())

    for _ in range(2):
        run_once(once, wid(), workflow)
    assert all(len(set(ids)) == 1 and len(ids) >= 2 for ids in seen.values())
    assert len({i for ids in seen.values() for i in ids[0]}) == 8
    with pytest.raises(DoryError, match="outside a Data call"):
        dory.stable_id("x")


def test_the_table_is_made_once(db: Db) -> None:
    """migrate, for a deployment, and the first use, several at once."""
    dory.migrate(db.url)
    with ThreadPoolExecutor(4) as pool:
        assert list(pool.map(lambda _: make(db).find("none"), range(4))) == [None] * 4


def test_sql_servers_bounded_keys(db: Db) -> None:
    if db.backend != "mssql":
        pytest.skip("SQL Server only")
    once, workflow_id = make(db), "w" * 256
    assert refused(once, workflow_id, lambda: 1) is Reason.UNSUPPORTED
