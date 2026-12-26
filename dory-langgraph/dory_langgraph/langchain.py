"""What of LangChain's objects counts when the core compares calls: projection
rules for messages, models and tools (dory.register_projection). The adapter
registers them itself. An application that calls the core's operations with
such objects and without the adapter registers them so:

    from dory_langgraph import langchain
    langchain.register()

LangChain's objects carry fields that change on every run (message IDs,
response metadata, token usage, run IDs) and fields that are not data at
all (clients, callbacks). The rules keep what a call's result depends on:

    message      type, role, content, name, tool calls (name, arguments,
                 ID), invalid tool calls, tool_call_id and status;
                 dropped: id, response_metadata, usage_metadata,
                 additional_kwargs, a tool message's artifact
    chat model   provider (_llm_type) and every configuration field but
                 timeouts, retries, streaming switches, credentials and
                 sensitive headers; LangChain already excludes clients,
                 callbacks, tags, metadata, cache and rate limiters
    tool         name, description and parameter schema, as the model sees
                 them (convert_to_openai_tool); dropped: the implementation
                 and injected arguments
    binding      model.bind_tools(...) and model.bind(...): the bound
                 model, the bound arguments (tools, tool_choice, ...) and
                 config["configurable"]; dropped: callbacks, tags, metadata
    sequence     each of its steps, in order

A message comes back to the workflow function as a message again, built
from the kept fields only, so the function cannot branch on what is not
compared. Tool call IDs are the model's output: they are part of the
recorded result, so they stay the same from run to run.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from dory import Tagged
from dory import projector as _projector

if TYPE_CHECKING:
    from dory._codec import Projector

MESSAGE = "langchain.message"

# Configuration that changes how a call is made, not what it returns.
_TRANSPORT = frozenset(
    {
        "max_retries",
        "timeout",
        "request_timeout",
        "default_request_timeout",
        "streaming",
        "stream",
        "stream_usage",
        "disable_streaming",
    }
)
# Credentials, by key; SecretStr values are dropped anywhere.
_CREDENTIAL = re.compile(
    r"(^|_)(api_key|access_key|secret|password|credentials?"
    r"|(access|session|auth|refresh|bearer)_token)($|_)|^token$"
)
_SENSITIVE_HEADERS = frozenset(
    {"authorization", "proxy-authorization", "x-api-key", "api-key", "cookie"}
)


def register(projector: Projector = _projector) -> None:
    from langchain_core.language_models import BaseLanguageModel
    from langchain_core.messages import BaseMessage
    from langchain_core.runnables import RunnableBinding, RunnableSequence
    from langchain_core.tools import BaseTool

    projector.register(BaseMessage, project_message)
    projector.register(BaseLanguageModel, project_model)
    projector.register(BaseTool, project_tool)
    projector.register(RunnableBinding, project_binding)
    projector.register(RunnableSequence, lambda seq: {"sequence": list(seq.steps)})
    projector.register_reviver(MESSAGE, revive_message)


def project_message(m: Any) -> Tagged:
    data: dict[str, Any] = {"type": m.type, "content": m.content}
    if m.name is not None:
        data["name"] = m.name
    role = getattr(m, "role", None)  # ChatMessage
    if role is not None:
        data["role"] = role
    tool_calls = getattr(m, "tool_calls", None)
    if tool_calls:
        data["tool_calls"] = [
            {"name": c["name"], "args": c["args"], "id": c.get("id")} for c in tool_calls
        ]
    invalid = getattr(m, "invalid_tool_calls", None)
    if invalid:
        data["invalid_tool_calls"] = [
            {k: c.get(k) for k in ("name", "args", "id", "error")} for c in invalid
        ]
    tool_call_id = getattr(m, "tool_call_id", None)  # ToolMessage
    if tool_call_id is not None:
        data["tool_call_id"] = tool_call_id
        data["status"] = getattr(m, "status", "success")
    return Tagged(MESSAGE, data)


def revive_message(data: Any) -> Any:
    from langchain_core.messages import messages_from_dict

    return messages_from_dict([{"type": data["type"], "data": dict(data)}])[0]


def project_model(model: Any) -> dict[str, Any]:
    config = _without_credentials(model.model_dump(mode="python"))
    for key in _TRANSPORT:
        config.pop(key, None)
    return {"provider": model._llm_type, "config": config}


def project_tool(tool: Any) -> dict[str, Any]:
    from langchain_core.utils.function_calling import convert_to_openai_tool

    return {"tool": convert_to_openai_tool(tool)}


def project_binding(binding: Any) -> dict[str, Any]:
    data: dict[str, Any] = {"bound": binding.bound, "kwargs": dict(binding.kwargs)}
    configurable = (binding.config or {}).get("configurable")
    if configurable:
        data["configurable"] = configurable
    return data


def _without_credentials(value: Any) -> Any:
    from pydantic import SecretBytes, SecretStr

    if isinstance(value, Mapping):
        out = {}
        for k, v in value.items():
            if isinstance(v, (SecretStr, SecretBytes)):
                continue
            if isinstance(k, str):
                if _CREDENTIAL.search(k.lower()):
                    continue
                if k.lower() in _SENSITIVE_HEADERS:
                    continue
            out[k] = _without_credentials(v)
        return out
    if isinstance(value, (list, tuple)):
        return type(value)(_without_credentials(v) for v in value)
    return value
