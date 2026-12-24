"""Going on after a crash from the host's records of the completed steps
(_records.py; the paper's Section 3.5).

Here the host is a list in memory: Host keeps what Dory saves, through JSON
as a real host would, and gives it to the next execution of the same
workflow. A crash is a BaseException that nothing in Dory handles: the
execution is gone, its V rolled back, as if the process had ended there.

Every test runs on PostgreSQL (DORY_TEST_DATABASE_URL) and on SQL Server
(DORY_TEST_MSSQL_URL); the SQLite case needs no setup and does not count.
"""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from collections.abc import Iterator
from typing import Any, Callable, Optional

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from dory import _runtime as dory
from dory._binding import _STARTED_AND_XID
from dory._errors import ComputeStepError, DoryError, Reason
from dory._records import StepRecord
from dory._types import RetryPolicy
from test_handles import Db, compute, db, wid  # noqa: F401  (db is a fixture)
from test_replay import Steps
from test_requests import Events, add, events, put  # noqa: F401  (events is a fixture)


class Crash(BaseException):
    """The process ends here."""


class Host:
    """Runs one workflow's executions, and keeps its records."""

    def __init__(self, runtime: dory.DoryRuntime, fn: Callable[..., Any]) -> None:
        self.runtime, self.fn, self.id = runtime, fn, wid()
        self.rows: list[str] = []
        self.executions = 0
        self.fail: Optional[Exception] = None  # save raises it

    def load(self) -> Iterator[StepRecord]:
        for row in self.rows:
            record = StepRecord.from_dict(json.loads(row))
            assert record is not None
            yield record

    def save(self, record: StepRecord) -> None:
        if self.fail is not None:
            raise self.fail
        self.rows.append(json.dumps(record.to_dict()))

    def steps(self) -> list[str]:
        """What was saved, in order: "<position>:<name>"."""
        return [f"{r['step_id']}:{r['function_name']}" for r in map(json.loads, self.rows)]

    def run(self) -> Any:
        self.executions += 1
        call = (self.id, f"e{self.executions}", "wf", self.fn, (), {})
        if asyncio.iscoroutinefunction(self.fn):
            return asyncio.run(self.runtime.run_async(*call, records=self))
        return self.runtime.run(*call, records=self)

    def crash(self) -> None:
        with pytest.raises(Crash):
            self.run()


class Model:
    """The compute steps of a workflow, each counted under its name. at says
    what happens during the n-th execution of one, such as a crash."""

    def __init__(self, **at: Callable[[int], None]) -> None:
        self.calls: Counter[str] = Counter()
        self.at = at

    def __call__(self, name: str, *values: Any) -> Any:
        def step(*args: Any) -> Any:
            self.calls[name] += 1
            if name in self.at:
                self.at[name](self.calls[name])
            return args[0] if args else None

        return compute(name, step, *values)


def crash_at(n: int) -> Callable[[int], None]:
    def at(call: int) -> None:
        if call == n:
            raise Crash

    return at


def test_goes_on_from_the_first_step_not_completed(db: Db, events: Events) -> None:  # noqa: F811
    """The process ends during the third model call. The next execution takes
    the two answers and the read from the records, asks the third again, and
    commits once. V runs every db step itself."""
    step, model = Steps(db), Model(third=crash_at(1))

    def workflow() -> int:
        n = step("read", step.read, "order")
        n = model("second", model("first", n))
        n = model("third", n)
        step("insert", step.insert, n)
        return n

    host = Host(db.runtime(), workflow)
    host.crash()
    assert host.steps() == ["0:read", "1:first", "2:second"] and db.orders() == []
    assert host.run() == 41
    assert db.orders() == [41]
    assert model.calls == {"first": 1, "second": 1, "third": 2}
    # The insert's transaction outside V executes the read again, V both.
    assert step.runs == {"read": 3, "insert": 2}
    assert events.count("PREPARE take recorded result") == 3
    assert host.steps() == ["0:read", "1:first", "2:second", "3:third", "4:insert"]
    assert host.run() == 41  # finished: the outcome, nothing runs
    assert model.calls["third"] == 2 and step.runs["insert"] == 2


@pytest.mark.parametrize("seen", [True, False], ids=["seen", "not seen"])
def test_a_stale_record_is_found_in_v(db: Db, seen: bool) -> None:  # noqa: F811
    """Others change what the read returned while the workflow is down. The
    recorded answer to a request that holds the old value is asked again
    after V; one that does not is kept. The insert has V's value."""
    step, model = Steps(db), Model(last=crash_at(1))

    def workflow() -> int:
        n = step("read", step.read, "order")
        model("first", n if seen else n > 0)
        model("last")
        step("insert", step.insert, n)
        return n

    host = Host(db.runtime(), workflow)
    host.crash()
    add(db, "order", 5)
    assert host.run() == 46 and db.orders() == [46]
    assert model.calls == {"first": 2 if seen else 1, "last": 2}


def test_early_validation_finds_a_stale_record_before_v(db: Db, events: Events) -> None:  # noqa: F811
    """With early validation the first db step the recovery executes finds
    that the recorded read is out of date, and repair runs before any V."""
    if db.backend == "sqlite":
        pytest.skip("PostgreSQL and SQL Server only")
    step, model = Steps(db), Model(last=crash_at(1))

    def workflow() -> int:
        n = step("read", step.read, "order")
        model("first", n)
        model("last")
        step("insert", step.insert, n)
        return n

    host = Host(db.runtime(early_validation="repair"), workflow)
    host.crash()
    add(db, "order", 5)
    assert host.run() == 46 and db.orders() == [46]
    assert events.count("PREPARE early repair: deviation at step 0") == 1
    assert events.count("VALIDATE begin V") == 1
    assert model.calls == {"first": 2, "last": 2}


def test_a_crash_in_repair(db: Db) -> None:  # noqa: F811
    """V reads 46, so the answer to 41 no longer holds, and the process ends
    in the repair, after the first model call has been made for 46. The
    records have the read V made and that answer, so the next execution asks
    only the rest."""
    step = Steps(db)

    def second(n: int) -> None:
        if n == 1:
            add(db, "order", 5)  # after the read: V finds it
        elif n == 2:
            raise Crash

    model = Model(second=second)

    def workflow() -> int:
        n = step("read", step.read, "order")
        n = model("second", model("first", n))
        step("insert", step.insert, n)
        return n

    host = Host(db.runtime(), workflow)
    host.crash()
    assert model.calls == {"first": 2, "second": 2}
    assert host.steps() == ["0:read", "1:first", "2:second", "3:insert", "0:read", "1:first"]
    assert host.run() == 46 and db.orders() == [46]
    assert model.calls == {"first": 2, "second": 3}


def test_a_db_step_from_before_the_repair_is_executed(db: Db) -> None:  # noqa: F811
    """The repair ran again from the first model call and ended before the
    last db step. That step's record is of the run before: the next
    execution executes it, on what the database holds now."""
    step = Steps(db)

    def first(n: int) -> None:
        if n == 2:
            add(db, "b", 5)

    def between(n: int) -> None:
        if n == 1:
            add(db, "order", 1)
        elif n == 2:
            raise Crash

    model = Model(first=first, between=between)
    put(db, "b", 10)

    def workflow() -> list[int]:
        n = step("read", step.read, "order")
        model("first", n)
        model("between", n)
        return [step("b", step.read, "b"), model("last", 0)]

    host = Host(db.runtime(), workflow)
    host.crash()
    # prepare 0-4, V, repair: the read V made, and the first model call.
    assert host.steps() == ["0:read", "1:first", "2:between", "3:b", "4:last", "0:read", "1:first"]
    before = step.runs["b"]
    assert host.run() == [15, 0]
    assert step.runs["b"] == before + 2  # in prepare and in V
    assert model.calls == {"first": 2, "between": 3, "last": 1}


def test_a_changed_step_or_request_is_not_taken(db: Db) -> None:  # noqa: F811
    """A record is taken for the same call only: not when the step's
    contract version is another one (new code), or its input."""
    state = {"version": "1", "input": "a", "crash": True}
    calls: list[str] = []

    def answer(text: str) -> str:
        calls.append(text)
        return text

    def workflow() -> str:
        out = dory.run_compute_step("ask", {"version": state["version"]}, answer, (state["input"],), {}, RetryPolicy())
        if state["crash"]:
            raise Crash
        return str(out)

    for change in ({}, {"version": "2"}, {"input": "b"}):
        calls.clear()
        state.update({"version": "1", "input": "a", "crash": True})
        host = Host(db.runtime(), workflow)
        host.crash()
        state.update({**change, "crash": False})
        assert host.run() == state["input"]
        assert len(calls) == (2 if change else 1)


def test_a_recorded_error_is_the_steps_result(db: Db) -> None:  # noqa: F811
    """A model call that failed, which the function went on from, is a
    completed step: it fails the same way again, without being tried."""
    tries: list[int] = []
    crash = [True]

    def fails() -> None:
        tries.append(1)
        raise ValueError("no answer")

    def workflow() -> list[str]:
        try:
            compute("fails", fails)
        except ComputeStepError as exc:
            if crash.pop() if crash else False:
                raise Crash from None
            return [exc.error.category, exc.error.message]
        raise AssertionError

    host = Host(db.runtime(), workflow)
    host.crash()
    assert host.run() == ["ValueError", "no answer"]
    assert len(tries) == 1


def test_a_handle_is_bound_again(db: Db) -> None:  # noqa: F811
    """The step that bound a handle is taken from the records. The step that
    reads the handle finds it all the same: its transaction executes the
    first one again."""
    step, model = Steps(db), Model(between=crash_at(1))

    def bind(session: Session) -> str:
        dory.bind("n_1", step.read(session, "order"))
        return "n_1"

    def workflow() -> int:
        step("bind", bind)
        model("between")
        return int(step("use", lambda session: dory.bound("n_1")))

    for settings in ({}, {"replay_writers_only": True}):
        model.calls.clear()
        host = Host(db.runtime(**settings), workflow)
        host.crash()
        assert host.run() == 41


@pytest.mark.parametrize("early", ["off", "repair"])
def test_with_writers_only_a_recorded_write_is_there(db: Db, early: str) -> None:  # noqa: F811
    """What a recorded step left in its transaction is not in its record: it
    counts as a writer until it has been executed again."""
    step, model = Steps(db), Model(between=crash_at(1))

    def workflow() -> int:
        step("read", step.read, "order")
        step("insert", step.insert, 7)
        model("between")
        step("count", step.count)
        return int(step("again", step.count))

    host = Host(db.runtime(replay_writers_only=True, early_validation=early), workflow)
    host.crash()
    step.runs.clear()
    assert host.run() == 1 and db.orders() == [7]
    # Before count both, before again the insert alone, unless early
    # validation compares the read; V.
    assert step.runs == {"read": 2 if early == "off" else 3, "insert": 3, "count": 2 if early == "off" else 3, "again": 2}


def test_parallel_steps(db: Db) -> None:  # noqa: F811
    """Two model calls at once; one has returned when the process ends. It
    alone is not asked again."""
    calls: Counter[str] = Counter()

    async def ask(name: str) -> str:
        calls[name] += 1
        if name == "slow":
            await asyncio.sleep(0.05)
            if calls[name] == 1:
                raise Crash
        return name

    async def workflow() -> list[str]:
        policy = RetryPolicy()
        both = [dory.run_compute_step("ask", {}, ask, (name,), {}, policy) for name in ("slow", "fast")]
        return list(await asyncio.gather(*both))

    host = Host(db.runtime(), workflow)
    host.crash()
    assert host.steps() == ["1:ask"]
    assert host.run() == ["slow", "fast"]
    assert calls == {"slow": 2, "fast": 1}


def test_nothing_is_recorded_in_v(db: Db) -> None:  # noqa: F811
    """A V that runs into a conflict, or commits, saves nothing."""
    step, in_v = Steps(db), []

    def workflow() -> int:
        return int(step("read", step.read, "order"))

    host = Host(db.runtime(), workflow)
    commit = host.runtime._binding.commit

    def spy(*args: Any, **kwargs: Any) -> Any:
        in_v.append(list(host.steps()))
        return commit(*args, **kwargs)

    host.runtime._binding.commit = spy  # type: ignore[method-assign]
    assert host.run() == 41
    assert in_v == [["0:read"]] and host.steps() == ["0:read"]


def test_a_host_that_refuses_the_record_ends_the_run(db: Db) -> None:  # noqa: F811
    """The host raises LOST_OWNERSHIP: another execution has the workflow, and
    this one stops, whatever the function does with the error. Dory records
    no outcome, so that the other execution can."""
    step, model = Steps(db), Model()

    def workflow() -> int:
        try:
            step("read", step.read, "order")
        except Exception:
            pass
        return int(model("ask", 1))

    host = Host(db.runtime(), workflow)
    host.fail = DoryError(Reason.LOST_OWNERSHIP)
    with pytest.raises(DoryError) as lost:
        host.run()
    assert lost.value.reason is Reason.LOST_OWNERSHIP and model.calls == {}
    host.fail = None
    assert host.run() == 1


def test_a_record_that_cannot_be_written_is_left_out(  # noqa: F811
    db: Db, caplog: pytest.LogCaptureFixture
) -> None:
    """Any other error of the host costs the record, not the workflow."""
    step = Steps(db)
    host = Host(db.runtime(), lambda: step("read", step.read, "order"))
    host.fail = OSError("disk full")
    assert host.run() == 41
    assert "was not recorded" in caplog.text


def test_the_hosts_commits_are_not_progress(db: Db) -> None:  # noqa: F811
    """A host may keep its records on the business database's server, where
    every commit moves the transaction IDs Dory reads progress from. Its
    records are left out, as Dory's own bookkeeping is."""
    if db.backend != "postgresql":
        pytest.skip("PostgreSQL only")
    rt = db.runtime()
    own = rt._status.own  # type: ignore[attr-defined]

    def note(server: Optional[str] = None) -> bool:
        """Whether the transaction's ID is left out."""
        with db.engine.begin() as conn:
            conn.execute(sa.text(f"UPDATE {db.t('counter')} SET n = n WHERE name = 'order'"))
            started, xid = conn.exec_driver_sql(_STARTED_AND_XID).one()
            if server is not None:  # as if conn were on a server that is not the business database's
                rt._binding._own_server[started] = False
            rt.not_progress(conn)
        return int(xid) in own.recent()

    assert note()
    with db.engine.begin() as conn:
        rt.not_progress(conn)  # wrote nothing: there is no ID to leave out
    assert not note(server="another")
