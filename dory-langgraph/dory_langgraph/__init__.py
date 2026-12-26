"""Dory for LangGraph: a compiled StateGraph whose every invoke commits once,
as one Dory workflow, or not at all.

    llm = dory_langgraph.model(ChatOpenAI(model="gpt-4o"))

    @tool
    @dory_langgraph.db_step
    def read_order(order_id: str) -> dict: ...      # its own Session(engine)

    agent = dory_langgraph.graph(builder.compile(checkpointer=...), engine)
    agent.invoke(input, {"configurable": {"thread_id": "t1"}})

The adapter wraps the graph's run loop, its model calls and its database tools
into the three operations of the core (_adapter.py).
"""

from dory import sql_session

from ._adapter import DoryGraph, db_step, graph, workflow_id
from ._langchain import model

__all__ = ["DoryGraph", "db_step", "graph", "model", "sql_session", "workflow_id"]
