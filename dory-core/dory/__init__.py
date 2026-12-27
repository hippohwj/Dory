"""Dory: agent workflows that take effect once, in one SERIALIZABLE database
transaction, or not at all. An implementation of the paper "Observational
Equivalence for Agent Workflows": the workflow runs speculatively, then again
inside a short transaction, which commits when the LLM would have been asked
the same.

The core is the paper's Section 3, and its interface the three operations of
Section 6.1:

    Dory(engine)                  one business database (_runtime.py)
      .run(input, call)           the workflow as a whole
      .data_call(args, call)      one Data call
      .reason_call(request, call) one Reason call
    run, RunWorkflow, Validate    Algorithm 1 (_protocol.py)
    DatabaseBinding               the transactions (_binding.py), one binding
                                  for each DBMS (_databases.py), and the
                                  sessions in them (_sessions.py)

It imports no agent framework. An adapter integrates one framework: it wraps
the framework's run loop, model calls and database tools into the three
operations (the OpenAI Agents SDK: dory_openai_agents; LangGraph:
dory_langgraph; DBOS: dbos/_dory_adapter.py in dory-dbos).

What stands beside it, for adapters:

    current, refuse          where f runs, and refusing what Dory cannot run
    bind, bound, variables   values kept inside a transaction (_variables.py)
    sql_session, guarded     a Data call's transaction as a session, and the
                             application's sessions outside Data calls
    Once, stable_id          a workflow ID that commits at most once, and
                             cancelling (once.py)
    Step                     a durable framework's step, for crash recovery
    retrying, RetryPolicy    an LLM call that is tried again (_retry.py)
    register_projection      what of an object counts when calls are compared
    FakeLLMServer            a fake OpenAI-compatible server, for tests
"""

from __future__ import annotations

from typing import Any, Callable

from ._codec import Tagged, projector
from ._config import DorySettings
from ._errors import CanonicalError, DataCallError, DoryError, Reason, ReasonCallError
from ._fake_llm import ChatReply, ChatRequest, FakeLLMServer, ToolCallReply
from ._function import refuse
from ._retry import RetryPolicy, retrying
from ._runtime import Dory, bind, bound, current, data_call_number, variables
from ._sessions import guarded, sql_session
from ._types import Call, CallKind, Current, Step
from ._variables import VariableError
from .once import Once, current_workflow_id, migrate, stable_id


def register_projection(typ: type, rule: Callable[[Any], Any]) -> None:
    """What of an object of this type counts when calls are compared, and
    comes back from a recorded result: rule(object). Rules run before the
    generic ones; later registrations win."""
    projector.register(typ, rule)


__all__ = [
    "Call",
    "CallKind",
    "CanonicalError",
    "ChatReply",
    "ChatRequest",
    "Current",
    "DataCallError",
    "Dory",
    "DoryError",
    "DorySettings",
    "FakeLLMServer",
    "Once",
    "Reason",
    "ReasonCallError",
    "RetryPolicy",
    "Step",
    "Tagged",
    "ToolCallReply",
    "VariableError",
    "bind",
    "bound",
    "current",
    "current_workflow_id",
    "data_call_number",
    "guarded",
    "migrate",
    "refuse",
    "register_projection",
    "retrying",
    "sql_session",
    "stable_id",
    "variables",
]
