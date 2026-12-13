"""@observed and inspect: toolspec's views and handles on the tools of an
OpenAI Agents SDK program.

    @function_tool
    @db_step
    @observed(returns=FLIGHTS, read_only=True)
    def search_direct_flight(origin: str, destination: str, date: str) -> str: ...

@observed goes under @db_step, on the tool's own function, and returns a
function for @function_tool to read:

- its signature has the tool's parameters, each type (nested TypedDict and
  pydantic fields and list items too) widened to accept {"$ref": "<handle>"}
  and {"$expr": "<expression>"}, and three more, observe, where and bind,
  so the SDK's schema and its argument checks accept them as they are;
- its docstring ends with a sentence on the shape of the result, volatile
  fields marked (toolspec.Observed.describe);
- a call runs toolspec's Observed.run: observe, where and bind are checked
  against returns, the handles and expressions resolved, the values checked
  against the tool's own parameter types, the tool called, and the result
  reduced as the model asked.

The handles are those of the transaction the call runs in: in a db step of
a Dory run, the core's (dory.bind, bound, handle_ids, db_step_number);
elsewhere the request environment toolspec.request_environment() set up, if
any. In neither, observe and where work and bind, handles and inspect are
refused with a message. A DoryRunner gives Dory an export hook: when the
run's transaction holds handles, the {{...}} of a final output that is text
are filled in from V's handles before the commit (toolspec.render). A
final reply whose {{...}} does not parse or names a handle the tools have
not shown the model goes back to the model first (correction): it is asked
for the reply again, up to REPLY_RETRIES times, so that a slip of the model
costs a model call and not the run.
"""

from __future__ import annotations

import contextlib
import functools
import inspect as _inspect
import json
import re
import types
import typing
from collections.abc import Iterator, Mapping
from typing import Annotated, Any, Callable, Optional, Union

import pydantic
import toolspec
from agents import RunContextWrapper, function_tool
from agents.tool_context import ToolContext
from dory import _runtime as dory
from dory._handles import HandleError
from typing_extensions import NotRequired, TypedDict, is_typeddict

from ._adapter import DB, _inside, db_step


class Ref(pydantic.BaseModel):
    """A handle in place of a value."""

    model_config = pydantic.ConfigDict(extra="forbid", populate_by_name=True, title="Handle")
    ref: str = pydantic.Field(alias="$ref", description="a handle ID, such as fare_3_HAT271")


class Expr(pydantic.BaseModel):
    """A value computed from handles in place of a value."""

    model_config = pydantic.ConfigDict(extra="forbid", populate_by_name=True, title="Expression")
    expr: str = pydantic.Field(alias="$expr", description="an expression over handles, such as fare_3_HAT271 * 2")


class Observe(TypedDict):
    name: str
    expr: str


class Bind(TypedDict):
    name: str
    path: Optional[str]


_OBSERVE = Annotated[
    Optional[list[Observe]],
    "What to read of the result: named expressions over a row (or the result). "
    "null: the result as it is, volatile fields hidden; []: only row keys and handles.",
]
_WHERE = Annotated[Optional[str], "For a list: the condition a row must meet to be returned. null: every row."]
_BIND = Annotated[
    Optional[list[Bind]],
    "Fields to keep as handles instead of reading them: each a name and a field path "
    "(null: the field of that name). The result has {\"$ref\": <handle ID>} in their place.",
]
_EXTRA = ("observe", "where", "bind")


def observed(returns: Mapping[str, Any], *, read_only: bool = False) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Declare a tool's result, so that the model can call it with observe,
    where and bind and pass handles to it. returns is the JSON Schema of
    the result (for a list, "key" names the field that keys a row; any field
    may be marked "volatile": true); read_only says that the tool only
    reads, so that an expression that fails on the data is the call's
    result rather than its failure."""

    def decorate(function: Callable[..., Any]) -> Callable[..., Any]:
        if not callable(function) or _inspect.iscoroutinefunction(function):
            raise TypeError("@observed takes a tool's synchronous function, under @db_step")
        return _Wrapped(function, toolspec.Observed(function.__name__, returns, read_only)).function

    return decorate


class _Wrapped:
    """A tool's function and the function @observed gives @function_tool."""

    def __init__(self, function: Callable[..., Any], observation: toolspec.Observed) -> None:
        self.original = function
        self.observation = observation
        hints = typing.get_type_hints(function, include_extras=True)
        signature = _inspect.signature(function)
        params = list(signature.parameters.values())
        self.context: Optional[str] = None
        if params and _is_context(hints.get(params[0].name, params[0].annotation)):
            self.context = params[0].name
        widened: list[_inspect.Parameter] = []
        annotations: dict[str, Any] = {}
        self.adapters: dict[str, pydantic.TypeAdapter[Any]] = {}
        for param in params:
            if param.name in _EXTRA:
                raise TypeError(f"@observed: {function.__name__} has a parameter named {param.name}")
            if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
                raise TypeError(f"@observed: {function.__name__} takes *args or **kwargs")
            annotation = hints.get(param.name, Any)
            if param.name == self.context:
                annotations[param.name] = annotation
                widened.append(param.replace(annotation=annotation))
                continue
            self.adapters[param.name] = pydantic.TypeAdapter(annotation)
            annotations[param.name] = _widen(annotation)
            widened.append(param.replace(annotation=annotations[param.name]))
        for name, annotation in zip(_EXTRA, (_OBSERVE, _WHERE, _BIND)):
            annotations[name] = annotation
            widened.append(_inspect.Parameter(name, _inspect.Parameter.KEYWORD_ONLY, default=None, annotation=annotation))
        if "return" in hints:
            annotations["return"] = hints["return"]
        self.text = hints.get("return") is str
        self.signature = signature.replace(parameters=widened)

        @functools.wraps(function)
        def tool(*args: Any, **kwargs: Any) -> Any:
            return self.call(*args, **kwargs)

        tool.__signature__ = self.signature  # type: ignore[attr-defined]
        tool.__annotations__ = annotations
        tool.__doc__ = _described(function.__doc__, observation.describe())
        tool.__dory_observed__ = self  # type: ignore[attr-defined]
        self.function = tool

    def call(self, *args: Any, **kwargs: Any) -> Any:
        return self.call_with(self.original, *args, **kwargs)

    def call_with(self, function: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """A call of the tool, as the model made it, with function in place
        of the tool's own (a host that runs the tool's work its own way,
        such as in one long transaction); function takes what the tool's
        function takes."""
        given = self.signature.bind(*args, **kwargs)
        given.apply_defaults()
        values = dict(given.arguments)
        observe, where, bind = (values.pop(name) for name in _EXTRA)
        context = values.pop(self.context) if self.context is not None else None
        arguments = {name: _data(value) for name, value in values.items()}

        def run(**resolved: Any) -> Any:
            if self.context is not None:
                return function(context, **resolved)
            return function(**resolved)

        with environment() as env:
            return self.observation.run(
                run,
                arguments,
                observe=_data(observe),
                where=where,
                bind=_data(bind),
                env=env,
                validate=self.validate,
                text=self.text,
            )

    def validate(self, resolved: dict[str, Any]) -> dict[str, Any]:
        """The resolved arguments as the tool's own parameter types take them."""
        checked: dict[str, Any] = {}
        for name, value in resolved.items():
            try:
                checked[name] = self.adapters[name].validate_python(value)
            except pydantic.ValidationError as exc:
                error = exc.errors()[0]
                where = "".join(f"[{part}]" if isinstance(part, int) else f".{part}" for part in error["loc"])
                raise toolspec.ToolInputError(f"{name}{where}: {error['msg']}") from None
        return checked


# --- where the handles are -----------------------------------------------------


class _DoryStep:
    """The handles of the Dory db step running in this context: the core's."""

    def bind(self, handle_id: str, value: Any) -> None:
        dory.bind(handle_id, value)

    def bound(self, handle_id: str) -> Any:
        try:
            return dory.bound(handle_id)
        except HandleError as exc:
            raise LookupError(str(exc)) from None

    def ids(self) -> list[str]:
        return dory.handle_ids()

    def step_number(self) -> int:
        return dory.db_step_number()


@contextlib.contextmanager
def environment() -> Iterator[Optional[toolspec.StepEnvironment]]:
    """The handles a wrapped call uses: in a db step of a Dory run, the
    core's; elsewhere the request environment of the context, as one call
    of it; or none."""
    if _inside.get() == DB:
        yield _DoryStep()
        return
    request = toolspec.current_environment()
    if request is None:
        yield None
        return
    with request.step() as env:
        yield env


def export(output: Any, env: Mapping[str, Any]) -> Any:
    """Dory's export hook for a DoryRunner's runs: the final output's
    {{...}} filled in from V's handles, when it is text and the transaction
    holds handles; the outcome as it is otherwise."""
    if not env or not isinstance(output, dict):
        return output
    final = output.get("final_output")
    if not isinstance(final, str):
        return output
    rendered = toolspec.render(final, env)
    return output if rendered == final else {**output, "final_output": rendered}


# How often the model is asked again for a final reply whose {{...}} cannot
# be filled in. After that the reply stands, and its export fails the run.
REPLY_RETRIES = 2


def correction(input: Any, output: list[Any]) -> Optional[dict[str, Any]]:
    """For a model response that is a final reply: a message asking for the
    reply again when its {{...}} cannot be filled in from the handles the
    tools have returned to the model (toolspec.reply_problem). None when it
    can, when the response asks for a tool, or when no tool has returned a
    handle (then nothing is exported). It reads only the request and the
    response, so a repair that takes the response again decides the same."""
    if any(isinstance(item, Mapping) and item.get("type") == "function_call" for item in output):
        return None
    texts = [
        part["text"]
        for item in output
        if isinstance(item, Mapping) and item.get("type") == "message"
        for part in item.get("content") or ()
        if isinstance(part, Mapping) and part.get("type") == "output_text" and isinstance(part.get("text"), str)
    ]
    if not any("{{" in text for text in texts):
        return None
    shown: set[str] = set()
    for item in input if isinstance(input, list) else ():
        if isinstance(item, Mapping) and item.get("type") == "function_call_output":
            result = item.get("output")
            parts = result if isinstance(result, list) else [result]
            for part in parts:
                shown |= toolspec.handle_refs(part.get("text") if isinstance(part, Mapping) else part)
    if not shown:
        return None
    for text in texts:
        problem = toolspec.reply_problem(text, shown)
        if problem is not None:
            return {
                "role": "system",
                "content": f"Your reply was not sent: {problem}. Write the whole reply again; "
                "inside {{...}} name only handles that the tools returned to you.",
            }
    return None


# --- inspect -------------------------------------------------------------------


@function_tool(name_override="inspect")
@db_step
def _inspect_tool(observe: list[Observe]) -> str:
    """Evaluate expressions over handles and return their values by name,
    such as [{"name": "needs_review", "expr": "order_id_1 >= 50"}]. A handle
    bound from a volatile field can only be compared."""
    with environment() as env:
        return json.dumps(toolspec.inspect_handles([dict(item) for item in observe], env), sort_keys=True)


inspect = _inspect_tool


# --- types ---------------------------------------------------------------------


def _is_context(annotation: Any) -> bool:
    origin = typing.get_origin(annotation) or annotation
    return origin is RunContextWrapper or origin is ToolContext


_widened: dict[Any, Any] = {}


def _widen(annotation: Any) -> Any:
    """The type and Ref and Expr: at its own level and, for a list, a
    TypedDict or a pydantic model, at every level inside."""
    if annotation is Any or annotation is _inspect.Parameter.empty:
        return Any
    return Union[_inner(annotation), Ref, Expr]


def _inner(annotation: Any) -> Any:
    origin = typing.get_origin(annotation)
    args = typing.get_args(annotation)
    if origin is Annotated:
        return Annotated[(_inner(args[0]), *args[1:])]  # type: ignore[return-value]
    if origin is Union or origin is types.UnionType:
        return Union[tuple(_widen(a) if a is not type(None) else a for a in args)]
    if origin in (list, typing.List) and args:  # noqa: UP006
        return list[_widen(args[0])]  # type: ignore[misc]
    if is_typeddict(annotation):
        return _typed_dict(annotation)
    if isinstance(annotation, type) and issubclass(annotation, pydantic.BaseModel):
        return _model(annotation)
    return annotation


def _typed_dict(kind: Any) -> Any:
    if kind in _widened:
        return _widened[kind]
    hints = typing.get_type_hints(kind, include_extras=True)
    required = getattr(kind, "__required_keys__", set(hints))
    fields = {
        name: _widen(hint) if name in required else NotRequired[_widen(hint)]  # type: ignore[valid-type]
        for name, hint in hints.items()
    }
    made = TypedDict(kind.__name__, fields)  # type: ignore[operator]
    _widened[kind] = made
    return made


def _model(kind: type[pydantic.BaseModel]) -> Any:
    if kind in _widened:
        return _widened[kind]
    fields: dict[str, Any] = {}
    for name, info in kind.model_fields.items():
        default = info.default if not info.is_required() else ...
        fields[name] = (_widen(info.annotation), pydantic.Field(default, alias=info.alias, description=info.description))
    made = pydantic.create_model(kind.__name__, **fields)  # type: ignore[call-overload]
    _widened[kind] = made
    return made


def _data(value: Any) -> Any:
    """A parsed argument as JSON data: models as their fields (by alias, so
    a Ref is {"$ref": ...}), lists and dicts member by member."""
    if isinstance(value, pydantic.BaseModel):
        return _data(value.model_dump(by_alias=True))
    if isinstance(value, Mapping):
        return {k: _data(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_data(v) for v in value]
    return value


_SECTION = re.compile(r"^\s*(Args|Arguments|Parameters|Returns|Raises|Examples?)\s*:\s*$", re.MULTILINE)


def _described(doc: Optional[str], sentence: str) -> str:
    """The tool's docstring with the sentence on its result, before any
    Args/Returns section."""
    text = _inspect.cleandoc(doc or "")
    if not text:
        return sentence
    section = _SECTION.search(text)
    if section is None:
        return f"{text}\n\n{sentence}"
    return f"{text[: section.start()].rstrip()}\n\n{sentence}\n\n{text[section.start():]}"
