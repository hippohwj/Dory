"""What ends a Dory workflow of DBOS's, errors of its steps, cancelling, and a
second execution.

A DoryError raised into the workflow function, by a refused call or a refused
DBOS operation, fails the workflow although the function catches it, and the
run's later calls raise it again. A step's result over the size limit fails
the workflow at once, without retries. A step without retries of its own is
retried as the setting compute_retry says. A failed step reaches the function
as a ReasonCallError built from the recorded fields. A cancel before the
workflow has begun is not lost, and of two executions of a running workflow
one commits. The tests run on SQLite and PostgreSQL.
"""

from __future__ import annotations

import threading
import uuid
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from conftest import Business, Events, start_dbos
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from dbos._dbos import _get_dbos_instance
from dbos._error import DBOSAwaitedWorkflowCancelledError
from dbos._utils import GlobalParams
from dory import DoryError, Reason, ReasonCallError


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


# --- steps ---------------------------------------------------------------------------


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
        except ReasonCallError:
            return answer

    DBOS.launch()
    assert run(wf) == "answer"
    assert flaky_calls == [1, 1, 1]  # tried three times, as compute_retry says
    assert once_calls == [1]  # its own options: once


def test_a_failed_step_reaches_the_function_in_canonical_form(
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
        except ReasonCallError as exc:
            seen.append(exc)
            return "no answer"

    DBOS.launch()
    assert run(wf) == "no answer"
    assert calls == [1]  # the error is the step's recorded result: V took it
    exc = seen[0]
    assert not isinstance(exc, ModelRefused) and not hasattr(exc, "code")
    assert (exc.error.category, exc.error.message) == ("ModelRefused", "refused")
    assert exc.call is not None and exc.call.startswith("0:")
    assert exc.__cause__ is None and exc.__context__ is None


# --- cancellation ---------------------------------------------------------------------


def test_a_cancel_before_the_function_runs_is_not_lost(
    dbos: None, business: Business, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DBOS has started the execution, but Dory has not begun when the cancel
    comes."""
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
    host = _get_dbos_instance()._dory
    begin = host.once.run

    def cancel_then_run(workflow_id: str, *args: Any, **kwargs: Any) -> Any:
        canceller = threading.Thread(target=DBOS.cancel_workflow, args=(workflow_id,))
        canceller.start()
        canceller.join()
        return begin(workflow_id, *args, **kwargs)

    monkeypatch.setattr(host.once, "run", cancel_then_run)
    wid = new_id()
    with SetWorkflowID(wid), pytest.raises(DBOSAwaitedWorkflowCancelledError):
        wf()  # DBOS's own answer for a cancelled workflow
    assert writes == []
    assert rows(business, table) == []
    assert host.once.find(wid).status == "CANCELLED"


def test_cancelling_a_workflow_that_is_not_dorys(dbos: None, business: Business) -> None:
    """Dory's table is left alone."""

    @DBOS.workflow()
    def plain() -> str:
        return "done"

    DBOS.launch()
    wid = new_id()
    with SetWorkflowID(wid):
        assert plain() == "done"
    DBOS.cancel_workflow(wid)
    assert _get_dbos_instance()._dory.once.find(wid) is None


# --- executions -----------------------------------------------------------------------


def test_two_executions_of_one_workflow(dbos: None, business: Business, events: Events) -> None:
    """A recovery starts a second execution of a workflow whose first one is
    still running in this process. The first no longer owns the workflow and
    ends when its step is to be recorded; the second commits, and both
    callers get its result."""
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
    wid = new_id()
    results: list[Any] = []

    def first() -> None:
        with SetWorkflowID(wid):
            results.append(wf(21))

    runner = threading.Thread(target=first)
    runner.start()
    assert entered.wait(20)
    handles = DBOS._recover_pending_workflows([GlobalParams.executor_id])
    gate.set()
    runner.join(20)
    assert results == [42]
    assert [h.get_result() for h in handles] == [42]
    assert calls == [21, 21]  # the first execution's was not recorded
    status = DBOS.get_workflow_status(wid)
    assert status is not None and status.status == "SUCCESS"
    story = events.of(wid)
    assert sum(e.startswith("fails: DBOSWorkflowConflictIDError") for e in story) == 1, story
    assert sum(e.startswith("committed in attempt") for e in story) == 1, story
