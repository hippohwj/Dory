"""Dory's own failures and compute step errors (design §2.2, §3.1, §3.4, §7.3,
§8.6).

A DoryError raised into the workflow function, by a refused call, a refused
DBOS operation or a budget, fails the workflow although the function catches
it, and the run's later step calls raise it again. A compute step's result
over the size limit fails the workflow at once, without retries. Every try
of a compute step takes a unit of the step execution budget. A failed
compute step reaches the function as a ComputeStepError built from the
recorded fields. A cancel that lands before Dory has taken the workflow is
not lost. The tests run on SQLite and PostgreSQL.
"""

from __future__ import annotations

import threading
import uuid
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from conftest import Business, start_dbos
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from dbos._dbos import _get_dbos_instance
from dbos._error import DBOSAwaitedWorkflowCancelledError
from dbos._dory._errors import ComputeStepError, DoryError, Reason
from dbos._dory._types import WorkflowStatus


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
    dbos: None, business: Business, tenant: str, tmp_path: Path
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
    with pytest.raises(DoryError) as info:
        run(wf)
    assert info.value.reason is Reason.BUDGET_EXHAUSTED
    assert calls == [1, 1, 1]  # the fourth try found the budget used up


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
