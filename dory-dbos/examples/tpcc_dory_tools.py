"""TPC-C database steps and tool metadata for ``tpcc_dory_agent.py``.

The TPC-C schema and rows are owned by the benchmark/loader.  This module
does not create or seed application tables.  Each database operation uses the
single Dory SQLAlchemy datasource, so prepare can roll it back and validate can
replay every operation in one SERIALIZABLE transaction.
"""

from __future__ import annotations

import os
from decimal import Decimal
from typing import Any

from dbos import SQLAlchemyDatasource
from psycopg.rows import dict_row
from sqlalchemy import text

from primitives.order import new_order


TPCC_DATABASE_URL = os.environ.get(
    "TPCC_DATABASE_URL",
    "postgresql+psycopg://junhaohu@localhost:5432/tpcc",
)
TPCC_SCHEMA = os.environ.get("TPCC_SCHEMA", "public")

if not TPCC_SCHEMA.replace("_", "").isalnum():
    raise ValueError("TPCC_SCHEMA must be a simple SQL identifier")

ds = SQLAlchemyDatasource.create(TPCC_DATABASE_URL)


def _table(name: str) -> str:
    # TPCC_SCHEMA is validated above. Bind parameters cannot represent names.
    return f'"{TPCC_SCHEMA}"."{name}"'


def _row_dict(row: Any) -> dict[str, Any]:
    return dict(row._mapping)


@ds.transaction()
def read_latest_pending_order(
    warehouse_id: int,
    district_id: int,
    customer_id: int,
) -> dict[str, Any]:
    rows = ds.sql_session().execute(
        text(
            f"""
            SELECT
                o.o_w_id AS warehouse_id,
                o.o_d_id AS district_id,
                o.o_id AS order_id,
                o.o_c_id AS customer_id
            FROM {_table('orders')} AS o
            JOIN {_table('new_order')} AS no
              ON no.no_w_id = o.o_w_id
             AND no.no_d_id = o.o_d_id
             AND no.no_o_id = o.o_id
            WHERE o.o_w_id = :warehouse_id
              AND o.o_d_id = :district_id
              AND o.o_c_id = :customer_id
            ORDER BY o.o_id DESC
            LIMIT 1
            """
        ),
        {
            "warehouse_id": warehouse_id,
            "district_id": district_id,
            "customer_id": customer_id,
        },
    ).all()
    return {"order": _row_dict(rows[0]) if rows else None}


@ds.transaction()
def read_order_lines(
    warehouse_id: int,
    district_id: int,
    order_id: int,
) -> dict[str, Any]:
    rows = ds.sql_session().execute(
        text(
            f"""
            SELECT
                ol.ol_number AS line_number,
                ol.ol_i_id AS item_id,
                i.i_name AS item_name,
                ol.ol_quantity AS quantity,
                ol.ol_supply_w_id AS supply_warehouse_id,
                ol.ol_amount AS historical_line_amount,
                i.i_price AS current_unit_price
            FROM {_table('order_line')} AS ol
            JOIN {_table('item')} AS i ON i.i_id = ol.ol_i_id
            WHERE ol.ol_w_id = :warehouse_id
              AND ol.ol_d_id = :district_id
              AND ol.ol_o_id = :order_id
            ORDER BY ol.ol_number
            """
        ),
        {
            "warehouse_id": warehouse_id,
            "district_id": district_id,
            "order_id": order_id,
        },
    ).all()
    lines = [_row_dict(row) for row in rows]
    total = sum(
        (Decimal(str(row["historical_line_amount"])) for row in lines),
        Decimal("0"),
    )
    for row in lines:
        row["historical_line_amount"] = str(row["historical_line_amount"])
        row["current_unit_price"] = str(row["current_unit_price"])
    return {"order_id": order_id, "lines": lines, "original_budget": str(total)}


@ds.transaction()
def read_item_details(item_id: int) -> dict[str, Any]:
    row = ds.sql_session().execute(
        text(
            f"""
            SELECT i_id AS item_id, i_name AS item_name, i_price AS unit_price
            FROM {_table('item')}
            WHERE i_id = :item_id
            """
        ),
        {"item_id": item_id},
    ).one_or_none()
    if row is None:
        return {"item": None}
    item = _row_dict(row)
    item["unit_price"] = str(item["unit_price"])
    return {"item": item}


@ds.transaction()
def read_alternative_warehouses(
    item_id: int,
    excluded_warehouse_id: int,
) -> dict[str, Any]:
    rows = ds.sql_session().execute(
        text(
            f"""
            SELECT
                s.s_w_id AS warehouse_id,
                s.s_i_id AS item_id,
                s.s_quantity AS stock_quantity
            FROM {_table('stock')} AS s
            WHERE s.s_i_id = :item_id
              AND s.s_w_id <> :excluded_warehouse_id
            ORDER BY s.s_quantity DESC, s.s_w_id
            """
        ),
        {
            "item_id": item_id,
            "excluded_warehouse_id": excluded_warehouse_id,
        },
    ).all()
    return {"warehouses": [_row_dict(row) for row in rows]}


class _PsycopgCursorCompat:
    """Adapt the existing qmark/dictionary cursor primitive to psycopg 3."""

    def __init__(self, raw_cursor: Any):
        self._cursor = raw_cursor

    def execute(self, query: str, params: Any = None) -> "_PsycopgCursorCompat":
        query = query.replace("?", "%s")
        self._cursor.execute(query, params or ())
        return self

    def executemany(self, query: str, params: Any) -> "_PsycopgCursorCompat":
        self._cursor.executemany(query.replace("?", "%s"), params)
        return self

    def fetchone(self) -> Any:
        return self._cursor.fetchone()

    def fetchall(self) -> list[Any]:
        return self._cursor.fetchall()

    @property
    def rowcount(self) -> int:
        return self._cursor.rowcount

    @property
    def lastrowid(self) -> Any:
        return self._cursor.lastrowid

    def close(self) -> None:
        self._cursor.close()

    def __enter__(self) -> "_PsycopgCursorCompat":
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._cursor, name)


class _PsycopgConnectionCompat:
    """Expose the cursor API expected by the existing ``new_order`` primitive.

    commit/rollback are deliberately unavailable: Dory owns the surrounding
    transaction and its savepoint.
    """

    def __init__(self, raw_connection: Any):
        self._connection = raw_connection

    def cursor(self, dictionary: bool = False) -> _PsycopgCursorCompat:
        row_factory = dict_row if dictionary else None
        return _PsycopgCursorCompat(self._connection.cursor(row_factory=row_factory))

    def commit(self) -> None:
        raise RuntimeError("new_order must not commit inside a Dory database step")

    def rollback(self) -> None:
        raise RuntimeError("new_order must not roll back inside a Dory database step")

    def close(self) -> None:
        raise RuntimeError("new_order must not close Dory's database connection")


@ds.transaction()
def write_new_order(
    warehouse_id: int,
    district_id: int,
    customer_id: int,
    items: list[dict[str, int]],
) -> dict[str, Any]:
    """Run the existing TPC-C primitive inside Dory's transaction.

    The primitive must leave transaction ownership to its caller. The old
    wrapper already committed after ``new_order`` returned, which indicates
    that the primitive itself follows that rule.
    """
    if not 5 <= len(items) <= 15:
        print("TPC-C requires 5 to 15 order lines")
        return {"status": "REJECTED", "reason": "TPC-C requires 5 to 15 order lines."}
    if any(not 1 <= int(item["quantity"]) <= 10 for item in items):
        print("Each quantity must be between 1 and 10")
        return {"status": "REJECTED", "reason": "Each quantity must be between 1 and 10."}
    if any(int(item["supply_warehouse_id"]) == warehouse_id for item in items):
        print("Use alternative supply warehouses")
        return {"status": "REJECTED", "reason": "Use alternative supply warehouses."}

    sqlalchemy_connection = ds.sql_session().connection()
    raw = sqlalchemy_connection.connection.driver_connection
    result = new_order(
        _PsycopgConnectionCompat(raw),
        warehouse_id=warehouse_id,
        district_id=district_id,
        customer_id=customer_id,
        items=[
            (
                int(item["item_id"]),
                int(item["supply_warehouse_id"]),
                int(item["quantity"]),
            )
            for item in items
        ],
    )
    return {"status": "STAGED", "result": str(result)}


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_latest_pending_order",
            "description": "Find the customer's latest pending order.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_order_lines",
            "description": "Get order lines, quantities, prices, and order total.",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "integer"}},
                "required": ["order_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_item_details",
            "description": "Get the current price and name of an item.",
            "parameters": {
                "type": "object",
                "properties": {"item_id": {"type": "integer"}},
                "required": ["item_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_alternative_warehouses",
            "description": "Find other warehouses that hold an item.",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_id": {"type": "integer"},
                    "excluded_warehouse_id": {"type": "integer"},
                },
                "required": ["item_id", "excluded_warehouse_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "place_new_order",
            "description": "Stage a standard TPC-C NewOrder operation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "minItems": 5,
                        "maxItems": 15,
                        "items": {
                            "type": "object",
                            "properties": {
                                "item_id": {"type": "integer"},
                                "supply_warehouse_id": {"type": "integer"},
                                "quantity": {"type": "integer", "minimum": 1, "maximum": 10},
                            },
                            "required": ["item_id", "supply_warehouse_id", "quantity"],
                            "additionalProperties": False,
                        },
                    }
                },
                "required": ["items"],
                "additionalProperties": False,
            },
        },
    },
]


def execute_tool(
    name: str,
    arguments: dict[str, Any],
    *,
    warehouse_id: int,
    district_id: int,
    customer_id: int,
    order_created: bool,
) -> dict[str, Any]:
    if name == "get_latest_pending_order":
        return read_latest_pending_order(warehouse_id, district_id, customer_id)
    if name == "get_order_lines":
        return read_order_lines(warehouse_id, district_id, int(arguments["order_id"]))
    if name == "get_item_details":
        return read_item_details(int(arguments["item_id"]))
    if name == "find_alternative_warehouses":
        return read_alternative_warehouses(
            int(arguments["item_id"]), int(arguments["excluded_warehouse_id"])
        )
    if name == "place_new_order":
        if order_created:
            return {"status": "REJECTED", "reason": "An order has already been created."}
        return write_new_order(warehouse_id, district_id, customer_id, arguments["items"])
    raise ValueError(f"unknown tool: {name}")
