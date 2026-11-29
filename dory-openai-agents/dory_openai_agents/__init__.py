"""Dory in the OpenAI Agents SDK: an agent run commits once, like one
database transaction, or not at all.

The SDK hosts Dory directly, beside DBOS and LangGraph, the way DBOS's own
dbos-openai-agents hosts DBOS. An application makes a DoryRunner for its
business database and runs its agents with it in place of the SDK's Runner,
and marks the tools that use that database @db_step, under @function_tool.
The rest stays the SDK's: Agent, @function_tool, RunConfig, RunResult, and
SQLAlchemy's own sessions in the tools. One run is one Dory workflow: every
model call is a compute step, a call of a marked tool a db step whose
sessions run in Dory's transaction, and any other tool call a compute step
the SDK runs. _adapter.py has the mapping.
"""

from ._adapter import DoryRunner, db_step

__all__ = ["DoryRunner", "db_step"]
