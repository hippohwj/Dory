"""Dory in the OpenAI Agents SDK: an agent run that commits once, like one
database transaction, or not at all.

The SDK hosts Dory directly, beside DBOS and LangGraph. Write the agent as
for the SDK; make the function tools that use the database with db_tool
(their SQL through sql_session()) and the ones that only compute with
compute_tool, and run the agent with DoryRunner(runtime).run in place of
Runner.run. Or leave the application's code the SDK's and name its agents
and its tools' kinds once at startup, with install(), and make the sessions
of the tools' own database code with sessionmaker(). Every model call is a
compute step. _adapter.py has the mapping.
"""

from ._adapter import (
    DoryModel,
    DoryRunner,
    DoryRunResult,
    RunItemData,
    compute_tool,
    db_tool,
    install,
    sessionmaker,
    sql_session,
    uninstall,
    workflow_id,
)

__all__ = [
    "DoryModel",
    "DoryRunResult",
    "DoryRunner",
    "RunItemData",
    "compute_tool",
    "db_tool",
    "install",
    "sessionmaker",
    "sql_session",
    "uninstall",
    "workflow_id",
]
