"""Dory for LangGraph: a compiled StateGraph whose every invoke commits once,
as one Dory workflow, or not at all.

    agent = dory_langgraph.graph(builder.compile(checkpointer=...), dory.Dory(url))
    agent.invoke(input, {"configurable": {"thread_id": "t1"}})

Nodes are marked with node metadata: {"dory": "db"} for a node whose SQL goes
through sql_session(), {"dory": "compute"} for a node that calls a model.
LangGraph hosts Dory beside DBOS, through its own adapter (_adapter.py).
"""

from ._adapter import COMPUTE, DB, DoryGraph, graph, sql_session, workflow_id

__all__ = ["COMPUTE", "DB", "DoryGraph", "graph", "sql_session", "workflow_id"]
