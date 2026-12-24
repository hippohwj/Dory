"""Dory in the OpenAI Agents SDK: an agent run commits once, like one
database transaction, or not at all.

The SDK hosts Dory directly, beside DBOS and LangGraph, the way DBOS's own
dbos-openai-agents hosts DBOS. An application makes a DoryRunner for its
business database and runs its agents with it in place of the SDK's Runner,
and marks the tools that use that database @db_step, under @function_tool.
The rest stays the SDK's: Agent, @function_tool, RunConfig, RunResult, and
SQLAlchemy's own sessions in the tools. One run is one Dory workflow: every
model call is a Reason call, a call of a marked tool a Data call whose
sessions run in Dory's transaction, and any other tool call a Reason call
around the SDK's own invoker. _adapter.py has the mapping.

A tool may also declare its result with @observed (under @db_step), so that
the model reads only what it asks for (observe) and passes values on
unread as handles (bind, {"$ref": ...}, {"$expr": ...}, the inspect tool,
{{...}} in its reply): toolspec's views and handles, _observed.py.
"""

from ._adapter import DoryRunner, db_step
from ._observed import inspect, observed

__all__ = ["DoryRunner", "db_step", "inspect", "observed"]
