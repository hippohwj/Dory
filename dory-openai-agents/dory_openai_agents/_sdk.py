"""The OpenAI Agents SDK's data as Dory's plain values: a model call's request
and response, a session's copy, a run's settings."""

from __future__ import annotations

import copy
from typing import Any, Optional

import dory
import pydantic
from agents import FunctionTool, Model, ModelResponse, ModelSettings, RunConfig, Usage
from agents import run_config as sdk_run_config
from agents.items import TResponseOutputItem
from agents.memory import SessionABC
from dory import RetryPolicy
from pydantic_core import to_jsonable_python


def jsonable(value: Any) -> Any:
    """value as JSON values: pydantic models and dataclasses by their fields."""
    return to_jsonable_python(value, fallback=str)


# --- a model call ---


def request_of(
    model: Model,
    instructions: Optional[str],
    input: Any,
    settings: ModelSettings,
    tools: list[Any],
    output_schema: Any,
    handoffs: list[Any],
    prompt: Any,
) -> dict[str, Any]:
    """A model call's request: everything the model's response
    depends on, and nothing that differs between two runs of the same call."""
    name = getattr(model, "model", None)
    output = None
    if output_schema is not None:
        output = {"name": output_schema.name(), "plain_text": output_schema.is_plain_text()}
        if not output_schema.is_plain_text():
            output["schema"] = output_schema.json_schema()
            output["strict"] = output_schema.is_strict_json_schema()
    return jsonable(
        {
            "model": name if isinstance(name, str) else type(model).__qualname__,
            "instructions": instructions,
            "input": input,
            "settings": _settings(settings),
            "tools": [_definition(tool) for tool in tools],
            "output": output,
            "handoffs": [
                {
                    "name": handoff.tool_name,
                    "description": handoff.tool_description,
                    "parameters": handoff.input_json_schema,
                    "strict": handoff.strict_json_schema,
                }
                for handoff in handoffs
            ],
            "prompt": prompt,
        }
    )


def _definition(tool: Any) -> dict[str, Any]:
    """What the model is told of a tool."""
    if isinstance(tool, FunctionTool):
        return {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.params_json_schema,
            "strict": tool.strict_json_schema,
        }
    # A tool the model's side runs (web search, file search, ...).
    return {"type": type(tool).__name__, "name": getattr(tool, "name", None), "definition": jsonable(tool)}


def _settings(settings: ModelSettings) -> dict[str, Any]:
    """The model settings that are set, without what the SDK makes up per
    run (a prompt cache key)."""
    data = {k: v for k, v in settings.to_json_dict().items() if v is not None and k != "retry"}
    for key in ("extra_args", "extra_body"):
        extra = data.get(key)
        if isinstance(extra, dict) and "prompt_cache_key" in extra:
            data[key] = {k: v for k, v in extra.items() if k != "prompt_cache_key"}
    return data


def response_data(response: ModelResponse) -> dict[str, Any]:
    """A model's response as the Reason call's."""
    return {
        "output": [item.model_dump(exclude_unset=True, mode="json") for item in response.output],
        "usage": jsonable(response.usage),
        "response_id": response.response_id,
    }


_output_item: Optional[pydantic.TypeAdapter[Any]] = None
_usage: Optional[pydantic.TypeAdapter[Any]] = None


def output_items() -> pydantic.TypeAdapter[Any]:
    """What makes a model's output item of its JSON value again."""
    global _output_item
    if _output_item is None:
        _output_item = pydantic.TypeAdapter(TResponseOutputItem)
    return _output_item


def response_of(data: dict[str, Any]) -> ModelResponse:
    """The model's response again, from the Reason call's."""
    global _usage
    if _usage is None:
        _usage = pydantic.TypeAdapter(Usage)
    items = output_items()
    return ModelResponse(
        output=[items.validate_python(item) for item in data["output"]],
        usage=_usage.validate_python(data["usage"]),
        response_id=data["response_id"],
    )


def retry_of(settings: Any) -> Optional[RetryPolicy]:
    """ModelSettings.retry as Dory's RetryPolicy; None when it asks for no
    retries. Its policy callback, max_delay and jitter have no counterpart:
    every error is tried again."""
    retries = getattr(settings, "max_retries", None)
    if not retries or retries <= 0:
        return None
    backoff = getattr(settings, "backoff", None)
    interval = getattr(backoff, "initial_delay", None)
    rate = getattr(backoff, "multiplier", None)
    return RetryPolicy(
        max_attempts=retries + 1,
        interval_seconds=1.0 if interval is None else interval,
        backoff_rate=2.0 if rate is None else rate,
    )


# --- a run ---


class SessionCopy(SessionABC):
    """The session one run of the run loop reads and writes: the session's
    items as they were when the workflow started, and what the run adds."""

    def __init__(self, session: Any, base: list[Any]) -> None:
        self.session_id = session.session_id
        self.session_settings = getattr(session, "session_settings", None)
        self._items = copy.deepcopy(base)
        self._base = len(base)

    async def get_items(self, limit: Optional[int] = None) -> list[Any]:
        items = self._items if limit is None else self._items[-limit:] if limit > 0 else []
        return copy.deepcopy(items)

    async def add_items(self, items: list[Any]) -> None:
        self._items.extend(copy.deepcopy(items))

    async def pop_item(self) -> Any:
        if len(self._items) <= self._base:
            dory.refuse("a run that removes earlier items of its session")
        return self._items.pop()

    async def clear_session(self) -> None:
        dory.refuse("a run that clears its session")

    def added(self) -> list[Any]:
        return self._items[self._base :]


def sdk_config(config: Any) -> RunConfig:
    """The run's RunConfig as the SDK takes it: its RunConfig, a dict of
    its fields, or none."""
    if config is None:
        return RunConfig()
    if isinstance(config, RunConfig):
        return config
    coerce = getattr(sdk_run_config, "_coerce_run_config", None)
    return coerce(config) if coerce is not None else RunConfig(**config)  # type: ignore[no-any-return]
