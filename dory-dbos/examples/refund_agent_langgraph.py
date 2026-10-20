"""The refund agent called from a LangGraph graph (design §6.4).

LangGraph is not changed and knows nothing of Dory: a node calls the Dory
workflow of refund_agent.py like any function and puts its committed result
into the state. This is how DBOS's reliable-refunds-langchain demo calls its
refund workflow from a LangGraph tool.

The workflow ID identifies the Dory workflow. Deriving it from the thread
makes a retried or resumed node reach the same workflow, which returns its
recorded output instead of running again.
"""

from __future__ import annotations

from typing import Any, TypedDict

from dbos import DBOS, SetWorkflowID
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from refund_agent import create_schema, refund_agent


class RefundState(TypedDict, total=False):
    customer_id: str
    order_id: str
    decision: dict[str, Any]


def refund_node(state: RefundState, config: RunnableConfig) -> RefundState:
    thread_id = config["configurable"]["thread_id"]
    with SetWorkflowID(f"{thread_id}/refund/{state['order_id']}"):
        decision = refund_agent(state["customer_id"], state["order_id"])
    return {"decision": decision}


graph = (
    StateGraph(RefundState)
    .add_node("refund", refund_node)
    .add_edge(START, "refund")
    .add_edge("refund", END)
    .compile(checkpointer=InMemorySaver())
)


if __name__ == "__main__":
    DBOS.launch()
    create_schema()
    config: RunnableConfig = {"configurable": {"thread_id": "refund-thread-1"}}
    print(graph.invoke({"customer_id": "c-17", "order_id": "o-42"}, config))
    DBOS.destroy()
