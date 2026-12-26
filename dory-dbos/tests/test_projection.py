"""LangChain's messages and a chat model as arguments and results of DBOS steps,
through a deviation and a repair, on SQLite and PostgreSQL. The rules for these
objects are dory-langgraph's (dory_langgraph/langchain.py), and so are their
own tests; without that package this file is skipped.
"""

from __future__ import annotations

import uuid
from typing import Any, Optional

import pytest
import sqlalchemy as sa

langchain = pytest.importorskip("dory_langgraph.langchain")

from langchain_core.callbacks import BaseCallbackHandler  # noqa: E402
from langchain_core.language_models.chat_models import BaseChatModel  # noqa: E402
from langchain_core.messages import (  # noqa: E402
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
)
from langchain_core.outputs import ChatGeneration, ChatResult  # noqa: E402
from pydantic import SecretStr  # noqa: E402

from conftest import Business  # noqa: E402
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource  # noqa: E402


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


def test_chat_steps_through_a_repair(dbos: None, business: Business) -> None:
    langchain.register()
    refunds = f"{business.prefix}refunds"
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {refunds} (workflow_id text PRIMARY KEY, amount_cents int)")
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
    ds = SQLAlchemyDatasource.create(business.url)
    llm = EchoChat(model="m1", api_key=SecretStr("sk-test"), callbacks=[Noisy()])
    calls: list[str] = []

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
        return str(second.content)

    DBOS.launch()
    with SetWorkflowID(f"wf-{uuid.uuid4().hex[:8]}"):
        assert agent() == "m1: Total so far: 40000"
    # Outside V the model was asked twice, with 10000 in the second question. In
    # V that question had 40000: the repair claimed the first answer (the same
    # model, the same messages after projection) and asked again.
    assert calls == ["Refund o-42?", "Total so far: 10000", "Total so far: 40000"]
