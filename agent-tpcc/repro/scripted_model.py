"""A scripted model for the TPC-C agent, served by dory.FakeLLMServer.

It plays the conversation a real model has with the agent's tools, five
turns, and answers from the conversation it is sent, so the same
conversation always gets the same answer (tool call IDs aside: the server
makes up new ones each time, as a real API does):

    1. get_latest_order
    2. get_order_lines of that order
    3. find_alternative_warehouses for the first two items (W2, W3)
    4. place_new_order: five items, the first two from the alternative
       warehouse with the healthiest stock level, the rest from W1
    5. the final report, which names the order ID when the tool result has one
"""

from __future__ import annotations

import json
from typing import Any

from dory import ChatReply, ChatRequest, ToolCallReply


def _tool_results(request: ChatRequest) -> list[tuple[str, Any]]:
    """(tool name, decoded result) of every tool message, in order."""
    names: dict[str, str] = {}
    results = []
    for message in request.messages:
        for call in message.get("tool_calls") or ():
            names[call["id"]] = call["function"]["name"]
        if message.get("role") == "tool":
            content = message.get("content")
            try:
                value = json.loads(content)
            except (TypeError, ValueError):
                value = content
            results.append((names.get(message.get("tool_call_id"), "?"), value))
    return results


def _last(results: list[tuple[str, Any]], name: str) -> Any:
    for tool, value in reversed(results):
        if tool == name:
            return value
    raise LookupError(f"no {name} result")


def respond(request: ChatRequest) -> str | ChatReply:
    turn = sum(1 for m in request.messages if m.get("role") == "assistant") + 1
    results = _tool_results(request)

    if turn == 1:
        return ChatReply(tool_calls=(ToolCallReply("get_latest_order", {}),))

    if turn == 2:
        order = _last(results, "get_latest_order")["order"]
        return ChatReply(
            tool_calls=(ToolCallReply("get_order_lines", {"order_id": order["order_id"]}),)
        )

    lines = _last(results, "get_order_lines")["lines"]
    items = list(dict.fromkeys(line["item_id"] for line in lines))[:5]

    if turn == 3:
        return ChatReply(
            content="Checking alternative supply for the first two items.",
            tool_calls=tuple(
                ToolCallReply("find_alternative_warehouses",
                              {"item_id": item, "warehouse_ids": [2, 3]})
                for item in items[:2]
            ),
        )

    if turn == 4:
        alternatives = [v for t, v in results if t == "find_alternative_warehouses"]
        quantity = {line["item_id"]: min(int(line["quantity"]), 5) for line in lines}
        order_items = []
        for k, item in enumerate(items):
            supply = 1
            if k < len(alternatives) and alternatives[k].get("warehouses"):
                supply = alternatives[k]["warehouses"][0]["warehouse_id"]
            order_items.append(
                {"item_id": item, "supply_warehouse_id": supply, "quantity": quantity[item]}
            )
        return ChatReply(
            content="Placing the follow-up order.",
            tool_calls=(ToolCallReply("place_new_order", {"items": order_items}),),
        )

    placed = _last(results, "place_new_order")
    if not isinstance(placed, dict) or placed.get("status") == "REJECTED":
        return f"No order was placed: {placed}"
    lines_out = placed.get("order_lines") or placed.get("lines") or []
    summary = "; ".join(
        f"item {line['item_id']} x{line['quantity']} from W{line['supply_warehouse_id']}"
        for line in lines_out
    )
    head = (
        f"Placed follow-up order {placed['order_id']}"
        if "order_id" in placed
        else "Placed the follow-up order"
    )
    return (
        f"{head} for Customer 2 (W1, D1): {summary}. The first two items come from the "
        "alternative warehouse with the healthiest stock; the rest from Warehouse 1."
    )
