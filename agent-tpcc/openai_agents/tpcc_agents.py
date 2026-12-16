"""
agent-tpcc's TPC-C supply chain agent as a program of the OpenAI Agents SDK,
run three ways, so that the colleague's results on DBOS (the scripts one
directory up) can be made again with dory-openai-agents; and a fourth,
dory-c2, with views and handles.

The program is the SDK's: an agent with six @function_tool tools, each
marked @db_step and running its SQL in a transaction of a sessionmaker's,
and a run of the agent per request. The methods differ only in how that
program runs:

    postgres  the whole run in one SERIALIZABLE transaction, the tools' SQL
              in it; a failed attempt is run again from the start, up to
              3 times, 1, 2 and 4 s later, each attempt cut at 180 s
              (his dbos_agent_multi_baseline_thread_history.py and
              postgre_open_loop.py)
    nocc      the SDK's own Runner: each tool call a transaction of its own
              at the database's default isolation, committed; failed
              requests retried as postgres's (his
              dbos_agent_multi_nocc_thread_history.py, nocc_open_loop.py)
    dory      dory-openai-agents' DoryRunner in place of the SDK's Runner:
              each run one Dory workflow, each model call a compute step,
              each tool call a db step, with the Dory settings of his
              mini_dory_agent1_history.py (closed loop) or dory_open_loop.py
              (open loop)
    dory-c2   dory with the tools' results declared (build_observed: views
              and handles, toolspec through dory_openai_agents.observed)
              and a mock of its own (mock_llm_observed.py: his mock's
              decisions; it reads only what it observes, passes the latest
              order's ID and the new order's as handles, and names the new
              order in its reply as {{order_id_<step>}}, which Dory fills
              in before the commit)

Taken from his code unchanged: the instructions and the request (those of
his PostgreSQL baseline, which dory_open_loop.py has too), the tools' names
and SQL (mini_dory_tools.py), the customers drawn (the same seeds and Zipf
weights, closed loop and open loop), the model (his mock_llm.py with
MOCK_LLM=1, else the model OPENAI_MODEL at OPENAI_BASE_URL with the key
OPENROUTER_API_KEY), and the summary's fields. What differs: every tool
returns its whole result (his tools gave the model stock levels in place of
the quantities and the NewOrder's result without its order ID and the stock
left; here what the model reads is reduced only by dory-c2's views and
handles, and the two tools' descriptions say what they return), one program
and one prompt for all three methods (his three scripts each had a prompt
and tool results of their own), SQLAlchemy with psycopg in place of pyodbc
for the baselines, and the counts the summary adds (model calls, tool
calls, runs of the run loop, and Dory's validates, conflicts, deviations
and repairs).

A tool's error ends the run (failure_error_function=None), so that a
conflict fails the attempt in the baselines, as his NewOrder did; under
Dory a conflict goes to Dory and never reaches the tool. Tool calls run one
at a time, in the model's order, as his runners ran them.

From agent-tpcc/ (the TPC-C database of go-tpc, 20 warehouses; his
eligible_customers.json lists the customers that may be drawn):

    PYTHONPATH=../dory-openai-agents:../dory-core:../toolspec MOCK_LLM=1 \\
        python openai_agents/tpcc_agents.py --method dory --k 3 --concurrency 20 \\
        --skewness 1.2 --out summary.json --records records.jsonl

TPCC_DATABASE_URL names the database (default: database tpcc, reached as
psql reaches it). --arrival-rate R --duration S runs open loop, as his
*_open_loop.py do.
"""

from __future__ import annotations

import argparse
import asyncio
import contextvars
import dataclasses
import importlib.util
import json
import logging
import math
import os
import re
import threading
import time
import uuid
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np
from agents import (
    Agent,
    Model,
    OpenAIChatCompletionsModel,
    RunConfig,
    RunContextWrapper,
    RunHooks,
    Runner,
    function_tool,
    set_tracing_disabled,
)
from agents.function_schema import function_schema
from agents.run_config import ToolExecutionConfig
from agents.tool import FunctionTool
import toolspec
from dory_openai_agents import DoryRunner, db_step, inspect, observed
from openai import AsyncOpenAI
from pydantic import BaseModel, Field
from sqlalchemy import Engine, bindparam, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

AGENT_TPCC = Path(__file__).resolve().parent.parent

# As his scripts: the SDK's traces would go to OpenAI.
set_tracing_disabled(True)

TPCC_DATABASE_URL = os.environ.get("TPCC_DATABASE_URL", "postgresql+psycopg:///tpcc")
POOL_SIZE = int(os.environ.get("TPCC_POOL_SIZE", "128"))  # his NOCC_POOL's size
# Dory's setting early_validation for dory and dory-c2 (off, observe or
# repair), in place of the loop's own: off in the closed loop, repair in the
# open loop, as in his two scripts.
EARLY_VALIDATION = os.environ.get("TPCC_EARLY_VALIDATION") or None

METHODS = ("postgres", "nocc", "dory", "dory-c2")

# His settings (dbos_agent_multi_*_thread_history.py, mini_dory_agent1_history.py).
WAREHOUSE_IDS = tuple(range(1, 21))
DISTRICT_IDS = tuple(range(1, 11))
MAX_TURNS = 20
AGENT_TIMEOUT = 180.0  # an attempt of the baselines
MAX_RETRIES = 3  # M: the baselines' retries after the first attempt
BASE_BACKOFF_SECONDS = 1.0
MAX_BACKOFF_SECONDS = 8.0

# Dory's settings in his two scripts: the closed loop's
# (mini_dory_agent1_history.py) and the open loop's (dory_open_loop.py).
DORY_CLOSED_LOOP = {
    "tenant_id": "tpcc",
    "max_attempts": 3,
    "max_step_executions": 256,
    "deadline_seconds": 900.0,
    "compute_retry": {"max_attempts": 3, "interval_seconds": 1.0},
}
DORY_OPEN_LOOP = {
    "tenant_id": "tpcc",
    "max_attempts": 3,
    "max_validations": 8,
    "max_step_executions": 256,
    "deadline_seconds": 200.0,
    "progress_stall_seconds": 30.0,
    "conflict_backoff_seconds": 0.05,
    "compute_retry": {"max_attempts": 3, "interval_seconds": 1.0},
    "engine_kwargs": {"pool_size": 128, "max_overflow": 0, "pool_timeout": 30, "pool_pre_ping": True},
    "early_validation": "repair",
}

INSTRUCTIONS = """
You are an internal supply chain operations agent
operating on a TPC-C database.

Your task is to investigate a customer's previous orders,
evaluate inventory availability, and CREATE a follow-up order.

Mandatory requirements:

1. You MUST attempt to create a new order using
   the place_new_order tool.

2. Do not stop after investigating inventory or
   generating an order proposal.

3. Inspect the customer's latest order and its order lines.

4. Retrieve item and inventory information, and select
   appropriate supply warehouses.

5. Every new order must contain 5-15 order lines,
   with quantities between 1 and 10 per line.

6. Prefer warehouses with healthier stock levels,
   but do not reject an order merely because stock is low.
   Follow standard TPC-C stock semantics.

7. Do not modify or cancel existing orders.

8. Creating a new order is mandatory.

The benchmark assigns only customers whose latest order
contains at least five distinct, valid items.

Use items from the customer's actual purchase history.
Do not invent item IDs or substitute arbitrary fallback items.
Select 5-15 distinct items from the latest order and investigate
their current inventory before placing a new order.

9. Do not finish the task after constructing a plan.
   Call place_new_order to execute the plan.

"""

REQUEST = """
You are an internal supply chain operations agent
for a wholesale distribution company.

Create a new follow-up order for Customer {customer_id}
(Warehouse {warehouse_id}, District {district_id}).

You MUST successfully place a new order.

First, inspect the customer's latest order and its order lines,
then investigate relevant inventory.

This customer was selected because their latest order contains
at least five distinct items with valid stock records.
Select 5-15 distinct items from their purchase history.
Use the actual historical item IDs; do not invent items or
use any preselected fallback items.

Each order line must have a quantity between 1 and 10.
Choose appropriate supplying warehouses after checking stock.
Low stock alone is not a reason to skip ordering;
follow standard TPC-C NewOrder stock semantics.

Do not finish by merely proposing an order.
You MUST call place_new_order and only report success
after the order has been created.
"""


@dataclass
class Request:
    """One request: the run's context. place_new_order marks it, with the
    ID of the tool call that placed the order."""

    warehouse_id: int
    district_id: int
    customer_id: int
    order_created: bool = False
    order_call: Optional[str] = None
    new_order: Optional[dict[str, Any]] = None

    def input(self) -> str:
        return REQUEST.format(
            customer_id=self.customer_id, warehouse_id=self.warehouse_id, district_id=self.district_id
        )


class OrderItem(BaseModel):
    item_id: int
    supply_warehouse_id: int
    quantity: int = Field(ge=1, le=10)


def dump(value: Any) -> str:
    """A tool's result as the model gets it: JSON, keys sorted, as his runners sent it."""

    return json.dumps(value, sort_keys=True, default=str)


# ============================================================
# The tools' SQL (mini_dory_tools.py), on a session
# ============================================================

def latest_pending_order(session: Session, req: Request) -> dict[str, Any]:
    row = session.execute(
        text(
            """
            SELECT o.o_w_id AS warehouse_id, o.o_d_id AS district_id,
                   o.o_id AS order_id, o.o_c_id AS customer_id
            FROM orders AS o
            JOIN new_order AS no
              ON no.no_w_id = o.o_w_id AND no.no_d_id = o.o_d_id AND no.no_o_id = o.o_id
            WHERE o.o_w_id = :w AND o.o_d_id = :d AND o.o_c_id = :c
            ORDER BY o.o_id DESC
            LIMIT 1
            """
        ),
        {"w": req.warehouse_id, "d": req.district_id, "c": req.customer_id},
    ).mappings().one_or_none()
    return {"order": dict(row) if row is not None else None}


def latest_order(session: Session, req: Request) -> dict[str, Any]:
    row = session.execute(
        text(
            """
            SELECT o.o_w_id AS warehouse_id, o.o_d_id AS district_id,
                   o.o_id AS order_id, o.o_c_id AS customer_id,
                   o.o_entry_d AS entry_date, o.o_carrier_id AS carrier_id,
                   CASE WHEN no.no_o_id IS NOT NULL THEN TRUE ELSE FALSE END AS is_pending
            FROM orders AS o
            LEFT JOIN new_order AS no
              ON no.no_w_id = o.o_w_id AND no.no_d_id = o.o_d_id AND no.no_o_id = o.o_id
            WHERE o.o_w_id = :w AND o.o_d_id = :d AND o.o_c_id = :c
            ORDER BY o.o_id DESC
            LIMIT 1
            """
        ),
        {"w": req.warehouse_id, "d": req.district_id, "c": req.customer_id},
    ).mappings().one_or_none()
    if row is None:
        return {"order": None}
    order = dict(row)
    if order["entry_date"] is not None:
        order["entry_date"] = str(order["entry_date"])
    return {"order": order}


def order_lines(session: Session, req: Request, order_id: int) -> dict[str, Any]:
    rows = session.execute(
        text(
            """
            SELECT ol.ol_number AS line_number, ol.ol_i_id AS item_id, i.i_name AS item_name,
                   ol.ol_quantity AS quantity, ol.ol_supply_w_id AS supply_warehouse_id,
                   ol.ol_amount AS historical_line_amount, i.i_price AS current_unit_price
            FROM order_line AS ol
            JOIN item AS i ON i.i_id = ol.ol_i_id
            WHERE ol.ol_w_id = :w AND ol.ol_d_id = :d AND ol.ol_o_id = :o
            ORDER BY ol.ol_number
            """
        ),
        {"w": req.warehouse_id, "d": req.district_id, "o": order_id},
    ).mappings().all()
    lines = [dict(row) for row in rows]
    total = sum((Decimal(str(row["historical_line_amount"])) for row in lines), Decimal("0"))
    for row in lines:
        row["historical_line_amount"] = str(row["historical_line_amount"])
        row["current_unit_price"] = str(row["current_unit_price"])
    return {"order_id": order_id, "lines": lines, "original_budget": str(total)}


def item_details(session: Session, req: Request, item_id: int) -> dict[str, Any]:
    row = session.execute(
        text("SELECT i_id AS item_id, i_name AS item_name, i_price AS unit_price FROM item WHERE i_id = :i"),
        {"i": item_id},
    ).mappings().one_or_none()
    if row is None:
        return {"item": None}
    item = dict(row)
    item["unit_price"] = str(item["unit_price"])
    return {"item": item}


def alternative_stock(
    session: Session, req: Request, item_id: int, warehouse_ids: list[int]
) -> Any:
    """The item's stock rows in the warehouses asked for (not the home one), as they are."""

    if not 1 <= len(warehouse_ids) <= 2:
        return {"error": "Choose 1 or 2 warehouse IDs."}
    candidates = list(dict.fromkeys(w for w in warehouse_ids if w != req.warehouse_id))
    if not candidates:
        return []
    rows = session.execute(
        text(
            "SELECT s.s_w_id AS warehouse_id, s.s_i_id AS item_id, s.s_quantity AS stock_quantity"
            " FROM stock AS s WHERE s.s_i_id = :i AND s.s_w_id IN :ws"
        ).bindparams(bindparam("ws", expanding=True)),
        {"i": item_id, "ws": candidates},
    ).mappings().all()
    return sorted((dict(r) for r in rows), key=lambda r: r["warehouse_id"])


def alternative_warehouses(
    session: Session, req: Request, item_id: int, warehouse_ids: list[int]
) -> Any:
    """find_alternative_warehouses: the item's stock rows as they are
    (alternative_stock), under "warehouses", where his mock reads them."""

    rows = TOOLS["alternative_stock"](session, req, item_id, warehouse_ids)
    return rows if isinstance(rows, dict) else {"warehouses": rows}


def new_order(
    session: Session, req: Request, items: list[OrderItem], call_id: Optional[str] = None
) -> dict[str, Any]:
    """place_new_order: the NewOrder (place_order) and its whole result."""

    return TOOLS["place_order"](session, req, items, call_id)


def place_order(
    session: Session, req: Request, items: list[OrderItem], call_id: Optional[str] = None
) -> dict[str, Any]:
    """
    TPC-C's NewOrder, as one transaction (his new_order_step), with its
    whole result (the order's ID and the stock left too); the request
    keeps it. A refused order has a status, a reason and no order ID.

    A second order is refused, as his tool refuses it. His checks run
    outside the transaction; here the whole tool is the db step, which
    Dory runs again for the same call (in each later transaction outside V
    and in V), so the request remembers which call placed the order and
    refuses only another one.
    """

    def refused(reason: str) -> dict[str, Any]:
        return {"status": "REJECTED", "reason": reason, "order_id": None}

    if req.order_created and (call_id is None or call_id != req.order_call):
        return refused("An order has already been created.")
    if not 5 <= len(items) <= 15:
        return refused("TPC-C requires 5 to 15 order lines.")
    if any(not 1 <= item.quantity <= 10 for item in items):
        return refused("Each quantity must be between 1 and 10.")

    w, d, c = req.warehouse_id, req.district_id, req.customer_id
    warehouse = session.execute(text("SELECT w_tax FROM warehouse WHERE w_id = :w"), {"w": w}).one_or_none()
    if warehouse is None:
        raise ValueError(f"Warehouse {w} not found")
    customer = session.execute(
        text("SELECT c_discount, c_last, c_credit FROM customer WHERE c_w_id = :w AND c_d_id = :d AND c_id = :c"),
        {"w": w, "d": d, "c": c},
    ).mappings().one_or_none()
    if customer is None:
        raise ValueError(f"Customer {c} not found")
    district = session.execute(
        text("SELECT d_tax, d_next_o_id FROM district WHERE d_w_id = :w AND d_id = :d FOR UPDATE"),
        {"w": w, "d": d},
    ).mappings().one_or_none()
    if district is None:
        raise ValueError(f"District {d} not found")
    order_id = int(district["d_next_o_id"])
    session.execute(
        text("UPDATE district SET d_next_o_id = d_next_o_id + 1 WHERE d_w_id = :w AND d_id = :d"),
        {"w": w, "d": d},
    )
    all_local = all(item.supply_warehouse_id == w for item in items)
    session.execute(
        text(
            "INSERT INTO orders (o_id, o_d_id, o_w_id, o_c_id, o_entry_d, o_carrier_id, o_ol_cnt, o_all_local)"
            " VALUES (:o, :d, :w, :c, CURRENT_TIMESTAMP, NULL, :n, :local)"
        ),
        {"o": order_id, "d": d, "w": w, "c": c, "n": len(items), "local": int(all_local)},
    )
    session.execute(
        text("INSERT INTO new_order (no_o_id, no_d_id, no_w_id) VALUES (:o, :d, :w)"),
        {"o": order_id, "d": d, "w": w},
    )

    lines = []
    for number, item in enumerate(items, start=1):
        found = session.execute(
            text("SELECT i_price, i_name, i_data FROM item WHERE i_id = :i"), {"i": item.item_id}
        ).mappings().one_or_none()
        if found is None:
            raise ValueError(f"Invalid item ID: {item.item_id}")
        stock = session.execute(
            text(
                "SELECT s_quantity, s_data, s_dist_01, s_dist_02, s_dist_03, s_dist_04, s_dist_05,"
                " s_dist_06, s_dist_07, s_dist_08, s_dist_09, s_dist_10"
                " FROM stock WHERE s_w_id = :sw AND s_i_id = :i FOR UPDATE"
            ),
            {"sw": item.supply_warehouse_id, "i": item.item_id},
        ).mappings().one_or_none()
        if stock is None:
            raise ValueError(f"Stock not found: warehouse={item.supply_warehouse_id}, item={item.item_id}")
        price = Decimal(str(found["i_price"]))
        quantity = int(stock["s_quantity"])
        left = quantity - item.quantity if quantity >= item.quantity + 10 else quantity - item.quantity + 91
        session.execute(
            text(
                "UPDATE stock SET s_quantity = :left, s_ytd = s_ytd + :q, s_order_cnt = s_order_cnt + 1,"
                " s_remote_cnt = s_remote_cnt + :remote WHERE s_w_id = :sw AND s_i_id = :i"
            ),
            {
                "left": left, "q": item.quantity, "remote": int(item.supply_warehouse_id != w),
                "sw": item.supply_warehouse_id, "i": item.item_id,
            },
        )
        amount = price * item.quantity
        item_data, stock_data = found["i_data"] or "", stock["s_data"] or ""
        session.execute(
            text(
                "INSERT INTO order_line (ol_o_id, ol_d_id, ol_w_id, ol_number, ol_i_id, ol_supply_w_id,"
                " ol_delivery_d, ol_quantity, ol_amount, ol_dist_info)"
                " VALUES (:o, :d, :w, :n, :i, :sw, NULL, :q, :amount, :info)"
            ),
            {
                "o": order_id, "d": d, "w": w, "n": number, "i": item.item_id, "sw": item.supply_warehouse_id,
                "q": item.quantity, "amount": amount, "info": stock[f"s_dist_{d:02d}"],
            },
        )
        lines.append({
            "line_number": number,
            "item_id": item.item_id,
            "item_name": found["i_name"],
            "supply_warehouse_id": item.supply_warehouse_id,
            "quantity": item.quantity,
            "item_price": str(price),
            "amount": str(amount),
            "stock_quantity_after": left,
            "brand_generic": "B" if "ORIGINAL" in item_data and "ORIGINAL" in stock_data else "G",
        })

    subtotal = sum((Decimal(line["amount"]) for line in lines), Decimal("0"))
    total = (
        subtotal
        * (Decimal("1") - Decimal(str(customer["c_discount"])))
        * (Decimal("1") + Decimal(str(warehouse.w_tax)) + Decimal(str(district["d_tax"])))
    )
    result = {
        "order_id": order_id,
        "warehouse_id": w,
        "district_id": d,
        "customer_id": c,
        "customer_last_name": customer["c_last"],
        "customer_credit": customer["c_credit"],
        "all_local": all_local,
        "order_line_count": len(items),
        "subtotal": str(subtotal),
        "total": str(total),
        "order_lines": lines,
    }
    req.order_created = True
    req.order_call = call_id
    req.new_order = result
    return result | {"status": "PLACED"}


# Each tool's SQL, by the tool's name: what the tools run on their own
# session, and what postgres runs on the attempt's. Every tool returns its
# whole result: what the model reads is reduced only by dory-c2's views and
# handles. Then the two that dory-c2's tools run themselves: the same SQL,
# the stock rows as a list.
TOOLS: dict[str, Callable[..., Any]] = {
    "get_latest_pending_order": latest_pending_order,
    "get_order_lines": order_lines,
    "get_item_details": item_details,
    "find_alternative_warehouses": alternative_warehouses,
    "place_new_order": new_order,
    "get_latest_order": latest_order,
    "alternative_stock": alternative_stock,
    "place_order": place_order,
}


def build(model: Model, engine: Optional[Engine]) -> Agent[Request]:
    """
    The agent: his tools, in his order, each a transaction of its own on
    the business database. The run's context is the request.
    """

    Session = sessionmaker(engine)

    def run(name: str, ctx: RunContextWrapper[Request], **args: Any) -> str:
        with Session.begin() as session:
            return dump(TOOLS[name](session, ctx.context, **args))

    @function_tool(failure_error_function=None)
    @db_step
    def get_latest_pending_order(ctx: RunContextWrapper[Request]) -> str:
        """Find the customer's latest pending order."""
        return run("get_latest_pending_order", ctx)

    @function_tool(failure_error_function=None)
    @db_step
    def get_order_lines(ctx: RunContextWrapper[Request], order_id: int) -> str:
        """
        Get order lines, quantities, prices,
        and original order total.
        """
        return run("get_order_lines", ctx, order_id=order_id)

    @function_tool(failure_error_function=None)
    @db_step
    def get_item_details(ctx: RunContextWrapper[Request], item_id: int) -> str:
        """Get the current price and name of an item."""
        return run("get_item_details", ctx, item_id=item_id)

    @function_tool(failure_error_function=None)
    @db_step
    def find_alternative_warehouses(ctx: RunContextWrapper[Request], item_id: int, warehouse_ids: list[int]) -> str:
        """
        Check stock availability for an item in selected
        alternative warehouses. Returns each warehouse's
        stock quantity for the item. A stock level is high
        at 50 or more, medium at 20 to 49 and low under 20.

        Args:
            item_id: The item to investigate.
            warehouse_ids: Warehouse IDs selected by the agent.
                Choose at most 2 alternative warehouses.
                Do not include the customer's home warehouse.
        """
        return run("find_alternative_warehouses", ctx, item_id=item_id, warehouse_ids=warehouse_ids)

    @function_tool(failure_error_function=None)
    @db_step
    def place_new_order(ctx: RunContextWrapper[Request], items: list[OrderItem]) -> str:
        """Place a new order through the TPC-C NewOrder transaction."""
        return run("place_new_order", ctx, items=items, call_id=getattr(ctx, "tool_call_id", None))

    @function_tool(failure_error_function=None)
    @db_step
    def get_latest_order(ctx: RunContextWrapper[Request]) -> str:
        """
        Find the customer's latest order, whether pending
        or completed.
        """
        return run("get_latest_order", ctx)

    return Agent(
        name="TPC-C Supply Chain Agent",
        instructions=INSTRUCTIONS,
        model=model,
        tools=[
            get_latest_pending_order,
            get_order_lines,
            get_item_details,
            find_alternative_warehouses,
            place_new_order,
            get_latest_order,
        ],
    )


# ============================================================
# dory-c2: the same tools with their results declared (views and handles)
# ============================================================

def _object(**fields: Any) -> dict[str, Any]:
    return {"type": "object", "properties": fields}


def _nullable(schema: dict[str, Any]) -> dict[str, Any]:
    return {**schema, "type": [schema["type"], "null"]}


INT, TEXT, BOOL = {"type": "integer"}, {"type": "string"}, {"type": "boolean"}
# A value every concurrent NewOrder or Delivery may change: hidden from a call without observe.
VOLATILE_INT = {"type": "integer", "volatile": True}

ORDER = _object(
    warehouse_id=INT, district_id=INT, order_id=INT, customer_id=INT,
    entry_date=_nullable(TEXT), carrier_id=_nullable(INT), is_pending=BOOL,
)
LATEST_ORDER_RETURNS = _object(order=_nullable(ORDER))
PENDING_ORDER_RETURNS = _object(order=_nullable(_object(warehouse_id=INT, district_id=INT, order_id=INT, customer_id=INT)))
ORDER_LINES_RETURNS = {
    "type": "array",
    "key": "line_number",
    "items": _object(
        line_number=INT, item_id=INT, item_name=TEXT, quantity=INT, supply_warehouse_id=INT,
        historical_line_amount=TEXT, current_unit_price=TEXT,
    ),
}
ITEM_RETURNS = _object(item=_nullable(_object(item_id=INT, item_name=TEXT, unit_price=TEXT)))
STOCK_RETURNS = {
    "type": "array",
    "key": "warehouse_id",
    "items": _object(warehouse_id=INT, item_id=INT, stock_quantity=VOLATILE_INT),
}
NEW_ORDER_RETURNS = _object(
    status=TEXT, reason=TEXT, order_id=_nullable(VOLATILE_INT),
    warehouse_id=INT, district_id=INT, customer_id=INT, customer_last_name=TEXT, customer_credit=TEXT,
    all_local=BOOL, order_line_count=INT, subtotal=TEXT, total=TEXT,
    order_lines={"type": "array", "items": _object(
        line_number=INT, item_id=INT, item_name=TEXT, supply_warehouse_id=INT, quantity=INT,
        item_price=TEXT, amount=TEXT, stock_quantity_after=VOLATILE_INT, brand_generic=TEXT,
    )},
)


def build_observed(model: Model, engine: Optional[Engine]) -> Agent[Request]:
    """
    dory-c2's agent: the same six tools with the same SQL, each returning
    its whole result (the order lines and the stock rows as lists, the
    stock quantities and the new order's ID as they are) and declaring it
    with @observed, so the model reads what it asks for in observe and
    passes on as handles what it binds; inspect beside them; the
    instructions followed by toolspec's rules for the model.
    """

    Session = sessionmaker(engine)

    def run(name: str, ctx: RunContextWrapper[Request], **args: Any) -> Any:
        with Session.begin() as session:
            return TOOLS[name](session, ctx.context, **args)

    @function_tool(failure_error_function=None)
    @db_step
    @observed(returns=PENDING_ORDER_RETURNS, read_only=True)
    def get_latest_pending_order(ctx: RunContextWrapper[Request]) -> str:
        """Find the customer's latest pending order."""
        return dump(run("get_latest_pending_order", ctx))

    @function_tool(failure_error_function=None)
    @db_step
    @observed(returns=ORDER_LINES_RETURNS, read_only=True)
    def get_order_lines(ctx: RunContextWrapper[Request], order_id: int) -> str:
        """Get the order's lines: items, quantities and prices."""
        return dump(run("get_order_lines", ctx, order_id=order_id)["lines"])

    @function_tool(failure_error_function=None)
    @db_step
    @observed(returns=ITEM_RETURNS, read_only=True)
    def get_item_details(ctx: RunContextWrapper[Request], item_id: int) -> str:
        """Get the current price and name of an item."""
        return dump(run("get_item_details", ctx, item_id=item_id))

    @function_tool(failure_error_function=None)
    @db_step
    @observed(returns=STOCK_RETURNS, read_only=True)
    def find_alternative_warehouses(ctx: RunContextWrapper[Request], item_id: int, warehouse_ids: list[int]) -> str:
        """
        Check the stock of an item in selected alternative
        warehouses. A stock level is high at 50 or more, medium
        at 20 to 49 and low under 20.

        Args:
            item_id: The item to investigate.
            warehouse_ids: Warehouse IDs selected by the agent.
                Choose at most 2 alternative warehouses.
                Do not include the customer's home warehouse.
        """
        return dump(run("alternative_stock", ctx, item_id=item_id, warehouse_ids=warehouse_ids))

    @function_tool(failure_error_function=None)
    @db_step
    @observed(returns=NEW_ORDER_RETURNS)
    def place_new_order(ctx: RunContextWrapper[Request], items: list[OrderItem]) -> str:
        """Place a new order through the TPC-C NewOrder transaction."""
        return dump(run("place_order", ctx, items=items, call_id=getattr(ctx, "tool_call_id", None)))

    @function_tool(failure_error_function=None)
    @db_step
    @observed(returns=LATEST_ORDER_RETURNS, read_only=True)
    def get_latest_order(ctx: RunContextWrapper[Request]) -> str:
        """
        Find the customer's latest order, whether pending
        or completed.
        """
        return dump(run("get_latest_order", ctx))

    return Agent(
        name="TPC-C Supply Chain Agent",
        instructions=INSTRUCTIONS + "\n" + toolspec.OBSERVATION_RULES,
        model=model,
        tools=[
            get_latest_pending_order,
            get_order_lines,
            get_item_details,
            find_alternative_warehouses,
            place_new_order,
            get_latest_order,
            inspect,
        ],
    )


# ============================================================
# The model, and what a request counts
# ============================================================

# A request's counts (model calls, tool calls, runs of the run loop): one
# Counter per request, set before its run. The SDK and Dory copy the
# context into the tasks and threads they make; the Counter is shared.
COUNTS: contextvars.ContextVar[Optional[Counter[str]]] = contextvars.ContextVar("tpcc_counts", default=None)
# The open loop with --deadline: when the request must have ended (time.perf_counter()), counted from its arrival.
REQUEST_DEADLINE: contextvars.ContextVar[Optional[float]] = contextvars.ContextVar("tpcc_deadline", default=None)


def count(name: str) -> None:
    counter = COUNTS.get()
    if counter is not None:
        counter[name] += 1


def load_mock_llm(observing: bool = False) -> Any:
    """His mock_llm.py, from agent-tpcc/, as it is; or, for dory-c2's
    tools, mock_llm_observed.py beside this file (his decisions, with
    observe and bind)."""

    path = Path(__file__).resolve().parent / "mock_llm_observed.py" if observing else AGENT_TPCC / "mock_llm.py"
    spec = importlib.util.spec_from_file_location(f"agent_tpcc_{path.stem}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def model_name() -> str:
    """OPENAI_MODEL, which a real model needs; the mock answers to any name (his scripts: mock-tpcc)."""

    if os.environ.get("MOCK_LLM", "0") == "1":
        return os.environ.get("OPENAI_MODEL", "mock-tpcc")
    return os.environ["OPENAI_MODEL"]


def create_client(observing: bool = False) -> AsyncOpenAI:
    """His create_client: the mock with MOCK_LLM=1, else the configured endpoint, no retries."""

    if os.environ.get("MOCK_LLM", "0") == "1":
        return load_mock_llm(observing).create_mock_client()
    return AsyncOpenAI(
        api_key=os.environ["OPENROUTER_API_KEY"],
        base_url=os.environ["OPENAI_BASE_URL"],
        timeout=60.0,
        max_retries=0,
    )


class CountedModel(Model):
    """
    The agent's one model, whatever thread calls it: each call goes to the
    calling thread's own client (an AsyncOpenAI client belongs to the event
    loop it was first used on), and is counted. Inside Dory's model step,
    so a call that Dory reuses is not counted.
    """

    def __init__(self, name: str, observing: bool = False) -> None:
        self.model = name
        self.observing = observing  # the mock for dory-c2's tools
        self.local = threading.local()

    def _model(self) -> OpenAIChatCompletionsModel:
        model = getattr(self.local, "model", None)
        if model is None:
            model = OpenAIChatCompletionsModel(model=self.model, openai_client=create_client(self.observing))
            self.local.model = model
        return model

    async def get_response(self, *args: Any, **kwargs: Any) -> Any:
        count("model_calls")
        return await self._model().get_response(*args, **kwargs)

    def stream_response(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError("the benchmark does not stream")


class Hooks(RunHooks[Request]):
    """Counts each run of the run loop and each tool call, as his DebugHooks printed them."""

    async def on_agent_start(self, context: Any, agent: Any) -> None:
        count("loop_runs")

    async def on_tool_start(self, context: Any, agent: Any, tool: Any) -> None:
        count(f"tool:{tool.name}")


HOOKS = Hooks()
# Tool calls one at a time, in the model's order, as his runners made them.
RUN_CONFIG = RunConfig(tool_execution=ToolExecutionConfig(max_function_tool_concurrency=1))


def sqlstate(error: BaseException) -> Optional[str]:
    """The SQLSTATE behind an error, through its causes."""

    seen: set[int] = set()
    e: Optional[BaseException] = error
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        state = getattr(e, "sqlstate", None) or getattr(getattr(e, "orig", None), "sqlstate", None)
        if state:
            return str(state)
        e = e.__cause__ or e.__context__
    return None


def error_info(error: BaseException) -> dict[str, Any]:
    return {"error_type": type(error).__name__, "sqlstate": sqlstate(error), "error": str(error)[:500]}


# ============================================================
# The methods
# ============================================================

class NoOrder(RuntimeError):
    """A baseline's run ended without placing the order."""


class DeadlineExceeded(RuntimeError):
    """A baseline's request reached its deadline (--deadline) before an attempt placed the order."""


class Method:
    """How a request runs; execute gives its record."""

    name: str

    async def execute(self, req: Request, label: str) -> dict[str, Any]:
        raise NotImplementedError


class Retried(Method):
    """
    His run_workflow_with_retry: an attempt, and after a failure (any
    error, or no order) up to MAX_RETRIES more, each after min(1 * 2**n,
    8) s; each attempt cut at AGENT_TIMEOUT and run on a fresh request.
    With a deadline (REQUEST_DEADLINE) an attempt is also cut there and no
    attempt starts after it; the record then says timed_out.
    """

    async def attempt(self, req: Request) -> Any:
        raise NotImplementedError

    async def execute(self, req: Request, label: str) -> dict[str, Any]:
        history = []
        deadline = REQUEST_DEADLINE.get()
        for n in range(MAX_RETRIES + 1):
            fresh = dataclasses.replace(req)
            timeout = AGENT_TIMEOUT if deadline is None else min(AGENT_TIMEOUT, deadline - time.perf_counter())
            try:
                if timeout <= 0:
                    raise DeadlineExceeded("the request's deadline passed before this attempt")
                await asyncio.wait_for(self.attempt(fresh), timeout)
                if not fresh.order_created:
                    raise NoOrder("the run ended without placing the order")
                return {"status": "SUCCESS", "attempts": n + 1, "attempt_history": history,
                        "new_order": fresh.new_order}
            except Exception as e:
                history.append({"attempt": n, **error_info(e)})
                late = deadline is not None and time.perf_counter() >= deadline
                if n >= MAX_RETRIES or late:
                    return {"status": "FAILED", "attempts": n + 1, "attempt_history": history,
                            "timed_out": late, **error_info(e)}
                pause = min(BASE_BACKOFF_SECONDS * 2 ** n, MAX_BACKOFF_SECONDS)
                if deadline is not None:
                    pause = min(pause, max(0.0, deadline - time.perf_counter()))
                await asyncio.sleep(pause)
        raise AssertionError("unreachable")


class NoCC(Retried):
    """nocc: the program run by the SDK's Runner, each tool committing by itself."""

    name = "nocc"

    def __init__(self, agent: Agent[Request]) -> None:
        self.agent = agent

    async def attempt(self, req: Request) -> Any:
        return await Runner.run(
            self.agent, req.input(), context=req, hooks=HOOKS, run_config=RUN_CONFIG, max_turns=MAX_TURNS
        )


class Postgres(Retried):
    """
    postgres: the program's agent with each tool's SQL run in the attempt's
    SERIALIZABLE transaction, in place of a transaction of its own, and the
    whole run inside that transaction. A tool as the model knows it (its
    name, description and parameters), with the arguments converted as the
    SDK converts them for the tool's own function.
    """

    name = "postgres"

    def __init__(self, agent: Agent[Request], engine: Engine) -> None:
        self.engine = engine.execution_options(isolation_level="SERIALIZABLE")
        self.session: contextvars.ContextVar[Session] = contextvars.ContextVar("tpcc_attempt")
        self.agent = agent.clone(tools=[self.in_the_attempt(tool) for tool in agent.tools])

    def in_the_attempt(self, tool: Any) -> FunctionTool:
        schema = function_schema(tool.__wrapped__, strict_json_schema=bool(tool.strict_json_schema))
        body = TOOLS[tool.name]

        async def invoke(context: Any, arguments: str) -> str:
            parsed = schema.params_pydantic_model(**json.loads(arguments or "{}"))
            args, kwargs = schema.to_call_args(parsed)
            if tool.name == "place_new_order":
                kwargs["call_id"] = context.tool_call_id
            return dump(body(self.session.get(), context.context, *args, **kwargs))

        return dataclasses.replace(tool, on_invoke_tool=invoke)

    async def attempt(self, req: Request) -> Any:
        with Session(self.engine) as session, session.begin():
            token = self.session.set(session)
            try:
                return await Runner.run(
                    self.agent, req.input(), context=req, hooks=HOOKS, run_config=RUN_CONFIG, max_turns=MAX_TURNS
                )
            finally:
                self.session.reset(token)


class Dory(Method):
    """
    dory: the program run by a DoryRunner, the request a workflow; Dory
    retries, nothing else does. dory-c2: the same with build_observed's
    agent; its record adds the reply, whose {{...}} Dory filled in with
    the ID of the order that committed.
    """

    def __init__(self, agent: Agent[Request], runner: DoryRunner, name: str = "dory") -> None:
        self.agent, self.runner, self.name = agent, runner, name

    async def execute(self, req: Request, label: str) -> dict[str, Any]:
        workflow_id = f"tpcc-dory-{label}-{uuid.uuid4()}"
        try:
            result = await self.runner.run(
                self.agent, req.input(), context=req, hooks=HOOKS, max_turns=MAX_TURNS, workflow_id=workflow_id
            )
        except Exception as e:
            return {"status": "FAILED", "workflow_id": workflow_id,
                    "timed_out": "DEADLINE_EXCEEDED" in str(e), **error_info(e)}
        committed: Request = result.context_wrapper.context
        record = {
            "status": "SUCCESS" if committed.order_created else "NO_ORDER",
            "workflow_id": workflow_id,
            "new_order": committed.new_order,
        }
        if self.name != "dory":
            record["reply"] = result.final_output
        return record


class DoryEvents(logging.Handler):
    """Counts Dory's DEBUG events per workflow (as tau-bench's task7_dory_common.DoryEvents)."""

    PATTERNS = {
        "validates": r" VALIDATE begin V$",
        "commits": r" committed (SUCCESS|ERROR) ",
        "conflicts": r" VALIDATE (40001|40P01): validate again",
        "deviations": r" VALIDATE deviations? at steps? [\d, ]+: roll back V$",
        "repairs": r" REPAIR run the function",
        "attempts": r" a\d+ PREPARE run the function$",
        "model_runs": r" (PREPARE|REPAIR) execute \d+:model:\S*$",
        "model_reused": r" REPAIR reuse \d+:model:\S*:",
        "early_repairs": r" (PREPARE|REPAIR) early repair: deviation at step \d+$",
        "early_ends": r" (PREPARE|REPAIR) early end: ",
    }

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.counts: dict[str, Counter[str]] = {}
        self.patterns = {name: re.compile(p) for name, p in self.PATTERNS.items()}

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if not message.startswith("Dory "):
            return
        counts = self.counts.setdefault(message.split(" ", 2)[1], Counter())
        for name, pattern in self.patterns.items():
            if pattern.search(message):
                counts[name] += 1

    def of(self, workflow_id: str) -> dict[str, int]:
        with self.lock:
            counts = self.counts.get(workflow_id, Counter())
            return {name: counts[name] for name in self.PATTERNS}


def make_method(name: str, model: Model, open_loop: bool,
                deadline: Optional[float] = None) -> tuple[Method, Callable[[], None]]:
    """The method and what closes it; deadline (--deadline) becomes Dory's deadline_seconds."""

    engine = create_engine(TPCC_DATABASE_URL, pool_size=POOL_SIZE, max_overflow=0, pool_timeout=200)
    agent = build_observed(model, engine) if name == "dory-c2" else build(model, engine)
    if name == "nocc":
        return NoCC(agent), engine.dispose
    if name == "postgres":
        return Postgres(agent, engine), engine.dispose
    if name in ("dory", "dory-c2"):
        settings = dict(DORY_OPEN_LOOP if open_loop else DORY_CLOSED_LOOP)
        if EARLY_VALIDATION is not None:
            settings["early_validation"] = EARLY_VALIDATION
        if deadline is not None:
            settings["deadline_seconds"] = deadline
        runner = DoryRunner(engine, **settings)

        def close() -> None:
            runner.close()
            engine.dispose()

        return Dory(agent, runner, name), close
    raise ValueError(f"unknown method {name!r}")


async def run_request(method: Method, req: Request, label: str, events: Optional[DoryEvents]) -> dict[str, Any]:
    """One request with its counts and its latency, as a record."""

    counts: Counter[str] = Counter()
    COUNTS.set(counts)
    started = time.perf_counter()
    record = await method.execute(req, label)
    record.update({
        "method": method.name,
        "warehouse_id": req.warehouse_id,
        "district_id": req.district_id,
        "customer_id": req.customer_id,
        "latency_seconds": time.perf_counter() - started,
        "model_calls": counts["model_calls"],
        "loop_runs": counts["loop_runs"],
        "tool_calls": {k[5:]: v for k, v in counts.items() if k.startswith("tool:")},
    })
    if events is not None and "workflow_id" in record:
        record["dory"] = events.of(record["workflow_id"])
    return record


# ============================================================
# The customers (his load_eligible_customers and samplers)
# ============================================================

def load_eligible_customers(sort: bool) -> dict[tuple[int, int], np.ndarray]:
    """
    His cache, agent-tpcc/eligible_customers.json, in its order (the closed
    loop's samplers draw from it so) or sorted (the open loop's).
    """

    with (AGENT_TPCC / "eligible_customers.json").open(encoding="utf-8") as f:
        data = json.load(f)
    customers = {tuple(map(int, key.split(":"))): np.asarray(ids, dtype=np.int32) for key, ids in data.items()}
    missing = [(w, d) for w in WAREHOUSE_IDS for d in DISTRICT_IDS if len(customers.get((w, d), [])) == 0]
    if missing:
        raise RuntimeError(f"No eligible customers in {len(missing)} groups; examples: {missing[:10]}")
    return {key: np.sort(ids) if sort else ids for key, ids in customers.items()}  # type: ignore[misc]


class Customers:
    """The eligible customers and their Zipf weights (id ** -s within a group)."""

    def __init__(self, skewness: float, sort: bool) -> None:
        self.skewness = skewness
        self.ids = load_eligible_customers(sort)
        self.weights = {}
        for group, ids in self.ids.items():
            weights = ids.astype(float) ** (-skewness)
            self.weights[group] = weights / weights.sum()
        self.groups = [(w, d) for w in WAREHOUSE_IDS for d in DISTRICT_IDS]
        group_weights = np.arange(1, len(self.groups) + 1, dtype=float) ** (-skewness)
        self.group_weights = group_weights / group_weights.sum()

    def draw(self, rng: np.random.Generator) -> Request:
        w, d = self.groups[int(rng.choice(len(self.groups), p=self.group_weights))]
        c = int(rng.choice(self.ids[w, d], p=self.weights[w, d]))
        return Request(warehouse_id=w, district_id=d, customer_id=c)

    def thread_plan(self, thread_id: int, k: int) -> list[Request]:
        """His closed loop's thread: K requests from default_rng(42 + thread)."""

        rng = np.random.default_rng(42 + thread_id)
        return [self.draw(rng) for _ in range(k)]

    def arrival_plan(self, count: int, seed: int) -> list[Request]:
        """His open loop's make_arrival_plan."""

        rng = np.random.default_rng(seed)
        plan = []
        for index in rng.choice(len(self.groups), size=count, p=self.group_weights):
            w, d = self.groups[int(index)]
            c = int(rng.choice(self.ids[w, d], p=self.weights[w, d]))
            plan.append(Request(warehouse_id=w, district_id=d, customer_id=c))
        return plan


# ============================================================
# The loops and the summary
# ============================================================

def latency_stats(values: list[float]) -> Optional[dict[str, float]]:
    if not values:
        return None
    return {
        "mean": float(np.mean(values)),
        "p50": float(np.percentile(values, 50)),
        "p95": float(np.percentile(values, 95)),
        "p99": float(np.percentile(values, 99)),
        "max": float(np.max(values)),
    }


def closed_loop(method: Method, customers: Customers, concurrency: int, k: int,
                events: Optional[DoryEvents]) -> tuple[list[dict[str, Any]], float]:
    """His closed loop: CONCURRENCY threads, each with its event loop, each K requests one after another."""

    results: list[dict[str, Any]] = []
    lock = threading.Lock()

    def worker(thread_id: int) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        local = []
        try:
            for seq, req in enumerate(customers.thread_plan(thread_id, k)):
                record = loop.run_until_complete(run_request(method, req, f"t{thread_id}-{seq}", events))
                record.update({"thread_id": thread_id, "seq": seq})
                print(f"[{record['status']}] thread={thread_id} customer={req.customer_id} "
                      f"latency={record['latency_seconds']:.2f}s", flush=True)
                local.append(record)
        finally:
            with lock:
                results.extend(local)

    started = time.perf_counter()
    threads = [threading.Thread(target=worker, args=(i,), name=f"tpcc-worker-{i}") for i in range(concurrency)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results, time.perf_counter() - started


_TRANSACTIONS: list[tuple[float, float, str]] = []
_TRANSACTIONS_LOCK = threading.Lock()


def watch_transactions() -> None:
    """
    --transactions: time every transaction this process runs, from
    SQLAlchemy's begin to its commit or rollback (a savepoint is no
    transaction of its own), as tau-bench's task8_hybrid_ol does: a tool
    call's (nocc), an attempt's long one (postgres), Dory's own (outside V
    and V, and its bookkeeping in dory_meta).
    """

    from sqlalchemy import event

    def begun(conn: Any) -> None:
        conn.info["tpcc_begun"] = time.perf_counter()

    def ended(how: str) -> Callable[[Any], None]:
        def end(conn: Any) -> None:
            began = conn.info.pop("tpcc_begun", None)
            if began is not None:
                with _TRANSACTIONS_LOCK:
                    _TRANSACTIONS.append((began, time.perf_counter() - began, how))

        return end

    event.listen(Engine, "begin", begun)
    event.listen(Engine, "commit", ended("commit"))
    event.listen(Engine, "rollback", ended("rollback"))


def transactions_in(t0: float, duration: float, path: str) -> dict[str, Any]:
    """The watched transactions, written to path as CSV (began_s after t0, ms, how); the stats of those begun in the window."""

    with _TRANSACTIONS_LOCK:
        rows = sorted(_TRANSACTIONS)
    with open(path, "w", encoding="utf-8") as f:
        f.write("began_s,ms,how\n")
        for began, seconds, how in rows:
            f.write(f"{began - t0:.3f},{seconds * 1000:.3f},{how}\n")
    kept = [seconds * 1000 for began, seconds, _ in rows if 0 <= began - t0 <= duration]
    return {
        "count": len(kept),
        "commits": sum(1 for began, _, how in rows if 0 <= began - t0 <= duration and how == "commit"),
        "ms": latency_stats(kept),
    }


def open_loop(method: Method, customers: Customers, args: argparse.Namespace,
              events: Optional[DoryEvents]) -> tuple[list[dict[str, Any]], float, dict[str, Any]]:
    """His run_open_loop: arrivals at a fixed rate for a fixed window, then the drain."""

    rate, duration = args.arrival_rate, args.duration
    count_planned = math.floor(rate * duration)
    plan = customers.arrival_plan(count_planned, args.seed)
    local = threading.local()

    def execute(arrival_id: int, req: Request, scheduled: float, enqueued: float, t0: float) -> dict[str, Any]:
        started = time.perf_counter()
        if not hasattr(local, "loop"):
            local.loop = asyncio.new_event_loop()
            asyncio.set_event_loop(local.loop)
        token = REQUEST_DEADLINE.set(None if args.deadline is None else scheduled + args.deadline)
        try:
            record = local.loop.run_until_complete(run_request(method, req, f"a{arrival_id}", events))
        finally:
            REQUEST_DEADLINE.reset(token)
        finished = time.perf_counter()
        record.update({
            "arrival_id": arrival_id,
            "scheduled_s": scheduled - t0,
            "enqueued_s": enqueued - t0,
            "started_s": started - t0,
            "finished_s": finished - t0,
            "dispatch_lag_s": enqueued - scheduled,
            "queue_wait_s": started - enqueued,
            "end_to_end_latency_s": finished - scheduled,
        })
        return record

    futures = []
    with ThreadPoolExecutor(max_workers=args.max_inflight, thread_name_prefix="agent-open") as pool:
        start_epoch = time.time()
        t0 = time.perf_counter()
        deadline = t0 + duration
        print(f"[MEASUREMENT START] epoch={start_epoch:.6f} duration={duration} rate={rate} "
              f"planned={count_planned}", flush=True)
        for i, req in enumerate(plan):
            scheduled = t0 + i / rate
            time.sleep(max(0.0, scheduled - time.perf_counter()))
            enqueued = time.perf_counter()
            if enqueued >= deadline:
                break
            futures.append(pool.submit(execute, i, req, scheduled, enqueued, t0))
        time.sleep(max(0.0, deadline - time.perf_counter()))
        print(f"[MEASUREMENT END] epoch={start_epoch + duration:.6f} submitted={len(futures)} "
              f"planned={count_planned} unfinished={sum(not f.done() for f in futures)}", flush=True)
        results = [f.result() for f in futures]
    elapsed = time.perf_counter() - t0

    started = [r for r in results if r["started_s"] < duration]
    completed = [r for r in results if r["finished_s"] <= duration]
    success = sum(r["status"] == "SUCCESS" for r in completed)
    moves = sorted(
        [(r["started_s"], 1) for r in started] + [(min(r["finished_s"], duration), -1) for r in started]
    )
    active = peak = 0
    for _, delta in moves:
        active += delta
        peak = max(peak, active)
    stats = {
        "arrival_rate_target": rate,
        "measurement_duration_s": duration,
        "measurement_start_epoch": start_epoch,
        "measurement_end_epoch": start_epoch + duration,
        "seed": args.seed,
        "planned_arrivals": count_planned,
        "submitted_arrivals": len(futures),
        "missed_arrivals": count_planned - len(futures),
        "actual_submission_rate": len(futures) / duration,
        "started_in_window": len(started),
        "completed_in_window": len(completed),
        "successful_in_window": success,
        "failed_in_window": len(completed) - success,
        "goodput_in_window": success / duration,
        "queued_at_cutoff": len(futures) - len(started),
        "running_at_cutoff": len(started) - len(completed),
        "peak_active_in_window": peak,
        "mean_active_in_window": sum(min(r["finished_s"], duration) - r["started_s"] for r in started) / duration,
        "queue_wait_seconds": latency_stats([r["queue_wait_s"] for r in results]),
        "dispatch_lag_seconds": latency_stats([r["dispatch_lag_s"] for r in results]),
        "end_to_end_latency_seconds": latency_stats([r["end_to_end_latency_s"] for r in results]),
        "drain_seconds": max(0.0, elapsed - duration),
    }
    if args.transactions:
        stats["transactions_in_window"] = transactions_in(t0, duration, args.transactions)
    return results, elapsed, stats


def summarize(method: str, model: str, records: list[dict[str, Any]], wall_seconds: float,
              args: argparse.Namespace, open_stats: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """His summary's fields, and the counts this port adds."""

    n = len(records)
    success = sum(r["status"] == "SUCCESS" for r in records)
    summary: dict[str, Any] = {
        "method": method,
        "mode": "open_loop" if open_stats is not None else "closed_loop",
        "model": model,
        "concurrency": args.max_inflight if open_stats is not None else args.concurrency,
        "workflows_per_thread": None if open_stats is not None else args.k,
        "skewness": args.skewness,
        "logical_workflow_count": open_stats["submitted_arrivals"] if open_stats is not None else n,
        "completed_count": n,
        "success_count": success,
        "failure_count": sum(r["status"] == "FAILED" for r in records),
        "no_order_count": sum(r["status"] == "NO_ORDER" for r in records),
        "deadline_seconds": getattr(args, "deadline", None),
        "timed_out_count": sum(bool(r.get("timed_out")) for r in records),
        "wall_seconds": wall_seconds,
        "latency_seconds": latency_stats([r["latency_seconds"] for r in records]),
        "throughput": success / wall_seconds if wall_seconds > 0 else 0,
        "total_model_calls": sum(r["model_calls"] for r in records),
        "model_calls_per_request": sum(r["model_calls"] for r in records) / n if n else None,
        "loop_runs_per_request": sum(r["loop_runs"] for r in records) / n if n else None,
        "place_new_order_calls": sum(r["tool_calls"].get("place_new_order", 0) for r in records),
    }
    if method in ("postgres", "nocc"):
        summary["max_retries"] = MAX_RETRIES
        summary["total_retries"] = sum(r["attempts"] - 1 for r in records)
        errors: Counter[str] = Counter()
        for r in records:
            for a in r["attempt_history"]:
                errors[f"{a['error_type']}:{a['sqlstate']}"] += 1
        summary["attempt_errors"] = dict(errors.most_common())
    if method in ("dory", "dory-c2"):
        totals: Counter[str] = Counter()
        for r in records:
            totals.update(r.get("dory", {}))
        summary["dory"] = dict(totals)
        summary["early_validation"] = EARLY_VALIDATION or (
            DORY_OPEN_LOOP if summary.get("mode") == "open_loop" else DORY_CLOSED_LOOP
        ).get("early_validation", "off")
        summary["dory_errors"] = dict(Counter(
            f"{r['error_type']}:{r['error'][:80]}" for r in records if r["status"] == "FAILED"
        ).most_common())
    if method == "dory-c2":
        # The reply names the order Dory committed: {{order_id_<step>}} filled in with its ID.
        placed = [r for r in records if r["status"] == "SUCCESS"]
        summary["replies_with_the_order_id"] = sum(
            isinstance(r.get("reply"), str) and (r.get("new_order") or {}).get("order_id") is not None
            and re.search(rf"\border {r['new_order']['order_id']}\b", r["reply"]) is not None
            for r in placed
        )
    if open_stats is not None:
        summary["open_loop"] = open_stats
        summary["cohort_success_rate"] = success / n if n else None
        summary["counter_scope"] = "all submitted workflows, including drain"
    return summary


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="agent-tpcc's TPC-C agent on the OpenAI Agents SDK")
    parser.add_argument("--method", choices=METHODS, required=True)
    parser.add_argument("--k", type=int, default=3, help="closed loop: requests per thread")
    parser.add_argument("--concurrency", type=int, default=15, help="closed loop: threads")
    parser.add_argument("--skewness", type=float, default=1.2, help="Zipf skewness of districts and customers")
    parser.add_argument("--arrival-rate", type=float, default=None, help="open loop: requests a second")
    parser.add_argument("--duration", type=float, default=300.0, help="open loop: the arrival window in seconds")
    parser.add_argument("--max-inflight", type=int, default=128, help="open loop: requests run at once")
    parser.add_argument("--seed", type=int, default=42, help="open loop: the arrival plan's seed")
    parser.add_argument("--transactions", default=None,
                        help="open loop: time every transaction (SQLAlchemy's begin to commit or rollback) into "
                             "this CSV; the summary has those begun in the window")
    parser.add_argument("--deadline", type=float, default=None,
                        help="open loop: seconds a request has from its arrival (Dory: from its start, as its "
                             "deadline_seconds); default: the methods' own limits")
    parser.add_argument("--out", default=None, help="the summary, as JSON")
    parser.add_argument("--records", default=None, help="one record a request, as JSON lines")
    parser.add_argument("--dory-log", default=None, help="dory: every Dory event, with its time, into this file")
    args = parser.parse_args(argv)
    if args.k <= 0 or args.concurrency <= 0 or args.max_inflight <= 0:
        parser.error("--k, --concurrency and --max-inflight must be positive")
    if args.deadline is not None and (args.arrival_rate is None or not math.isfinite(args.deadline)
                                      or args.deadline <= 0):
        parser.error("--deadline is for the open loop and must be finite and positive")
    if not math.isfinite(args.skewness):
        parser.error("--skewness must be finite")
    if args.arrival_rate is not None:
        if not math.isfinite(args.arrival_rate) or args.arrival_rate <= 0:
            parser.error("--arrival-rate must be finite and positive")
        if not math.isfinite(args.duration) or args.duration <= 0:
            parser.error("--duration must be finite and positive")
        if args.arrival_rate * args.duration < 1:
            parser.error("arrival rate * duration must schedule at least one request")
    return args


def main(argv: Optional[list[str]] = None) -> dict[str, Any]:
    args = parse_args(argv)
    open_mode = args.arrival_rate is not None
    customers = Customers(args.skewness, sort=open_mode)
    events = None
    if args.method in ("dory", "dory-c2"):
        events = DoryEvents()
        logger = logging.getLogger("dory")
        logger.setLevel(logging.DEBUG)
        logger.addHandler(events)
        if args.dory_log:
            trace = logging.FileHandler(args.dory_log, mode="w")
            trace.setFormatter(logging.Formatter("%(asctime)s.%(msecs)03d %(threadName)s %(message)s", "%H:%M:%S"))
            logger.addHandler(trace)
    if args.transactions:
        watch_transactions()
    model = CountedModel(model_name(), observing=args.method == "dory-c2")
    method, close = make_method(args.method, model, open_mode, args.deadline)
    try:
        if open_mode:
            records, wall, open_stats = open_loop(method, customers, args, events)
        else:
            records, wall = closed_loop(method, customers, args.concurrency, args.k, events)
            open_stats = None
    finally:
        close()
    summary = summarize(args.method, model.model, records, wall, args, open_stats)
    if args.records:
        with open(args.records, "w", encoding="utf-8") as f:
            for record in records:
                f.write(json.dumps(record, default=str) + "\n")
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2, default=str)
            f.write("\n")
    print(json.dumps(summary, indent=2, default=str), flush=True)
    return summary


if __name__ == "__main__":
    main()
