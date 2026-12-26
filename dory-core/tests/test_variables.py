"""Variables (dory/_variables.py): Data calls bind values in their transaction
and read them back.

The case behind most tests is the order ID of a NewOrder: one Data call
allocates the next ID from a counter and keeps it under a variable, an LLM call
passes the variable on, and a later Data call inserts the order under the ID
its own transaction holds. Other transactions commit to the counter while the
workflow runs, so each of Dory's transactions reads another ID.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

import dory
from dory import DataCallError, DoryError, Reason, VariableError
from support import ALGORITHM_1, Calls, Db, data, reason


def allocate(d: Db, seen: list[int], *, bind: bool = True, review_at: Optional[int] = None) -> Callable[..., Any]:
    """Takes the next order ID. With bind it keeps the ID under the variable
    order_id_<its number> and returns the variable; without, it returns the
    ID. review_at adds a condition on the ID the model reads."""

    def sql(session: Session) -> Any:
        n = int(session.execute(sa.text(f"SELECT n FROM {d.t('counter')} WHERE name = 'order'")).scalar_one())
        session.execute(sa.text(f"UPDATE {d.t('counter')} SET n = n + 1 WHERE name = 'order'"))
        seen.append(n)
        name_of = f"order_id_{dory.data_call_number()}"
        dory.bind(name_of, n)
        out: dict[str, Any] = {"order_id": {"$ref": name_of} if bind else n}
        if review_at is not None:
            out["needs_review"] = n >= review_at
        return out

    return sql


def insert(d: Db, used: list[Any]) -> Callable[..., Any]:
    """Inserts the order under the ID it is given: a variable resolves to the
    value this transaction holds (what a tool wrapper does with {"$ref"})."""

    def sql(session: Session, ref: Any) -> Any:
        try:
            order_id = dory.bound(ref["$ref"]) if isinstance(ref, dict) else ref
        except VariableError as exc:
            used.append(exc)
            raise
        used.append(order_id)
        session.execute(sa.text(f"INSERT INTO {d.t('orders')} (id, note) VALUES (:id, 'x')"), {"id": order_id})
        return {}

    return sql


# --- a variable passed on -------------------------------------------------------


@pytest.mark.parametrize("bind", [True, False], ids=["bound", "raw"])
def test_each_transaction_uses_the_id_it_allocated(db: Db, bind: bool) -> None:
    """Other orders commit after the allocation (41 -> 57) and again before
    V (57 -> 73). With the variable, the allocation returns the same variable in
    every transaction, each transaction inserts the ID it allocated itself
    (57 in Speculate, 73 in V), V commits at once and the model is asked once.
    With the raw ID, the model's request in V holds 73 where it held 41:
    repair asks the model again."""
    d = db.dory(**ALGORITHM_1)
    allocated: list[int] = []
    used: list[Any] = []
    model = Calls(lambda: db.add("order", 16))
    later = Calls(lambda: db.add("order", 16))

    def workflow() -> str:
        a = data("allocate", allocate(db, allocated, bind=bind))
        order_id = reason("model", model, a["order_id"])
        data("insert", insert(db, used), order_id)
        reason("reply", later)
        return "placed"

    assert d.run(workflow) == "placed"
    assert db.orders() == [73] and db.value("order") == 74
    if bind:
        assert allocated == [41, 57, 73]  # speculate, the insert's transaction, V
        assert used == [57, 73]
        assert model.n == 1
    else:
        assert model.n == 2


@pytest.mark.parametrize(("review_at", "model_calls"), [(50, 2), (100, 1)])
def test_a_condition_on_a_bound_value_is_compared(db: Db, review_at: int, model_calls: int) -> None:
    """The model reads whether the ID is at least review_at, and the ID is
    a variable. From 41 to 73 the condition at 50 turns true: the request
    changes and repair asks the model again. At 100 it stays false: V commits at once.
    Either way the order is inserted under V's ID."""
    d = db.dory()
    model = Calls(lambda: db.add("order", 16))
    later = Calls(lambda: db.add("order", 16))

    def workflow() -> str:
        a = data("allocate", allocate(db, [], review_at=review_at))
        order_id = reason("model", model, a["order_id"], a["needs_review"])
        data("insert", insert(db, []), order_id)
        reason("reply", later)
        return "placed"

    assert d.run(workflow) == "placed"
    assert model.n == model_calls
    assert db.orders() == [73]


def test_the_function_goes_another_way_in_v(db: Db) -> None:
    """The counter row is gone before V: the allocation fails there and
    binds nothing, and the function, running in V, ends without an order.
    No model was to be asked on that way, so V commits it: one V, no
    repair."""
    d = db.dory()
    used: list[Any] = []
    later = Calls(lambda: db.execute(f"DELETE FROM {db.t('counter')}"))

    def workflow() -> str:
        try:
            a = data("allocate", allocate(db, []))
        except DataCallError:
            return "no counter"
        data("insert", insert(db, used), a["order_id"])
        reason("reply", later)
        return "placed"

    assert d.run(workflow) == "no counter"
    assert used == [41]  # speculate only: in V the function did not come to it
    assert later.n == 1
    assert db.orders() == []


# --- bindings and errors ----------------------------------------------------------


def test_a_failed_call_leaves_no_binding(db: Db) -> None:
    """A call binds, writes and fails: its savepoint undoes the write and
    its binding is dropped, so the next call's lookup is that call's
    error."""
    d = db.dory()

    def fails(session: Session) -> Any:
        dory.bind(f"order_id_{dory.data_call_number()}", 99)
        session.execute(sa.text(f"INSERT INTO {db.t('orders')} (id, note) VALUES (99, 'x')"))
        raise ValueError("the tool failed")

    def reads(session: Session) -> Any:
        return dory.bound("order_id_1")

    def workflow() -> list[Any]:
        errors = []
        for name, fn in (("fails", fails), ("reads", reads)):
            try:
                data(name, fn)
            except DataCallError as exc:
                errors.append([exc.error.category, exc.error.message])
        return errors

    assert d.run(workflow) == [["ValueError", "the tool failed"], ["VariableError", "no variable order_id_1"]]
    assert db.orders() == []


def test_a_call_that_fails_after_its_function_returned_leaves_no_binding(db: Db) -> None:
    """PostgreSQL checks a call's deferred constraints after its function
    has returned: the call then ends with an error, its savepoint rolled
    back, and its binding is dropped too."""
    if db.backend != "postgresql":
        pytest.skip("deferred constraints: PostgreSQL")
    db.execute(
        f"CREATE TABLE {db.t('once')} (id INT, CONSTRAINT once_id UNIQUE (id) DEFERRABLE INITIALLY DEFERRED)"
    )
    d = db.dory()

    def twice(session: Session) -> Any:
        dory.bind("once_1", 1)
        session.execute(sa.text(f"INSERT INTO {db.t('once')} (id) VALUES (1), (1)"))
        return {"id": {"$ref": "once_1"}}

    def reads(session: Session) -> Any:
        return dory.bound("once_1")

    def workflow() -> list[Any]:
        errors = []
        for name, fn in (("twice", twice), ("reads", reads)):
            try:
                data(name, fn)
            except DataCallError as exc:
                errors.append([exc.error.category, exc.error.sqlstate])
        return errors

    first, second = d.run(workflow)
    assert first[1] == "23505"  # unique_violation, found at the call's end
    assert second == ["VariableError", None]


def test_a_call_reads_its_own_bindings_and_binds_an_id_once(db: Db) -> None:
    """A call sees what it bound itself, in bound and in variables; a value
    comes back as a copy, so changing it changes nothing bound; an ID bound
    once in the transaction cannot be bound again, in the same call or a
    later one."""
    d = db.dory()

    def first(session: Session) -> Any:
        items = [1]
        dory.bind("items_1", items)
        items.append(2)
        copy = dory.bound("items_1")
        copy.append(3)
        try:
            dory.bind("items_1", [9])
        except VariableError as exc:
            again = str(exc)
        return {"items": dory.bound("items_1"), "again": again, "ids": dory.variables()}

    def second(session: Session) -> Any:
        dory.bind("other_2", 0)
        assert dory.variables() == ["items_1", "other_2"]
        dory.bind("items_1", [9])

    def workflow() -> list[Any]:
        out = data("first", first)
        try:
            data("second", second)
        except DataCallError as exc:
            return [out, exc.error.category, exc.error.message]
        return [out]

    assert d.run(workflow) == [
        {"items": [1], "again": "variable items_1 is bound already", "ids": ["items_1"]},
        "VariableError",
        "variable items_1 is bound already",
    ]


def test_data_calls_are_numbered_the_same_in_every_execution(db: Db) -> None:
    """compute, db, compute, db, db: the Data calls are 1, 2 and 3 in Speculate,
    in each transaction that re-executes them, in V and in repair (the
    counter moves before V, so the request made from it changes)."""
    d = db.dory(**ALGORITHM_1)
    seen: list[tuple[str, int]] = []
    later = Calls(lambda: db.add("order", 1))

    def numbered(name: str) -> Callable[..., Any]:
        def sql(session: Session) -> Any:
            seen.append((name, dory.data_call_number()))
            return int(session.execute(sa.text(f"SELECT n FROM {db.t('counter')} WHERE name = 'order'")).scalar_one())

        return sql

    def workflow() -> str:
        reason("think", Calls())
        n = data("a", numbered("a"))
        reason("decide", later, n)
        data("b", numbered("b"))
        data("c", numbered("c"))
        return "done"

    assert d.run(workflow) == "done"
    assert set(seen) == {("a", 1), ("b", 2), ("c", 3)}
    assert len(seen) == 15  # speculate 1 + 2 + 3, V 1, repair 2 + 3, V again 3


@pytest.mark.parametrize("where", ["workflow", "compute", "no workflow"])
def test_variables_outside_a_data_call_are_refused(db: Db, where: str) -> None:
    """Outside a Data call there is no transaction to hold a variable: the
    call is refused, and the workflow fails even when it catches the error."""
    if where == "no workflow":
        with pytest.raises(DoryError) as outside:
            dory.data_call_number()
        assert outside.value.reason is Reason.UNSUPPORTED
        return
    d = db.dory()

    def binds() -> None:
        dory.bind("x_1", 1)

    def workflow() -> str:
        try:
            if where == "workflow":
                binds()
            else:
                reason("binds", binds)
        except (DoryError, Exception):
            pass
        return "done"

    with pytest.raises(DoryError) as refused:
        d.run(workflow)
    assert refused.value.reason is Reason.UNSUPPORTED
    assert "bind outside a Data call" in str(refused.value)


# --- a Data call that only V makes -------------------------------------------------


def test_the_output_with_vs_variables(db: Db) -> None:
    """The workflow's text names a variable, "Order {{order_id_1}} is placed.".
    V's ID is known in V alone, so the function puts it in there: it makes a
    last Data call that reads every bound value when current() says V. That
    is what commits and what the caller gets; no request has seen it."""
    seen: list[dict[str, Any]] = []

    def values(session: Session) -> dict[str, Any]:
        seen.append({name_of: dory.bound(name_of) for name_of in dory.variables()})
        return seen[-1]

    def workflow() -> str:
        a = data("allocate", allocate(db, []))
        order_id = reason("model", Calls(lambda: db.add("order", 16)), a["order_id"])
        data("insert", insert(db, []), order_id)
        reason("reply", Calls(lambda: db.add("order", 16)))
        text = "Order {{order_id_1}} is placed."
        now = dory.current()
        if now is not None and now.in_v:
            for name_of, value in data("values", values).items():
                text = text.replace("{{" + name_of + "}}", str(value))
        return text

    assert db.dory().run(workflow) == "Order 73 is placed."
    assert seen == [{"order_id_1": 73}] and db.orders() == [73]
