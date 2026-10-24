"""The model's answers to the refund agent's prompts, scripted for the fake
model server (dory.FakeLLMServer), and that server.

It reads the JSON the agent sends in its user message, as a model would, and
answers in the format the prompts ask for: a proposal is the order's amount;
a review lowers the proposal so that the customer's refunds stay within the
cap. A real model given the same prompts is expected to answer the same.
"""

from __future__ import annotations

import json

from dbos import dory


def answer(request: dory.ChatRequest) -> str:
    data = json.loads(request.last("user"))
    if "order" in data:
        amount = data["order"]["amount_cents"]
    else:
        proposal = data["proposal"]["amount_cents"]
        others = data["refunds_total_cents"] - proposal
        amount = max(0, min(proposal, data["cap_cents"] - others))
    return json.dumps({"amount_cents": amount})


def fake_server(latency_seconds: tuple[float, float]) -> dory.FakeLLMServer:
    """A fake model server in this process, started, that gives these
    answers after a latency drawn from latency_seconds."""
    return dory.FakeLLMServer(answer, latency_seconds=latency_seconds).start()
