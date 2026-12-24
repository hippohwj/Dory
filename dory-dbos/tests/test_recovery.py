"""A Dory workflow after a crash: DBOS recovers it as it recovers any
workflow, and Dory takes the results of the steps that had completed from
operation_outputs, where DBOS recorded them (dbos/_dory_adapter.py,
WorkflowSteps; dory._records; the paper's Section 3.5).

Most tests crash in the process: a BaseException leaves the workflow function,
which DBOS and Dory record nothing of, so the workflow stays PENDING and V, if
one was open, is rolled back. test_a_killed_process ends a real one.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import textwrap
import threading
import uuid
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from dbos._dbos import _get_dbos_instance
from dbos._utils import GlobalParams

from conftest import DATABASE_URL, Business, Events, in_order, start_dbos
from test_parallel import run as on_a_loop


def new_id() -> str:
    return f"wf-{uuid.uuid4().hex[:8]}"


class Crash(BaseException):
    """The process ends here."""


class App:
    """A counter, an orders table and a workflow on them: read the counter,
    ask the model twice, insert the order under the number read. at says what
    happens during the n-th execution of a model call."""

    def __init__(self, business: Business) -> None:
        self.db = business
        self.calls: Counter[str] = Counter()
        self.at: dict[str, Callable[[int], None]] = {}
        self.counter, self.orders = f"{business.prefix}counter", f"{business.prefix}orders"
        with business.engine.begin() as conn:
            conn.exec_driver_sql(f"CREATE TABLE {self.counter} (n INT)")
            conn.exec_driver_sql(f"CREATE TABLE {self.orders} (id INT PRIMARY KEY)")
            conn.exec_driver_sql(f"INSERT INTO {self.counter} VALUES (41)")
        ds = SQLAlchemyDatasource.create(business.url)

        @ds.transaction()
        def read() -> int:
            self.calls["read"] += 1
            return int(ds.sql_session().execute(sa.text(f"SELECT n FROM {self.counter}")).scalar_one())

        @ds.transaction()
        def insert(n: int) -> None:
            self.calls["insert"] += 1
            ds.sql_session().execute(sa.text(f"INSERT INTO {self.orders} VALUES (:n)"), {"n": n})

        @DBOS.step(dory=True)
        def first(n: int) -> int:
            return self.ask("first", n)

        @DBOS.step(dory=True)
        def second(n: int) -> int:
            return self.ask("second", n)

        @DBOS.workflow(dory=True)
        def place() -> int:
            n = second(first(read()))
            insert(n)
            return n

        self.place, self.read, self.insert = place, read, insert

    def ask(self, name: str, n: int) -> int:
        self.calls[name] += 1
        if name in self.at:
            self.at[name](self.calls[name])
        return n

    def crash_at(self, name: str, call: int = 1) -> None:
        def at(n: int) -> None:
            if n == call:
                raise Crash

        self.at[name] = at

    def others(self, n: int = 5) -> None:
        with self.db.engine.begin() as conn:
            conn.execute(sa.text(f"UPDATE {self.counter} SET n = n + :n"), {"n": n})

    def placed(self) -> list[int]:
        with self.db.engine.connect() as conn:
            return [r[0] for r in conn.exec_driver_sql(f"SELECT id FROM {self.orders} ORDER BY id")]


def run(fn: Callable[[], Any], workflow_id: str) -> Any:
    with SetWorkflowID(workflow_id):
        return fn()


def crash(fn: Callable[[], Any], workflow_id: str) -> None:
    with pytest.raises(Crash):
        run(fn, workflow_id)


def recover(workflow_id: str) -> Any:
    [handle] = [
        h
        for h in DBOS._recover_pending_workflows([GlobalParams.executor_id])
        if h.workflow_id == workflow_id
    ]
    return handle.get_result()


def recorded(workflow_id: str) -> list[str]:
    """The steps DBOS lists, "<function_id> <position>:<name>"."""
    return [
        f"{s['function_id']} {s['output']['step_id']}:{s['function_name'].rsplit('.', 1)[-1]}"
        for s in DBOS.list_workflow_steps(workflow_id)
    ]


def test_a_recovery_goes_on_from_the_recorded_steps(
    dbos: None, business: Business, events: Events
) -> None:
    app = App(business)
    DBOS.launch()
    app.crash_at("second")
    wid = new_id()
    crash(app.place, wid)
    assert DBOS.get_workflow_status(wid).status == "PENDING"  # type: ignore[union-attr]
    assert recorded(wid) == ["1 0:read", "2 1:first"] and app.placed() == []

    assert recover(wid) == 41
    assert app.placed() == [41] and app.calls["first"] == 1 and app.calls["second"] == 2
    assert recorded(wid) == ["1 0:read", "2 1:first", "3 2:second", "4 3:insert"]
    story = events.of(wid, "App.__init__.<locals>.")
    assert in_order(
        story,
        [
            "taken by execution",
            "taken by execution",
            "a1 PREPARE take recorded result 0:read",
            "a1 PREPARE take recorded result 1:first",
            "a1 PREPARE execute 2:second",
            "committed SUCCESS",
        ],
    ), story
    assert run(app.place, wid) == 41 and app.calls["second"] == 2  # finished


def test_a_stale_record_and_a_crash_in_repair(dbos: None, business: Business) -> None:
    """V finds the counter moved; the process ends in the repair, once the
    first model call has been made for the new number. Then the counter moves
    again while the workflow is down. The recovery takes the records of the
    repair, V finds the counter changed, and the model is asked for what it
    holds now. One order, under that number."""
    app = App(business)
    DBOS.launch()

    def second(n: int) -> None:
        if n == 1:
            app.others()
        elif n == 2:
            raise Crash

    app.at["second"] = second
    wid = new_id()
    crash(app.place, wid)
    assert recorded(wid) == ["1 0:read", "2 1:first", "3 2:second", "4 3:insert", "5 0:read", "6 1:first"]
    app.others()
    assert recover(wid) == 51 and app.placed() == [51]
    # 41 and 46, then second for 46 (its record is for 41), both for 51.
    assert app.calls["first"] == 3 and app.calls["second"] == 4


def test_a_crash_after_the_commit(dbos: None, business: Business, monkeypatch: pytest.MonkeyPatch) -> None:
    """V has committed and DBOS has not recorded the outcome: the recovery
    returns it from the business database and runs nothing."""
    app = App(business)
    DBOS.launch()
    runtime = _get_dbos_instance()._dory_runtime
    assert runtime is not None
    deliver = runtime._controller._deliver

    def crashes(*args: Any) -> Any:
        raise Crash

    monkeypatch.setattr(runtime._controller, "_deliver", crashes)
    wid = new_id()
    crash(app.place, wid)
    monkeypatch.setattr(runtime._controller, "_deliver", deliver)
    calls = dict(app.calls)
    assert app.placed() == [41]
    assert recover(wid) == 41 and app.placed() == [41] and app.calls == calls


def test_an_async_workflow_with_parallel_calls(
    dbos: None, business: Business, events: Events
) -> None:
    """Three model calls at once; the process ends while one of them is still
    running. The other two are not asked again."""
    calls: Counter[int] = Counter()

    @DBOS.step(dory=True)
    async def ask(n: int) -> int:
        calls[n] += 1
        if n == 0:
            await asyncio.sleep(0.05)
            if calls[n] == 1:
                raise Crash
        return n * 10

    @DBOS.workflow(dory=True)
    async def wf() -> list[int]:
        return list(await asyncio.gather(*(ask(n) for n in range(3))))

    DBOS.launch()
    wid = new_id()

    async def start() -> None:
        with SetWorkflowID(wid):
            await wf()

    with pytest.raises(Crash):
        on_a_loop(start())
    assert recorded(wid) == ["1 1:ask", "2 2:ask"]
    assert recover(wid) == [0, 10, 20] and calls == {0: 2, 1: 1, 2: 1}
    assert "committed SUCCESS in attempt 1" in events.of(wid)


def test_a_started_async_workflow_runs_in_dory(dbos: None, business: Business, events: Events) -> None:
    """DBOS starts an async workflow (start_workflow_async, a queue, a
    recovery) on another path than a direct call; both lead to Dory."""
    app = App(business)

    @DBOS.workflow(dory=True)
    async def wf() -> int:
        n = app.read()
        app.insert(n)
        return int(n)

    DBOS.launch()
    wid = new_id()

    async def start() -> int:
        with SetWorkflowID(wid):
            handle = await DBOS.start_workflow_async(wf)
        return await handle.get_result()

    assert on_a_loop(start()) == 41 and app.placed() == [41]
    assert "committed SUCCESS in attempt 1" in events.of(wid)


def test_an_execution_that_was_replaced_stops(dbos: None, business: Business, events: Events) -> None:
    """While the first execution calls the model, a recovery starts a second
    one, which owns the workflow from then on and here waits for the first to
    end. The first cannot record its step any more and ends there; its caller
    gets what the second commits, which takes the steps recorded before."""
    app = App(business)
    DBOS.launch()
    wid = new_id()
    second: list[Any] = []

    def replaced(n: int) -> None:
        if n == 1:
            second.extend(DBOS._recover_pending_workflows([GlobalParams.executor_id]))

    app.at["second"] = replaced
    assert run(app.place, wid) == 41
    assert [h.get_result() for h in second] == [41]
    assert app.placed() == [41]
    assert app.calls["first"] == 1 and app.calls["second"] == 2
    assert recorded(wid) == ["1 0:read", "2 1:first", "3 2:second", "4 3:insert"]
    assert sum("LOST_OWNERSHIP" in e for e in events.of(wid)) == 1


def test_a_cancelled_workflow_stops(dbos: None, business: Business) -> None:
    """Cancelled during a model call: the call's record is refused and the
    run ends there."""
    app = App(business)
    DBOS.launch()
    wid = new_id()

    def cancel(n: int) -> None:
        canceller = threading.Thread(target=DBOS.cancel_workflow, args=(wid,))
        canceller.start()
        canceller.join()

    app.at["first"] = cancel
    with pytest.raises(BaseException) as cancelled:
        run(app.place, wid)
    assert "ancelled" in type(cancelled.value).__name__, repr(cancelled.value)
    assert app.calls["second"] == 0 and app.placed() == []
    assert DBOS.get_workflow_status(wid).status == "CANCELLED"  # type: ignore[union-attr]


def test_a_fork_takes_the_steps_before_it(dbos: None, business: Business) -> None:
    """DBOS copies a fork's steps up to the given one; the forked workflow is
    another one to Dory, which takes them and executes the rest."""
    app = App(business)
    DBOS.launch()
    wid = new_id()
    assert run(app.place, wid) == 41
    app.others()
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"DELETE FROM {app.orders}")
        conn.execute(sa.text(f"UPDATE {app.counter} SET n = 41"))
    assert DBOS.fork_workflow(wid, 3).get_result() == 41
    assert app.calls["first"] == 1 and app.calls["second"] == 2 and app.placed() == [41]


def test_the_system_database_on_the_same_server(
    pg_business: Business, tenant: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DBOS's commits then move the transaction IDs Dory reads progress from.
    The records' own are left out: what committed since a step read is not
    the record of that step."""
    import conftest

    monkeypatch.setattr(conftest, "SYSTEM_DATABASE_URL", pg_business.url)
    start_dbos(pg_business, tenant, tmp_path)
    try:
        app = App(pg_business)
        DBOS.launch()
        dbos_instance = _get_dbos_instance()
        schema = dbos_instance._sys_db.schema
        runtime = dbos_instance._dory_runtime
        assert runtime is not None
        noted: list[int] = []
        own = runtime._status.own  # type: ignore[attr-defined]
        add = own.add
        inside: list[bool] = []
        not_progress = runtime.not_progress

        def spy(conn: sa.Connection) -> None:
            inside.append(True)
            before = len(noted)
            not_progress(conn)
            assert len(noted) == before + 1
            inside.pop()

        def note(xid: int) -> None:
            if inside:
                noted.append(xid)
            add(xid)

        monkeypatch.setattr(own, "add", note)
        monkeypatch.setattr(runtime, "not_progress", spy)
        assert run(app.place, new_id()) == 41
        assert len(noted) == 4 == len(set(noted))  # one for each step recorded
    finally:
        DBOS.destroy(destroy_registry=True)
        with pg_business.engine.begin() as conn:
            conn.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


PROGRAM = """
import json, os, sys
import sqlalchemy as sa
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource

mode, url, system, prefix, tenant, log = sys.argv[1:]

def note(text):
    with open(log, "a") as f:
        f.write(text + "\\n")

DBOS(config={"name": "crash", "system_database_url": system, "executor_id": "one",
             "application_version": "1", "log_level": "ERROR",
             "dory": {"database_url": url, "tenant_id": tenant}})
ds = SQLAlchemyDatasource.create(url)

@ds.transaction()
def read():
    return ds.sql_session().execute(sa.text(f"SELECT n FROM {prefix}counter")).scalar_one()

@ds.transaction()
def insert(n):
    ds.sql_session().execute(sa.text(f"INSERT INTO {prefix}orders VALUES (:n)"), {"n": n})

@DBOS.step(dory=True)
def ask(question, n):
    note(f"{mode} {question}")
    if mode == "crash" and question == "second":
        os._exit(9)
    return n

@DBOS.workflow(dory=True)
def place():
    n = ask("second", ask("first", read()))
    insert(n)
    return n

DBOS.launch()  # recovers this executor's pending workflows
if mode == "crash":
    with SetWorkflowID("order-1"):
        place()
print(json.dumps(DBOS.retrieve_workflow("order-1").get_result()))
DBOS.destroy()
"""


def test_a_killed_process(pg_business: Business, tenant: str, tmp_path: Path) -> None:
    """A process that ends in the second model call (os._exit) and one
    started after it, whose launch recovers the workflow."""
    with pg_business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {pg_business.prefix}counter (n INT)")
        conn.exec_driver_sql(f"CREATE TABLE {pg_business.prefix}orders (id INT PRIMARY KEY)")
        conn.exec_driver_sql(f"INSERT INTO {pg_business.prefix}counter VALUES (41)")
    program, log = tmp_path / "program.py", tmp_path / "calls.log"
    program.write_text(textwrap.dedent(PROGRAM))

    def process(mode: str) -> subprocess.CompletedProcess[str]:
        assert DATABASE_URL is not None
        return subprocess.run(
            [sys.executable, str(program), mode, DATABASE_URL, f"sqlite:///{tmp_path}/system.sqlite",
             pg_business.prefix, tenant, str(log)],
            env={**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)},
            capture_output=True, text=True, timeout=60,
        )

    assert process("crash").returncode == 9
    done = process("recover")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout.splitlines()[-1]) == 41
    assert log.read_text().split("\n")[:-1] == ["crash first", "crash second", "recover second"]
    with pg_business.engine.connect() as conn:
        rows = conn.exec_driver_sql(f"SELECT id FROM {pg_business.prefix}orders").scalars().all()
    assert rows == [41]
