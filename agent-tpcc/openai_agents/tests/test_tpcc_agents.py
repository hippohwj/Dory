"""
tpcc_agents.py without a database: the customers it draws are the ones his
runs drew, his mock model drives the SDK's agent to the order, and the
postgres method hands the tools' SQL the model's arguments. The tools' SQL
is replaced by fakes here; sessions with no SQL executed open no connection.

From agent-tpcc/:
    PYTHONPATH=../dory-openai-agents:../dory-core:../toolspec python -m pytest -q openai_agents/tests
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tpcc_agents as ta  # noqa: E402

HOME = 14


# Each (warehouse, district, customer) his three methods drew first, per
# thread, in ../logs/oltp_interference_20261117_092555.log (its dory runs
# print the warehouse and the district too).
HIS_DRAWS = {
    0.0: {
        0: [(16, 5, 1317), (18, 2, 2093), (2, 9, 2927)],
        1: [(14, 1, 132), (1, 5, 2518), (12, 8, 675)],
        2: [(3, 5, 775), (9, 2, 2908), (4, 3, 2572)],
        3: [(12, 5, 1586), (16, 3, 2436), (11, 3, 2339)],
    },
    1.2: {
        0: [(3, 6, 5), (6, 1, 40), (1, 1, 1774)],
        1: [(2, 1, 1), (1, 1, 193), (1, 8, 2)],
        2: [(1, 1, 2), (1, 3, 1558), (1, 1, 246)],
        3: [(1, 7, 10), (3, 4, 136), (1, 5, 93)],
    },
}


@pytest.mark.parametrize("skewness", sorted(HIS_DRAWS))
def test_closed_loop_draws_his_customers(skewness: float) -> None:
    customers = ta.Customers(skewness, sort=False)
    for thread, expected in HIS_DRAWS[skewness].items():
        drawn = [(r.warehouse_id, r.district_id, r.customer_id) for r in customers.thread_plan(thread, 3)]
        assert drawn == expected


def test_open_loop_plan_is_fixed_by_its_seed() -> None:
    customers = ta.Customers(1.2, sort=True)
    first = customers.arrival_plan(20, seed=42)
    assert first == customers.arrival_plan(20, seed=42)
    assert first != customers.arrival_plan(20, seed=43)


class FakeTools:
    """The tools' SQL, as fakes: a latest order of six items, stock quantities by warehouse.
    find_alternative_warehouses and place_new_order stay the program's own, over these."""

    LEVELS = {HOME + 1: "low", HOME + 2: "high"}
    QUANTITIES = {"low": 5, "medium": 30, "high": 80}

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for name in ta.TOOLS:
            if hasattr(self, name):
                monkeypatch.setitem(ta.TOOLS, name, getattr(self, name))

    def get_latest_pending_order(self, session: Any, req: ta.Request) -> dict[str, Any]:
        self.calls.append(("get_latest_pending_order", {}))
        return {"order": None}

    def get_latest_order(self, session: Any, req: ta.Request) -> dict[str, Any]:
        self.calls.append(("get_latest_order", {}))
        return {"order": {"warehouse_id": req.warehouse_id, "district_id": req.district_id, "order_id": 77,
                          "customer_id": req.customer_id, "entry_date": "2026-11-17", "carrier_id": 3,
                          "is_pending": False}}

    def get_order_lines(self, session: Any, req: ta.Request, order_id: int) -> dict[str, Any]:
        self.calls.append(("get_order_lines", {"order_id": order_id}))
        lines = [{"line_number": n, "item_id": 100 + n, "item_name": f"item {n}", "quantity": n + 6,
                  "supply_warehouse_id": req.warehouse_id, "historical_line_amount": "1.00",
                  "current_unit_price": "1.00"} for n in range(1, 7)]
        return {"order_id": order_id, "lines": lines, "original_budget": "6.00"}

    def get_item_details(self, session: Any, req: ta.Request, item_id: int) -> dict[str, Any]:
        self.calls.append(("get_item_details", {"item_id": item_id}))
        return {"item": {"item_id": item_id, "item_name": f"item {item_id}", "unit_price": "1.00"}}

    def alternative_stock(
        self, session: Any, req: ta.Request, item_id: int, warehouse_ids: list[int]
    ) -> list[dict[str, Any]]:
        self.calls.append(("find_alternative_warehouses", {"item_id": item_id, "warehouse_ids": warehouse_ids}))
        return [
            {"warehouse_id": w, "item_id": item_id, "stock_quantity": self.QUANTITIES[self.LEVELS.get(w, "medium")]}
            for w in warehouse_ids
        ]

    def place_order(
        self, session: Any, req: ta.Request, items: list[ta.OrderItem], call_id: Any = None
    ) -> dict[str, Any]:
        self.calls.append(("place_new_order", {"items": [item.model_dump() for item in items]}))
        req.order_created = True
        req.new_order = {"order_id": 3001}
        return {
            "status": "PLACED", "order_id": 3001, "warehouse_id": req.warehouse_id, "district_id": req.district_id,
            "customer_id": req.customer_id, "customer_last_name": "BARBARBAR", "customer_credit": "GC",
            "all_local": False, "order_line_count": len(items), "subtotal": "6.00", "total": "6.50",
            "order_lines": [
                {"line_number": n, "item_id": item.item_id, "item_name": f"item {item.item_id}",
                 "supply_warehouse_id": item.supply_warehouse_id, "quantity": item.quantity,
                 "item_price": "1.00", "amount": "1.00", "stock_quantity_after": 70, "brand_generic": "G"}
                for n, item in enumerate(items, start=1)
            ],
        }


@pytest.fixture
def mock_model(monkeypatch: pytest.MonkeyPatch) -> ta.CountedModel:
    monkeypatch.setenv("MOCK_LLM", "1")
    monkeypatch.setenv("MOCK_LLM_DELAY", "0")
    monkeypatch.setenv("MOCK_WAREHOUSES", "20")
    return ta.CountedModel(ta.model_name())


def check_order(tools: FakeTools, req: ta.Request, counts: Counter[str], details: int = 6) -> None:
    assert req.order_created and req.new_order == {"order_id": 3001}
    names = [name for name, _ in tools.calls]
    assert names[:2] == ["get_latest_order", "get_order_lines"]
    assert names[-1] == "place_new_order"
    assert names.count("get_item_details") == details and names.count("find_alternative_warehouses") == 6
    # His mock asks for the next two warehouses and supplies from the healthier one.
    asked = [args["warehouse_ids"] for name, args in tools.calls if name == "find_alternative_warehouses"]
    assert all(w == [HOME + 1, HOME + 2] for w in asked)
    items = tools.calls[-1][1]["items"]
    assert [i["item_id"] for i in items] == [101, 102, 103, 104, 105, 106]
    assert {i["supply_warehouse_id"] for i in items} == {HOME + 2}
    assert [i["quantity"] for i in items] == [7, 8, 9, 10, 10, 10]  # his mock caps at 10
    assert counts["model_calls"] == 5 and counts["loop_runs"] == 1
    assert counts["tool:place_new_order"] == 1


def run_attempt(method: ta.Retried, req: ta.Request) -> Counter[str]:
    async def attempt() -> Counter[str]:
        counts: Counter[str] = Counter()
        ta.COUNTS.set(counts)
        await method.attempt(req)
        return counts

    return asyncio.run(attempt())


def test_nocc_runs_his_mock_to_the_order(monkeypatch: pytest.MonkeyPatch, mock_model: ta.CountedModel) -> None:
    tools = FakeTools()
    tools.install(monkeypatch)
    req = ta.Request(warehouse_id=HOME, district_id=1, customer_id=132)
    counts = run_attempt(ta.NoCC(ta.build(mock_model, None)), req)
    check_order(tools, req, counts)


class OneWarehouseTools(FakeTools):
    """FakeTools in a database of one warehouse: find_alternative_warehouses is the program's
    own SQL, on a session that answers a stock row for each warehouse the query names."""

    class Session:
        def __init__(self, asked: list[list[int]]) -> None:
            self.asked = asked

        def execute(self, statement: Any, params: dict[str, Any]) -> Any:
            self.asked.append(list(params["ws"]))
            rows = [{"warehouse_id": w, "item_id": params["i"], "stock_quantity": 40} for w in params["ws"]]
            return type("Result", (), {"mappings": lambda self: type("M", (), {"all": lambda self: rows})()})()

    def __init__(self) -> None:
        super().__init__()
        self.queried: list[list[int]] = []

    def alternative_stock(
        self, session: Any, req: ta.Request, item_id: int, warehouse_ids: list[int]
    ) -> Any:
        self.calls.append(("find_alternative_warehouses", {"item_id": item_id, "warehouse_ids": warehouse_ids}))
        return ta.alternative_stock(self.Session(self.queried), req, item_id, warehouse_ids)


def test_at_one_warehouse_his_mock_supplies_from_home(
    monkeypatch: pytest.MonkeyPatch, mock_model: ta.CountedModel
) -> None:
    """At one warehouse (cross.py's CROSS_WAREHOUSES=1) his mock, told of 3 (it refuses fewer), asks
    about two warehouses that do not exist; the tool reads the home one, the only supplier, and the
    order is supplied from home, as go-tpc's NewOrder is there."""

    monkeypatch.setenv("MOCK_WAREHOUSES", "3")
    monkeypatch.setattr(ta, "WAREHOUSE_IDS", (HOME,))
    tools = OneWarehouseTools()
    tools.install(monkeypatch)
    req = ta.Request(warehouse_id=HOME, district_id=1, customer_id=132)
    counts = run_attempt(ta.NoCC(ta.build(mock_model, None)), req)
    assert req.order_created and counts["model_calls"] == 5
    asked = [args["warehouse_ids"] for name, args in tools.calls if name == "find_alternative_warehouses"]
    assert len(asked) == 6 and all(HOME not in w for w in asked)
    assert tools.queried == [[HOME]] * 6
    items = tools.calls[-1][1]["items"]
    assert {i["supply_warehouse_id"] for i in items} == {HOME}


def test_at_one_warehouse_dory_c2_s_mock_supplies_from_home(
    monkeypatch: pytest.MonkeyPatch, mock_model: ta.CountedModel
) -> None:
    """dory-c2's mock at one warehouse, as his: the tool reads the home warehouse, and the order is supplied from it."""

    import toolspec

    monkeypatch.setenv("MOCK_WAREHOUSES", "3")
    monkeypatch.setattr(ta, "WAREHOUSE_IDS", (HOME,))
    tools = OneWarehouseTools()
    tools.install(monkeypatch)
    model = ta.CountedModel(ta.model_name(), observing=True)
    req = ta.Request(warehouse_id=HOME, district_id=1, customer_id=132)
    method = ta.NoCC(ta.build_observed(model, None))

    async def attempt() -> Counter[str]:
        counts: Counter[str] = Counter()
        ta.COUNTS.set(counts)
        with toolspec.request_environment():
            await ta.Runner.run(method.agent, req.input(), context=req, hooks=ta.HOOKS, max_turns=ta.MAX_TURNS,
                                run_config=ta.RUN_CONFIG)
        return counts

    counts = asyncio.run(attempt())
    assert req.order_created and counts["model_calls"] == 5
    assert tools.queried == [[HOME]] * 6
    assert {i["supply_warehouse_id"] for i in tools.calls[-1][1]["items"]} == {HOME}


def test_the_model_gets_whole_results(monkeypatch: pytest.MonkeyPatch, mock_model: ta.CountedModel) -> None:
    """The program's tools hide nothing: the stock quantities, the new
    order's ID and the stock left reach the model as the SQL returned them."""

    tools = FakeTools()
    tools.install(monkeypatch)
    req = ta.Request(warehouse_id=HOME, district_id=1, customer_id=132)
    method = ta.NoCC(ta.build(mock_model, None))

    async def attempt() -> tuple[Counter[str], Any]:
        counts: Counter[str] = Counter()
        ta.COUNTS.set(counts)
        result = await ta.Runner.run(
            method.agent, req.input(), context=req, hooks=ta.HOOKS, max_turns=ta.MAX_TURNS, run_config=ta.RUN_CONFIG
        )
        return counts, result

    counts, result = asyncio.run(attempt())
    check_order(tools, req, counts)
    outputs = [json.loads(item.output) for item in result.new_items if item.type == "tool_call_output_item"]
    assert outputs[3] == {"warehouses": [
        {"warehouse_id": HOME + 1, "item_id": 101, "stock_quantity": 5},
        {"warehouse_id": HOME + 2, "item_id": 101, "stock_quantity": 80},
    ]}
    placed = outputs[-1]
    assert placed["status"] == "PLACED" and placed["order_id"] == 3001
    assert all(line["stock_quantity_after"] == 70 for line in placed["order_lines"])


def test_postgres_hands_the_tools_the_models_arguments(
    monkeypatch: pytest.MonkeyPatch, mock_model: ta.CountedModel
) -> None:
    tools = FakeTools()
    tools.install(monkeypatch)
    # No SQL runs, so the engine never connects.
    engine = create_engine("postgresql+psycopg://nobody@127.0.0.1:1/none")
    method = ta.Postgres(ta.build(mock_model, engine), engine)
    req = ta.Request(warehouse_id=HOME, district_id=1, customer_id=132)
    counts = run_attempt(method, req)
    check_order(tools, req, counts)


def test_a_tool_error_ends_the_attempt(monkeypatch: pytest.MonkeyPatch, mock_model: ta.CountedModel) -> None:
    tools = FakeTools()
    tools.install(monkeypatch)

    def conflict(session: Any, req: ta.Request, items: list[ta.OrderItem], call_id: Any = None) -> dict[str, Any]:
        raise RuntimeError("could not serialize access due to concurrent update")

    monkeypatch.setitem(ta.TOOLS, "place_new_order", conflict)
    monkeypatch.setattr(ta, "BASE_BACKOFF_SECONDS", 0.0)
    method = ta.NoCC(ta.build(mock_model, None))
    record = asyncio.run(method.execute(ta.Request(warehouse_id=HOME, district_id=1, customer_id=132), "t0-0"))
    assert record["status"] == "FAILED" and record["attempts"] == ta.MAX_RETRIES + 1
    assert all("concurrent update" in a["error"] for a in record["attempt_history"])


def test_the_tools_are_his(mock_model: ta.CountedModel) -> None:
    agent = ta.build(mock_model, None)
    assert [t.name for t in agent.tools] == [
        "get_latest_pending_order", "get_order_lines", "get_item_details",
        "find_alternative_warehouses", "place_new_order", "get_latest_order",
    ]
    assert all(getattr(t.__wrapped__, "__dory_db_step__", None) for t in agent.tools)
    schema = {t.name: t.params_json_schema for t in agent.tools}
    assert set(schema["find_alternative_warehouses"]["properties"]) == {"item_id", "warehouse_ids"}
    assert set(schema["place_new_order"]["properties"]) == {"items"}


def test_dory_c2_s_mock_reads_less_and_places_the_same_order(
    monkeypatch: pytest.MonkeyPatch, mock_model: ta.CountedModel
) -> None:
    """dory-c2's tools and mock, run by the SDK's own Runner with a request
    environment for the handles (Dory's own run is checked on a database):
    the same calls and order as his mock's, the model reading only what it
    asked for, the order ID passed as handles, the reply filled in by render."""

    import toolspec

    tools = FakeTools()
    tools.install(monkeypatch)
    model = ta.CountedModel(ta.model_name(), observing=True)
    req = ta.Request(warehouse_id=HOME, district_id=1, customer_id=132)
    method = ta.NoCC(ta.build_observed(model, None))

    async def attempt() -> tuple[Counter[str], Any]:
        counts: Counter[str] = Counter()
        ta.COUNTS.set(counts)
        with toolspec.request_environment() as env:
            result = await ta.Runner.run(
                method.agent, req.input(), context=req, hooks=ta.HOOKS, max_turns=ta.MAX_TURNS,
                run_config=ta.RUN_CONFIG,
            )
        return counts, (result, env)

    counts, (result, env) = asyncio.run(attempt())
    check_order(tools, req, counts, details=0)  # the lines say all it needs of an item
    assert tools.calls[1] == ("get_order_lines", {"order_id": 77})  # the bound ID, resolved
    sent = {
        item.raw_item.get("call_id"): json.loads(item.output) for item in result.new_items
        if item.type == "tool_call_output_item"
    }
    outputs = list(sent.values())
    assert outputs[0] == {"order_id": {"$ref": "order_id_1"}, "warehouse_id": HOME}
    assert outputs[1][0] == {"line_number": 1, "item_id": 101, "quantity": 7}
    assert outputs[2] == [
        {"warehouse_id": HOME + 1, "high": False, "medium": False},
        {"warehouse_id": HOME + 2, "high": True, "medium": True},
    ]
    step = 3 + 6  # two lookups, then a call an item, then the order
    assert outputs[-1] == {"status": "PLACED", "order_id": {"$ref": f"order_id_{step}"}}
    assert result.final_output == "Follow-up order {{order_id_%d}} placed successfully." % step
    assert toolspec.render(result.final_output, env.values) == "Follow-up order 3001 placed successfully."


def test_dory_c2_s_tools_take_observe_and_bind(mock_model: ta.CountedModel) -> None:
    agent = ta.build_observed(mock_model, None)
    assert [t.name for t in agent.tools] == [
        "get_latest_pending_order", "get_order_lines", "get_item_details",
        "find_alternative_warehouses", "place_new_order", "get_latest_order", "inspect",
    ]
    assert all(getattr(t.__wrapped__, "__dory_db_step__", None) for t in agent.tools)
    schema = {t.name: t.params_json_schema for t in agent.tools}
    assert set(schema["find_alternative_warehouses"]["properties"]) == {"item_id", "warehouse_ids", "observe", "bind"}
    assert set(schema["place_new_order"]["properties"]) == {"items", "observe", "bind"}
    assert agent.instructions.endswith(__import__("toolspec").OBSERVATION_RULES)


def test_summary_has_his_fields() -> None:
    args = argparse.Namespace(concurrency=2, k=1, skewness=1.2, max_inflight=8)
    base = {"model_calls": 5, "loop_runs": 1, "tool_calls": {"place_new_order": 1}, "attempt_history": []}
    records = [
        {**base, "status": "SUCCESS", "latency_seconds": 10.0, "attempts": 1},
        {**base, "status": "FAILED", "latency_seconds": 30.0, "attempts": 4, "error_type": "TimeoutError",
         "attempt_history": [{"error_type": "OperationalError", "sqlstate": "40001"}] * 4},
    ]
    summary = ta.summarize("postgres", "mock-tpcc", records, 20.0, args)
    for field in ("concurrency", "workflows_per_thread", "skewness", "logical_workflow_count", "completed_count",
                  "success_count", "failure_count", "no_order_count", "wall_seconds", "latency_seconds",
                  "throughput"):
        assert field in summary
    assert summary["success_count"] == 1 and summary["failure_count"] == 1
    assert summary["throughput"] == 0.05 and summary["total_retries"] == 3
    assert summary["attempt_errors"] == {"OperationalError:40001": 4}
    assert summary["latency_seconds"]["mean"] == 20.0
    json.dumps(summary)


def test_sql_server_s_dialect(monkeypatch: pytest.MonkeyPatch) -> None:
    district = "SELECT d_tax, d_next_o_id FROM district WHERE d_w_id = :w AND d_id = :d FOR UPDATE"
    latest = "SELECT o.o_id, CASE WHEN x THEN TRUE ELSE FALSE END AS p FROM orders AS o ORDER BY o.o_id DESC\n LIMIT 1\n "
    assert ta.sql(district) == district and ta.sql(latest) == latest  # PostgreSQL's as written
    monkeypatch.setattr(ta, "MSSQL", True)
    monkeypatch.setattr(ta, "MEMORY_OPTIMIZED", False)
    assert ta.sql(district) == "SELECT d_tax, d_next_o_id FROM district WITH (UPDLOCK) WHERE d_w_id = :w AND d_id = :d"
    assert ta.sql(latest) == "SELECT TOP 1 o.o_id, CASE WHEN x THEN 1 ELSE 0 END AS p FROM orders AS o ORDER BY o.o_id DESC"
    monkeypatch.setattr(ta, "MEMORY_OPTIMIZED", True)  # no update lock on memory-optimized tables
    assert ta.sql(district) == "SELECT d_tax, d_next_o_id FROM district WHERE d_w_id = :w AND d_id = :d"


def test_sql_server_s_conflicts_get_postgresql_s_sqlstates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ta, "MSSQL", True)

    class OdbcError(Exception):
        pass

    def odbc(number: int) -> Exception:
        return OdbcError("42000", f"[42000] [Microsoft][ODBC Driver 18 for SQL Server][SQL Server]x ({number}) (SQLExecDirectW)")

    assert ta.sqlstate(odbc(1205)) == "40P01"
    assert ta.sqlstate(odbc(41302)) == "40001"
    assert ta.sqlstate(odbc(2627)) == "42000"


def test_a_statement_waits_no_longer_than_its_request(monkeypatch: pytest.MonkeyPatch) -> None:
    """SQL Server's long transactions: each statement's driver timeout is the request's time left."""

    class Driver(sqlite3.Connection):
        """The driver's connection, whose timeout (seconds, 0 for none) counts from the next cursor on."""

        timeout = 0

    engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(":memory:", factory=Driver))
    ta.end_waits_at_deadline(engine)
    now = time.perf_counter()
    monkeypatch.setattr(ta.time, "perf_counter", lambda: now)
    with engine.connect() as conn:
        for left, timeout in ((41.2, 42), (0.3, 1), (-5, 1), (None, 0)):
            token = ta.REQUEST_DEADLINE.set(None if left is None else now + left)
            conn.execute(text("SELECT 1"))
            ta.REQUEST_DEADLINE.reset(token)
            assert conn.connection.dbapi_connection.timeout == timeout
    engine.dispose()
