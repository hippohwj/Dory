"""Dory in the OpenAI Agents SDK: an agent run that commits once, like one
database transaction, or not at all.

The SDK hosts Dory directly, beside DBOS and LangGraph. The application is
written for the SDK and stays as it is: its agents, its @function_tool
tools, their SQLAlchemy sessions and Runner.run. A run says that Dory runs
it with its run_config, this package's RunConfig in place of the SDK's: it
names the database's engine and what kind each tool is. Such a run is one
Dory workflow, every model call a compute step, and the sessions of a db
tool run in Dory's transaction. _adapter.py has the mapping.
"""

from ._adapter import RunConfig, close

__all__ = ["RunConfig", "close"]
