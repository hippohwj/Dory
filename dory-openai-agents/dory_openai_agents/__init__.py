"""Dory in the OpenAI Agents SDK: the database work of an agent run commits
once, like one database transaction, or not at all.

The SDK hosts Dory directly, beside DBOS and LangGraph. The application is
written for the SDK and stays as it is: its agents, its @function_tool
tools, their SQLAlchemy sessions and Runner.run. A run says that its
database work is Dory's with its run_config, this package's RunConfig in
place of the SDK's: it names the database's engine and the tools that use
it. Dory takes over that run's database operations, not its control flow:
what the run does next is the SDK's run loop's to decide, as without Dory.
From the run's first call of a db tool until the model asks for no other,
its database work is one Dory workflow, every model call in it a compute
step, and the sessions of a db tool run in Dory's transaction. Dory commits
there, and the run goes on in the SDK. _adapter.py has the mapping.
"""

from ._adapter import RunConfig, close

__all__ = ["RunConfig", "close"]
