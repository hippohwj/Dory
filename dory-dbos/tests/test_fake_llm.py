"""dory.FakeLLMServer, and Dory workflows whose steps call a chat
model over HTTP through LangChain's ChatOpenAI.

The server answers the OpenAI Chat Completions API: the openai SDK and
ChatOpenAI read its answers, a latency from the given range comes first,
and fail_next() answers with an HTTP error such as 429. In a Dory workflow
the server's request log shows what Dory asks the model: validate takes the
recorded answers without a request, repair asks again only from the
deviation on, and a rate-limited try is retried by the step's retry options
and counts against the step budget. The workflow tests run on SQLite and
PostgreSQL; the client tests need openai and langchain-openai, those with ChatOpenAI
also dory-langgraph.
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
import sqlalchemy as sa

from conftest import Business, Events, in_order
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource, dory


def echo(request: dory.ChatRequest) -> str:
    return f"{request.model}: {request.last()}"


@pytest.fixture
def server() -> Iterator[dory.FakeLLMServer]:
    with dory.FakeLLMServer(echo, latency_seconds=(0.0, 0.01)) as s:
        yield s


def chat(server: dory.FakeLLMServer, content: str, model: str = "m1") -> httpx.Response:
    return httpx.post(
        f"{server.base_url}/chat/completions",
        json={"model": model, "messages": [{"role": "system", "content": "Be brief."}, {"role": "user", "content": content}]},
        timeout=10,
    )


# --- the server ------------------------------------------------------------------------


def test_it_answers_the_chat_completions_api(server: dory.FakeLLMServer) -> None:
    response = chat(server, "Refund o-42?")
    assert response.status_code == 200
    body = response.json()
    assert body["object"] == "chat.completion" and body["model"] == "m1"
    [choice] = body["choices"]
    assert choice["message"] == {"role": "assistant", "content": "m1: Refund o-42?", "refusal": None}
    assert choice["finish_reason"] == "stop"
    assert body["usage"]["total_tokens"] == body["usage"]["prompt_tokens"] + body["usage"]["completion_tokens"]
    [request] = server.requests
    assert request.last("system") == "Be brief." and request.last() == "Refund o-42?"
    assert httpx.get(f"{server.base_url}/models").json()["data"][0]["id"] == "m1"


def test_a_latency_from_the_range_comes_first() -> None:
    with dory.FakeLLMServer(echo, latency_seconds=(0.3, 0.4)) as server:
        start = time.monotonic()
        assert chat(server, "hi").status_code == 200
        assert 0.3 <= time.monotonic() - start < 3


def test_fail_next_answers_with_an_error(server: dory.FakeLLMServer) -> None:
    server.fail_next(2, 429)
    first, second, third = (chat(server, f"try {n}") for n in (1, 2, 3))
    assert (first.status_code, second.status_code, third.status_code) == (429, 429, 200)
    assert first.json()["error"]["code"] == "rate_limit_exceeded"
    assert first.headers["Retry-After"] == "1"
    assert len(server.requests) == 3  # failed ones included


def test_an_error_in_respond_is_a_server_error() -> None:
    def broken(request: dory.ChatRequest) -> str:
        raise RuntimeError("no answer")

    with dory.FakeLLMServer(broken, latency_seconds=(0, 0)) as server:
        response = chat(server, "hi")
    assert response.status_code == 500
    assert response.json()["error"]["message"] == "RuntimeError: no answer"


def test_the_openai_client_reads_its_answers(server: dory.FakeLLMServer) -> None:
    openai = pytest.importorskip("openai")
    client = openai.OpenAI(base_url=server.base_url, api_key="fake", max_retries=0)
    completion = client.chat.completions.create(
        model="m2", messages=[{"role": "user", "content": "Refund o-42?"}]
    )
    assert completion.choices[0].message.content == "m2: Refund o-42?"
    server.fail_next(1, 429)
    with pytest.raises(openai.RateLimitError):
        client.chat.completions.create(model="m2", messages=[{"role": "user", "content": "again"}])


def test_a_reply_can_call_tools() -> None:
    openai = pytest.importorskip("openai")

    def lookup(request: dory.ChatRequest) -> dory.ChatReply:
        return dory.ChatReply(
            tool_calls=(
                dory.ToolCallReply("get_order", {"order_id": "o-42"}, id="call_1"),
                dory.ToolCallReply("get_customer", {"customer_id": "c-7"}),
            )
        )

    with dory.FakeLLMServer(lookup, latency_seconds=(0, 0)) as server:
        client = openai.OpenAI(base_url=server.base_url, api_key="fake", max_retries=0)
        completion = client.chat.completions.create(
            model="m3", messages=[{"role": "user", "content": "Refund o-42?"}]
        )
    [choice] = completion.choices
    assert choice.finish_reason == "tool_calls" and choice.message.content is None
    first, second = choice.message.tool_calls
    assert (first.id, first.function.name) == ("call_1", "get_order")
    assert json.loads(first.function.arguments) == {"order_id": "o-42"}
    assert second.function.name == "get_customer" and second.id.startswith("call_")


# --- Dory workflows calling a chat model over HTTP ------------------------------------------


def refund_review(request: dory.ChatRequest) -> str:
    """A reviewer model: approves within the cap, from the JSON it is sent."""
    data = json.loads(request.last())
    return json.dumps({"amount_cents": min(data["amount_cents"], 50_000 - data["others_cents"])})


def test_a_chat_model_through_a_repair(dbos: None, business: Business, events: Events) -> None:
    langchain_openai = pytest.importorskip("langchain_openai")
    langchain = pytest.importorskip("dory_langgraph.langchain")
    from langchain_core.messages import HumanMessage

    langchain.register()

    refunds = f"{business.prefix}refunds"
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {refunds} (workflow_id text PRIMARY KEY, amount_cents int)")
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
    ds = SQLAlchemyDatasource.create(business.url)
    server = dory.FakeLLMServer(refund_review, latency_seconds=(0.01, 0.05)).start()
    llm = langchain_openai.ChatOpenAI(model="m1", base_url=server.base_url, api_key="fake", max_retries=0)

    @DBOS.step(dory=True)
    def review(model: Any, amount_cents: int, others_cents: int) -> int:
        if len(server.requests) == 1:  # meanwhile another workflow commits a refund
            with business.engine.begin() as conn:
                conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('other', 30000)")
        payload = json.dumps({"amount_cents": amount_cents, "others_cents": others_cents})
        return int(json.loads(model.invoke([HumanMessage(payload)]).content)["amount_cents"])

    @ds.transaction()
    def others() -> int:
        return int(ds.sql_session().execute(sa.text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one())

    @DBOS.workflow(dory=True)
    def agent() -> list[int]:
        first = review(llm, 20000, 0)
        return [first, review(llm, 20000, others())]

    DBOS.launch()
    wid = f"wf-{uuid.uuid4().hex[:8]}"
    try:
        with SetWorkflowID(wid):
            assert agent() == [20000, 10000]
    finally:
        server.stop()
    # Outside V the model was asked twice (others 10000). In V nothing was asked,
    # and the second request had changed: the repair claimed the first answer and
    # asked again (40000).
    asked = [json.loads(r.last())["others_cents"] for r in server.requests]
    assert asked == [0, 10000, 40000]
    story = events.of(wid, strip=f"{test_a_chat_model_through_a_repair.__name__}.<locals>.")
    assert in_order(
        story,
        ["VALIDATE changed 1:others: recorded 10000, now 40000", "REPAIR claim 0:review", "committed in attempt 2"],
    ), story


def test_a_rate_limited_try_is_tried_again(dbos: None, business: Business, events: Events) -> None:
    langchain_openai = pytest.importorskip("langchain_openai")
    langchain = pytest.importorskip("dory_langgraph.langchain")
    from langchain_core.messages import HumanMessage

    langchain.register()

    server = dory.FakeLLMServer(echo, latency_seconds=(0.01, 0.02)).start()
    server.fail_next(1, 429)
    llm = langchain_openai.ChatOpenAI(model="m1", base_url=server.base_url, api_key="fake", max_retries=0)

    @DBOS.step(dory=True, retries_allowed=True, max_attempts=3, interval_seconds=0.01)
    def ask(model: Any, question: str) -> str:
        return str(model.invoke([HumanMessage(question)]).content)

    @DBOS.workflow(dory=True)
    def agent() -> str:
        return ask(llm, "Refund o-42?")

    DBOS.launch()
    wid = f"wf-{uuid.uuid4().hex[:8]}"
    try:
        with SetWorkflowID(wid):
            assert agent() == "m1: Refund o-42?"
    finally:
        server.stop()
    assert len(server.requests) == 2  # the 429, then the answer; V asked nothing
    story = events.of(wid, strip=f"{test_a_rate_limited_try_is_tried_again.__name__}.<locals>.")
    assert in_order(story, ["SPECULATE execute 0:ask", "SPECULATE result 0:ask", "committed in attempt 1"]), story
    assert any("Dory LLM call: try 1 failed: " in line and "RateLimitError" in line for line in events.lines), events.lines
