"""P4: semantic projection (design §7.2) of LangChain's messages, chat
models, tools and bound runnables, and of pydantic model classes.

Two values that differ only in what the projection drops encode to the same
bytes; any kept field changes them. Messages come back to the workflow
function as messages, built from the kept fields. The end-to-end test runs a
LangChain chat model in compute steps through a deviation and a repair, on
SQLite and PostgreSQL.
"""

from __future__ import annotations

import uuid
from typing import Any, Optional

import pytest
import sqlalchemy as sa

langchain_core = pytest.importorskip("langchain_core")

from langchain_core.callbacks import BaseCallbackHandler  # noqa: E402
from langchain_core.language_models.chat_models import BaseChatModel  # noqa: E402
from langchain_core.messages import (  # noqa: E402
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.outputs import ChatGeneration, ChatResult  # noqa: E402
from langchain_core.tools import tool  # noqa: E402
from pydantic import BaseModel, SecretStr  # noqa: E402

from conftest import Business  # noqa: E402
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource  # noqa: E402
from dory._codec import Canonicalizer, Projector, TaggedJsonCodec  # noqa: E402
from dory import _runtime  # noqa: E402


@pytest.fixture
def canon() -> Canonicalizer:
    return Canonicalizer(
        TaggedJsonCodec(), Projector(), max_input_bytes=1 << 20, max_result_bytes=1 << 20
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
    return canon.input_bytes((a,), {}) == canon.input_bytes((b,), {})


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


# --- models, tools, bindings, schemas ----------------------------------------------


def test_chat_model_configuration_without_transport_and_credentials(canon: Canonicalizer) -> None:
    a = EchoChat(
        model="m1", api_key=SecretStr("sk-1"), max_retries=5, timeout=3.0,
        default_headers={"Authorization": "Bearer x", "X-Region": "eu"},
        callbacks=[Noisy()], tags=["a"], metadata={"run": 1},
    )
    b = EchoChat(model="m1", api_key=SecretStr("sk-2"), default_headers={"X-Region": "eu"})
    assert same(canon, a, b)
    assert b"sk-" not in canon.input_bytes((a,), {})
    assert b"Bearer" not in canon.input_bytes((a,), {})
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


def test_pydantic_model_classes_by_their_schema(canon: Canonicalizer) -> None:
    class Decision(BaseModel):
        amount_cents: int

    class Decision2(BaseModel):
        amount_cents: int

    class Other(BaseModel):
        amount_cents: str

    Decision2.__name__ = "Decision"
    assert same(canon, Decision, Decision2)
    assert not same(canon, Decision, Other)


def test_an_application_rule_wins(canon: Canonicalizer) -> None:
    canon.projector.register(HumanMessage, lambda m: {"just": m.content})
    assert canon.decode(canon.result_bytes(HumanMessage("hi", name="ann"))) == {"just": "hi"}


# --- end to end: a chat model in compute steps, through a repair --------------------


def test_chat_steps_through_a_repair(dbos: None, business: Business) -> None:
    refunds = f"{business.prefix}refunds"
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {refunds} (workflow_id text PRIMARY KEY, amount_cents int)")
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
    ds = SQLAlchemyDatasource.create(business.url)
    llm = EchoChat(model="m1", api_key=SecretStr("sk-test"), callbacks=[Noisy()])
    calls: list[str] = []
    lineage: list[Any] = []

    @DBOS.step(dory={"version": "chat-v1"})
    def chat(model: EchoChat, messages: list[BaseMessage]) -> AIMessage:
        calls.append(str(messages[-1].content))
        if len(calls) == 2:  # meanwhile another workflow commits a refund
            with business.engine.begin() as conn:
                conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('other', 30000)")
        return model.invoke(messages)

    @ds.transaction()
    def total() -> int:
        return int(ds.sql_session().execute(sa.text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one())

    @DBOS.workflow(dory=True)
    def agent() -> str:
        messages: list[BaseMessage] = [SystemMessage("You review refunds."), HumanMessage("Refund o-42?")]
        first = chat(llm, messages)
        assert isinstance(first, AIMessage)  # a message, not a dict
        messages += [first, HumanMessage(f"Total so far: {total()}")]
        second = chat(llm, messages)
        # A message's fields count as coming from its step; a new message,
        # which shares constants with both, comes from none.
        steps = [{k.step_id for k in _runtime.sources_of(v)} for v in (first.content, AIMessage(content="x"))]
        lineage.append(steps)
        return str(second.content)

    DBOS.launch()
    with SetWorkflowID(f"wf-{uuid.uuid4().hex[:8]}"):
        assert agent() == "m1: Total so far: 40000"
    # prepare asked twice and read 10000; validate missed at total(); repair
    # claimed the first answer (same model, same messages after projection)
    # and asked the second question again with 40000.
    assert calls == ["Refund o-42?", "Total so far: 10000", "Total so far: 40000"]
    assert lineage[-1] == [{0}, set()]
