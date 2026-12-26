"""LangChain's messages, models and tools as a call's request and result."""

from __future__ import annotations

import functools
import inspect
from collections.abc import Iterator, Mapping, Sequence
from typing import Any, Callable, Optional, TypeVar

import dory
from dory import Tagged
from dory import langchain as projections
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.language_models.chat_models import generate_from_stream
from langchain_core.messages import AIMessageChunk, BaseMessage, message_to_dict, messages_from_dict
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langgraph.types import Command, Send
from pydantic_core import to_jsonable_python
from toolspec.reduction import Reduction, accepting_variables, filled, filled_item

from ._run import REASON, Run, inside, running

# --- requests and results ------------------------------------------------------------

_MESSAGE, _COMMAND, _SEND = "langgraph.message", "langgraph.command", "langgraph.send"


def register() -> None:
    """The rules for these objects in the core. In an input a message counts by
    what a model reads of it (dory.langchain); in a result it is kept whole."""
    projections.register()
    dory.register_projection(Command, recorded)
    dory.register_projection(Send, recorded)
    dory.projector.register_reviver(_MESSAGE, lambda data: messages_from_dict([data])[0])
    dory.projector.register_reviver(_COMMAND, lambda data: Command(**data))
    dory.projector.register_reviver(_SEND, lambda data: Send(data["node"], data["arg"]))


def jsonable(value: Any) -> Any:
    return to_jsonable_python(value)


def recorded(value: Any) -> Any:
    """A call's result for the trace: its messages, Commands and Sends come
    back as what they were, with every field."""
    if isinstance(value, BaseMessage):
        return Tagged(_MESSAGE, jsonable(message_to_dict(value)))
    if isinstance(value, Command):
        return Tagged(
            _COMMAND, {"graph": value.graph, "update": recorded(value.update), "goto": recorded(value.goto)}
        )
    if isinstance(value, Send):
        return Tagged(_SEND, {"node": value.node, "arg": recorded(value.arg)})
    if isinstance(value, Mapping):
        return {key: recorded(item) for key, item in value.items()}
    if type(value) in (list, tuple):
        return type(value)(recorded(item) for item in value)
    return value


def _sent(message: BaseMessage) -> dict[str, Any]:
    """What a model is sent of a message. Its ID, usage and response metadata,
    and a tool message's artifact, stay here."""
    data = dict(projections.project_message(message).value)
    if message.additional_kwargs:
        data["additional_kwargs"] = jsonable(message.additional_kwargs)
    return data


# --- the model -------------------------------------------------------------------------

_M = TypeVar("_M", bound=BaseChatModel)
_TAG = "dory"  # on a model from model(), for the check below


def model(llm: _M) -> _M:
    """The application's chat model for the nodes of a Dory graph:

        llm = dory_langgraph.model(ChatOpenAI(model="gpt-4o"))

    Every call of it in an invoke of a Dory graph is a Reason call, whose
    request is everything the model is passed: its configuration, the messages,
    the tools and the other arguments. It is still a ChatOpenAI, with
    bind_tools() and with_structured_output(), and anywhere else it does what
    the given model does, but for LangChain's response cache, which it does not
    use."""
    if not isinstance(llm, BaseChatModel):
        raise TypeError("model() takes a LangChain chat model, before bind_tools() or with_structured_output()")
    if _TAG in (llm.tags or ()):
        return llm
    # A cached response would be no Reason call, and a wait for the rate
    # limiter in V would be one for nothing: the call itself waits.
    clone = llm.model_copy(update={"tags": [*(llm.tags or ()), _TAG], "cache": False, "rate_limiter": None})
    object.__setattr__(clone, "__class__", _wrapped(type(llm), llm.rate_limiter))
    return clone


@functools.lru_cache(maxsize=None)
def _wrapped(kind: type[BaseChatModel], limiter: Any) -> type[BaseChatModel]:
    """The model's class with the methods through which LangChain calls any chat
    model, for a whole response and for a streamed one, going to Dory."""

    def _generate(self: Any, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> ChatResult:
        def ask(kwargs: dict[str, Any]) -> ChatResult:
            return kind._generate(self, messages, stop=stop, **_manager(kind._generate, run_manager), **kwargs)

        return _respond(self, limiter, messages, stop, kwargs, ask)

    def _stream(
        self: Any, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any
    ) -> Iterator[ChatGenerationChunk]:
        def stream(kwargs: dict[str, Any]) -> Iterator[ChatGenerationChunk]:
            return kind._stream(self, messages, stop=stop, **_manager(kind._stream, run_manager), **kwargs)

        if running() is None:
            if limiter is not None:
                limiter.acquire(blocking=True)
            yield from stream(kwargs)
            return
        result = _respond(
            self, limiter, messages, stop, kwargs, lambda kwargs: generate_from_stream(iter(stream(kwargs)))
        )
        for generation in result.generations:  # the whole response is one chunk
            data = generation.message.model_dump(exclude={"type"})
            yield ChatGenerationChunk(message=AIMessageChunk(**data), generation_info=generation.generation_info)

    async def _agenerate(self: Any, *args: Any, **kwargs: Any) -> ChatResult:
        _refuse_async()
        if limiter is not None:
            await limiter.aacquire(blocking=True)
        return await kind._agenerate(self, *args, **kwargs)

    async def _astream(self: Any, *args: Any, **kwargs: Any) -> Any:
        _refuse_async()
        if limiter is not None:
            await limiter.aacquire(blocking=True)
        async for chunk in kind._astream(self, *args, **kwargs):
            yield chunk

    def _events(self: Any, *args: Any, **kwargs: Any) -> Iterator[Any]:
        if running() is not None:
            dory.refuse("the event stream of a model in a Dory graph")
        yield from kind._stream_chat_model_events(self, *args, **kwargs)  # type: ignore[attr-defined]

    methods: dict[str, Any] = {"_generate": _generate, "_agenerate": _agenerate}
    # LangChain asks whether a model has these.
    if kind._stream is not BaseChatModel._stream:
        methods["_stream"] = _stream
    if kind._astream is not BaseChatModel._astream:
        methods["_astream"] = _astream
    if getattr(kind, "_stream_chat_model_events", None) is not None:  # a provider's own events
        methods["_stream_chat_model_events"] = _events
    named = {"__module__": kind.__module__, "__qualname__": kind.__qualname__, "__doc__": kind.__doc__}
    return type(kind)(kind.__name__, (kind,), {**named, **methods})


def _manager(method: Callable[..., Any], run_manager: Any) -> dict[str, Any]:
    """run_manager for a model's method that takes one, as LangChain does it."""
    return {"run_manager": run_manager} if "run_manager" in inspect.signature(method).parameters else {}


def _refuse_async() -> None:
    if running() is not None:
        dory.refuse("an async call of a model in a Dory graph")


def _respond(
    llm: Any,
    limiter: Any,
    messages: Sequence[BaseMessage],
    stop: Any,
    kwargs: dict[str, Any],
    ask: Callable[[dict[str, Any]], ChatResult],
) -> ChatResult:
    """One call of the model: a Reason call in a run of a Dory graph."""

    def asked(kwargs: dict[str, Any]) -> ChatResult:
        if limiter is not None:
            limiter.acquire(blocking=True)
        return ask(kwargs)

    run = running()
    if run is None:
        return asked(kwargs)
    _refuse_conversation(llm, kwargs)
    kwargs = _told(kwargs, run)
    request = {"model": llm, "messages": [_sent(message) for message in messages], "stop": stop, "kwargs": kwargs}

    def call(_: Any) -> dict[str, Any]:
        with inside(REASON):
            return _response(asked(kwargs))

    retry = run.node_retry or run.compute_retry
    return _result(run.dory.reason_call(request, dory.retrying(call, retry), name=run.node))


def _response(result: ChatResult) -> dict[str, Any]:
    return {
        "generations": [
            {"message": recorded(item.message), "info": jsonable(item.generation_info)}
            for item in result.generations
        ],
        "llm_output": jsonable(result.llm_output),
    }


def _result(response: dict[str, Any]) -> ChatResult:
    return ChatResult(
        generations=[
            ChatGeneration(message=item["message"], generation_info=item["info"])
            for item in response["generations"]
        ],
        llm_output=response["llm_output"],
    )


def _refuse_conversation(llm: Any, kwargs: dict[str, Any]) -> None:
    """With the conversation on the model's server, a request does not say all
    that the model reads."""
    configured = getattr(llm, "model_kwargs", None) or {}
    for name in ("previous_response_id", "conversation"):
        if kwargs.get(name) or configured.get(name):
            dory.refuse(f"a conversation kept on the model's server ({name}) in a Dory graph")
    if getattr(llm, "use_previous_response_id", False):
        dory.refuse("a conversation kept on the model's server (use_previous_response_id) in a Dory graph")


class Unwrapped(BaseCallbackHandler):
    """Refuses a model that is not from model(): it would be asked in V too."""

    raise_error = True
    run_inline = True

    def on_chat_model_start(self, serialized: Any, messages: Any, *, tags: Any = None, **kwargs: Any) -> None:
        if running() is not None and _TAG not in (tags or ()):
            dory.refuse("a call of a model that is not wrapped by dory_langgraph.model() in a Dory graph")

    def on_llm_start(self, serialized: Any, prompts: Any, **kwargs: Any) -> None:
        if running() is not None:
            dory.refuse("a call of a completion model in a Dory graph (a chat model wrapped by dory_langgraph.model())")


# --- reduced results: what the model is told, and the values put in ------------------------


def _told(kwargs: dict[str, Any], run: Run) -> dict[str, Any]:
    """A model call's arguments whose tool definitions say what the db tools'
    results are reduced to, and take a variable where a db tool takes a value."""
    tools = kwargs.get("tools")
    if not isinstance(tools, (list, tuple)) or not any(r.declared for r in run.db_tools.values()):
        return kwargs
    return {**kwargs, "tools": [_told_tool(tool, run) for tool in tools]}


def _told_tool(tool: Any, run: Run) -> Any:
    if not isinstance(tool, Mapping):
        return tool
    if isinstance(tool.get("function"), Mapping):  # {"type": "function", "function": {...}}
        return {**tool, "function": _told_tool(tool["function"], run)}
    reduction: Optional[Reduction] = run.db_tools.get(str(tool.get("name")))
    if reduction is None:
        return tool
    told = dict(tool)
    if reduction.declared:
        told["description"] = f"{tool.get('description') or ''}\n\n{reduction.describe()}".strip()
    for key in ("parameters", "input_schema"):
        if run.binds and key in told:
            told[key] = accepting_variables(told[key])
    return told


def with_values(value: Any, values: Mapping[str, Any]) -> Any:
    """A part of the graph's state with the variables in it replaced by their
    values."""
    if isinstance(value, BaseMessage):
        return _message_with_values(value, values)
    if isinstance(value, Mapping):
        return {key: with_values(item, values) for key, item in value.items()}
    if type(value) in (list, tuple):
        return type(value)(with_values(item, values) for item in value)
    return filled(value, values)


def _message_with_values(message: BaseMessage, values: Mapping[str, Any]) -> BaseMessage:
    # A tool's message is data: a number loses the quotes its variable had.
    content = message.content
    update: dict[str, Any] = {
        "content": filled_item({"output": content}, values)["output"]
        if message.type == "tool"
        else filled_item({"text": content}, values)["text"],
        "additional_kwargs": _data_with_values(message.additional_kwargs, values),
    }
    for name in ("tool_calls", "invalid_tool_calls"):
        if getattr(message, name, None):
            update[name] = filled(getattr(message, name), values)
    return message.model_copy(update=update)


def _data_with_values(value: Any, values: Mapping[str, Any]) -> Any:
    if isinstance(value, dict):
        return filled_item({key: _data_with_values(item, values) for key, item in value.items()}, values)
    if isinstance(value, list):
        return [_data_with_values(item, values) for item in value]
    return value
