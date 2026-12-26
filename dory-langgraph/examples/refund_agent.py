"""The refund agent as a LangGraph graph that Dory runs: each invoke commits
once, like one database transaction, or not at all.

Compared with a plain LangGraph graph, three things differ: the functions that
use the database are marked @db_step, the model is wrapped by
dory_langgraph.model(...), and the compiled graph by dory_langgraph.graph(...).
In Dory's terms each call of such a function is a Data call and each call of the
model a Reason call; the rest of the graph is workflow code.

The model is LangChain's ChatOpenAI, over any OpenAI-compatible API. With
neither DORY_LLM_BASE_URL nor an API key set, the script starts a fake model
server in this process (dory.FakeLLMServer): the same HTTP calls, a model's
latency, and the answers of refund_model.py (propose the order's 40000, then
lower it to keep the customer's refunds within the 50000 cap).

Needs the dory, toolspec and dory-langgraph packages and LangChain's OpenAI
client: pip install -e dory-core -e toolspec -e dory-langgraph langchain-openai.
It runs on the PostgreSQL database refund_demo, reached as psql reaches it
(PGHOST, PGPORT, PGUSER, PGPASSWORD); DORY_DATABASE_URL names another database.
README.md in this directory runs it step by step and with a real model;
DORY_LOG_LEVEL=DEBUG shows what Dory does.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any, TypedDict

import dory
import dory_langgraph
import refund_model
from dory_langgraph import db_step
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

CAP_CENTS = 50_000
# The business database: by default refund_demo, on the server and as the user
# that PGHOST, PGPORT, PGUSER and PGPASSWORD (or ~/.pgpass) give, as for psql.
DSN = os.environ.get("DORY_DATABASE_URL", "postgresql+psycopg:///refund_demo")
LOG_LEVEL = os.environ.get("DORY_LOG_LEVEL", "INFO")  # DEBUG shows what each attempt does

# The model: an OpenAI-compatible chat completions API.
LLM_BASE_URL = os.environ.get("DORY_LLM_BASE_URL")  # unset: OpenAI, or the fake server
LLM_API_KEY = os.environ.get("DORY_LLM_API_KEY") or os.environ.get("OPENAI_API_KEY")
LLM_MODEL = os.environ.get("DORY_LLM_MODEL", "gpt-5.4-mini")
FAKE_LLM_LATENCY = os.environ.get("DORY_FAKE_LLM_LATENCY", "0.5,1.5")  # seconds, low,high


class RefundState(TypedDict, total=False):
    customer_id: str
    order_id: str
    order: dict[str, Any]
    proposal: dict[str, int]
    total_cents: int
    decision: dict[str, int]
    amount_cents: int


def chat_model() -> ChatOpenAI:
    """The application's chat model. The nodes' retry_policy tries a call
    again, so the client itself does not."""
    base_url, api_key = LLM_BASE_URL, LLM_API_KEY
    if base_url is None and api_key is None:
        low, high = (float(s) for s in FAKE_LLM_LATENCY.split(","))
        server = dory.FakeLLMServer(refund_model.answer, latency_seconds=(low, high)).start()
        base_url, api_key = server.base_url, "fake"
    return ChatOpenAI(
        model=LLM_MODEL, base_url=base_url, api_key=api_key or "unused", timeout=60, max_retries=0
    )


def parse_amount(content: Any, most: int) -> dict[str, int]:
    """The model's reply as {"amount_cents": n} with 0 <= n <= most. Any other
    reply raises, and the node tries again."""
    reply = str(content).strip().removeprefix("```json").removesuffix("```").strip()
    amount = json.loads(reply).get("amount_cents")
    if not isinstance(amount, int) or isinstance(amount, bool) or not 0 <= amount <= most:
        raise ValueError(f"the model answered {content!r}")
    return {"amount_cents": amount}


def build(llm: BaseChatModel, engine: Engine) -> StateGraph:
    """The graph. llm comes from dory_langgraph.model()."""

    @db_step
    def read_order(state: RefundState) -> RefundState:
        with Session(engine) as session:
            row = session.execute(
                text("SELECT customer_id, amount_cents FROM orders WHERE id = :id"),
                {"id": state["order_id"]},
            ).one()
        return {"order": row._asdict()}

    def propose_refund(state: RefundState) -> RefundState:
        order = state["order"]
        reply = llm.invoke(
            [
                SystemMessage(
                    "You are a refund agent. Propose a refund for the order. "
                    'Reply with JSON only: {"amount_cents": <integer>}.'
                ),
                HumanMessage(json.dumps({"order": order}, sort_keys=True)),
            ]
        )
        return {"proposal": parse_amount(reply.content, order["amount_cents"])}

    @db_step
    def create_refund(state: RefundState) -> RefundState:
        with Session(engine) as session, session.begin():
            session.execute(
                text(
                    "INSERT INTO refunds (workflow_id, customer_id, amount_cents)"
                    " VALUES (:w, :c, :a)"
                ),
                {
                    "w": dory_langgraph.workflow_id(),
                    "c": state["customer_id"],
                    "a": state["proposal"]["amount_cents"],
                },
            )
        return {}

    @db_step
    def read_refund_total(state: RefundState) -> RefundState:
        with Session(engine) as session:
            total = session.execute(
                text("SELECT COALESCE(SUM(amount_cents), 0) FROM refunds WHERE customer_id = :c"),
                {"c": state["customer_id"]},
            ).scalar_one()
        return {"total_cents": int(total)}

    def review_refund(state: RefundState) -> RefundState:
        proposal = state["proposal"]
        reply = llm.invoke(
            [
                SystemMessage(
                    "You review a proposed refund. The customer's refunds, this one "
                    "included, must stay within the cap; lower the amount if they "
                    'do not. Reply with JSON only: {"amount_cents": <integer>}.'
                ),
                HumanMessage(
                    json.dumps(
                        {
                            "proposal": proposal,
                            "refunds_total_cents": state["total_cents"],
                            "cap_cents": CAP_CENTS,
                        },
                        sort_keys=True,
                    )
                ),
            ]
        )
        return {"decision": parse_amount(reply.content, proposal["amount_cents"])}

    # The cap is a business rule: the code enforces it, whatever the model said.
    def apply_cap(state: RefundState) -> RefundState:
        proposed = state["proposal"]["amount_cents"]
        allowed = max(0, CAP_CENTS - (state["total_cents"] - proposed))
        return {"amount_cents": min(state["decision"]["amount_cents"], allowed)}

    @db_step
    def adjust_refund(state: RefundState) -> RefundState:
        with Session(engine) as session, session.begin():
            session.execute(
                text("UPDATE refunds SET amount_cents = :a WHERE workflow_id = :w"),
                {"a": state["amount_cents"], "w": dory_langgraph.workflow_id()},
            )
        return {}

    def adjusted(state: RefundState) -> str:
        return "adjust_refund" if state["amount_cents"] != state["proposal"]["amount_cents"] else END

    # An API error, such as a rate limit, and a reply that is no amount.
    retry = RetryPolicy(max_attempts=3, initial_interval=1.0, retry_on=Exception)
    builder = StateGraph(RefundState)
    builder.add_node("read_order", read_order)  # call 0
    builder.add_node("propose_refund", propose_refund, retry_policy=retry)  # call 1
    builder.add_node("create_refund", create_refund)  # call 2, write
    builder.add_node("read_refund_total", read_refund_total)  # call 3
    builder.add_node("review_refund", review_refund, retry_policy=retry)  # call 4
    builder.add_node("apply_cap", apply_cap)  # workflow code
    builder.add_node("adjust_refund", adjust_refund)  # call 5, write
    builder.add_edge(START, "read_order")
    builder.add_edge("read_order", "propose_refund")
    builder.add_edge("propose_refund", "create_refund")
    builder.add_edge("create_refund", "read_refund_total")
    builder.add_edge("read_refund_total", "review_refund")
    builder.add_edge("review_refund", "apply_cap")
    builder.add_conditional_edges("apply_cap", adjusted, ["adjust_refund", END])
    builder.add_edge("adjust_refund", END)
    return builder


def create_schema(engine: Engine) -> None:
    """Create the tables and the order once. A second run keeps the refunds,
    so it shows that the workflow ID returns the recorded output."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY,"
                " customer_id TEXT NOT NULL, amount_cents INTEGER NOT NULL)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS refunds (workflow_id TEXT PRIMARY KEY,"
                " customer_id TEXT NOT NULL, amount_cents INTEGER NOT NULL)"
            )
        )
        conn.execute(
            text("INSERT INTO orders VALUES ('o-42', 'c-17', 40000) ON CONFLICT DO NOTHING")
        )


if __name__ == "__main__":
    logging.basicConfig(format="%(message)s")
    logging.getLogger("dory").setLevel(LOG_LEVEL)
    engine = create_engine(DSN)
    create_schema(engine)
    llm = dory_langgraph.model(chat_model())
    compiled = build(llm, engine).compile(checkpointer=InMemorySaver())
    agent = dory_langgraph.graph(compiled, engine, tenant_id="shop", name="refund_agent")
    result = agent.invoke(
        {"customer_id": "c-17", "order_id": "o-42"},
        {"configurable": {"thread_id": "refund-thread-1"}},
    )
    print({"amount_cents": result["amount_cents"]})
    agent.close()
