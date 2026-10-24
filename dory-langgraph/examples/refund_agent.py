"""The refund agent of design §5 as a LangGraph graph that Dory runs: each
invoke commits once, like one database transaction, or not at all.

LangGraph hosts Dory here beside DBOS, not through it; dory-dbos has the
same agent written for DBOS. Compared with a plain LangGraph graph, three
things differ: the nodes that use the database are marked "db" in their
metadata and run their SQL through dory_langgraph.sql_session(), the nodes
that call the model are marked "compute", and the compiled graph is wrapped
by dory_langgraph.graph(...). Each marking also names the node's parents,
which is optional. In Dory's terms each db node is a db step and
each model node a compute step; decide is workflow code.

The two model nodes call a chat model through LangChain's ChatOpenAI, over
any OpenAI-compatible API. With neither DORY_LLM_BASE_URL nor an API key
set, the script starts a fake model server in this process
(dory.FakeLLMServer): the same HTTP calls, a model's latency, and the
answers of refund_model.py (propose the order's 40000, then lower it to keep
the customer's refunds within the 50000 cap).

Needs the dory and dory-langgraph packages and LangChain's OpenAI client:
pip install -e dory-core -e dory-langgraph langchain-openai. It runs on the
PostgreSQL database refund_demo, reached as psql reaches it (PGHOST, PGPORT,
PGUSER, PGPASSWORD); DORY_DATABASE_URL names another database. README.md in
this directory runs it step by step and with a real model;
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
from dory_langgraph import sql_session
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from sqlalchemy import create_engine, text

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
    """The chat model the model nodes call. Retries are left to Dory
    (compute_retry below), so the client itself does not retry."""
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


def build(llm: BaseChatModel) -> StateGraph:
    """The graph: six steps, as in the DBOS version, and decide in between."""

    def read_order(state: RefundState) -> RefundState:
        row = sql_session().execute(
            text("SELECT customer_id, amount_cents FROM orders WHERE id = :id"),
            {"id": state["order_id"]},
        ).one()
        return {"order": row._asdict()}

    # A model node's prompt is in its code, so the version Dory gives it
    # changes when the prompt changes. Its input is the state.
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

    def create_refund(state: RefundState) -> RefundState:
        sql_session().execute(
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

    def read_refund_total(state: RefundState) -> RefundState:
        total = sql_session().execute(
            text("SELECT COALESCE(SUM(amount_cents), 0) FROM refunds WHERE customer_id = :c"),
            {"c": state["customer_id"]},
        )
        return {"total_cents": int(total.scalar_one())}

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

    def decide(state: RefundState) -> RefundState:
        # The cap is a business rule: the code enforces it, whatever the model said.
        proposed = state["proposal"]["amount_cents"]
        allowed = max(0, CAP_CENTS - (state["total_cents"] - proposed))
        return {"amount_cents": min(state["decision"]["amount_cents"], allowed)}

    def adjust_refund(state: RefundState) -> RefundState:
        sql_session().execute(
            text("UPDATE refunds SET amount_cents = :a WHERE workflow_id = :w"),
            {"a": state["amount_cents"], "w": dory_langgraph.workflow_id()},
        )
        return {}

    def adjusted(state: RefundState) -> str:
        return "adjust_refund" if state["amount_cents"] != state["proposal"]["amount_cents"] else END

    # "parents" names the nodes a node reads, through the state they wrote or the
    # rows they wrote: when validate finds a deviation, repair runs again only
    # the nodes it affects. [] means none; leaving it out means every earlier node.
    builder = StateGraph(RefundState)
    builder.add_node(  # step 0
        "read_order", read_order, metadata={"dory": {"kind": "db", "parents": []}}
    )
    builder.add_node(  # step 1
        "propose_refund",
        propose_refund,
        metadata={"dory": {"kind": "compute", "parents": ["read_order"]}},
    )
    builder.add_node(  # step 2, write
        "create_refund",
        create_refund,
        metadata={"dory": {"kind": "db", "parents": ["propose_refund"]}},
    )
    builder.add_node(  # step 3
        "read_refund_total",
        read_refund_total,
        metadata={"dory": {"kind": "db", "parents": ["create_refund"]}},
    )
    builder.add_node(  # step 4
        "review_refund",
        review_refund,
        metadata={"dory": {"kind": "compute", "parents": ["propose_refund", "read_refund_total"]}},
    )
    builder.add_node("decide", decide)  # workflow code
    builder.add_node(  # step 5, write
        "adjust_refund",
        adjust_refund,
        metadata={
            "dory": {
                "kind": "db",
                "parents": ["propose_refund", "read_refund_total", "review_refund"],
            }
        },
    )
    builder.add_edge(START, "read_order")
    builder.add_edge("read_order", "propose_refund")
    builder.add_edge("propose_refund", "create_refund")
    builder.add_edge("create_refund", "read_refund_total")
    builder.add_edge("read_refund_total", "review_refund")
    builder.add_edge("review_refund", "decide")
    builder.add_conditional_edges("decide", adjusted, ["adjust_refund", END])
    builder.add_edge("adjust_refund", END)
    return builder


def create_schema(database_url: str) -> None:
    """Create the tables and the order once. A second run keeps the refunds,
    so it shows that the workflow ID returns the recorded outcome."""
    engine = create_engine(database_url)
    try:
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
    finally:
        engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(format="%(message)s")
    logging.getLogger("dory").setLevel(LOG_LEVEL)
    runtime = dory.DoryRuntime(
        {
            "database_url": DSN,
            "tenant_id": "shop",
            "max_attempts": 3,
            # Every model node is retried this way unless it has a retry_policy
            # of its own; each try counts against Dory's step budget.
            "compute_retry": {"max_attempts": 3, "interval_seconds": 1.0},
        }
    )
    runtime.migrate()  # dory_meta, on PostgreSQL
    create_schema(DSN)
    compiled = build(chat_model()).compile(checkpointer=InMemorySaver())
    agent = dory_langgraph.graph(compiled, runtime, name="refund_agent")
    result = agent.invoke(
        {"customer_id": "c-17", "order_id": "o-42"},
        {"configurable": {"thread_id": "refund-thread-1"}},
    )
    print({"amount_cents": result["amount_cents"]})
    runtime.destroy()
