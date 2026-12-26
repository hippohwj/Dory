"""What of LangChain's messages, chat models, tools and bound runnables counts
when calls are compared (dory_langgraph/langchain.py).

Two values that differ only in what a rule drops encode to the same bytes; any
kept field changes them. Messages come back as messages, built from the kept
fields.
"""

from __future__ import annotations

import uuid
from typing import Any, Optional

import pytest
from dory._codec import Canonicalizer, Projector, TaggedJsonCodec
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from pydantic import SecretStr

from dory_langgraph import langchain


@pytest.fixture
def canon() -> Canonicalizer:
    projector = Projector()
    langchain.register(projector)
    return Canonicalizer(
        TaggedJsonCodec(), projector, max_input_bytes=1 << 20, max_result_bytes=1 << 20
    )


class EchoChat(BaseChatModel):
    """A chat model that answers with its model name and the last message,
    under a new message ID and token usage each time, like a real one."""

    model: str
    temperature: float = 0.0
    api_key: Optional[SecretStr] = None
    max_retries: int = 2
    timeout: Optional[float] = None
    default_headers: Optional[dict[str, str]] = None

    @property
    def _llm_type(self) -> str:
        return "echo"

    def _generate(self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kwargs: Any) -> ChatResult:
        reply = AIMessage(
            content=f"{self.model}: {messages[-1].content}",
            id=f"run-{uuid.uuid4()}",
            response_metadata={"model": self.model, "created": str(uuid.uuid4())},
            usage_metadata={"input_tokens": 3, "output_tokens": 5, "total_tokens": 8},
        )
        return ChatResult(generations=[ChatGeneration(message=reply)])


class Noisy(BaseCallbackHandler):
    pass


def same(canon: Canonicalizer, a: Any, b: Any) -> bool:
    return canon.input_bytes([a]) == canon.input_bytes([b])


# --- messages -----------------------------------------------------------------


def test_messages_keep_their_semantic_fields_only(canon: Canonicalizer) -> None:
    call = {"name": "refund", "args": {"cents": 40000}, "id": "call_1"}
    a = AIMessage(
        content="ok", tool_calls=[call], id="run-1",
        response_metadata={"finish_reason": "tool_calls"},
        usage_metadata={"input_tokens": 1, "output_tokens": 2, "total_tokens": 3},
        additional_kwargs={"refusal": None},
    )
    b = AIMessage(content="ok", tool_calls=[call], id="run-2")
    assert same(canon, a, b)
    assert not same(canon, a, AIMessage(content="ok!", tool_calls=[call]))
    assert not same(canon, a, AIMessage(content="ok", tool_calls=[{**call, "args": {"cents": 1}}]))
    assert not same(canon, a, AIMessage(content="ok", tool_calls=[{**call, "id": "call_2"}]))
    assert not same(canon, a, HumanMessage(content="ok"))

    t = ToolMessage(content="done", tool_call_id="call_1", artifact={"raw": 1}, id="m-1")
    assert same(canon, t, ToolMessage(content="done", tool_call_id="call_1"))
    assert not same(canon, t, ToolMessage(content="done", tool_call_id="call_2"))
    assert not same(canon, t, ToolMessage(content="done", tool_call_id="call_1", status="error"))
    assert not same(canon, HumanMessage("hi", name="ann"), HumanMessage("hi", name="bob"))


def test_a_message_comes_back_as_a_message(canon: Canonicalizer) -> None:
    reply = AIMessage(
        content=[{"type": "text", "text": "refund 40000"}],
        tool_calls=[{"name": "refund", "args": {"cents": 40000}, "id": "call_1"}],
        id="run-1",
        usage_metadata={"input_tokens": 1, "output_tokens": 2, "total_tokens": 3},
    )
    data = canon.result_bytes({"reply": reply, "history": [SystemMessage("s"), HumanMessage("h")]})
    back = canon.decode(data)
    got = back["reply"]
    assert isinstance(got, AIMessage)
    assert got.content == reply.content
    assert [(c["name"], c["args"], c["id"]) for c in got.tool_calls] == [("refund", {"cents": 40000}, "call_1")]
    assert got.id is None and got.usage_metadata is None  # dropped fields stay dropped
    assert [type(m) for m in back["history"]] == [SystemMessage, HumanMessage]
    assert canon.result_bytes(back) == data  # the rebuilt value encodes the same


# --- models, tools, bindings ----------------------------------------------


def test_chat_model_configuration_without_transport_and_credentials(canon: Canonicalizer) -> None:
    a = EchoChat(
        model="m1", api_key=SecretStr("sk-1"), max_retries=5, timeout=3.0,
        default_headers={"Authorization": "Bearer x", "X-Region": "eu"},
        callbacks=[Noisy()], tags=["a"], metadata={"run": 1},
    )
    b = EchoChat(model="m1", api_key=SecretStr("sk-2"), default_headers={"X-Region": "eu"})
    assert same(canon, a, b)
    assert b"sk-" not in canon.input_bytes([a])
    assert b"Bearer" not in canon.input_bytes([a])
    assert not same(canon, a, EchoChat(model="m2", default_headers={"X-Region": "eu"}))
    assert not same(canon, a, EchoChat(model="m1", temperature=0.5, default_headers={"X-Region": "eu"}))
    assert not same(canon, a, EchoChat(model="m1", default_headers={"X-Region": "us"}))


def test_tools_by_what_the_model_sees(canon: Canonicalizer) -> None:
    @tool
    def lookup(order_id: str) -> str:
        """Look up an order."""
        return order_id

    @tool("lookup")
    def lookup_v2(order_id: str) -> str:
        """Look up an order."""
        return order_id.upper()  # another implementation

    @tool("lookup")
    def lookup_doc(order_id: str) -> str:
        """Look up an order by its ID."""
        return order_id

    assert same(canon, lookup, lookup_v2)
    assert not same(canon, lookup, lookup_doc)

    model = EchoChat(model="m1")
    bound = model.bind(tools=[lookup], tool_choice="auto")
    assert same(canon, bound, EchoChat(model="m1").bind(tools=[lookup_v2], tool_choice="auto").with_config(callbacks=[Noisy()]))
    assert not same(canon, bound, model.bind(tools=[lookup_doc], tool_choice="auto"))
    assert not same(canon, bound, model.bind(tools=[lookup], tool_choice="lookup"))


def test_an_application_rule_wins(canon: Canonicalizer) -> None:
    canon.projector.register(HumanMessage, lambda m: {"just": m.content})
    assert canon.decode(canon.result_bytes(HumanMessage("hi", name="ann"))) == {"just": "hi"}
