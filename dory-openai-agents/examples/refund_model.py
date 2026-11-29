"""The model's answers to the refund agent, scripted for the fake model
server (dory.FakeLLMServer).

It reads the request and the tool results it is sent, as a model would, and
calls the agent's tools: first read_order and read_refund_total, in one
turn; then create_refund with the order's amount, lowered so that the
customer's refunds stay within the cap; then it reports the amount refunded
in the format the agent's output type asks for. A real model given the same
instructions and tools is expected to do the same.
"""

from __future__ import annotations

import ast
import json
import re
from typing import Union

import dory

CAP_CENTS = 50_000


def answer(request: dory.ChatRequest) -> Union[str, dory.ChatReply]:
    found = re.search(r"order (\S+) of customer ([^\s.]+)", request.last("user"))
    assert found is not None, "the request names an order and a customer"
    order_id, customer_id = found.groups()
    results = [str(m.get("content")) for m in request.messages if m.get("role") == "tool"]
    if not results:
        return dory.ChatReply(
            tool_calls=(
                dory.ToolCallReply("read_order", {"order_id": order_id}),
                dory.ToolCallReply("read_refund_total", {"customer_id": customer_id}),
            )
        )
    if len(results) == 2:
        order, total = ast.literal_eval(results[0]), int(results[1])
        amount = max(0, min(order["amount_cents"], CAP_CENTS - total))
        arguments = {"customer_id": customer_id, "amount_cents": amount}
        return dory.ChatReply(tool_calls=(dory.ToolCallReply("create_refund", arguments),))
    refund = ast.literal_eval(results[2])
    return json.dumps({"amount_cents": refund["amount_cents"]})
