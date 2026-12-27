"""A durable framework's step, and going on after a crash (dory/_protocol.py,
RunWorkflow._execute; the paper's Section 3.5).

Here the framework is a list in memory: Framework records what each step
returned, through JSON as a real one would, and in the next execution of the
workflow gives a call the record at its position when it is the same call. A
crash is a BaseException that nothing in Dory handles: the execution is gone,
its V rolled back, as if the process had ended there.
"""

from __future__ import annotations

import asyncio
import inspect
import json
from collections import Counter
from collections.abc import Callable
from typing import Any, Optional

import pytest
from sqlalchemy.orm import Session

import dory
from dory import Call, DoryError, Reason, ReasonCallError
from support import ALGORITHM_1, Db, Events, reason, run
from test_private import Counted


class Crash(BaseException):
    """The process ends here."""


class Framework:
    """Runs one workflow's executions, and keeps the results of its steps."""

    def __init__(self, d: dory.Dory, f: Callable[..., Any]) -> None:
        self.dory, self.f = d, f
        self.rows: list[str] = []
        self.recorded: dict[int, Any] = {}  # of earlier executions, by position
        self.fail: Optional[Exception] = None  # recording raises it

    def step(self, call: Call, execute: Callable[[], Any]) -> Any:
        row = self.recorded.get(call.position)
        found = row["result"] if row and (row["name"], row["digest"]) == (call.name, call.digest) else None
        if inspect.iscoroutinefunction(execute):

            async def step() -> Any:
                return found or self.save(call, await execute())

            return step()
        return found or self.save(call, execute())

    def save(self, call: Call, result: Any) -> Any:
        if self.fail is not None:
            raise self.fail
        self.rows.append(json.dumps(
            {"position": call.position, "name": call.name, "digest": call.digest, "result": result}
        ))
        return result

    def steps(self) -> list[str]:
        """What was recorded, in order: "<position>:<name>"."""
        return [f"{r['position']}:{r['name']}" for r in map(json.loads, self.rows)]

    def run(self) -> Any:
        self.recorded = {r["position"]: r for r in map(json.loads, self.rows)}  # the latest one
        if inspect.iscoroutinefunction(self.f):
            return asyncio.run(run(self.dory, self.f, step=self.step))
        return run(self.dory, self.f, step=self.step)

    def crash(self) -> None:
        with pytest.raises(Crash):
            self.run()


class Model:
    """Reason calls, each counted under its name. at says what happens during
    the n-th call of one, such as a crash."""

    def __init__(self, **at: Callable[[int], None]) -> None:
        self.calls: Counter[str] = Counter()
        self.at = at

    def __call__(self, name: str, *values: Any) -> Any:
        def llm(*args: Any) -> Any:
            self.calls[name] += 1
            if name in self.at:
                self.at[name](self.calls[name])
            return args[0] if args else None

        return reason(name, llm, *values)


def crash_at(n: int) -> Callable[[int], None]:
    def at(call: int) -> None:
        if call == n:
            raise Crash

    return at


def test_goes_on_from_the_first_call_not_completed(db: Db, events: Events) -> None:
    """The process ends during the third Reason call. The next execution gets
    the read and the two answers from the framework, asks the third again,
    and commits. V executes every Data call itself, and none of its calls is
    a step."""
    call, model = Counted(db), Model(third=crash_at(1))

    def workflow() -> int:
        n = call("read", call.read, "order")
        n = model("second", model("first", n))
        n = model("third", n)
        call("insert", call.insert, n)
        return int(n)

    framework = Framework(db.dory(), workflow)
    framework.crash()
    assert framework.steps() == ["0:read", "1:first", "2:second"] and db.orders() == []
    assert framework.run() == 41
    assert db.orders() == [41]
    assert model.calls == {"first": 1, "second": 1, "third": 2}
    # The insert's private execution replays the read, and V executes both.
    assert call.runs == {"read": 3, "insert": 2}
    assert events.count("SPECULATE take recorded result") == 3
    assert framework.steps() == ["0:read", "1:first", "2:second", "3:third", "4:insert"]


@pytest.mark.parametrize("seen", [True, False], ids=["seen", "not seen"])
def test_a_stale_record_is_found_in_v(db: Db, seen: bool) -> None:
    """Others change what the read returned while the workflow is down. The
    recorded answer to a request that holds the old value is asked again
    after V; one that does not is kept. The insert has V's value."""
    call, model = Counted(db), Model(last=crash_at(1))

    def workflow() -> int:
        n = call("read", call.read, "order")
        model("first", n if seen else n > 0)
        model("last")
        call("insert", call.insert, n)
        return int(n)

    framework = Framework(db.dory(repair_mode="selective_reuse"), workflow)
    framework.crash()
    db.add("order", 5)
    assert framework.run() == 46 and db.orders() == [46]
    assert model.calls == {"first": 2 if seen else 1, "last": 2}


def test_a_crash_in_repair(db: Db) -> None:
    """V reads 46, so the answer to 41 no longer holds, and the process ends
    in the repair, after the first Reason call was made for 46. That answer is
    recorded, with a read that is out of date: the next execution finds
    that in V, and its repair asks both again."""
    call = Counted(db)

    def second(n: int) -> None:
        if n == 1:
            db.add("order", 5)  # after the read: V finds it
        elif n == 2:
            raise Crash

    model = Model(second=second)

    def workflow() -> int:
        n = call("read", call.read, "order")
        n = model("second", model("first", n))
        call("insert", call.insert, n)
        return int(n)

    framework = Framework(db.dory(**ALGORITHM_1), workflow)
    framework.crash()
    assert framework.steps() == ["0:read", "1:first", "2:second", "3:insert", "1:first"]
    assert framework.run() == 46 and db.orders() == [46]


def test_a_changed_request_is_not_taken(db: Db) -> None:
    """The framework knows a call by its position, name and the digest of its
    input."""
    state = {"input": "a", "crash": True}
    calls: list[str] = []

    def answer(text: str) -> str:
        calls.append(text)
        return text

    def workflow() -> str:
        out = reason("ask", answer, state["input"])
        if state["crash"]:
            raise Crash
        return str(out)

    for text in ("a", "b"):
        calls.clear()
        state.update({"input": "a", "crash": True})
        framework = Framework(db.dory(), workflow)
        framework.crash()
        state.update({"input": text, "crash": False})
        assert framework.run() == text
        assert len(calls) == (1 if text == "a" else 2)


def test_a_recorded_error_is_the_calls_result(db: Db) -> None:
    """A Reason call that failed, which the function went on from, has
    completed: it fails the same way again, without being made."""
    tries: list[int] = []
    crash = [True]

    def fails() -> None:
        tries.append(1)
        raise ValueError("no answer")

    def workflow() -> list[str]:
        try:
            reason("fails", fails)
        except ReasonCallError as exc:
            if crash and crash.pop():
                raise Crash from None
            return [exc.error.category, exc.error.message]
        raise AssertionError

    framework = Framework(db.dory(), workflow)
    framework.crash()
    assert framework.run() == ["ValueError", "no answer"]
    assert len(tries) == 1


@pytest.mark.parametrize("skip_read_only", [False, True])
def test_a_handle_is_bound_again(db: Db, skip_read_only: bool) -> None:
    """The call that bound a handle is taken from the records. The call that
    reads the handle finds it all the same: its transaction replays the
    first one."""
    call, model = Counted(db), Model(between=crash_at(1))

    def bind(session: Session) -> str:
        dory.bind("n_1", call.read(session, "order"))
        return "n_1"

    def workflow() -> int:
        call("bind", bind)
        model("between")
        return int(call("use", lambda session: dory.bound("n_1")))

    framework = Framework(db.dory(skip_read_only=skip_read_only), workflow)
    framework.crash()
    assert framework.run() == 41


def test_with_skip_read_only_a_recorded_write_is_there(db: Db) -> None:
    """What a recorded call left in its transaction is not in its record: it
    counts as a writer until it has been executed again."""
    call, model = Counted(db), Model(between=crash_at(1))

    def workflow() -> int:
        call("read", call.read, "order")
        call("insert", call.insert, 7)
        model("between")
        call("count", call.count)
        return int(call("again", call.count))

    framework = Framework(db.dory(skip_read_only=True), workflow)
    framework.crash()
    call.runs.clear()
    assert framework.run() == 1 and db.orders() == [7]
    # Before count both, before again the insert alone; V.
    assert call.runs == {"read": 2, "insert": 3, "count": 2, "again": 2}


@pytest.mark.parametrize("form", ["async def", "lambda"])
def test_parallel_calls(db: Db, form: str) -> None:
    """Two Reason calls at once; one has returned when the process ends. It
    alone is not made again, and its record says that it is awaited."""
    calls: Counter[str] = Counter()

    async def ask(name: str) -> str:
        calls[name] += 1
        if name == "slow":
            await asyncio.sleep(0.05)
            if calls[name] == 1:
                raise Crash
        return name

    async def workflow() -> list[str]:
        call = ask if form == "async def" else lambda name: ask(name)
        return list(await asyncio.gather(*(reason("ask", call, name) for name in ("slow", "fast"))))

    framework = Framework(db.dory(), workflow)
    framework.crash()
    assert framework.steps() == ["1:ask"]
    assert framework.run() == ["slow", "fast"]
    assert calls == {"slow": 2, "fast": 1}


def test_an_error_of_the_framework_ends_the_workflow(db: Db) -> None:
    """The framework refuses to record, as when another execution has the
    workflow: this one stops, whatever the function does with the error,
    and the caller gets it."""

    class Conflict(Exception):
        pass

    call, model = Counted(db), Model()

    def workflow() -> int:
        try:
            call("read", call.read, "order")
        except Exception:
            pass
        return int(model("ask", 1))

    framework = Framework(db.dory(), workflow)
    framework.fail = Conflict()
    with pytest.raises(Conflict):
        framework.run()
    assert model.calls == {}
    framework.fail = None
    assert framework.run() == 1


def test_the_deadline_passes_through_a_step(db: Db) -> None:
    """No LLM is called past the deadline."""
    model = Model()
    framework = Framework(db.dory(deadline_seconds=0.0), lambda: model("ask", 1))
    with pytest.raises(DoryError) as failed:
        framework.run()
    assert failed.value.reason is Reason.DEADLINE_EXCEEDED and model.calls == {}
