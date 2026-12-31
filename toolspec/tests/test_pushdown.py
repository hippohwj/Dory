"""Procedure pushdown through Dory (dory-core, PostgreSQL).

An order needs the next order ID, which every order takes from one
counter row. Another allocation commits between speculate and V.

- Uncombined: a Data call returns the ID, a model call reads it, and a Data
  call inserts the order with it. The allocation in V returns
  the next ID: a deviation, and repair calls the model again.
- Combined: one procedure tool allocates the ID and inserts the order, and
  returns the item and a status but no ID. V runs it again on current
  data, allocates the next ID, and gets the same result: no deviation,
  and the model is called once. The committed order has the ID allocated
  in V, not speculate's: the procedure computed its local values again.

The hooks see it too: the allocation's raw result changed between speculate
and V, the procedure's returned result did not.
"""

from __future__ import annotations

import logging
import uuid
from collections import Counter
from collections.abc import Iterator
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from conftest import Business
from dory import Dory, Once
from toolspec import ToolCall, ToolSpec, add_listener


class Events(logging.Handler):
    """Dory's DEBUG events of the test's workflows."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())

    def of(self, workflow_id: str) -> list[str]:
        return [x for x in self.lines if x.startswith(f"Dory {workflow_id} ")]


@pytest.fixture
def events() -> Iterator[Events]:
    logger = logging.getLogger("dory")
    handler, level = Events(), logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    try:
        yield handler
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)


def order_tools(business: Business) -> dict[str, ToolSpec]:
    """The counter and orders tables, and the three tools on them."""

    counters, orders = f"{business.prefix}counters", f"{business.prefix}orders"
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {counters} (name text PRIMARY KEY, next_id int NOT NULL)")
        conn.exec_driver_sql(f"INSERT INTO {counters} VALUES ('orders', 100)")
        conn.exec_driver_sql(f"CREATE TABLE {orders} (id int PRIMARY KEY, item text NOT NULL)")

    def allocate_fn(session: Any) -> int:
        return int(session.execute(sa.text(
            f"UPDATE {counters} SET next_id = next_id + 1 WHERE name = 'orders' RETURNING next_id - 1"
        )).scalar_one())

    def insert_fn(session: Any, order_id: int, item: str) -> None:
        session.execute(sa.text(f"INSERT INTO {orders} VALUES (:id, :item)"), {"id": order_id, "item": item})

    allocate = ToolSpec("allocate_order_id", "Take the next order ID.", {"type": "object"}, allocate_fn,
                        output_schema={"type": "integer"})
    insert = ToolSpec("insert_order", "Insert an order with its ID.",
                      {"type": "object", "properties": {"order_id": {"type": "integer"}, "item": {"type": "string"}}},
                      insert_fn)

    def place_fn(session: Any, item: str) -> dict[str, str]:
        order_id = allocate(session)
        insert(session, order_id=order_id, item=item)
        return {"item": item, "status": "placed"}

    place = ToolSpec("place_order", "Allocate an order ID and insert the order; the ID is not returned.",
                     {"type": "object", "properties": {"item": {"type": "string"}}}, place_fn,
                     output_schema={"type": "object", "properties": {"item": {"type": "string"},
                                                                     "status": {"type": "string"}}})
    return {"allocate": allocate, "insert": insert, "place": place}


def other_allocation(business: Business) -> None:
    """Someone else's order, committed: the counter moves on."""

    with business.engine.begin() as conn:
        taken = conn.exec_driver_sql(
            f"UPDATE {business.prefix}counters SET next_id = next_id + 1 WHERE name = 'orders' RETURNING next_id - 1"
        ).scalar_one()
        conn.exec_driver_sql(f"INSERT INTO {business.prefix}orders VALUES ({taken}, 'coffee')")


def committed_orders(business: Business) -> dict[int, str]:
    with business.engine.connect() as conn:
        return dict(conn.exec_driver_sql(f"SELECT id, item FROM {business.prefix}orders").all())


def run(dory: Dory, workflow: Any) -> tuple[str, Any]:
    wid = f"pushdown-{uuid.uuid4().hex[:8]}"
    return wid, Once(dory, "toolspec-test").run(wid, "tea", workflow)


def test_uncombined_the_model_reads_the_id_and_runs_again(business: Business, dory: Dory, events: Events) -> None:
    tools = order_tools(business)
    calls: Counter[str] = Counter()

    def allocate_order_id() -> int:
        with Session(business.engine) as session, session.begin():
            return tools["allocate"](session)

    def insert_order(order_id: int, item: str) -> None:
        with Session(business.engine) as session, session.begin():
            tools["insert"](session, order_id=order_id, item=item)

    def confirm(order_id: int) -> str:
        calls["confirm"] += 1
        if calls["confirm"] == 1:
            other_allocation(business)
        return f"order {order_id} confirmed"

    def order_tea(item: str) -> str:
        order_id = dory.data_call({}, allocate_order_id)
        note = dory.reason_call({"order_id": order_id}, lambda: confirm(order_id), name="confirm")
        dory.data_call({"order_id": order_id, "item": item}, lambda: insert_order(order_id, item), name="insert_order")
        return note

    wid, note = run(dory, order_tea)
    assert note == "order 101 confirmed"
    assert calls["confirm"] == 2  # the model read the ID, which changed
    story = events.of(wid)
    # Found before the insert ran outside V (early validation).
    assert any("SPECULATE early miss 0:" in e and "allocate_order_id" in e for e in story), story
    assert sum("VALIDATE begin V" in e for e in story) == 1
    assert committed_orders(business) == {100: "coffee", 101: "tea"}


def test_combined_the_procedure_keeps_the_id_and_v_matches(business: Business, dory: Dory, events: Events) -> None:
    tools = order_tools(business)
    calls: Counter[str] = Counter()
    seen: list[ToolCall] = []

    def place_order(item: str) -> dict[str, str]:
        with Session(business.engine) as session, session.begin():
            return tools["place"](session, item=item)

    def confirm(placed: dict[str, str]) -> str:
        calls["confirm"] += 1
        if calls["confirm"] == 1:
            other_allocation(business)
        return f"{placed['item']} {placed['status']}"

    def order_tea(item: str) -> str:
        placed = dory.data_call({"item": item}, lambda: place_order(item), name="place_order")
        return dory.reason_call(placed, lambda: confirm(placed), name="confirm")

    remove = add_listener(seen.append)
    try:
        wid, note = run(dory, order_tea)
    finally:
        remove()
    assert note == "tea placed"
    assert calls["confirm"] == 1  # no deviation: the model ran once
    story = events.of(wid)
    assert sum("VALIDATE begin V" in e for e in story) == 1
    assert not any("VALIDATE changed" in e for e in story), story
    # V allocated the order's ID again: 101, after the other order's 100.
    assert committed_orders(business) == {100: "coffee", 101: "tea"}
    # Speculate's run and V's: the allocation changed, the procedure's result did not.
    allocations = [c for c in seen if c.name == "allocate_order_id"]
    placed = [c for c in seen if c.name == "place_order"]
    assert len(allocations) == len(placed) == 2
    assert allocations[0].returned_digest != allocations[1].returned_digest
    assert placed[0].returned_digest == placed[1].returned_digest
