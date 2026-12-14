"""Handles (dory/_handles.py) and the export hook, through DoryRuntime.run,
without a host: plain workflow functions whose db steps bind values in their
business transaction and read them back, and whose compute steps stand for
the model.

The case behind most tests is the order ID of a NewOrder: one db step
allocates the next ID from a counter and keeps it under a handle, a model
call passes the handle on, and a later db step inserts the order under the
ID its own transaction holds. Other transactions commit to the counter
while the workflow runs (from inside the compute steps, when no
transaction of Dory's is open), so each of Dory's transactions reads
another ID.

Each test runs on PostgreSQL (DORY_TEST_DATABASE_URL) and on SQL Server
(DORY_TEST_MSSQL_URL, see conftest.py), each skipped without its URL, and on
SQLite, which needs no setup and does not count as a test of the feature.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from dory import DoryError, DoryRuntime, HandleError, Reason, StepError
from dory import _runtime as dory
from dory._types import RetryPolicy

PG_URL = os.environ.get("DORY_TEST_DATABASE_URL")

DbStep = Callable[[Session, tuple[Any, ...], dict[str, Any]], Any]


@dataclass
class Db:
    """The business database of a test: its URL, an engine of the test's own
    (setup, the other transactions, checks), and the schema of its tables."""

    backend: str
    url: str
    engine: sa.Engine
    schema: Optional[str]
    runtimes: list[DoryRuntime] = field(default_factory=list)

    def t(self, name: str) -> str:
        return f"{self.schema}.{name}" if self.schema else name

    def runtime(self, **settings: Any) -> DoryRuntime:
        settings.setdefault("tenant_id", f"tenant-{uuid.uuid4().hex[:8]}")
        rt = DoryRuntime({"database_url": self.url, **settings})  # type: ignore[typeddict-item]
        rt.migrate()
        self.runtimes.append(rt)
        return rt

    def execute(self, statement: str, **params: Any) -> None:
        with self.engine.begin() as conn:
            conn.execute(sa.text(statement), params)

    def scalar(self, statement: str, **params: Any) -> Any:
        with self.engine.connect() as conn:
            return conn.execute(sa.text(statement), params).scalar()

    def counter(self) -> int:
        return int(self.scalar(f"SELECT n FROM {self.t('counter')} WHERE name = 'order'"))

    def orders(self) -> list[int]:
        with self.engine.connect() as conn:
            return [int(r[0]) for r in conn.execute(sa.text(f"SELECT id FROM {self.t('orders')} ORDER BY id"))]

    def others_order(self, count: int) -> None:
        """Other workflows take the next `count` order IDs and commit."""
        self.execute(f"UPDATE {self.t('counter')} SET n = n + :count WHERE name = 'order'", count=count)


@pytest.fixture(params=["postgresql", "mssql", "sqlite"])
def db(request: pytest.FixtureRequest, tmp_path: Any) -> Iterator[Db]:
    """The counter (the next order ID, 41) and the orders table, on each
    backend."""
    backend = request.param
    schema: Optional[str] = None
    if backend == "postgresql":
        if not PG_URL:
            pytest.skip("DORY_TEST_DATABASE_URL is not set")
        url, engine = PG_URL, sa.create_engine(PG_URL)
        schema = f"dory_handles_{uuid.uuid4().hex[:10]}"
        with engine.begin() as conn:
            conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
        text = "VARCHAR(32)"
    elif backend == "mssql":
        url = request.getfixturevalue("mssql_url")
        engine = request.getfixturevalue("engine")  # Change Tracking on in the database
        schema = request.getfixturevalue("schema")
        text = "NVARCHAR(32)"
    else:
        url = f"sqlite:///{tmp_path}/business.db"
        engine = sa.create_engine(url)
        text = "VARCHAR(32)"
    d = Db(backend, url, engine, schema)
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {d.t('counter')} (name {text} NOT NULL PRIMARY KEY, n INT NOT NULL)")
        conn.exec_driver_sql(f"CREATE TABLE {d.t('orders')} (id INT NOT NULL PRIMARY KEY, note {text})")
        if backend == "mssql":  # progress on SQL Server reads Change Tracking
            for table in ("counter", "orders"):
                conn.exec_driver_sql(f"ALTER TABLE {d.t(table)} ENABLE CHANGE_TRACKING")
        conn.exec_driver_sql(f"INSERT INTO {d.t('counter')} (name, n) VALUES ('order', 41)")
    try:
        yield d
    finally:
        for rt in d.runtimes:
            rt.destroy()
        if backend == "postgresql":
            with engine.begin() as conn:
                conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
            engine.dispose()
        elif backend == "sqlite":
            engine.dispose()
        # SQL Server: the schema fixture drops the schema and its tables


def wid() -> str:
    return f"wf-{uuid.uuid4().hex[:10]}"


def run(rt: DoryRuntime, fn: Callable[[], Any], workflow_id: Optional[str] = None, **options: Any) -> Any:
    return rt.run(workflow_id or wid(), uuid.uuid4().hex, "wf", fn, (), {}, options or None)  # type: ignore[arg-type]


def db_step(d: Db, name: str, fn: DbStep, *args: Any) -> Any:
    return dory.run_db_step(name, fn, args, {}, d.url)


def compute(name: str, fn: Callable[..., Any], *args: Any) -> Any:
    return dory.run_compute_step(name, {}, fn, args, {}, RetryPolicy())


class Calls:
    """Counts a compute step's executions; the first one may do something,
    such as let other workflows commit. It returns its first argument."""

    def __init__(self, first: Optional[Callable[[], None]] = None) -> None:
        self.n = 0
        self._first = first

    def __call__(self, *values: Any) -> Any:
        self.n += 1
        if self.n == 1 and self._first is not None:
            self._first()
        return values[0] if values else None


def allocate(d: Db, seen: list[int], *, handle: bool = True, review_at: Optional[int] = None) -> DbStep:
    """Takes the next order ID. With handle it keeps the ID under the handle
    order_id_<its number> and returns the handle; without, it returns the
    ID. review_at adds a condition on the ID the model reads."""

    def step(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        n = int(session.execute(sa.text(f"SELECT n FROM {d.t('counter')} WHERE name = 'order'")).scalar_one())
        session.execute(sa.text(f"UPDATE {d.t('counter')} SET n = n + 1 WHERE name = 'order'"))
        seen.append(n)
        handle_id = f"order_id_{dory.db_step_number()}"
        dory.bind(handle_id, n)
        out: dict[str, Any] = {"order_id": {"$ref": handle_id} if handle else n}
        if review_at is not None:
            out["needs_review"] = n >= review_at
        return out

    return step


def insert(d: Db, used: list[Any]) -> DbStep:
    """Inserts the order under the ID it is given: a handle resolves to the
    value this transaction holds (what a tool wrapper does with {"$ref"})."""

    def step(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        ref = args[0]
        try:
            order_id = dory.bound(ref["$ref"]) if isinstance(ref, dict) else ref
        except HandleError as exc:
            used.append(exc)
            raise
        used.append(order_id)
        session.execute(sa.text(f"INSERT INTO {d.t('orders')} (id, note) VALUES (:id, 'x')"), {"id": order_id})
        return {}

    return step


# --- a handle passed on -------------------------------------------------------


@pytest.mark.parametrize("handle", [True, False], ids=["handle", "raw"])
def test_each_transaction_uses_the_id_it_allocated(db: Db, handle: bool) -> None:
    """Other orders commit after the allocation (41 -> 57) and again before
    V (57 -> 73). With the handle, the allocation returns the same handle in
    every transaction, each transaction inserts the ID it allocated itself
    (57 in prepare, 73 in V), V commits at once and the model is asked once.
    With the raw ID, V finds 73 where 41 was recorded: repair asks the
    model again."""
    rt = db.runtime()
    allocated: list[int] = []
    used: list[Any] = []
    model = Calls(lambda: db.others_order(16))
    later = Calls(lambda: db.others_order(16))

    def workflow() -> str:
        a = db_step(db, "allocate", allocate(db, allocated, handle=handle))
        order_id = compute("model", model, a["order_id"])
        db_step(db, "insert", insert(db, used), order_id)
        compute("reply", later)
        return "placed"

    assert run(rt, workflow) == "placed"
    assert db.orders() == [73] and db.counter() == 74
    if handle:
        assert allocated == [41, 57, 73]  # prepare, the insert's transaction, V
        assert used == [57, 73]
        assert model.n == 1
    else:
        assert model.n == 2


@pytest.mark.parametrize(("review_at", "model_calls"), [(50, 2), (100, 1)])
def test_a_condition_on_a_bound_value_is_compared(db: Db, review_at: int, model_calls: int) -> None:
    """The model reads whether the ID is at least review_at, and the ID is
    a handle. From 41 to 73 the condition at 50 turns true: V misses and
    repair asks the model again. At 100 it stays false: V commits at once.
    Either way the order is inserted under V's ID."""
    rt = db.runtime()
    model = Calls(lambda: db.others_order(16))
    later = Calls(lambda: db.others_order(16))

    def workflow() -> str:
        a = db_step(db, "allocate", allocate(db, [], review_at=review_at))
        order_id = compute("model", model, a["order_id"], a["needs_review"])
        db_step(db, "insert", insert(db, []), order_id)
        compute("reply", later)
        return "placed"

    assert run(rt, workflow) == "placed"
    assert model.n == model_calls
    assert db.orders() == [73]


def test_validate_skips_the_consumer_of_a_producer_that_missed(db: Db) -> None:
    """The counter row is gone before V: the allocation fails there, binds
    nothing, and misses. The insert after it is skipped, so it never looks
    for the handle in V; repair runs the workflow again, which now ends
    without an order."""
    rt = db.runtime()
    used: list[Any] = []
    later = Calls(lambda: db.execute(f"DELETE FROM {db.t('counter')}"))

    def workflow() -> str:
        try:
            a = db_step(db, "allocate", allocate(db, []))
        except StepError:
            return "no counter"
        db_step(db, "insert", insert(db, used), a["order_id"])
        compute("reply", later)
        return "placed"

    assert run(rt, workflow) == "no counter"
    assert used == [41]  # prepare only: V skipped it, repair did not call it
    assert db.orders() == []


# --- bindings and errors ----------------------------------------------------------


def test_a_failed_step_leaves_no_binding(db: Db) -> None:
    """A step binds, writes and fails: its savepoint undoes the write and
    its binding is dropped, so the next step's lookup is that step's error,
    which validate compares like any result."""
    rt = db.runtime()

    def fails(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        dory.bind(f"order_id_{dory.db_step_number()}", 99)
        session.execute(sa.text(f"INSERT INTO {db.t('orders')} (id, note) VALUES (99, 'x')"))
        raise ValueError("the tool failed")

    def reads(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        return dory.bound("order_id_1")

    def workflow() -> list[Any]:
        errors = []
        for name, fn in (("fails", fails), ("reads", reads)):
            try:
                db_step(db, name, fn)
            except StepError as exc:
                errors.append([exc.error.category, exc.error.message])
        return errors

    assert run(rt, workflow) == [["ValueError", "the tool failed"], ["HandleError", "no handle order_id_1"]]
    assert db.orders() == []


def test_a_step_that_fails_after_its_function_returned_leaves_no_binding(db: Db) -> None:
    """PostgreSQL checks a step's deferred constraints after its function
    has returned: the step then ends with an error, its savepoint rolled
    back, and its binding is dropped too."""
    if db.backend != "postgresql":
        pytest.skip("deferred constraints: PostgreSQL")
    db.execute(
        f"CREATE TABLE {db.t('once')} (id INT, CONSTRAINT once_id UNIQUE (id) DEFERRABLE INITIALLY DEFERRED)"
    )
    rt = db.runtime()

    def twice(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        dory.bind("once_1", 1)
        session.execute(sa.text(f"INSERT INTO {db.t('once')} (id) VALUES (1), (1)"))
        return {"id": {"$ref": "once_1"}}

    def reads(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        return dory.bound("once_1")

    def workflow() -> list[Any]:
        errors = []
        for name, fn in (("twice", twice), ("reads", reads)):
            try:
                db_step(db, name, fn)
            except StepError as exc:
                errors.append([exc.error.category, exc.error.sqlstate])
        return errors

    first, second = run(rt, workflow)
    assert first[1] == "23505"  # unique_violation, found at the step's end
    assert second == ["HandleError", None]


def test_a_step_reads_its_own_bindings_and_binds_an_id_once(db: Db) -> None:
    """A step sees what it bound itself, in bound and in handle_ids; a value
    comes back as a copy, so changing it changes nothing bound; an ID bound
    once in the transaction cannot be bound again, in the same step or a
    later one."""
    rt = db.runtime()

    def first(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        items = [1]
        dory.bind("items_1", items)
        items.append(2)
        copy = dory.bound("items_1")
        copy.append(3)
        try:
            dory.bind("items_1", [9])
        except HandleError as exc:
            again = str(exc)
        return {"items": dory.bound("items_1"), "again": again, "ids": dory.handle_ids()}

    def second(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        dory.bind("other_2", 0)
        assert dory.handle_ids() == ["items_1", "other_2"]
        dory.bind("items_1", [9])

    def workflow() -> list[Any]:
        out = db_step(db, "first", first)
        try:
            db_step(db, "second", second)
        except StepError as exc:
            return [out, exc.error.category, exc.error.message]
        return [out]

    assert run(rt, workflow) == [
        {"items": [1], "again": "handle items_1 is bound already", "ids": ["items_1"]},
        "HandleError",
        "handle items_1 is bound already",
    ]


def test_db_steps_are_numbered_the_same_in_every_execution(db: Db) -> None:
    """compute, db, compute, db, db: the db steps are 1, 2 and 3 in prepare,
    in each transaction that re-executes them, in V and in repair (the
    counter moves before V, so the first db step misses). Each writes a row,
    so each transaction outside V re-executes the ones before it."""
    rt = db.runtime()
    seen: list[tuple[str, int]] = []
    later = Calls(lambda: db.others_order(1))

    def numbered(name: str) -> DbStep:
        def step(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
            seen.append((name, dory.db_step_number()))
            session.execute(
                sa.text(f"INSERT INTO {db.t('orders')} (id, note) VALUES (:id, :name)"),
                {"id": 100 + ord(name), "name": name},
            )
            return int(session.execute(sa.text(f"SELECT n FROM {db.t('counter')} WHERE name = 'order'")).scalar_one())

        return step

    def workflow() -> str:
        compute("think", Calls())
        db_step(db, "a", numbered("a"))
        compute("decide", later)
        db_step(db, "b", numbered("b"))
        db_step(db, "c", numbered("c"))
        return "done"

    assert run(rt, workflow) == "done"
    assert set(seen) == {("a", 1), ("b", 2), ("c", 3)}
    assert len(seen) == 16  # prepare 1 + 2 + 3, V 1, repair 1 + 2 + 3, V 3


@pytest.mark.parametrize("where", ["workflow", "compute", "no workflow"])
def test_handles_outside_a_db_step_are_refused(db: Db, where: str) -> None:
    """Outside a db step there is no transaction to hold a handle: the
    call is refused, and the workflow fails even when it catches the error."""
    if where == "no workflow":
        with pytest.raises(DoryError) as outside:
            dory.db_step_number()
        assert outside.value.reason is Reason.UNSUPPORTED
        return
    rt = db.runtime()

    def binds() -> None:
        dory.bind("x_1", 1)

    def workflow() -> str:
        try:
            if where == "workflow":
                binds()
            else:
                compute("binds", binds)
        except (DoryError, Exception):
            pass
        return "done"

    with pytest.raises(DoryError) as refused:
        run(rt, workflow)
    assert refused.value.reason is Reason.UNSUPPORTED
    assert "bind outside a db step" in str(refused.value)


# --- the export hook -----------------------------------------------------------------


def resolve(output: Any, env: Any) -> Any:
    """Puts the values of the handles named in {{...}} into the text."""
    text = str(output)
    for handle_id, value in env.items():
        text = text.replace("{{" + handle_id + "}}", str(value))
    if "{{" in text:
        raise KeyError(text[text.index("{{"):])
    return text


def test_the_caller_gets_the_output_exported_with_vs_handles(db: Db) -> None:
    """The workflow returns "Order {{order_id_1}} is placed."; the export
    hook, in V, gives it V's ID. That is what commits, what the caller gets,
    and what a later execution of the workflow returns, without running it."""
    rt = db.runtime()
    envs: list[dict[str, Any]] = []
    runs = Calls()

    def export(output: Any, env: Any) -> Any:
        envs.append(dict(env))
        return resolve(output, env)

    def workflow() -> str:
        runs()
        a = db_step(db, "allocate", allocate(db, []))
        order_id = compute("model", Calls(lambda: db.others_order(16)), a["order_id"])
        db_step(db, "insert", insert(db, []), order_id)
        compute("reply", Calls(lambda: db.others_order(16)))
        return "Order {{order_id_1}} is placed."

    workflow_id = wid()
    assert run(rt, workflow, workflow_id, export=export) == "Order 73 is placed."
    assert envs == [{"order_id_1": 73}]
    assert db.orders() == [73]
    assert run(rt, workflow, workflow_id, export=export) == "Order 73 is placed."
    assert runs.n == 1 and len(envs) == 1


def test_an_export_that_fails_commits_nothing(db: Db) -> None:
    """The output names a handle no step bound: the hook fails in V, V is
    rolled back, and the workflow fails with WORKFLOW_ERROR, also when it is
    run again."""
    rt = db.runtime()
    runs = Calls()

    def workflow() -> str:
        runs()
        a = db_step(db, "allocate", allocate(db, []))
        db_step(db, "insert", insert(db, []), a["order_id"])
        return "Order {{order_id}} is placed."

    workflow_id = wid()
    with pytest.raises(DoryError) as failed:
        run(rt, workflow, workflow_id, export=resolve)
    assert failed.value.reason is Reason.WORKFLOW_ERROR
    assert "export failed: KeyError" in str(failed.value)
    with pytest.raises(DoryError) as again:
        run(rt, workflow, workflow_id, export=resolve)
    assert again.value.reason is Reason.WORKFLOW_ERROR
    assert runs.n == 1
    assert db.orders() == [] and db.counter() == 41


@pytest.mark.parametrize("ending", ["business error", "workflow error"])
def test_only_an_output_is_exported(db: Db, ending: str) -> None:
    """A business error (a db step's error the workflow raises on) and an
    error of the workflow function do not go through the hook."""
    rt = db.runtime()
    exported: list[Any] = []

    def fails(session: Session, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        raise ValueError("the tool failed")

    def workflow() -> str:
        db_step(db, "allocate", allocate(db, []))
        if ending == "business error":
            db_step(db, "fails", fails)
        raise RuntimeError("the workflow failed")

    with pytest.raises(DoryError) as failed:
        run(rt, workflow, export=lambda output, env: exported.append(output) or output)
    expected = Reason.BUSINESS_ERROR if ending == "business error" else Reason.WORKFLOW_ERROR
    assert failed.value.reason is expected
    assert exported == []
    assert db.counter() == 41
