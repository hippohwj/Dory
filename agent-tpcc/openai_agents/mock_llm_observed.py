"""
The mock model of dory-c2 (tpcc_agents.build_observed): his mock_llm.py's
decisions, five turns, made on tools that declare their results, so each
call says what the model reads (observe) and what it passes on unread
(bind):

    1. get_latest_order: reads the order's warehouse, binds its ID
    2. get_order_lines: the bound ID passed as {"$ref": ...}; reads each
       line's item and quantity
    3. for each of the first 15 distinct items: get_item_details (reads
       whether the item exists) and find_alternative_warehouses for the
       next two warehouses (reads whether each has 50 or more, 20 or more)
    4. place_new_order: each item from its healthiest warehouse (ties to
       the lower warehouse ID), quantity as in the latest order capped at
       10; reads the status, binds the new order's ID
    5. the reply, with the new order's ID as {{<handle>}}, which Dory fills
       in with the ID that commits

An OpenAI chat completions client over httpx's MockTransport, as his is,
with his settings: MOCK_LLM_DELAY seconds a call, MOCK_WAREHOUSES.
"""

from __future__ import annotations

import asyncio
import json
import os
from collections import defaultdict
from typing import Any

import httpx
from openai import AsyncOpenAI

REF = "$ref"

LATEST_ORDER = {
    "observe": [{"name": "warehouse_id", "expr": "order.warehouse_id"}],
    "bind": [{"name": "order_id", "path": "order.order_id"}],
}
ORDER_LINES = {"observe": [{"name": "item_id", "expr": "item_id"}, {"name": "quantity", "expr": "quantity"}]}
ITEM = {"observe": [{"name": "found", "expr": "item != null"}]}
STOCK = {
    "observe": [
        {"name": "high", "expr": "stock_quantity >= 50"},
        {"name": "medium", "expr": "stock_quantity >= 20"},
    ]
}
NEW_ORDER = {
    "observe": [{"name": "status", "expr": "status"}],
    "bind": [{"name": "order_id", "path": "order_id"}],
}
REPLY = "Follow-up order {{%s}} placed successfully."


def _history(messages: list[dict[str, Any]]) -> dict[str, list[tuple[dict[str, Any], Any]]]:
    """Each tool's calls so far, (arguments, result), in order; a result
    that is an error stops the request, as his mock does."""
    calls: dict[str, dict[str, Any]] = {}
    results: dict[str, list[tuple[dict[str, Any], Any]]] = defaultdict(list)
    for msg in messages:
        if msg["role"] == "assistant":
            for call in msg.get("tool_calls") or []:
                calls[call["id"]] = call["function"]
        elif msg["role"] == "tool":
            fn = calls[msg["tool_call_id"]]
            result = json.loads(msg["content"])
            if isinstance(result, dict) and result.get("error"):
                raise RuntimeError(f'{fn["name"]}: {result["error"]}')
            results[fn["name"]].append((json.loads(fn["arguments"]), result))
    return results


def _decide(messages: list[dict[str, Any]], warehouses: int) -> tuple[list[tuple[str, dict[str, Any]]], Any]:
    results = _history(messages)

    if not results["get_latest_order"]:
        return [("get_latest_order", dict(LATEST_ORDER))], None
    order = results["get_latest_order"][-1][1]
    if order.get("warehouse_id") is None:
        raise RuntimeError("Customer has no historical order")
    home = int(order["warehouse_id"])

    if not results["get_order_lines"]:
        return [("get_order_lines", {"order_id": order["order_id"], **ORDER_LINES})], None
    selected: dict[int, dict[str, Any]] = {}
    for line in results["get_order_lines"][-1][1]:
        selected.setdefault(int(line["item_id"]), line)
    selected = dict(list(selected.items())[:15])
    if len(selected) < 5:
        raise RuntimeError("Fewer than five distinct historical items")

    if not results["find_alternative_warehouses"]:
        others = [(home + offset - 1) % warehouses + 1 for offset in (1, 2)]
        calls: list[tuple[str, dict[str, Any]]] = []
        for item_id in selected:
            calls.append(("get_item_details", {"item_id": item_id, **ITEM}))
            calls.append(("find_alternative_warehouses", {"item_id": item_id, "warehouse_ids": others, **STOCK}))
        return calls, None

    if not results["place_new_order"]:
        found = {int(args["item_id"]): result["found"] for args, result in results["get_item_details"]}
        stock = {int(args["item_id"]): result for args, result in results["find_alternative_warehouses"]}

        def score(row: dict[str, Any]) -> tuple[int, int]:
            level = 3 if row["high"] else 2 if row["medium"] else 1
            return level, -int(row["warehouse_id"])

        items = []
        for item_id, line in selected.items():
            if not found.get(item_id):
                raise RuntimeError(f"Missing item {item_id}")
            candidates = stock.get(item_id) or []
            if not candidates:
                raise RuntimeError(f"Missing stock for item {item_id}")
            best = max(candidates, key=score)
            items.append({
                "item_id": item_id,
                "supply_warehouse_id": int(best["warehouse_id"]),
                "quantity": max(1, min(10, int(line["quantity"]))),
            })
        return [("place_new_order", {"items": items, **NEW_ORDER})], None

    result = results["place_new_order"][-1][1]
    if result.get("status") != "PLACED":
        raise RuntimeError(f"NewOrder failed: {result}")
    return [], REPLY % result["order_id"][REF]


def create_mock_client() -> AsyncOpenAI:
    delay = float(os.getenv("MOCK_LLM_DELAY", "0.2"))
    warehouses = int(os.getenv("MOCK_WAREHOUSES", "20"))
    if delay < 0 or warehouses < 3:
        raise ValueError("Require nonnegative delay and at least 3 warehouses")

    async def handler(request: httpx.Request) -> httpx.Response:
        if not request.url.path.endswith("/chat/completions"):
            raise RuntimeError(f"Unsupported mock endpoint: {request.url.path}")
        body = json.loads(await request.aread())
        if body.get("stream"):
            raise RuntimeError("Mock supports non-streaming calls only")
        messages = body["messages"]
        await asyncio.sleep(delay)
        calls, content = _decide(messages, warehouses)
        turn = sum(m["role"] == "assistant" for m in messages)
        message: dict[str, Any] = {"role": "assistant", "content": content or ""}
        if calls:
            message["tool_calls"] = [
                {
                    "id": f"mock_{turn}_{i}",
                    "type": "function",
                    "function": {"name": name, "arguments": json.dumps(args, sort_keys=True)},
                }
                for i, (name, args) in enumerate(calls)
            ]
        return httpx.Response(
            200,
            json={
                "id": f"mock_completion_{turn}",
                "object": "chat.completion",
                "created": 0,
                "model": body["model"],
                "choices": [{
                    "index": 0,
                    "message": message,
                    "finish_reason": "tool_calls" if calls else "stop",
                }],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            },
        )

    return AsyncOpenAI(
        api_key="mock-key",
        base_url="http://mock.invalid/v1",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        max_retries=0,
    )
