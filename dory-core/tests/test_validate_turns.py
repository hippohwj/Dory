"""When validate runs again after a conflict, and how many workflows of a
process may have a V open at once (dory/_backoff.py, dory/_lifecycle.py):

    conflict_backoff_seconds, conflict_backoff_max_seconds
        the wait after a V that met a conflict or a timing error: twice as
        long after each further one of the attempt, up to the maximum, at a
        random time in the second half of that
    max_concurrent_validates
        the process's places for an open V; None for no limit

The first tests need no database: the attempt, the binding and the workflow
status are stand-ins. The last one has workflows update one row at once, on
PostgreSQL (DORY_TEST_DATABASE_URL) and SQL Server (DORY_TEST_MSSQL_URL).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any, Callable, Optional

import pytest
from sqlalchemy.orm import Session
import sqlalchemy as sa

from dory import DoryError, Reason, _lifecycle
from dory._attempt import Attempt, Committed, Deviation
from dory._backoff import growing_wait
from dory._config import DoryConfig
from dory._errors import ValidationConflict
from dory._lifecycle import LifecycleController
from dory._memo import Memo
from test_handles import Db, db, db_step, run  # noqa: F401  (db is a fixture)

COMMITTED = Committed(outcome="committed", attempt=1)  # type: ignore[arg-type]


class StandIn:
    """An attempt whose validates do what the test says."""

    def __init__(self, validate: Callable[[int], Any], execution: str = "e") -> None:
        self.attempt, self.v_snapshot, self.early_deviation = 1, "s", None
        self.execution = SimpleNamespace(workflow_id=execution)
        self.validates = 0
        self.repairs = 0
        self._validate = validate

    @contextmanager
    def entered(self) -> Iterator[None]:
        yield

    def prepare(self) -> Any:
        return []

    def validate(self, memo: Any) -> Any:
        self.validates += 1
        return self._validate(self.validates)

    def repair(self, memo: Any, step_id: int) -> Any:
        self.repairs += 1
        return memo


def controller(check_deadline: Optional[Callable[[Any], None]] = None, **settings: Any) -> LifecycleController:
    return LifecycleController(
        config=DoryConfig(database_url="postgresql://", tenant_id="t", **settings),
        binding=SimpleNamespace(tracks_progress=True, committed_since=lambda since: True),  # type: ignore[arg-type]
        status=SimpleNamespace(check_deadline=check_deadline or (lambda execution: None)),  # type: ignore[arg-type]
        canon=None,  # type: ignore[arg-type]
    )


def go(c: LifecycleController, attempt: StandIn, seconds: float = 100.0) -> Any:
    """Run the attempt, its deadline `seconds` from now."""
    return c._run_attempt(attempt, time.monotonic() + seconds).outcome  # type: ignore[arg-type]


def conflict(until: int) -> Callable[[int], Any]:
    """Conflicts in the first validates, a commit in number `until`."""

    def validate(n: int) -> Any:
        if n < until:
            raise ValidationConflict("40001")
        return COMMITTED

    return validate


def test_the_wait_doubles_up_to_the_longest() -> None:
    for failures, full in ((1, 0.05), (2, 0.1), (3, 0.2), (5, 0.8), (6, 1.0), (500, 1.0)):
        waits = [growing_wait(0.05, 1.0, failures) for _ in range(200)]
        assert full / 2 <= min(waits) and max(waits) <= full
        assert max(waits) - min(waits) > full / 4  # not the same for everyone
    assert growing_wait(0.0, 1.0, 3) == 0


def test_the_waits_after_conflicts_in_v(monkeypatch: pytest.MonkeyPatch) -> None:
    """A deviation between two conflicts neither counts nor starts the count again."""
    slept: list[float] = []
    monkeypatch.setattr(_lifecycle.time, "sleep", slept.append)

    def validate(n: int) -> Any:
        return Deviation(Memo(), 0) if n == 3 else conflict(9)(n)

    attempt = StandIn(validate)
    assert go(controller(), attempt) == "committed"
    assert (attempt.validates, attempt.repairs, len(slept)) == (9, 1, 7)
    for wait, full in zip(slept, (0.05, 0.1, 0.2, 0.4, 0.8, 1.0, 1.0)):
        assert full / 2 <= wait <= full


def test_the_validates_run_out() -> None:
    """With max_validations = 3 the third validate that fails ends the
    workflow, whether by a conflict or a deviation: no repair after it, and
    no start from prepare."""
    for last in ("conflict", "deviation"):

        def validate(n: int) -> Any:
            if n == 2 or (n == 3 and last == "deviation"):
                return Deviation(Memo(), 0)
            raise ValidationConflict("40001")

        attempt = StandIn(validate)
        with pytest.raises(DoryError) as failed:
            go(controller(max_validations=3, conflict_backoff_seconds=0.0), attempt)
        assert failed.value.reason is Reason.BUDGET_EXHAUSTED
        assert (attempt.validates, attempt.repairs) == (3, 1)


@pytest.mark.parametrize("limit, most", [(2, 2), (None, 8)])
def test_the_places_for_an_open_v(limit: Optional[int], most: int) -> None:
    """Eight workflows want to validate at once. A workflow gives its place
    back when its V ends, also by a conflict: while it waits to validate
    again, others have the place."""
    here = threading.Lock()
    now = highest = 0
    all_in = threading.Barrier(most)

    def validate(n: int) -> Any:
        nonlocal now, highest
        with here:
            now += 1
            highest = max(highest, now)
        try:
            if n == 1:
                all_in.wait(5)  # breaks unless `most` Vs are open together
            time.sleep(0.01)
            return conflict(3)(n)
        finally:
            with here:
                now -= 1

    c = controller(max_concurrent_validates=limit, conflict_backoff_seconds=0.01)
    with ThreadPoolExecutor(8) as pool:
        attempts = [StandIn(validate, f"w{i}") for i in range(8)]
        assert list(pool.map(lambda a: go(c, a), attempts)) == ["committed"] * 8
    assert highest == most and all(a.validates == 3 for a in attempts)


def test_the_deadline_passes_while_waiting_for_a_place() -> None:
    """The one place is taken; the waiting workflow fails at its deadline and
    never opens a V, and the place is free again afterwards. It asks the
    database about the deadline once, when it has passed: workflows that
    wait must not give a busy process more to do."""
    started, end = threading.Event(), threading.Event()
    checks: list[str] = []

    def hold(n: int) -> Any:
        started.set()
        assert end.wait(10)
        return COMMITTED

    def check(execution: Any) -> None:
        checks.append(execution.workflow_id)
        if execution.workflow_id == "late":
            raise DoryError(Reason.DEADLINE_EXCEEDED, workflow_id="late")

    c = controller(check, max_concurrent_validates=1)
    late, next_one = StandIn(conflict(1), "late"), StandIn(conflict(1), "next")
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(go, c, StandIn(hold, "first"))
        assert started.wait(5)
        with pytest.raises(DoryError) as failed:
            go(c, late, seconds=1.0)
        assert failed.value.reason is Reason.DEADLINE_EXCEEDED and late.validates == 0
        assert checks == ["first", "late"]
        assert not first.done()
        end.set()
        assert first.result(5) == "committed"
    assert go(c, next_one) == "committed"


def test_a_limit_below_one_is_refused() -> None:
    with pytest.raises(ValueError, match="max_concurrent_validates"):
        DoryConfig(database_url="postgresql://", tenant_id="t", max_concurrent_validates=0)


def test_workflows_that_update_one_row_at_once(db: Db, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Sixteen workflows add one to a counter at once, with two places: at
    most two Vs are open together, every workflow commits once and none of
    the updates is lost."""
    if db.backend == "sqlite":
        pytest.skip("PostgreSQL and SQL Server only")
    here = threading.Lock()
    now = highest = 0
    validate = Attempt.validate

    def counted(self: Attempt, memo: Any) -> Any:
        nonlocal now, highest
        with here:
            now += 1
            highest = max(highest, now)
        try:
            return validate(self, memo)
        finally:
            with here:
                now -= 1

    monkeypatch.setattr(Attempt, "validate", counted)
    rt = db.runtime(max_concurrent_validates=2, deadline_seconds=60.0)
    together = threading.Barrier(16)

    def add(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> int:
        session.execute(sa.text(f"UPDATE {db.t('counter')} SET n = n + 1 WHERE name = 'order'"))
        return int(session.execute(sa.text(f"SELECT n FROM {db.t('counter')} WHERE name = 'order'")).scalar_one())

    def workflow() -> int:
        return int(db_step(db, "add", add))

    def one(_: int) -> int:
        together.wait(10)
        return int(run(rt, workflow))

    with ThreadPoolExecutor(16) as pool:
        numbers = sorted(pool.map(one, range(16)))
    assert numbers == list(range(42, 58)) and db.counter() == 57
    assert 1 <= highest <= 2
