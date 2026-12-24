"""What decides whether V commits: the requests of the compute steps, not the
results of the db steps (dory/_attempt.py). Validate runs the workflow
function in V; it commits when every compute step is asked what the memo has
an answer to, and otherwise the function runs again from there, outside V.

Plain workflow functions through DoryRuntime.run and run_async, without a
host. Compute steps stand for the model and are counted; other transactions
commit while they run. The refund is the example of the design: L0 plans, a
db step reads what was refunded so far (X), L1 proposes an amount B, the code
pays A = min(B, 500 - X), L2 writes the notice from A, and a db step records
the refund.

Every test runs on PostgreSQL (DORY_TEST_DATABASE_URL) and on SQL Server
(DORY_TEST_MSSQL_URL); the SQLite case needs no setup and does not count.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from collections.abc import Iterator
from typing import Any, Callable, Optional

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from dory import ComputeStepError, DoryError, DoryRuntime, Reason
from dory import _runtime as dory
from dory._binding import CONFLICT, DatabaseBinding
from dory._errors import RetryableDbError
from dory._types import RetryPolicy
from test_handles import Calls, Db, DbStep, compute, db, db_step, run, wid  # noqa: F401  (db is a fixture)

ONCE = RetryPolicy()


class Events:
    """Dory's DEBUG events of the test's workflows, without the workflow ID."""

    def __init__(self, caplog: pytest.LogCaptureFixture) -> None:
        self._caplog = caplog

    def all(self) -> list[str]:
        texts = (r.getMessage() for r in self._caplog.records if r.name.startswith("dory"))
        return [m.group(1) for t in texts if (m := re.match(r"Dory \S+ a\d+ (.*)", t))]

    def count(self, pattern: str) -> int:
        return sum(1 for e in self.all() if re.match(pattern, e))


@pytest.fixture
def events(caplog: pytest.LogCaptureFixture) -> Iterator[Events]:
    caplog.set_level(logging.DEBUG, logger="dory")
    yield Events(caplog)


def put(db: Db, name: str, n: int) -> None:  # noqa: F811
    db.execute(f"INSERT INTO {db.t('counter')} (name, n) VALUES (:name, :n)", name=name, n=n)


def add(db: Db, name: str, n: int) -> None:  # noqa: F811
    """Another transaction adds n to a row and commits."""
    db.execute(f"UPDATE {db.t('counter')} SET n = n + :n WHERE name = :name", name=name, n=n)


def value(db: Db, name: str) -> Optional[int]:  # noqa: F811
    return db.scalar(f"SELECT n FROM {db.t('counter')} WHERE name = :name", name=name)


def read(db: Db) -> DbStep:  # noqa: F811
    def step(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> int:
        text = sa.text(f"SELECT n FROM {db.t('counter')} WHERE name = :name")
        return int(session.execute(text, {"name": args[0]}).scalar_one())

    return step


def write(db: Db) -> DbStep:  # noqa: F811
    """Sets a row: args are its name and value."""

    def step(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> None:
        text = sa.text(f"UPDATE {db.t('counter')} SET n = :n WHERE name = :name")
        session.execute(text, {"name": args[0], "n": args[1]})

    return step


# --- the refund -----------------------------------------------------------------


class Refund:
    """The refund workflow; others refund `more` while L2 writes the notice."""

    def __init__(self, db: Db, more: int) -> None:  # noqa: F811
        put(db, "refunded", 300)
        put(db, "paid", 0)
        self.db = db
        self.l0, self.l1 = Calls(), Calls()
        self.l2 = Calls(lambda: add(db, "refunded", more) if more else None)
        self.amounts: list[int] = []

    def __call__(self) -> dict[str, Any]:
        compute("L0", self.l0, "plan")
        refunded = db_step(self.db, "read_refunded", read(self.db), "refunded")
        proposed = compute("L1", self.l1, 100)
        amount = min(proposed, max(0, 500 - refunded))
        self.amounts.append(amount)
        notice = compute("L2", self.l2, f"We refund {amount} dollars.")
        db_step(self.db, "pay", write(self.db), "paid", amount)
        db_step(self.db, "add", write(self.db), "refunded", refunded + amount)
        return {"notice": notice, "refunded_before": refunded}

    @property
    def model_calls(self) -> tuple[int, int, int]:
        return self.l0.n, self.l1.n, self.l2.n


def test_a_changed_row_that_changes_no_request_commits_in_the_same_v(db: Db, events: Events) -> None:  # noqa: F811
    """Others refund 50: V reads 350, the amount stays 100 and so does the
    notice's request. V commits: no model call, no second V. What it writes
    and returns comes from its own reads."""
    refund = Refund(db, more=50)
    assert run(db.runtime(), refund) == {"notice": "We refund 100 dollars.", "refunded_before": 350}
    assert refund.model_calls == (1, 1, 1)
    assert (value(db, "paid"), value(db, "refunded")) == (100, 450)
    assert events.count("VALIDATE begin V") == 1 and events.count("REPAIR") == 0
    assert events.count(r"VALIDATE changed 1:read_refunded: recorded 300, now 350") == 1


def test_a_changed_request_repairs_from_there_with_vs_results(db: Db, events: Events) -> None:  # noqa: F811
    """Others refund 150: V reads 450, so the amount is 50 and the notice's
    request another one. Repair goes on from the notice, step 3: the calls
    before it take V's results, the refund's read among them."""
    refund = Refund(db, more=150)
    assert run(db.runtime(), refund) == {"notice": "We refund 50 dollars.", "refunded_before": 450}
    assert refund.model_calls == (1, 1, 2)
    assert refund.amounts == [100, 50, 50, 50]  # prepare, V, repair, V
    assert (value(db, "paid"), value(db, "refunded")) == (50, 500)
    assert events.count("VALIDATE begin V") == 2
    assert events.count("VALIDATE deviation at step 3: roll back V") == 1
    assert events.count(r"REPAIR run the function from step 3") == 1
    assert [e for e in events.all() if e.startswith("REPAIR claim")] == [
        "REPAIR claim 0:L0", "REPAIR claim 1:read_refunded", "REPAIR claim 2:L1",
    ]
    assert events.count("REPAIR execute 3:L2") == 1


@pytest.mark.parametrize("mode, calls", [("reuse", (1, 2, 1)), ("prefix", (1, 2, 2))])
def test_repair_mode(db: Db, mode: str, calls: tuple[int, int, int]) -> None:  # noqa: F811
    """After the deviation, "reuse" asks a model again only when its request
    changed; "prefix", the base protocol, asks every one again."""
    first, second, third = Calls(), Calls(lambda: add(db, "order", 1)), Calls()

    def workflow() -> int:
        compute("first", first, "a")
        n = db_step(db, "read", read(db), "order")
        compute("second", second, n)
        compute("third", third, "the same")
        return int(n)

    assert run(db.runtime(repair_mode=mode), workflow) == 42
    assert (first.n, second.n, third.n) == calls


# --- the function goes another way --------------------------------------------------


@pytest.mark.parametrize("way", ["fewer", "more", "another kind"])
def test_the_code_branches_on_what_the_model_does_not_see(db: Db, way: str) -> None:  # noqa: F811
    """The row passes 50 before V, and the code goes another way: without
    the last model call (V commits), with one db step more before it (its
    position changes: it is asked again), or with a model call in place of a
    db step (it is asked, and the one after it takes its old answer)."""
    put(db, "flag", 0)
    think, last = Calls(lambda: add(db, "order", 20)), Calls()
    another = Calls()

    def workflow() -> str:
        n = db_step(db, "read", read(db), "order")
        compute("think", think, "x")
        if n >= 50:
            if way == "fewer":
                return f"short {n}"
            if way == "more":
                db_step(db, "flag", write(db), "flag", 1)
            else:
                compute("another", another, "y")
        elif way == "another kind":
            db_step(db, "flag", write(db), "flag", 2)
        compute("last", last, "z")
        return f"long {n}"

    result = run(db.runtime(), workflow)
    if way == "fewer":
        assert (result, last.n) == ("short 61", 1)
    elif way == "more":
        assert (result, last.n, value(db, "flag")) == ("long 61", 2, 1)
    else:
        assert (result, last.n, another.n, value(db, "flag")) == ("long 61", 1, 1, 0)
    assert think.n == 1


def test_a_run_that_catches_everything_still_ends(db: Db) -> None:  # noqa: F811
    """The signal that ends V's run passes `except Exception`; code that
    catches BaseException does not keep V going either: every later step call
    raises it again."""
    model = Calls(lambda: add(db, "order", 1))

    def workflow() -> int:
        n = db_step(db, "read", read(db), "order")
        try:
            compute("model", model, n)
        except BaseException:
            pass
        db_step(db, "write", write(db), "order", n + 100)
        return int(n)

    assert run(db.runtime(), workflow) == 42
    assert model.n == 2 and value(db, "order") == 142


# --- a workflow that is not deterministic -------------------------------------------


def test_a_request_that_changes_by_itself_fails_at_once(db: Db, events: Events) -> None:  # noqa: F811
    """The request holds the time: V's is another although every step before
    it gave the same result. Others commit all the while; that does not
    excuse it."""
    model = Calls(lambda: add(db, "order", 1))

    def workflow() -> None:
        put_read = db_step(db, "read", read(db), "fixed")
        compute("model", model, f"{put_read} at {time.time_ns()}")

    put(db, "fixed", 1)
    with pytest.raises(DoryError) as failed:
        run(db.runtime(), workflow)
    assert failed.value.reason is Reason.NONDETERMINISTIC_WORKFLOW
    assert model.n == 1 and events.count("VALIDATE begin V") == 1


def test_a_step_that_changes_by_itself(db: Db) -> None:  # noqa: F811
    """A db step returns a new random ID each time and nobody commits
    anything. A model that sees it is asked something else every time:
    NONDETERMINISTIC_STEP at once. One that does not see it is not: V
    commits, with V's ID."""
    ids: list[str] = []

    def new_id(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> str:
        session.execute(sa.text("SELECT 1"))
        ids.append(uuid.uuid4().hex)
        return ids[-1]

    unseen = Calls()

    def fine() -> str:
        made = db_step(db, "new_id", new_id)
        compute("model", unseen, "hello")
        return str(made)

    assert run(db.runtime(), fine) == ids[1]
    assert len(ids) == 2 and unseen.n == 1

    if db.backend == "sqlite":
        return  # it cannot tell whether others commit: three deviations
    seen = Calls()

    def wrong() -> str:
        return str(compute("model", seen, db_step(db, "new_id", new_id)))

    with pytest.raises(DoryError) as failed:
        run(db.runtime(), wrong)
    assert failed.value.reason is Reason.NONDETERMINISTIC_STEP and seen.n == 1


# --- errors ----------------------------------------------------------------------------


def test_a_recorded_error_is_an_answer_too(db: Db) -> None:  # noqa: F811
    """The model fails, the workflow goes on without it. V's request is the
    same, so V takes the error as recorded and commits: one call."""
    calls = Calls()

    def fails(prompt: str) -> str:
        calls()
        raise ValueError("no answer")

    def workflow() -> str:
        n = db_step(db, "read", read(db), "order")
        try:
            compute("model", fails, "hello")
        except ComputeStepError as exc:
            db_step(db, "write", write(db), "order", n + 1)
            return f"{exc.error.category}: {exc.error.message}"
        return "answered"

    assert run(db.runtime(), workflow) == "ValueError: no answer"
    assert calls.n == 1 and value(db, "order") == 42


def test_repair_asks_again_where_the_model_failed(db: Db) -> None:  # noqa: F811
    """An error after the deviation is no answer: repair asks once more."""
    first = Calls(lambda: add(db, "order", 1))
    tries = Calls()

    def shaky(prompt: str) -> str:
        tries()
        if tries.n == 1:
            raise ValueError("busy")
        return "fine"

    def workflow() -> str:
        compute("first", first, db_step(db, "read", read(db), "order"))
        try:
            return str(compute("second", shaky, "hello"))
        except ComputeStepError:
            return "gave up"

    assert run(db.runtime(), workflow) == "fine"
    assert (first.n, tries.n) == (2, 2)


class TooMuch(Exception):
    pass


def test_a_business_error_of_vs_run_undoes_its_writes(db: Db) -> None:  # noqa: F811
    """Only V's run finds that the limit is passed, after its write: the
    workflow ends as a business error and the write is gone."""
    model = Calls(lambda: add(db, "order", 20))

    def workflow() -> int:
        n = db_step(db, "read", read(db), "order")
        compute("model", model, "x")
        db_step(db, "write", write(db), "order", 0)
        if n > 50:
            raise TooMuch(n)
        return int(n)

    with pytest.raises(DoryError) as failed:
        run(db.runtime(), workflow, business_errors=(TooMuch,))
    assert failed.value.reason is Reason.BUSINESS_ERROR and failed.value.detail["args"] == [61]
    assert value(db, "order") == 61 and model.n == 1


# --- a run outside V that ends early ------------------------------------------------------


@pytest.mark.parametrize("after", [False, True], ids=["last step", "a model call after it"])
def test_v_goes_on_past_an_early_end(  # noqa: F811
    db: Db, events: Events, monkeypatch: pytest.MonkeyPatch, after: bool
) -> None:
    """The write meets 40001 twice outside V, so prepare's memo ends before
    it. V runs the write itself; it commits when nothing is left to ask, and
    otherwise the model call after it is the deviation."""
    outside = DatabaseBinding.run_outside_v
    model, reply = Calls(), Calls()

    def refused(self: DatabaseBinding, prior: Any, call: Any, *rest: Any) -> Any:
        if call.function_name == "write" and reply.n == 0:
            raise RetryableDbError(CONFLICT)
        return outside(self, prior, call, *rest)

    monkeypatch.setattr(DatabaseBinding, "run_outside_v", refused)

    def workflow() -> int:
        n = db_step(db, "read", read(db), "order")
        compute("model", model, n)
        db_step(db, "write", write(db), "order", n + 1)
        if after:
            if events.count("REPAIR run the function"):
                monkeypatch.setattr(DatabaseBinding, "run_outside_v", outside)
            compute("reply", reply, "done")
        return int(n)

    assert run(db.runtime(outside_v_lock_backoff_seconds=0.01), workflow) == 41
    assert value(db, "order") == 42 and model.n == 1
    assert events.count("PREPARE early end") == 1
    assert events.count("VALIDATE begin V") == (2 if after else 1)
    assert reply.n == (1 if after else 0)
    if after:
        assert events.count("VALIDATE deviation at step 3") == 1


# --- a host that needs a service --------------------------------------------------------------


def test_leave_v(db: Db, events: Events) -> None:  # noqa: F811
    """The host would have to fetch something in V: V is left, repair fetches
    it, and the next V has it."""
    kept: dict[str, str] = {}
    model = Calls()

    def workflow() -> str:
        n = db_step(db, "read", read(db), "order")
        if dory.validating() and "list" not in kept:
            dory.leave_v("a tool list")
        if not dory.validating() and events.count("VALIDATE"):
            kept["list"] = "fetched"  # repair; prepare did not come here, say
        return str(compute("model", model, n))

    assert run(db.runtime(), workflow) == "41"
    assert events.count("VALIDATE deviation at step 1") == 1
    assert model.n == 1 and kept == {"list": "fetched"}


# --- async workflow functions --------------------------------------------------------------------


def run_async(rt: DoryRuntime, *functions: Callable[..., Any]) -> list[Any]:
    """Run the async workflow functions together on one event loop."""

    async def main() -> list[Any]:
        return await asyncio.gather(
            *(rt.run_async(wid(), uuid.uuid4().hex, "wf", f, (), {}) for f in functions)
        )

    return asyncio.run(asyncio.wait_for(main(), 60))


async def ask(name: str, fn: Callable[..., Any], *args: Any) -> Any:
    return await dory.run_compute_step(name, {}, fn, args, {}, ONCE)


def test_two_workflows_of_one_loop_that_want_one_row(db: Db) -> None:  # noqa: F811
    """Both add to one counter and hold nothing of the event loop while
    their Vs wait for each other: both commit, one after the other."""
    if db.backend == "sqlite":
        pytest.skip("PostgreSQL and SQL Server only")

    async def think(prompt: str) -> str:
        await asyncio.sleep(0.05)
        return prompt

    async def workflow() -> int:
        n = db_step(db, "read", read(db), "order")
        await ask("model", think, "x")
        db_step(db, "write", write(db), "order", n + 1)
        return int(n)

    assert sorted(run_async(db.runtime(), *[workflow] * 4)) == [41, 42, 43, 44]
    assert value(db, "order") == 45


def test_one_request_of_a_parallel_group_changes(db: Db, events: Events) -> None:  # noqa: F811
    """Three steps of asyncio.gather, the second asked about a row that
    changes: repair asks it alone again. The first is before the deviation,
    the third takes its old answer."""
    asked: list[str] = []

    async def model(prompt: str) -> str:
        asked.append(prompt)
        await asyncio.sleep(0.01)
        if len(asked) == 3 and prompt == "c":
            add(db, "order", 1)
        return prompt

    async def workflow() -> list[str]:
        n = db_step(db, "read", read(db), "order")
        return list(await asyncio.gather(ask("a", model, "a"), ask("b", model, f"b{n}"), ask("c", model, "c")))

    assert run_async(db.runtime(), workflow) == [["a", "b42", "c"]]
    assert asked == ["a", "b41", "c", "b42"]
    assert events.count("REPAIR claim 1:a") == 1 and events.count("REPAIR reuse 3:c") == 1


def test_parallel_branches_keep_their_order_in_v(db: Db, events: Events) -> None:  # noqa: F811
    """Two branches of two model calls and a db step each. The second
    branch is the faster one in prepare, so its later steps came first. In V
    every answer is there at once; the steps are numbered as before."""

    async def model(prompt: str, seconds: float) -> str:
        await asyncio.sleep(seconds)
        return prompt

    async def branch(name: str, seconds: float) -> str:
        first = await ask("first", model, name, seconds)
        second = await ask("second", model, first + "2", seconds)
        db_step(db, "read", read(db), "order")
        return str(second)

    async def workflow() -> list[str]:
        return list(await asyncio.gather(branch("slow", 0.06), branch("fast", 0.01)))

    assert run_async(db.runtime(), workflow) == [["slow2", "fast2"]]
    assert events.count("VALIDATE commit") == 1 and events.count("VALIDATE begin V") == 1


@pytest.mark.parametrize("how", ["a failing member", "a timeout"])
def test_a_step_the_function_cancels(db: Db, events: Events, how: str) -> None:  # noqa: F811
    """One member of a group fails, which cancels the other while its model
    runs. In V the failure is there at once, and the other step waits for
    the cancel as it did. A step cancelled by a timeout is not cancelled
    again in V in time: it has no answer, and repair asks again."""
    asked = Calls()

    async def slow(prompt: str) -> str:
        asked()
        await asyncio.sleep(0.3 if how == "a failing member" or asked.n == 1 else 0.0)
        return prompt

    async def fails(prompt: str) -> str:
        await asyncio.sleep(0.01)
        raise ValueError("no")

    async def workflow() -> str:
        n = db_step(db, "read", read(db), "order")
        try:
            if how == "a timeout":
                return str(await asyncio.wait_for(ask("slow", slow, "x"), 0.2))
            async with asyncio.TaskGroup() as group:
                group.create_task(ask("slow", slow, "x"))
                group.create_task(ask("fails", fails, "y"))
        except* ComputeStepError:
            pass
        except* TimeoutError:
            pass
        db_step(db, "write", write(db), "order", n + 1)
        return "went on"

    result = run_async(db.runtime(), workflow)
    if how == "a failing member":
        assert result == ["went on"] and asked.n == 1 and value(db, "order") == 42
        assert events.count("VALIDATE begin V") == 1
    else:
        assert result == ["x"] and asked.n == 2


# --- early validation -----------------------------------------------------------------------------


def test_early_repair_keeps_unchanged_answers(db: Db, events: Events) -> None:  # noqa: F811
    """early_validation = "repair": the write's transaction outside V finds
    the read changed, and repair starts from the read at once. The request
    after it is unchanged: its answer is kept. No V fails."""
    if db.backend == "sqlite":
        pytest.skip("PostgreSQL and SQL Server only")
    model = Calls(lambda: add(db, "order", 1))

    def workflow() -> int:
        n = db_step(db, "read", read(db), "order")
        compute("model", model, "x")
        db_step(db, "write", write(db), "order", n + 1)
        return int(n)

    assert run(db.runtime(early_validation="repair"), workflow) == 42
    assert events.count("PREPARE early repair: deviation at step 0") == 1
    assert model.n == 1 and events.count("VALIDATE begin V") == 1


@pytest.mark.parametrize("busy", [False, True], ids=["quiet", "busy"])
def test_early_validation_and_a_random_id(  # noqa: F811
    db: Db, events: Events, monkeypatch: pytest.MonkeyPatch, busy: bool
) -> None:
    """A step that gives a new ID each time, which no request holds: starting
    again finds another one again. With nothing committed by others the run
    goes on at once. On a busy database, where others' commits could be why,
    it starts again once, sees that no request changed, and goes on too. V
    commits."""
    monkeypatch.setattr(DatabaseBinding, "committed_since", lambda self, snapshot: busy)
    model = Calls()

    def new_id(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> str:
        session.execute(sa.text("SELECT 1"))
        return uuid.uuid4().hex

    def workflow() -> str:
        db_step(db, "new_id", new_id)
        compute("model", model, "x")
        db_step(db, "write", write(db), "order", 7)
        return "done"

    assert run(db.runtime(early_validation="repair"), workflow) == "done"
    assert value(db, "order") == 7 and model.n == 1
    if db.backend != "sqlite":
        assert events.count("(PREPARE|REPAIR) early repair") == int(busy)
        assert events.count("VALIDATE begin V") == 1


@pytest.mark.parametrize("mode, calls", [("reuse", (1, 2, 1)), ("prefix", (1, 2, 2))])
def test_early_repair_begins_at_the_first_changed_request(  # noqa: F811
    db: Db, events: Events, mode: str, calls: tuple[int, int, int]
) -> None:
    """Early validation finds a db step changed; the requests after it decide
    what is asked again. The first one is unchanged and keeps its answer in
    both modes: it belongs to the prefix that matches. From the first changed
    one on, "prefix" asks every request again."""
    if db.backend == "sqlite":
        pytest.skip("PostgreSQL and SQL Server only")
    put(db, "a", 1)
    first, second, third = Calls(), Calls(), Calls(lambda: add(db, "a", 1))

    def workflow() -> int:
        seen = db_step(db, "read", read(db), "a")
        compute("first", first, "same")
        compute("second", second, seen)
        compute("third", third, "same")
        db_step(db, "write", write(db), "a", seen + 40)
        return seen

    assert run(db.runtime(early_validation="repair", repair_mode=mode), workflow) == 2
    assert (first.n, second.n, third.n) == calls
    assert value(db, "a") == 42
    assert events.count("VALIDATE begin V") == 1
    assert events.count("REPAIR reuse 1:first: input unchanged") == 1
