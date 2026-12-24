"""Dory: agent workflows that take effect once, in one SERIALIZABLE database
transaction, or not at all. An implementation of the paper "Observational
Equivalence for Agent Workflows": the workflow runs speculatively, then again
inside a short transaction, which commits when the LLM would have been asked
the same.

The core is the paper's Section 3 and nothing else:

    Dory, data_call, reason_call, current, refuse    the interface (_runtime.py)
    run, RunWorkflow, Validate                       Algorithm 1 (_protocol.py)

It imports no agent framework. Each framework has an adapter of its own,
which turns the framework's steps, nodes or tool calls into the two calls
(DBOS: dbos/_dory_adapter.py in dory-dbos; LangGraph: dory_langgraph; the
OpenAI Agents SDK: dory_openai_agents).

Beside the core, for those who need it:

    Once, stable_id          a workflow ID that commits at most once, and
                             cancelling (once.py)
    retrying, RetryPolicy    an LLM call that is tried again (_retry.py)
    bind, bound, handle_ids, data_call_number
                             values kept inside a transaction (_handles.py)
    register_projection      what of an object counts when calls are compared
    dory.langchain           those rules for LangChain's objects
    FakeLLMServer            a fake OpenAI-compatible server, for tests
"""

from __future__ import annotations

from typing import Any, Callable

from ._codec import Tagged, projector
from ._config import DorySettings
from ._errors import CanonicalError, DataCallError, DoryError, Reason, ReasonCallError
from ._fake_llm import ChatReply, ChatRequest, FakeLLMServer, ToolCallReply
from ._handles import HandleError
from ._retry import RetryPolicy, retrying
from ._runtime import (
    Dory,
    bind,
    bound,
    current,
    data_call,
    data_call_number,
    handle_ids,
    reason_call,
    refuse,
)
from ._types import Call, CallKind, Current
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
    "HandleError",
    "Once",
    "Reason",
    "ReasonCallError",
    "RetryPolicy",
    "Tagged",
    "ToolCallReply",
    "bind",
    "bound",
    "current",
    "current_workflow_id",
    "data_call",
    "data_call_number",
    "handle_ids",
    "migrate",
    "reason_call",
    "refuse",
    "register_projection",
    "retrying",
    "stable_id",
]
