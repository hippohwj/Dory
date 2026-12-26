"""Dory in the OpenAI Agents SDK: an agent run commits once, like one
database transaction, or not at all.

An application makes a DoryRunner for its business database and runs its
agents with it in place of the SDK's Runner, and marks the tools that use that
database @db_step, under @function_tool. The rest stays the SDK's: Agent,
@function_tool, RunConfig, RunResult, and SQLAlchemy's own sessions in the
tools. _adapter.py has the mapping onto the core's three operations;
@db_step(predicate=, bind=) reduces what the model reads (_reduction.py).
"""

from ._adapter import DoryRunner, db_step

__all__ = ["DoryRunner", "db_step"]
