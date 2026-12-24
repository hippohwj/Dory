"""Dory's own failures and compute step errors (design §2.2, §3.1, §3.4, §7.3,
§8.6).

A DoryError raised into the workflow function, by a refused call, a refused
DBOS operation or a budget, fails the workflow although the function catches
it, and the run's later step calls raise it again. A compute step's result
over the size limit fails the workflow at once, without retries. Every try
of a compute step takes a unit of the step execution budget, and a step
without retries of its own is retried as the settings' compute_retry says. A failed
compute step reaches the function as a ComputeStepError built from the
recorded fields. A cancel that lands before Dory has taken the workflow is
not lost, and a second execution of a running workflow waits for the first
instead of failing. The tests run on SQLite and PostgreSQL.
"""

from __future__ import annotations

import threading
import uuid
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from conftest import Business, Events, in_order, start_dbos
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from dbos._dbos import _get_dbos_instance
from dbos._error import DBOSAwaitedWorkflowCancelledError
from dbos._utils import GlobalParams
from dory._errors import ComputeStepError, DoryError, Reason
from dory._types import WorkflowStatus


def new_id() -> str:
    return f"wf-{uuid.uuid4().hex[:8]}"


def notes_table(business: Business) -> str:
    table = f"{business.prefix}notes"
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {table} (k text PRIMARY KEY)")
    return table


def rows(business: Business, table: str) -> list[Any]:
    with business.engine.connect() as conn:
        return [r[0] for r in conn.exec_driver_sql(f"SELECT k FROM {table} ORDER BY k")]


def run(workflow: Any, *args: Any) -> Any:
    with SetWorkflowID(new_id()):
        return workflow(*args)


# --- a caught DoryError still fails the workflow ------------------------------------


def test_a_caught_refusal_fails_the_workflow(dbos: None, business: Business) -> None:
    table = notes_table(business)
    ds = SQLAlchemyDatasource.create(business.url)

    @ds.transaction()
    def commit_early() -> None:
        ds.sql_session().execute(sa.text(f"INSERT INTO {table} VALUES ('x')"))
        ds.sql_session().commit()

    @DBOS.workflow(dory=True)
    def wf() -> str:
        try:
            commit_early()
        except Exception as exc:
            return f"caught {exc}"
        return "no error"

    DBOS.launch()
    with pytest.raises(DoryError) as info:
        run(wf)
    assert info.value.reason is Reason.UNSUPPORTED
    assert "Session.commit()" in str(info.value)
    assert rows(business, table) == []


def test_later_step_calls_raise_the_failure_again(dbos: None, business: Business) -> None:
    table = notes_table(business)
    ds = SQLAlchemyDatasource.create(business.url)
    seen: list[Reason] = []
    writes: list[str] = []

    @ds.transaction()
    def commit_early() -> None:
        ds.sql_session().commit()

    @ds.transaction()
    def write(key: str) -> None:
        writes.append(key)
        ds.sql_session().execute(sa.text(f"INSERT INTO {table} VALUES (:k)"), {"k": key})

    @DBOS.workflow(dory=True)
    def wf() -> str:
        try:
            commit_early()
        except Exception:
            pass
        try:
            write("after")
        except DoryError as exc:
            seen.append(exc.reason)
        return "continued"

    DBOS.launch()
    with pytest.raises(DoryError) as info:
        run(wf)
    assert info.value.reason is Reason.UNSUPPORTED
    assert seen == [Reason.UNSUPPORTED]
    assert writes == []  # the later step never ran
    assert rows(business, table) == []


def test_a_caught_refused_dbos_operation_fails_the_workflow(dbos: None, business: Business) -> None:
    @DBOS.workflow(dory=True)
    def wf() -> str:
        try:
            DBOS.sleep(0.01)  # DBOS.sleep(0) returns at once
        except Exception:
            pass
        return "slept"

    DBOS.launch()
    with pytest.raises(DoryError) as info:
        run(wf)
    assert info.value.reason is Reason.UNSUPPORTED


def test_a_caught_budget_failure_fails_the_workflow(
    dbos: None, business: Business, tenant: str, tmp_path: Path
) -> None:
    start_dbos(business, tenant, tmp_path, max_step_executions=2)

    @DBOS.step(dory={"version": "v1"})
    def ask(n: int) -> int:
        return n

    @DBOS.workflow(dory=True)
    def wf() -> list[int]:
        answers = []
        for n in range(3):
            try:
                answers.append(ask(n))
            except DoryError:
                pass
        return answers

    DBOS.launch()
    with pytest.raises(DoryError) as info:
        run(wf)
    assert info.value.reason is Reason.BUDGET_EXHAUSTED


# --- compute steps -------------------------------------------------------------------


def test_an_oversized_result_fails_without_retries(
    dbos: None, business: Business, tenant: str, tmp_path: Path
) -> None:
    start_dbos(business, tenant, tmp_path, max_result_bytes=300)
    calls: list[int] = []

    @DBOS.step(dory={"version": "v1"}, retries_allowed=True, max_attempts=3, interval_seconds=0.01)
    def big() -> str:
        calls.append(1)
        return "y" * 400

    @DBOS.workflow(dory=True)
    def wf() -> str:
        try:
            return big()
        except Exception as exc:
            return f"caught {type(exc).__name__}"

    DBOS.launch()
    with pytest.raises(DoryError) as info:
        run(wf)
    assert info.value.reason is Reason.SIZE_LIMIT
    assert calls == [1]


def test_every_try_takes_a_unit_of_budget(
    dbos: None, business: Business, tenant: str, tmp_path: Path, events: Events
) -> None:
    start_dbos(business, tenant, tmp_path, max_step_executions=3)
    calls: list[int] = []

    @DBOS.step(dory={"version": "v1"}, retries_allowed=True, max_attempts=5, interval_seconds=0.01)
    def flaky() -> str:
        calls.append(1)
        raise TimeoutError("rate limited")

    @DBOS.workflow(dory=True)
    def wf() -> str:
        return flaky()

    DBOS.launch()
    wid = new_id()
    with SetWorkflowID(wid), pytest.raises(DoryError) as info:
        wf()
    assert info.value.reason is Reason.BUDGET_EXHAUSTED
    assert calls == [1, 1, 1]  # the fourth try found the budget used up
    story = events.of(wid, strip="test_every_try_takes_a_unit_of_budget.<locals>.")
    failed = "0:flaky: TimeoutError: rate limited"
    assert in_order(
        story,
        [f"a1 PREPARE try {n} failed {failed}" for n in (1, 2, 3)] + ["fails: BUDGET_EXHAUSTED"],
    ), story


def test_compute_retry_retries_the_steps_without_retries_of_their_own(
    dbos: None, business: Business, tenant: str, tmp_path: Path
) -> None:
    start_dbos(business, tenant, tmp_path, compute_retry={"max_attempts": 3, "interval_seconds": 0.01})
    flaky_calls: list[int] = []
    once_calls: list[int] = []

    @DBOS.step(dory={"version": "v1"})
    def flaky() -> str:
        flaky_calls.append(1)
        if len(flaky_calls) < 3:
            raise TimeoutError("rate limited")
        return "answer"

    @DBOS.step(dory={"version": "v1"}, retries_allowed=True, max_attempts=1)
    def once() -> str:
        once_calls.append(1)
        if len(once_calls) == 1:
            raise TimeoutError("rate limited")
        return "again"

    @DBOS.workflow(dory=True)
    def wf() -> str:
        answer = flaky()
        try:
            return f"{answer} {once()}"
        except ComputeStepError:
            return answer

    DBOS.launch()
    assert run(wf) == "answer again"
    assert flaky_calls == [1, 1, 1]  # tried three times, as compute_retry says
    # Its own options try once() only once: repair asked again.
    assert once_calls == [1, 1]


def test_a_failed_compute_step_reaches_the_function_in_canonical_form(
    dbos: None, business: Business
) -> None:
    calls: list[int] = []
    seen: list[Any] = []

    class ModelRefused(Exception):
        code = 451

    @DBOS.step(dory={"version": "v1"})
    def ask() -> str:
        calls.append(1)
        if len(calls) == 1:
            raise ModelRefused("refused\nwith details")
        return "answer"

    @DBOS.workflow(dory=True)
    def wf() -> str:
        try:
            return ask()
        except ComputeStepError as exc:
            seen.append(exc)
            return "no answer"

    DBOS.launch()
    # validate never takes an error: repair asks again and gets the answer.
    assert run(wf) == "answer"
    assert calls == [1, 1]
    [exc] = seen
    assert not isinstance(exc, ModelRefused) and not hasattr(exc, "code")
    assert (exc.error.category, exc.error.message) == ("ModelRefused", "refused")
    assert exc.step_key is not None
    assert exc.__cause__ is None and exc.__context__ is None


# --- cancellation ---------------------------------------------------------------------


def test_a_cancel_before_dory_takes_the_workflow_is_not_lost(
    dbos: None, business: Business, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DBOS has started the execution, but Dory has not created its status
    row yet when the cancel comes: Dory's cancel finds no row to mark, and
    Dory sees DBOS's mark when it asks (§2.2)."""
    table = notes_table(business)
    ds = SQLAlchemyDatasource.create(business.url)
    writes: list[str] = []

    @ds.transaction()
    def write(key: str) -> None:
        writes.append(key)
        ds.sql_session().execute(sa.text(f"INSERT INTO {table} VALUES (:k)"), {"k": key})

    @DBOS.workflow(dory=True)
    def wf() -> str:
        write("x")
        return "done"

    DBOS.launch()
    runtime = _get_dbos_instance()._dory_runtime
    assert runtime is not None
    status = runtime._status
    take = status.init_workflow

    def cancel_then_take(workflow_id: str, *args: Any) -> Any:
        canceller = threading.Thread(target=DBOS.cancel_workflow, args=(workflow_id,))
        canceller.start()
        canceller.join()
        return take(workflow_id, *args)

    monkeypatch.setattr(status, "init_workflow", cancel_then_take)
    wid = new_id()
    with SetWorkflowID(wid), pytest.raises(DBOSAwaitedWorkflowCancelledError):
        wf()  # DBOS's own answer for a cancelled workflow
    assert writes == []
    assert rows(business, table) == []
    assert runtime.cancel(wid) is WorkflowStatus.CANCELLED  # already CANCELLED


# --- executions -----------------------------------------------------------------------


def test_a_second_execution_waits_for_the_first(
    dbos: None, business: Business, monkeypatch: pytest.MonkeyPatch, events: Events
) -> None:
    """A recovery starts a second execution of a workflow whose first one is
    still running in this process. It waits for the first (§8.2), which no
    longer owns the workflow and ends when its step is to be recorded; then
    the second takes the workflow over and commits it. Refusing it would have
    DBOS record an error while the first one may still commit."""
    entered, gate = threading.Event(), threading.Event()
    calls: list[int] = []

    @DBOS.step(dory={"version": "v1"})
    def slow(n: int) -> int:
        calls.append(n)
        entered.set()
        gate.wait(20)
        return n * 2

    @DBOS.workflow(dory=True)
    def wf(n: int) -> int:
        return slow(n)

    DBOS.launch()
    runtime = _get_dbos_instance()._dory_runtime
    assert runtime is not None
    lock = runtime._controller._lock
    waiting = threading.Event()
    wait = lock.wait

    def spy(timeout: Any = None) -> bool:
        waiting.set()
        return wait(timeout)

    monkeypatch.setattr(lock, "wait", spy)
    wid = new_id()
    results: list[Any] = []

    def first() -> None:
        with SetWorkflowID(wid):
            results.append(wf(21))

    runner = threading.Thread(target=first)
    runner.start()
    assert entered.wait(20)
    handles = DBOS._recover_pending_workflows([GlobalParams.executor_id])
    assert waiting.wait(20)  # the second execution waits for the first
    gate.set()
    runner.join(20)
    assert results == [42]
    assert [h.get_result() for h in handles] == [42]
    assert calls == [21, 21]  # the first execution's was not recorded
    status = DBOS.get_workflow_status(wid)
    assert status is not None and status.status == "SUCCESS"
    story = events.of(wid)
    assert in_order(
        story,
        [
            "taken by execution ",
            "waits for the execution running in this process",
            "fails: LOST_OWNERSHIP",
            "taken by execution ",
            "committed SUCCESS in attempt 1",
        ],
    ), story
