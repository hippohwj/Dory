from __future__ import annotations

import asyncio
import json
import os
from collections import defaultdict

import httpx
from openai import AsyncOpenAI


# ============================================================
# 1. Parse tool results
# ============================================================

def _decode(value):
    # Handle already serialized tool results.
    for _ in range(3):
        if not isinstance(value, str):
            break
        value = json.loads(value)

    if not isinstance(value, dict):
        raise ValueError(
            f"Expected tool result dict: {value!r}"
        )

    return value


def _history(messages):
    calls = {}
    results = defaultdict(list)

    for msg in messages:

        if msg["role"] == "assistant":
            for call in msg.get("tool_calls") or []:
                calls[call["id"]] = call["function"]

        elif msg["role"] == "tool":
            fn = calls[msg["tool_call_id"]]

            args = json.loads(fn["arguments"])
            result = _decode(msg["content"])

            if result.get("error"):
                raise RuntimeError(
                    f'{fn["name"]}: {result["error"]}'
                )

            results[fn["name"]].append(
                (args, result)
            )

    return results


# ============================================================
# 2. Deterministic LLM policy
# ============================================================

def _decide(messages, tools, warehouses):

    results = _history(messages)

    schemas = {
        t["function"]["name"]: t["function"]
        for t in tools
    }

    # --------------------------------------------------------
    # Turn 1: Find latest order
    # --------------------------------------------------------

    if not results["get_latest_order"]:
        return [
            ("get_latest_order", {})
        ], None

    order = results["get_latest_order"][-1][1]["order"]

    if order is None:
        raise RuntimeError(
            "Customer has no historical order"
        )

    home = int(order["warehouse_id"])

    # --------------------------------------------------------
    # Turn 2: Get historical order lines
    # --------------------------------------------------------

    if not results["get_order_lines"]:
        return [
            (
                "get_order_lines",
                {
                    "order_id": int(order["order_id"])
                },
            )
        ], None

    lines = results["get_order_lines"][-1][1]["lines"]

    selected = {}

    for line in lines:
        selected.setdefault(
            int(line["item_id"]),
            line,
        )

    # TPC-C requires 5-15 distinct items.
    selected = dict(
        list(selected.items())[:15]
    )

    if len(selected) < 5:
        raise RuntimeError(
            "Fewer than five distinct historical items"
        )

    # --------------------------------------------------------
    # Turn 3: Investigate item and inventory
    # --------------------------------------------------------

    if not results["find_alternative_warehouses"]:

        others = [
            (home + offset - 1) % warehouses + 1
            for offset in (1, 2)
        ]

        properties = schemas[
            "find_alternative_warehouses"
        ]["parameters"]["properties"]

        calls = []

        for item_id in selected:

            calls.append(
                (
                    "get_item_details",
                    {"item_id": item_id},
                )
            )

            args = {
                "item_id": item_id
            }

            if "warehouse_ids" in properties:
                args["warehouse_ids"] = others

            elif "excluded_warehouse_id" in properties:
                args["excluded_warehouse_id"] = home

            else:
                raise RuntimeError(
                    "Unknown inventory tool schema"
                )

            calls.append(
                (
                    "find_alternative_warehouses",
                    args,
                )
            )

        return calls, None

    # --------------------------------------------------------
    # Turn 4: Construct and place new order
    # --------------------------------------------------------

    if not results["place_new_order"]:

        details = {
            int(args["item_id"]): result.get("item")
            for args, result
            in results["get_item_details"]
        }

        inventory = {
            int(args["item_id"]): result["warehouses"]
            for args, result
            in results["find_alternative_warehouses"]
        }

        rank = {
            "low": 1,
            "medium": 2,
            "high": 3,
        }

        def score(row):

            if "stock_level" in row:
                level = rank[row["stock_level"]]

            else:
                qty = int(row["stock_quantity"])

                level = (
                    3 if qty >= 50
                    else 2 if qty >= 20
                    else 1
                )

            # Deterministic tie-breaking.
            return (
                level,
                -int(row["warehouse_id"]),
            )

        items = []

        for item_id, line in selected.items():

            if not details.get(item_id):
                raise RuntimeError(
                    f"Missing item {item_id}"
                )

            candidates = inventory.get(
                item_id, []
            )

            if not candidates:
                raise RuntimeError(
                    f"Missing stock for item {item_id}"
                )

            best = max(
                candidates,
                key=score,
            )

            items.append({
                "item_id": item_id,

                "supply_warehouse_id": int(
                    best["warehouse_id"]
                ),

                "quantity": max(
                    1,
                    min(
                        10,
                        int(line["quantity"]),
                    ),
                ),
            })

        return [
            (
                "place_new_order",
                {"items": items},
            )
        ], None

    # --------------------------------------------------------
    # Turn 5: Final response
    # --------------------------------------------------------

    result = results["place_new_order"][-1][1]

    if result.get("status") not in {
        "PLACED",
        "COMMITTED",
    }:
        raise RuntimeError(
            f"NewOrder failed: {result}"
        )

    return [], "Follow-up order placed successfully."


# ============================================================
# 3. Mock OpenAI client
# ============================================================

def create_mock_client() -> AsyncOpenAI:

    delay = float(
        os.getenv("MOCK_LLM_DELAY", "0.2")
    )

    warehouses = int(
        os.getenv("MOCK_WAREHOUSES", "20")
    )

    if delay < 0 or warehouses < 3:
        raise ValueError(
            "Require nonnegative delay "
            "and at least 3 warehouses"
        )

    async def handler(
        request: httpx.Request,
    ) -> httpx.Response:

        if not request.url.path.endswith(
            "/chat/completions"
        ):
            raise RuntimeError(
                f"Unsupported mock endpoint: "
                f"{request.url.path}"
            )

        body = json.loads(
            await request.aread()
        )

        if body.get("stream"):
            raise RuntimeError(
                "Mock supports non-streaming calls only"
            )

        messages = body["messages"]

        # Simulate LLM inference time.
        await asyncio.sleep(delay)

        calls, content = _decide(
            messages,
            body.get("tools", []),
            warehouses,
        )

        turn = sum(
            m["role"] == "assistant"
            for m in messages
        )

        message = {
            "role": "assistant",
            "content": content or "",
        }

        if calls:
            message["tool_calls"] = [
                {
                    "id": f"mock_{turn}_{i}",

                    "type": "function",

                    "function": {
                        "name": name,

                        "arguments": json.dumps(
                            args,
                            sort_keys=True,
                        ),
                    },
                }
                for i, (name, args)
                in enumerate(calls)
            ]

        return httpx.Response(
            200,
            json={
                "id": f"mock_completion_{turn}",

                "object": "chat.completion",

                "created": 0,

                "model": body["model"],

                "choices": [
                    {
                        "index": 0,

                        "message": message,

                        "finish_reason": (
                            "tool_calls"
                            if calls
                            else "stop"
                        ),
                    }
                ],

                "usage": {
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "total_tokens": 0,
                },
            },
        )

    return AsyncOpenAI(
        api_key="mock-key",

        base_url="http://mock.invalid/v1",

        http_client=httpx.AsyncClient(
            transport=httpx.MockTransport(
                handler
            ),
        ),

        max_retries=0,
    )