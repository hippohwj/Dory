"""The ways an application calls a model from dory_langgraph.model(): a
streamed response, with LangChain's callbacks, a structured output, a limited
rate, a cached response; what of a call is its request; and what is refused.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Iterator
from typing import Any, Optional, TypedDict

import pytest
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.caches import InMemoryCache
from langchain_core.globals import set_llm_cache
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGenerationChunk
from langchain_core.rate_limiters import BaseRateLimiter
from langgraph.graph import START, StateGraph
from pydantic import BaseModel, Field

import dory
import dory_langgraph
from conftest import Business, Events, Scripted
from dory import Dory, DoryError, Reason


class State(TypedDict, total=False):
    question: str
    answer: Any


Invoke = Callable[..., Any]


@pytest.fixture
def invoke(core: Dory, tenant: str, glue_code_in_v: None) -> Invoke:
    """Invoke a Dory graph of one node, which answers a question. V runs the
    node too."""

    def invoke(answer: Callable[[str], Any], config: Any = None, plain: bool = False) -> Any:
        builder = StateGraph(State)
        builder.add_node("ask", lambda state: {"answer": answer(state["question"])})
        builder.add_edge(START, "ask")
        compiled = builder.compile()
        agent: Any = compiled if plain else dory_langgraph.graph(compiled, core, tenant_id=tenant)
        return agent.invoke({"question": "How much?"}, config)["answer"]

    return invoke


class Streaming(Scripted):
    """Scripted, a word a chunk."""

    streamed: list[str] = Field(default_factory=list, exclude=True)

    def _stream(self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> Iterator[Any]:
        for word in self._generate(messages, **kwargs).generations[0].message.content.split(" "):
            self.streamed.append(word)
            chunk = ChatGenerationChunk(message=AIMessageChunk(word + " "))
            if run_manager is not None:
                run_manager.on_llm_new_token(word, chunk=chunk)
            yield chunk


def test_the_model_stays_what_it_is() -> None:
    fake = Scripted(answer=lambda messages: "yes", tags=["mine"])
    llm = dory_langgraph.model(fake)
    assert type(llm).__name__ == "Scripted" and isinstance(llm, Scripted)
    assert llm.tags == ["mine", "dory"] and fake.tags == ["mine"]
    assert dory_langgraph.model(llm) is llm
    # Outside a Dory graph it does what the given one does.
    assert llm.invoke("a").content == "yes" and [c.content for c in llm.stream("a")] == ["yes"]
    assert asyncio.run(llm.ainvoke("a")).content == "yes"
    streaming = dory_langgraph.model(Streaming(answer=lambda messages: "one two"))
    assert [c.content for c in streaming.stream("a") if c.content] == ["one ", "two "]
    with pytest.raises(TypeError, match="before bind_tools"):
        dory_langgraph.model(fake.bind(stop=["x"]))  # type: ignore[type-var]


def test_a_streamed_response_comes_whole(business: Business, invoke: Invoke) -> None:
    fake = Streaming(answer=lambda messages: "it is 40000")
    llm = dory_langgraph.model(fake)
    chunks: list[int] = []

    def answer(question: str) -> str:
        found = [chunk.content for chunk in llm.stream(question) if chunk.content]
        chunks.append(len(found))
        return "".join(found)

    assert invoke(answer) == "it is 40000 "
    assert fake.streamed == ["it", "is", "40000"]  # streamed once, from the model
    assert chunks == [1, 1]  # and one chunk for the node, outside V and in V


def test_callbacks_see_the_runs_outside_v(business: Business, invoke: Invoke) -> None:
    seen: list[str] = []

    class Watch(BaseCallbackHandler):
        def on_chat_model_start(self, *args: Any, **kwargs: Any) -> None:
            seen.append("start")

        def on_llm_end(self, response: Any, **kwargs: Any) -> None:
            seen.append(f"end {response.generations[0][0].message.usage_metadata['total_tokens']}")

    llm = dory_langgraph.model(Scripted(answer=lambda messages: "yes"))
    assert invoke(lambda question: llm.invoke(question).content, {"callbacks": [Watch()]}) == "yes"
    assert seen == ["start", "end 15"]


class Refund(BaseModel):
    amount_cents: int


@pytest.mark.parametrize("method", ["json_schema", "function_calling", "json_mode"])
def test_a_structured_output(business: Business, invoke: Invoke, method: str) -> None:
    langchain_openai = pytest.importorskip("langchain_openai")

    def respond(request: dory.ChatRequest) -> Any:
        if request.body.get("tools"):
            return dory.ChatReply(tool_calls=(dory.ToolCallReply("Refund", {"amount_cents": 40000}),))
        return json.dumps({"amount_cents": 40000})

    server = dory.FakeLLMServer(respond, latency_seconds=(0.0, 0.01)).start()
    llm = dory_langgraph.model(
        langchain_openai.ChatOpenAI(model="m1", base_url=server.base_url, api_key="fake", max_retries=0)
    )
    structured = llm.with_structured_output(Refund, method=method)
    kinds: list[type] = []

    def answer(question: str) -> int:
        found = structured.invoke(question)
        kinds.append(type(found))
        return found.amount_cents  # type: ignore[union-attr,no-any-return]

    try:
        assert invoke(answer) == 40000
        assert len(server.requests) == 1 and kinds == [Refund, Refund]
    finally:
        server.stop()


def test_a_rate_limiter_waits_for_the_model_only(business: Business, invoke: Invoke) -> None:
    class Limiter(BaseRateLimiter):
        waits = 0

        def acquire(self, *, blocking: bool = True) -> bool:
            Limiter.waits += 1
            return True

        async def aacquire(self, *, blocking: bool = True) -> bool:
            return self.acquire()

    llm = dory_langgraph.model(Scripted(answer=lambda messages: "yes", rate_limiter=Limiter()))
    assert invoke(lambda question: llm.invoke(question).content) == "yes"
    assert Limiter.waits == 1  # none in V
    assert invoke(lambda question: llm.invoke(question).content, plain=True) == "yes"
    assert Limiter.waits == 2


def test_a_cached_response_is_not_used(business: Business, invoke: Invoke) -> None:
    fake = Scripted(answer=lambda messages: "yes")
    llm = dory_langgraph.model(fake)
    set_llm_cache(InMemoryCache())
    try:
        for asked in (1, 2):
            assert invoke(lambda question: llm.invoke(question).content) == "yes"
            assert len(fake.asked) == asked
    finally:
        set_llm_cache(None)


@pytest.mark.usefixtures("glue_code_in_v")
@pytest.mark.parametrize(
    ("changed", "asked"),
    [
        ({}, 1),
        ({"id": "another"}, 1),
        ({"artifact": {"rows": 7}}, 1),
        ({"content": "7"}, 2),
        ({"status": "error"}, 2),
        ({"additional_kwargs": {"cache_control": "x"}}, 2),
    ],
)
def test_what_of_a_message_is_the_request(
    business: Business, core: Dory, tenant: str, changed: dict[str, Any], asked: int
) -> None:
    """The second run of the graph sends another message. V asks the model
    again only when it is one a model would read otherwise."""
    fake, runs = Scripted(answer=lambda messages: "yes"), []
    llm = dory_langgraph.model(fake)

    def ask(state: State) -> State:
        runs.append(1)
        given = {"content": "6", "tool_call_id": "c1", "id": "m1", **(changed if len(runs) > 1 else {})}
        return {"answer": llm.invoke([HumanMessage("a"), ToolMessage(**given)]).content}

    builder = StateGraph(State)
    builder.add_node("ask", ask)
    builder.add_edge(START, "ask")
    dory_langgraph.graph(builder.compile(), core, tenant_id=tenant).invoke({"question": "a"})
    assert len(fake.asked) == asked


@pytest.mark.usefixtures("glue_code_in_v")
@pytest.mark.parametrize("changed", ["model", "stop", "tools", "temperature"])
def test_every_argument_is_the_request(business: Business, core: Dory, tenant: str, changed: str) -> None:
    langchain_openai = pytest.importorskip("langchain_openai")
    server = dory.FakeLLMServer(lambda request: "yes", latency_seconds=(0.0, 0.01)).start()
    runs: list[int] = []

    def tool(description: str) -> dict[str, Any]:
        return {"type": "function", "function": {"name": "t", "description": description, "parameters": {}}}

    def ask(state: State) -> State:
        runs.append(1)
        new = len(runs) > 1
        llm = dory_langgraph.model(
            langchain_openai.ChatOpenAI(
                model="m2" if new and changed == "model" else "m1",
                temperature=0.5 if new and changed == "temperature" else 0,
                base_url=server.base_url, api_key="fake", max_retries=0,
            )
        )
        tools = [tool("new" if new and changed == "tools" else "old")]
        stop = ["end"] if new and changed == "stop" else None
        return {"answer": llm.bind_tools(tools).invoke("a", stop=stop).content}

    builder = StateGraph(State)
    builder.add_node("ask", ask)
    builder.add_edge(START, "ask")
    try:
        dory_langgraph.graph(builder.compile(), core, tenant_id=tenant).invoke({"question": "a"})
        assert len(server.requests) == 2
    finally:
        server.stop()


def test_what_a_model_call_refuses(business: Business, invoke: Invoke, events: Events) -> None:
    langchain_openai = pytest.importorskip("langchain_openai")
    llm = dory_langgraph.model(Scripted(answer=lambda messages: "yes"))
    openai: Any = lambda **options: dory_langgraph.model(  # noqa: E731
        langchain_openai.ChatOpenAI(model="m1", base_url="http://127.0.0.1:9", api_key="fake", max_retries=0, **options)
    )
    for call, why in (
        (lambda: asyncio.run(llm.ainvoke("a")), "async call"),
        (lambda: openai(use_previous_response_id=True).invoke("a"), "server"),
        (lambda: openai().invoke("a", previous_response_id="resp_1"), "server"),
        (lambda: Scripted(answer=lambda messages: "yes").invoke("a"), "not wrapped"),
        (lambda: Scripted(answer=lambda messages: "yes").bind(stop=["x"]).invoke("a"), "not wrapped"),
    ):

        def caught(question: str, call: Any = call) -> Optional[str]:
            try:
                call()
            except DoryError:  # catching it does not help
                pass
            return "went on"

        with pytest.raises(DoryError, match=why) as failed:
            invoke(caught)
        assert failed.value.reason is Reason.UNSUPPORTED


def test_the_whole_response_is_kept(business: Business, invoke: Invoke) -> None:
    llm = dory_langgraph.model(Scripted(answer=lambda messages: [("look", {"n": 1})]))
    kept: list[AIMessage] = []

    def answer(question: str) -> str:
        message = llm.invoke(question)
        kept.append(message)
        return message.tool_calls[0]["name"]

    assert invoke(answer) == "look"
    outside, in_v = kept
    assert outside.tool_calls == in_v.tool_calls and outside.usage_metadata == in_v.usage_metadata != None  # noqa: E711
