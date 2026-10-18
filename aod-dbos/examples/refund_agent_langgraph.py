"""The refund agent of design §5 inside a LangGraph graph.

The AoD part is examples/refund_agent.py with LangGraphAoD in place of
DbosAoD: the same task decorators and the same body. The graph has one node,
which runs the AoD transaction and puts its committed result into the state.
stream_mode="custom" shows every AoD step as {"aod": "r1 REPAIR run 0:read_order"}.
"""

from __future__ import annotations

import os
from typing import Any, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from sqlalchemy import create_engine, text

from aod.langgraph import LangGraphAoD

CAP_CENTS = 50_000
DSN = os.environ.get("AOD_DATABASE_URL", "sqlite:///refund_business.sqlite")

engine = create_engine(DSN)
aod = LangGraphAoD(engine=engine, tenant_id="shop", max_rounds=5, executor_id="worker-1")


@aod.transaction()
def read_order(order_id: str) -> dict[str, Any]:
    row = aod.sql_session().execute(
        text("SELECT customer_id, amount_cents FROM orders WHERE id = :id"),
        {"id": order_id},
    ).one()
    return row._asdict()


@aod.compute(version="proposal-v1")
def propose_refund(order: dict[str, Any]) -> dict[str, Any]:
    return {"amount_cents": order["amount_cents"]}  # stand-in for an LLM call


@aod.transaction()
def create_refund(request_id: str, customer_id: str, amount_cents: int) -> None:
    aod.sql_session().execute(
        text(
            "INSERT INTO refunds (request_id, customer_id, amount_cents)"
            " VALUES (:r, :c, :a)"
        ),
        {"r": request_id, "c": customer_id, "a": amount_cents},
    )


@aod.transaction()
def read_refund_total(customer_id: str) -> int:
    return int(
        aod.sql_session()
        .execute(
            text(
                "SELECT COALESCE(SUM(amount_cents), 0) FROM refunds"
                " WHERE customer_id = :c"
            ),
            {"c": customer_id},
        )
        .scalar_one()
    )


@aod.compute(version="review-v1")
def review_refund(proposal: dict[str, Any], total_cents: int) -> dict[str, Any]:
    # total_cents already includes this request's own proposed refund.
    others = total_cents - proposal["amount_cents"]
    return {"amount_cents": max(0, min(proposal["amount_cents"], CAP_CENTS - others))}


@aod.transaction()
def adjust_refund(request_id: str, amount_cents: int) -> None:
    aod.sql_session().execute(
        text("UPDATE refunds SET amount_cents = :a WHERE request_id = :r"),
        {"a": amount_cents, "r": request_id},
    )


@aod.workflow()
def refund_agent(customer_id: str, order_id: str) -> dict[str, Any]:
    rid = aod.request_id()
    order = read_order(order_id)  # S1 db
    proposal = propose_refund(order)  # S2 compute
    create_refund(rid, customer_id, proposal["amount_cents"])  # S3 db, write
    total = read_refund_total(customer_id)  # S4 db
    decision = review_refund(proposal, total)  # S5 compute
    if decision["amount_cents"] != proposal["amount_cents"]:
        adjust_refund(rid, decision["amount_cents"])  # S6 db, write
    return decision


class RefundState(TypedDict, total=False):
    customer_id: str
    order_id: str
    decision: dict[str, Any]


def refund_node(state: RefundState) -> RefundState:
    # One AoD transaction per node execution; only its committed result
    # reaches the graph state.
    return {"decision": refund_agent(state["customer_id"], state["order_id"])}


graph = (
    StateGraph(RefundState)
    .add_node("refund", refund_node)
    .add_edge(START, "refund")
    .add_edge("refund", END)
    .compile(checkpointer=InMemorySaver())
)


def create_schema() -> None:
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS refunds"))
        conn.execute(text("DROP TABLE IF EXISTS orders"))
        conn.execute(
            text(
                "CREATE TABLE orders (id TEXT PRIMARY KEY,"
                " customer_id TEXT NOT NULL, amount_cents INTEGER NOT NULL)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE refunds (request_id TEXT PRIMARY KEY,"
                " customer_id TEXT NOT NULL, amount_cents INTEGER NOT NULL)"
            )
        )
        conn.execute(text("INSERT INTO orders VALUES ('o-42', 'c-17', 40000)"))


if __name__ == "__main__":
    create_schema()
    config = {"configurable": {"thread_id": "refund-thread-1"}}
    inputs = {"customer_id": "c-17", "order_id": "o-42"}
    for mode, chunk in graph.stream(inputs, config, stream_mode=["custom", "values"]):
        print(mode, chunk)
