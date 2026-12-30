"""When Dory waits, and what it does not wait for: the waits after a conflict
in V and outside it (growing_wait), the places for an open V
(max_concurrent_validates), and the deadline.

The first tests need no database: the binding is a stand-in whose
transactions do what the test says.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from dory import Dory, DoryError, Reason, _protocol
from dory._binding import DatabaseBinding
from dory._config import DoryConfig
from dory._errors import RetryableDbError
from dory._retry import growing_wait
from dory._types import Call, Result
from support import Calls, Db, data, reason, run


class StandIn:
    """A binding: v(n) is what happens in the n-th V, private(n) in the n-th
    private execution; both may raise RetryableDbError."""

    conflicts_are_over = False  # DatabaseBinding's

    def __init__(
        self, v: Callable[[int], None] = lambda n: None, private: Callable[[int], None] = lambda n: None
    ) -> None:
        self._v, self._private = v, private
        self.vs = self.privates = 0
        self._lock = threading.Lock()

    def begin(self, *, calls: Any = ()) -> str:
        with self._lock:
            self.vs += 1
            n = self.vs
        self._v(n)
        return "V"

    def run_private(self, calls: Any, measure: Any = (), stop: Any = None) -> list[Result]:
        self.privates += 1
        self._private(self.privates)
        return [Result(b"1") for _ in calls]

    def run_in_savepoint(self, v: Any, call: Call) -> Result:
        return Result(b"1")

    def commit(self, v: Any) -> None: ...

    def rollback(self, v: Any) -> None: ...

    def rollback_confirmed(self, v: Any) -> None: ...


def standing_in(binding: StandIn, **settings: Any) -> Dory:
    d = Dory("sqlite://", **settings)
    d._db = binding  # type: ignore[assignment]
    return d


def conflicts(until: int, sqlstate: str = "40001") -> Callable[[int], None]:
    """Conflicts, up to number `until`, which goes through."""

    def at(n: int) -> None:
        if n < until:
            raise RetryableDbError(sqlstate)

    return at


@pytest.fixture
def slept(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The waits, not waited."""
    waits: list[float] = []
    monkeypatch.setattr(_protocol.time, "sleep", waits.append)
    return waits


def grows(waits: list[float], *full: float) -> bool:
    return len(waits) == len(full) and all(f / 2 <= w <= f for w, f in zip(waits, full))


def test_the_wait_doubles_up_to_the_longest() -> None:
    for failures, full in ((1, 0.05), (2, 0.1), (3, 0.2), (5, 0.8), (6, 1.0), (500, 1.0)):
        waits = [growing_wait(0.05, 1.0, failures) for _ in range(200)]
        assert full / 2 <= min(waits) and max(waits) <= full
        assert max(waits) - min(waits) > full / 4  # not the same for everyone
    assert growing_wait(0.0, 1.0, 3) == 0


def test_after_conflicts_in_v(slept: list[float]) -> None:
    binding = StandIn(v=conflicts(8))
    assert run(standing_in(binding), lambda: "done") == "done"
    assert binding.vs == 8 and grows(slept, 0.05, 0.1, 0.2, 0.4, 0.8, 1.0, 1.0)


def test_k_validations_and_no_wait_after_the_last(slept: list[float]) -> None:
    binding = StandIn(v=conflicts(100))
    with pytest.raises(DoryError) as failed:
        run(standing_in(binding, K=3), lambda: "done")
    assert failed.value.reason is Reason.ATTEMPTS_EXHAUSTED
    assert binding.vs == 3 and grows(slept, 0.05, 0.1)


@pytest.mark.parametrize("sqlstate", ["40001", "55P03", "57014", "08006"])
def test_outside_v(slept: list[float], sqlstate: str) -> None:
    """A private execution is run until it goes through, waiting longer each
    time. The count is the whole run's: the second call goes on with it."""
    binding = StandIn(private=lambda n: None if n in (4, 6) else conflicts(100, sqlstate)(n))

    def workflow() -> int:
        return int(data("a", lambda session: 1) + data("b", lambda session: 1))

    assert run(standing_in(binding), workflow) == 2
    assert binding.privates == 6 and grows(slept, 0.2, 0.4, 0.8, 1.6)


def test_a_conflict_that_is_over(slept: list[float]) -> None:
    """On PostgreSQL a private execution waits after a conflict as V does. A
    lock timeout is no conflict: it has its own waits, and its own count."""
    errors = {1: "40001", 2: "55P03", 3: "40001", 4: "55P03", 5: "40001"}

    def private(n: int) -> None:
        if n in errors:
            raise RetryableDbError(errors[n])

    binding = StandIn(private=private)
    binding.conflicts_are_over = True
    assert run(standing_in(binding), lambda: data("a", lambda session: 1)) == 1
    assert binding.privates == 6 and grows(slept, 0.05, 0.2, 0.1, 0.4, 0.2)


def test_a_deadlocks_victim_does_not_wait(slept: list[float]) -> None:
    binding = StandIn(private=conflicts(3, "40P01"))
    assert run(standing_in(binding), lambda: data("a", lambda session: 1)) == 1
    assert binding.privates == 3 and slept == []


def test_the_deadline() -> None:
    """It ends a private execution that never goes through, saying why, and
    is checked before V and before an LLM call."""
    settings = {"deadline_seconds": 0.3, "outside_v_lock_backoff_seconds": 0.02}
    with pytest.raises(DoryError, match="0:a outside V: 55P03") as failed:
        d = standing_in(StandIn(private=conflicts(10**6, "55P03")), **settings)
        run(d, lambda: data("a", lambda session: 1))
    assert failed.value.reason is Reason.DEADLINE_EXCEEDED

    binding, model = StandIn(), Calls(lambda: time.sleep(0.35))
    with pytest.raises(DoryError) as failed:
        run(standing_in(binding, **settings), lambda: [reason("m", model), reason("m", model)])
    assert failed.value.reason is Reason.DEADLINE_EXCEEDED
    assert model.n == 1 and binding.vs == 0


@pytest.mark.parametrize(
    "settings, most", [({}, 1), ({"max_concurrent_validates": 2}, 2), ({"max_concurrent_validates": None}, 8)]
)
def test_the_places_for_an_open_v(settings: dict[str, Any], most: int) -> None:
    """Eight workflows want to validate at once; by default one V is open at a
    time. A workflow gives its place back when its V ends, also by a conflict:
    while it waits to validate again, others have the place."""
    here = threading.Lock()
    now = highest = 0
    all_in = threading.Barrier(most)
    failures: dict[int, int] = {}

    def v(n: int) -> None:
        nonlocal now, highest
        me = threading.get_ident()
        with here:
            now += 1
            highest = max(highest, now)
            failures[me] = failures.get(me, 0) + 1
        try:
            if failures[me] == 1:
                all_in.wait(5)  # breaks unless `most` Vs are open together
            time.sleep(0.01)
            conflicts(3)(failures[me])
        finally:
            with here:
                now -= 1

    binding = StandIn(v)
    d = standing_in(binding, conflict_backoff_seconds=0.01, **settings)
    threads = [threading.Thread(target=run, args=(d, lambda: "done")) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert highest == most and binding.vs == 24


def test_the_deadline_passes_while_waiting_for_a_place() -> None:
    """The one place is taken; the waiting workflow fails at its deadline and
    never opens a V, and the place is free again afterwards."""
    started, end = threading.Event(), threading.Event()

    def hold(n: int) -> None:
        if n == 1:
            started.set()
            assert end.wait(10)

    binding = StandIn(hold)
    d = standing_in(binding, max_concurrent_validates=1, deadline_seconds=1.0)
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(run, d, lambda: "first")
        assert started.wait(5)
        with pytest.raises(DoryError) as failed:
            run(d, lambda: "late")
        assert failed.value.reason is Reason.DEADLINE_EXCEEDED and binding.vs == 1
        end.set()
        assert first.result(5) == "first"
    assert run(d, lambda: "next") == "next"


@pytest.mark.parametrize("settings", [{"max_concurrent_validates": 0}, {"K": 0}, {"repair_mode": "x"}, {"nonsense": 1}])
def test_settings_that_are_refused(settings: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match=next(iter(settings))):
        DoryConfig.from_settings({"database_url": "sqlite://", **settings})


def test_workflows_that_update_one_row_at_once(db: Db, monkeypatch: pytest.MonkeyPatch) -> None:
    """Sixteen workflows add one to a counter at once, with two places: at
    most two Vs are open together, every workflow commits once and none of
    the updates is lost."""
    if db.backend == "sqlite":
        pytest.skip("PostgreSQL and SQL Server only")
    here = threading.Lock()
    highest = 0
    # Counts the Vs that are open, not those that wait for a place.
    begin, rollback = DatabaseBinding.begin, DatabaseBinding.rollback
    open_vs: set[int] = set()

    def begins(self: DatabaseBinding, *, private: bool = False, calls: Any = ()) -> Any:
        nonlocal highest
        tx = begin(self, private=private, calls=calls)
        if not private:
            with here:
                open_vs.add(id(tx))
                highest = max(highest, len(open_vs))
        return tx

    def ends(self: DatabaseBinding, tx: Any) -> None:
        with here:
            open_vs.discard(id(tx))
        rollback(self, tx)

    monkeypatch.setattr(DatabaseBinding, "begin", begins)
    monkeypatch.setattr(DatabaseBinding, "rollback", ends)
    d = db.dory(max_concurrent_validates=2, deadline_seconds=60.0)
    together = threading.Barrier(16)

    def add(session: Session) -> int:
        session.execute(sa.text(f"UPDATE {db.t('counter')} SET n = n + 1 WHERE name = 'order'"))
        return db.read(session, "order")

    def one(_: int) -> int:
        together.wait(10)
        return int(run(d, lambda: data("add", add)))

    with ThreadPoolExecutor(16) as pool:
        numbers = sorted(pool.map(one, range(16)))
    assert numbers == list(range(42, 58)) and db.value("order") == 57
    assert 1 <= highest <= 2
