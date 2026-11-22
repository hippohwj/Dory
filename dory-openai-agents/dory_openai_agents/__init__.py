"""Dory in the OpenAI Agents SDK: an agent run that commits once, like one
database transaction, or not at all.

The SDK hosts Dory directly, beside DBOS and LangGraph. Write the agent as
for the SDK; make the function tools that use the database with db_tool
(their SQL through sql_session()) and the ones that only compute with
compute_tool, and run the agent with DoryRunner(runtime).run in place of
Runner.run. Every model call is a compute step. _adapter.py has the mapping.
"""

from ._adapter import (
    DoryModel,
    DoryRunner,
    DoryRunResult,
    compute_tool,
    db_tool,
    sql_session,
    workflow_id,
)

__all__ = [
    "DoryModel",
    "DoryRunResult",
    "DoryRunner",
    "compute_tool",
    "db_tool",
    "sql_session",
    "workflow_id",
]
