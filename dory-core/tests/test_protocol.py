"""Algorithm 1 (dory/_protocol.py): the requests of the Reason calls decide
whether V commits, not the results of the Data calls. Validate runs the
workflow function in V, which commits when every request is the recorded one;
otherwise the function runs again from there, outside V.

The refund is the example of the design: L0 plans, a Data call reads what was
refunded so far (X), L1 proposes an amount B, the code pays
A = min(B, 500 - X), L2 writes the notice from A, and a Data call records the
refund.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any, Callable

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

import dory
from dory import Dory, DoryError, Reason, ReasonCallError
from dory._binding import DatabaseBinding
from dory._errors import RetryableDbError
from support import ALGORITHM_1, Calls, Db, Events, data, reason, run

# --- the refund -----------------------------------------------------------------


class Refund:
    """The refund workflow; others refund `more` while L2 writes the notice."""

    def __init__(self, db: Db, more: int) -> None:
        db.put("refunded", 300)
        db.put("paid", 0)
        self.db = db
        self.l0, self.l1 = Calls(), Calls()
        self.l2 = Calls(lambda: db.add("refunded", more) if more else None)
        self.amounts: list[int] = []

    def __call__(self) -> dict[str, Any]:
        reason("L0", self.l0, "plan")
        refunded = data("read_refunded", self.db.read, "refunded")
        proposed = reason("L1", self.l1, 100)
        amount = min(proposed, max(0, 500 - refunded))
        self.amounts.append(amount)
        notice = reason("L2", self.l2, f"We refund {amount} dollars.")
        data("pay", self.db.write, "paid", amount)
        data("add", self.db.write, "refunded", refunded + amount)
        return {"notice": notice, "refunded_before": refunded}

    @property
    def model_calls(self) -> tuple[int, int, int]:
        return self.l0.n, self.l1.n, self.l2.n


def test_a_changed_row_that_changes_no_request_commits_without_a_model_call(db: Db, events: Events) -> None:
    """Others refund 50: V reads 350, the amount stays 100 and so does the
    notice's request. V begins again at the read, to run the glue code with
    it, and commits without a model call. What it writes and returns comes
    from its own reads."""
    refund = Refund(db, more=50)
    assert run(db.dory(**ALGORITHM_1), refund) == {"notice": "We refund 100 dollars.", "refunded_before": 350}
    assert refund.model_calls == (1, 1, 1)
    assert (db.value("paid"), db.value("refunded")) == (100, 450)
    assert refund.amounts == [100, 100]  # speculate, V
    assert events.count("VALIDATE begin V") == 2 and events.count("REPAIR") == 0
    assert events.count(r"VALIDATE changed 1:read_refunded: recorded 300, now 350") == 2


def test_a_changed_request_repairs_from_there_with_vs_results(db: Db, events: Events) -> None:
    """Others refund 150: V reads 450, so the amount is 50 and the notice's
    request another one. Repair goes on from the notice, call 3: the calls
    before it take V's results, the refund's read among them."""
    refund = Refund(db, more=150)
    assert run(db.dory(**ALGORITHM_1), refund) == {"notice": "We refund 50 dollars.", "refunded_before": 450}
    assert refund.model_calls == (1, 1, 2)
    assert refund.amounts == [100, 50, 50]  # speculate, V, repair; the last V needs no glue code
    assert (db.value("paid"), db.value("refunded")) == (50, 500)
    assert events.count("VALIDATE begin V") == 3  # the first began again at the read
    assert events.count("VALIDATE deviation at call 3: roll back V") == 1
    assert events.count(r"REPAIR run the function from call 3") == 1
    assert [e for e in events.all() if e.startswith("REPAIR claim")] == [
        "REPAIR claim 0:L0", "REPAIR claim 1:read_refunded", "REPAIR claim 2:L1",
    ]
    assert events.count("REPAIR execute 3:L2") == 1


@pytest.mark.parametrize("mode, calls", [("selective_reuse", (1, 2, 1)), ("prefix", (1, 2, 2))])
def test_repair_mode(db: Db, mode: str, calls: tuple[int, int, int]) -> None:
    """After the deviation "prefix", which is Algorithm 1 and the default,
    calls the LLM for every request; "selective_reuse" only where it changed."""
    first, second, third = Calls(), Calls(lambda: db.add("order", 1)), Calls()

    def workflow() -> int:
        reason("first", first, "a")
        n = data("read", db.read, "order")
        reason("second", second, n)
        reason("third", third, "the same")
        return int(n)

    assert run(db.dory(repair_mode=mode), workflow) == 42
    assert (first.n, second.n, third.n) == calls


# --- the function goes another way --------------------------------------------------


@pytest.mark.parametrize("way", ["fewer", "more", "another kind"])
def test_the_code_branches_on_what_the_llm_does_not_see(db: Db, way: str) -> None:
    """The row passes 50 before V, and the code goes another way: without
    the last Reason call (V commits), with one Data call more before it (its
    position changes: the LLM is called again), or with a Reason call in
    place of a Data call (with selective reuse the one after it keeps its
    old answer)."""
    db.put("flag", 0)
    think, last = Calls(lambda: db.add("order", 20)), Calls()
    another = Calls()

    def workflow() -> str:
        n = data("read", db.read, "order")
        reason("think", think, "x")
        if n >= 50:
            if way == "fewer":
                return f"short {n}"
            if way == "more":
                data("flag", db.write, "flag", 1)
            else:
                reason("another", another, "y")
        elif way == "another kind":
            data("flag", db.write, "flag", 2)
        reason("last", last, "z")
        return f"long {n}"

    result = run(db.dory(repair_mode="selective_reuse"), workflow)
    if way == "fewer":
        assert (result, last.n) == ("short 61", 1)
    elif way == "more":
        assert (result, last.n, db.value("flag")) == ("long 61", 2, 1)
    else:
        assert (result, last.n, another.n, db.value("flag")) == ("long 61", 1, 1, 0)
    assert think.n == 1


def test_a_run_that_catches_everything_still_ends(db: Db) -> None:
    """The signal that ends V's run passes `except Exception`; code that
    catches BaseException does not keep V going either: every later call
    raises it again."""
    model = Calls(lambda: db.add("order", 1))

    def workflow() -> int:
        n = data("read", db.read, "order")
        try:
            reason("model", model, n)
        except BaseException:
            pass
        data("write", db.write, "order", n + 100)
        return int(n)

    assert run(db.dory(), workflow) == 42
    assert model.n == 2 and db.value("order") == 142


# --- K, and a workflow that is not deterministic -----------------------------------


def test_a_request_that_changes_by_itself_uses_up_k(db: Db, events: Events) -> None:
    """The request holds an ID that is new in every transaction, so every V
    finds another one. Dory assumes that this does not happen and does not
    look for it: K ends it. The third failure is the last: there is no repair
    after it."""
    model = Calls()

    def new_id(session: Session) -> str:
        session.execute(sa.text("SELECT 1"))
        return uuid.uuid4().hex

    def workflow() -> None:
        made = data("new_id", new_id)
        reason("model", model, made)
        data("write", db.write, "order", 0)

    with pytest.raises(DoryError) as failed:
        run(db.dory(**ALGORITHM_1, K=3), workflow)
    assert failed.value.reason is Reason.ATTEMPTS_EXHAUSTED
    assert model.n == 3 and db.value("order") == 41
    assert events.count("VALIDATE deviation at call 1") == 3 and events.count("REPAIR run the function") == 2


def test_a_time_in_the_request_stands(db: Db, events: Events) -> None:
    """The glue code puts the time into the request. No Data call returns
    something else in V, so V does not run the glue code: what commits is the
    run outside V, with the time it saw and the answer to it."""
    model = Calls()

    def workflow() -> str:
        data("write", db.write, "order", 0)
        return str(reason("model", model, f"at {time.time_ns()}"))

    assert run(db.dory(K=1), workflow).startswith("at ")
    assert model.n == 1 and db.value("order") == 0
    assert events.count("VALIDATE begin V") == 1


def test_conflicts_and_deviations_count_together(db: Db, events: Events, monkeypatch: pytest.MonkeyPatch) -> None:
    """K = 3: a conflict, which validates the same trace again, a deviation,
    which repairs, and a commit. With K = 2 the workflow fails."""
    begin, tries = DatabaseBinding.begin, Calls()

    def begins(self: DatabaseBinding, *, private: bool = False, calls: Any = ()) -> Any:
        if not private and tries() is None and tries.n == 1:
            raise RetryableDbError("40001")
        return begin(self, private=private, calls=calls)

    monkeypatch.setattr(DatabaseBinding, "begin", begins)

    def execution(k: int) -> int:
        tries.n = 0
        model = Calls(lambda: db.add("order", 1))

        def workflow() -> int:
            n = data("read", db.read, "order")
            reason("model", model, n)
            return int(n)

        return int(run(db.dory(K=k, conflict_backoff_seconds=0.0), workflow))

    assert execution(3) == 42
    assert events.count("VALIDATE 40001: validate again") == 1
    assert events.count("committed in attempt 3") == 1
    with pytest.raises(DoryError) as failed:
        execution(2)
    assert failed.value.reason is Reason.ATTEMPTS_EXHAUSTED


def test_a_data_call_that_changes_by_itself(db: Db) -> None:
    """A Data call returns a new random ID each time. An LLM that does not see
    it is asked the same: V commits, with the ID of the V that commits, which
    is the second: the first ended at the new ID."""
    ids: list[str] = []

    def new_id(session: Session) -> str:
        session.execute(sa.text("SELECT 1"))
        ids.append(uuid.uuid4().hex)
        return ids[-1]

    unseen = Calls()

    def workflow() -> str:
        made = data("new_id", new_id)
        reason("model", unseen, "hello")
        return str(made)

    assert run(db.dory(), workflow) == ids[2]
    assert len(ids) == 3 and unseen.n == 1


# --- errors ----------------------------------------------------------------------------


def test_a_recorded_error_is_an_answer_too(db: Db) -> None:
    """The LLM fails, the workflow goes on without it. V's request is the
    same, so V takes the error as recorded and commits: one call."""
    calls = Calls()

    def fails(prompt: str) -> str:
        calls()
        raise ValueError("no answer")

    def workflow() -> str:
        n = data("read", db.read, "order")
        try:
            reason("model", fails, "hello")
        except ReasonCallError as exc:
            data("write", db.write, "order", n + 1)
            return f"{exc.error.category}: {exc.error.message}"
        return "answered"

    assert run(db.dory(), workflow) == "ValueError: no answer"
    assert calls.n == 1 and db.value("order") == 42


def test_repair_asks_again_where_the_model_failed(db: Db) -> None:
    """An error after the deviation is no answer: repair asks once more."""
    first = Calls(lambda: db.add("order", 1))
    tries = Calls()

    def shaky(prompt: str) -> str:
        tries()
        if tries.n == 1:
            raise ValueError("busy")
        return "fine"

    def workflow() -> str:
        reason("first", first, data("read", db.read, "order"))
        try:
            return str(reason("second", shaky, "hello"))
        except ReasonCallError:
            return "gave up"

    assert run(db.dory(), workflow) == "fine"
    assert (first.n, tries.n) == (2, 2)


class TooMuch(Exception):
    pass


def test_an_exception_of_vs_run_is_the_workflows(db: Db) -> None:
    """V's run finds that the limit is passed, after its write: the caller
    gets the function's own exception, and the write is gone."""
    model = Calls(lambda: db.add("order", 20))

    def workflow() -> int:
        n = data("read", db.read, "order")
        reason("model", model, "x")
        data("write", db.write, "order", 0)
        if n > 50:
            raise TooMuch(n)
        return int(n)

    with pytest.raises(TooMuch) as failed:
        run(db.dory(**ALGORITHM_1), workflow)
    assert failed.value.args == (61,)
    assert db.value("order") == 61 and model.n == 1


def test_an_exception_outside_v_is_not_final(db: Db, events: Events) -> None:
    """Speculate reads 41 and the function gives up. V reads 61, as others
    have committed: the workflow goes on, its request is new, and repair
    makes the call."""
    model = Calls()
    runs = Calls(lambda: None)

    def workflow() -> int:
        n = data("read", db.read, "order")
        if runs() is None and runs.n == 1:
            db.add("order", 20)
        if n < 50:
            raise ValueError(n)
        reason("model", model, n)
        return int(n)

    assert run(db.dory(), workflow) == 61
    assert events.count("SPECULATE the function raised: ValueError: 41") == 1
    assert events.count("REPAIR run the function from call 1") == 1 and model.n == 1


# --- what a workflow may not do -------------------------------------------------------


@pytest.mark.parametrize("what", ["refuse", "a call in a call", "a workflow in a workflow", "another thread"])
def test_refused(db: Db, what: str) -> None:
    """UNSUPPORTED, also when the function catches the error."""
    d = db.dory()

    def workflow() -> str:
        try:
            if what == "refuse":
                dory.refuse("a child workflow")
            elif what == "a call in a call":
                reason("outer", lambda: data("inner", db.read, "order"))
            elif what == "a workflow in a workflow":
                run(d, lambda: 1)
            else:
                import contextvars
                import threading

                context = contextvars.copy_context()
                caught: list[BaseException] = []

                def there() -> None:
                    try:
                        data("read", db.read, "order")
                    except BaseException as exc:
                        caught.append(exc)

                thread = threading.Thread(target=context.run, args=(there,))
                thread.start()
                thread.join()
                raise caught[0]
        except Exception:
            pass
        return "done"

    with pytest.raises(DoryError) as failed:
        run(d, workflow)
    assert failed.value.reason is Reason.UNSUPPORTED


def test_calls_outside_a_workflow() -> None:
    assert dory.current() is None
    for call in (lambda: data("x", lambda session: 1), lambda: reason("x", Calls()), lambda: dory.refuse("x")):
        with pytest.raises(DoryError, match="outside a Dory workflow"):
            call()


@pytest.mark.parametrize("changed", [False, True])
def test_current(db: Db, changed: bool) -> None:
    """V runs the function when what it read has changed."""
    seen: list[bool] = []
    model = Calls(lambda: db.add("order", 1) if changed else None)

    def workflow() -> None:
        now = dory.current()
        assert now is not None
        seen.append(now.in_v)
        data("read", db.read, "order")
        reason("model", model, "x")

    run(db.dory(), workflow)
    assert seen == [False] + [True] * changed and dory.current() is None


# --- async workflow functions --------------------------------------------------------------------


def run_async(d: Dory, *functions: Callable[..., Any]) -> list[Any]:
    """Run the async workflow functions together on one event loop."""

    async def main() -> list[Any]:
        return await asyncio.gather(*(run(d, f) for f in functions))

    return asyncio.run(asyncio.wait_for(main(), 60))


def test_two_workflows_of_one_loop_that_want_one_row(db: Db) -> None:
    """Both add to one counter and hold nothing of the event loop while
    their Vs wait for each other: both commit, one after the other."""
    if db.backend == "sqlite":
        pytest.skip("PostgreSQL and SQL Server only")

    async def think(prompt: str) -> str:
        await asyncio.sleep(0.05)
        return prompt

    async def workflow() -> int:
        n = data("read", db.read, "order")
        await reason("model", think, "x")
        data("write", db.write, "order", n + 1)
        return int(n)

    d = db.dory(max_concurrent_validates=4)  # their Vs open together
    assert sorted(run_async(d, *[workflow] * 4)) == [41, 42, 43, 44]
    assert db.value("order") == 45


def test_one_request_of_a_parallel_group_changes(db: Db, events: Events) -> None:
    """Three calls of asyncio.gather, the second asked about a row that
    changes: with selective reuse repair asks it alone again. The first is
    before the deviation, the third keeps its old answer."""
    asked: list[str] = []

    async def model(prompt: str) -> str:
        asked.append(prompt)
        await asyncio.sleep(0.01)
        if len(asked) == 3 and prompt == "c":
            db.add("order", 1)
        return prompt

    async def workflow() -> list[str]:
        n = data("read", db.read, "order")
        return list(await asyncio.gather(reason("a", model, "a"), reason("b", model, f"b{n}"), reason("c", model, "c")))

    assert run_async(db.dory(repair_mode="selective_reuse"), workflow) == [["a", "b42", "c"]]
    assert asked == ["a", "b41", "c", "b42"]
    assert events.count("REPAIR claim 1:a") == 1 and events.count("REPAIR reuse 3:c") == 1


def test_parallel_branches_keep_their_order_in_v(db: Db, events: Events) -> None:
    """Two branches of two Reason calls and a Data call each. The second
    branch is the faster one in Speculate, so its later calls came first. In V
    every answer is there at once; the calls are numbered as before."""

    async def model(prompt: str, seconds: float) -> str:
        await asyncio.sleep(seconds)
        return prompt

    async def branch(name: str, seconds: float) -> str:
        first = await reason("first", model, name, seconds)
        second = await reason("second", model, first + "2", seconds)
        data("read", db.read, "order")
        return str(second)

    async def workflow() -> list[str]:
        return list(await asyncio.gather(branch("slow", 0.06), branch("fast", 0.01)))

    assert run_async(db.dory(), workflow) == [["slow2", "fast2"]]
    assert events.count("VALIDATE commit") == 1 and events.count("VALIDATE begin V") == 1


@pytest.mark.parametrize("changed", [False, True])
@pytest.mark.parametrize("how", ["a failing member", "a timeout"])
def test_a_step_the_function_cancels(db: Db, events: Events, how: str, changed: bool) -> None:
    """One member of a group fails, which cancels the other while its model
    runs. When what V reads has not changed, the cancelled call stays without
    an answer, as the function left it. When it has, V runs the function: the
    failure is there at once, and the other call waits for the cancel as it
    did. A call cancelled by a timeout is not cancelled again in V in time:
    it has no answer, and repair asks again."""
    asked = Calls(lambda: db.add("order", 1) if changed else None)

    async def slow(prompt: str) -> str:
        asked()
        await asyncio.sleep(0.3 if how == "a failing member" or asked.n == 1 else 0.0)
        return prompt

    async def fails(prompt: str) -> str:
        await asyncio.sleep(0.01)
        raise ValueError("no")

    async def workflow() -> str:
        n = data("read", db.read, "order")
        try:
            if how == "a timeout":
                return str(await asyncio.wait_for(reason("slow", slow, "x"), 0.2))
            async with asyncio.TaskGroup() as group:
                group.create_task(reason("slow", slow, "x"))
                group.create_task(reason("fails", fails, "y"))
        except* ReasonCallError:
            pass
        except* TimeoutError:
            pass
        data("write", db.write, "order", n + 1)
        return "went on"

    result = run_async(db.dory(**ALGORITHM_1), workflow)
    if how == "a failing member" or not changed:
        assert result == ["went on"] and asked.n == 1 and db.value("order") == 42 + changed
        assert events.count("VALIDATE begin V") == 1 + changed and events.count("REPAIR") == 0
    else:
        assert result == ["x"] and asked.n == 2


# --- early validation -----------------------------------------------------------------------------


def test_the_papers_optimizations_are_the_defaults(db: Db) -> None:
    """Section 5.2 and the quick optimization of Section 3.4.1; repair is
    Algorithm 1's."""
    config = db.dory().config
    assert (config.early_validation, config.skip_read_only, config.repair_mode) == ("repair", True, "prefix")


@pytest.mark.parametrize("mode, asked", [("prefix", 2), ("selective_reuse", 1)])
def test_early_repair(db: Db, events: Events, mode: str, asked: int) -> None:
    """early_validation = "repair": the replay before the write finds the read
    changed, and repair starts from the read at once: this call and all later
    ones execute again. With selective reuse the request after it, which is
    unchanged, keeps its answer. No V fails."""
    if db.backend == "sqlite":
        pytest.skip("PostgreSQL and SQL Server only")
    model = Calls(lambda: db.add("order", 1))

    def workflow() -> int:
        n = data("read", db.read, "order")
        reason("model", model, "x")
        data("write", db.write, "order", n + 1)
        return int(n)

    assert run(db.dory(early_validation="repair", repair_mode=mode), workflow) == 42
    assert events.count("SPECULATE early repair: deviation at call 0") == 1
    assert model.n == asked and events.count("VALIDATE begin V") == 1


def test_early_validation_is_part_of_the_replay(db: Db, monkeypatch: pytest.MonkeyPatch) -> None:
    """It takes no transaction of its own: one for each Data call outside V."""
    model, transactions = Calls(), []

    def workflow() -> int:
        n = data("read", db.read, "order")
        reason("model", model, n)
        data("write", db.write, "order", n + 1)
        reason("model", model, "done")
        return int(data("again", db.read, "order"))

    d = db.dory(early_validation="repair")
    run_private = d._db.run_private

    def counted(calls: Any, *args: Any) -> Any:
        transactions.append([call.name for call in calls])
        return run_private(calls, *args)

    monkeypatch.setattr(d._db, "run_private", counted)
    assert run(d, workflow) == 42
    assert transactions == [["read"], ["read", "write"], ["read", "write", "again"]]


def test_early_validation_and_a_random_id(db: Db, events: Events) -> None:
    """A Data call that gives a new ID each time, which no request holds: the
    run starts again once, sees that no request changed, and goes on, past the
    next check too. V finds another ID, runs the function and commits."""
    first, second = Calls(), Calls()

    def new_id(session: Session) -> str:
        session.execute(sa.text("SELECT 1"))
        return uuid.uuid4().hex

    def workflow() -> str:
        data("new_id", new_id)
        reason("first", first, "x")
        data("write", db.write, "order", 7)
        reason("second", second, "y")
        data("count", db.count)
        return "done"

    assert run(db.dory(early_validation="repair", repair_mode="selective_reuse"), workflow) == "done"
    assert db.value("order") == 7 and (first.n, second.n) == (1, 1)
    assert events.count("(SPECULATE|REPAIR) early repair") == 1
    assert events.count("REPAIR changed no request: go on 0:new_id") == 1
    assert events.count("VALIDATE begin V") == 2 and events.count("committed in attempt 2") == 1


@pytest.mark.parametrize("skip", [False, True])
def test_when_early_validation_compares(db: Db, events: Events, skip: bool) -> None:
    """With each new Data call that has others before it. A Reason call has no
    replay, and none is made for it. Where read-only calls are not replayed,
    they are once after an LLM call."""
    model = Calls()

    def workflow() -> str:
        for name in ("a", "b"):
            reason(name, model, name)
        data("read", db.read, "order")
        data("again", db.read, "order")
        reason("c", model, "c")
        reason("d", model, "d")
        data("last", db.read, "order")
        data("write", db.write, "order", 7)
        return "done"

    assert run(db.dory(early_validation="repair", skip_read_only=skip), workflow) == "done"
    assert [e for e in events.all() if "early" in e] == [
        *(["SPECULATE early check 3:again: 1 calls match"] if not skip else []),
        "SPECULATE early check 6:last: 2 calls match",
        *(["SPECULATE early check 7:write: 3 calls match"] if not skip else []),
    ]


@pytest.mark.parametrize("asynchronous", [False, True])
def test_a_change_behind_two_model_calls(db: Db, events: Events, asynchronous: bool) -> None:
    """The change is found with the next Data call, after both LLM calls, and
    before any V."""
    if db.backend == "sqlite":
        pytest.skip("PostgreSQL and SQL Server only")
    first, second = Calls(lambda: db.add("order", 1)), Calls()

    async def ask_first(n: int) -> Any:
        return first(n)

    async def ask_second(n: int) -> Any:
        return second(n)

    def plain() -> int:
        n = data("read", db.read, "order")
        reason("first", first, n)
        n = int(reason("second", second, n))
        data("write", db.write, "order", n + 1)
        return n

    async def workflow() -> int:
        n = data("read", db.read, "order")
        await reason("first", ask_first, n)
        n = int(await reason("second", ask_second, n))
        data("write", db.write, "order", n + 1)
        return n

    d = db.dory(early_validation="repair")
    assert (run_async(d, workflow)[0] if asynchronous else run(d, plain)) == 42
    assert (first.n, second.n) == (2, 2)
    assert events.count("SPECULATE early miss 0:read: recorded 41, now 42") == 1
    assert events.count("VALIDATE begin V") == 1


def test_a_conflict_in_a_compared_replay(db: Db, events: Events, monkeypatch: pytest.MonkeyPatch) -> None:
    """The private transaction is run again, as any other, and compared then."""
    model, tries = Calls(), []

    def workflow() -> int:
        n = data("read", db.read, "order")
        reason("model", model, "x")
        data("again", db.read, "order")
        data("write", db.write, "order", 7)
        return int(n)

    d = db.dory(skip_read_only=False, outside_v_lock_backoff_seconds=0.01)
    run_private = d._db.run_private

    def failing(calls: Any, measure: Any = (), stop: Any = None) -> Any:
        if stop is not None:
            tries.append(len(calls))
            if len(tries) == 1:
                raise RetryableDbError("40001")
        return run_private(calls, measure, stop)

    monkeypatch.setattr(d._db, "run_private", failing)
    assert run(d, workflow) == 41 and tries == [2, 2, 3]
    assert events.count("SPECULATE 40001 outside V, wait .* 2:again") == 1
    assert events.count("SPECULATE early check 2:again: 1 calls match") == 1


def conflicts_at(d: Dory, name: str, times: int, monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """The first private transactions whose new call is this one meet a conflict
    there, after their replay. Returns the calls of every private transaction."""
    transactions: list[list[str]] = []
    run_private = d._db.run_private

    def conflicting(calls: Any, measure: Any = (), stop: Any = None) -> Any:
        transactions.append([call.name for call in calls])
        results = run_private(calls, measure, stop)
        if sum(t[-1] == name for t in transactions) <= times and calls[-1].name == name:
            raise RetryableDbError("40001")
        return results

    monkeypatch.setattr(d._db, "run_private", conflicting)
    return transactions


def test_a_conflict_after_the_comparison(db: Db, events: Events, monkeypatch: pytest.MonkeyPatch) -> None:
    """The read-only calls are compared once. A transaction that conflicts at
    the new call itself is run again without them, and with the ones that
    wrote. Time has passed in the wait, so the next Data call compares all."""
    if db.backend == "sqlite":
        pytest.skip("PostgreSQL and SQL Server only")
    model = Calls()

    def workflow() -> int:
        n = int(data("read", db.read, "order"))
        data("mark", db.insert, 1)
        reason("model", model, n)
        data("write", db.write, "order", 7)
        return n + int(data("again", db.read, "order"))

    d = db.dory(outside_v_lock_backoff_seconds=0.01)
    transactions = conflicts_at(d, "write", 2, monkeypatch)
    assert run(d, workflow) == 48 and model.n == 1
    assert transactions == [
        ["read"],
        ["mark"],
        ["read", "mark", "write"],
        ["mark", "write"],
        ["mark", "write"],
        ["read", "mark", "write", "again"],
    ]
    assert events.count("SPECULATE early check 3:write: 2 calls match") == 1
    assert events.count("SPECULATE early check 4:again: 3 calls match") == 1


def test_a_conflict_after_the_comparison_in_a_repair(
    db: Db, events: Events, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V does not say which calls only read. The first replay finds it out,
    also when its transaction meets a conflict at the new call."""
    if db.backend == "sqlite":
        pytest.skip("PostgreSQL and SQL Server only")
    db.put("b", 5)
    asked = []

    def model(n: int) -> str:
        asked.append(n)
        if n == 41:
            db.add("order", 1)
            return "wait"
        return "book"

    def workflow() -> str:
        n = data("read", db.read, "order")
        data("other", db.read, "b")
        answer = str(reason("model", model, n))
        if answer == "book":
            data("write", db.write, "order", 7)
        return answer

    d = db.dory(outside_v_lock_backoff_seconds=0.01)
    transactions = conflicts_at(d, "write", 1, monkeypatch)
    assert run(d, workflow) == "book" and asked == [41, 42] and db.value("order") == 7
    assert events.count("REPAIR 40001 outside V, wait .* 3:write") == 1
    assert transactions == [["read"], ["other"], ["read", "other", "write"], ["write"]]


@pytest.mark.parametrize("mode, calls", [("selective_reuse", (1, 2, 1)), ("prefix", (2, 2, 2))])
def test_which_answers_early_repair_keeps(
    db: Db, events: Events, mode: str, calls: tuple[int, int, int]
) -> None:
    """Early validation finds a Data call changed. "prefix" executes every
    later call again; with "selective_reuse" the requests that are unchanged
    keep their answers."""
    if db.backend == "sqlite":
        pytest.skip("PostgreSQL and SQL Server only")
    db.put("a", 1)
    first, second, third = Calls(), Calls(), Calls(lambda: db.add("a", 1))

    def workflow() -> int:
        seen = data("read", db.read, "a")
        reason("first", first, "same")
        reason("second", second, seen)
        reason("third", third, "same")
        data("write", db.write, "a", seen + 40)
        return seen

    assert run(db.dory(early_validation="repair", repair_mode=mode), workflow) == 2
    assert (first.n, second.n, third.n) == calls
    assert db.value("a") == 42
    assert events.count("VALIDATE begin V") == 1
    assert events.count("REPAIR reuse 1:first: request unchanged") == (mode == "selective_reuse")
