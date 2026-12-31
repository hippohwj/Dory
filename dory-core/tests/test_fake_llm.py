"""dory.FakeLLMServer, the chat completions server of the tests and examples: the
openai client reads its answers, a latency from the given range comes first, and
fail_next() answers with an HTTP error such as 429. No database is needed; two
tests need the openai package."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator

import httpx
import pytest

import dory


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
