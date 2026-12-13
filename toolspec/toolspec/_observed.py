"""Observation reduction written by the model in each tool call: views
(observe, where), handles (bind, {"$ref": ...}, {"$expr": ...}, inspect)
and exports ({{...}} in the reply).

A tool declares the JSON Schema of its result once (Observed: returns, the
row key of a list, fields marked "volatile": true, whether it only reads).
Each call may then carry three more arguments, chosen by the model before it
reads anything:

    observe  [{"name": ..., "expr": ...}]  the named values it reads; null:
             the result as it is, volatile fields hidden; []: only row keys
             and handles
    where    a condition: the rows of a list it keeps
    bind     [{"name": ..., "path": ...}]  fields kept as handles, passed on
             unread: the model gets {"$ref": "<name>_<step>[_<row key>]"}

and any argument of the tool, nested ones too, may be {"$ref": "<handle>"}
or {"$expr": "<expression over handles>"}, resolved in the transaction the
call runs in. Everything happens inside the call, so whoever records the
call (Dory's memo) and validates it again (V) sees only what the model saw.

Where the handles live is the host's: an environment, one per business
transaction (StepEnvironment: bind, bound, ids, step_number). Dory's core
has one per transaction; without Dory, request_environment() gives one per
request. A value is stored with the volatile field it came from, so inspect
cannot show it raw either. render(text, env) puts handles' values into a
reply's {{...}}.

The order of a call (Observed.run): check observe, where and bind against
the declared schema; resolve the arguments' handles and expressions; let the
host check them against the tool's own parameter types; call the tool; keep
the rows where says; evaluate observe and bind; return the result in the
tool's own form (JSON text for a tool that returns text). A check that fails
before the tool runs returns {"error": ...} without running it. An
expression that fails on the data returns {"error": ...} from a tool that
only reads, and raises ObservationError from one that writes, so that the
host undoes its writes and drops its handles.
"""

from __future__ import annotations

import contextlib
import contextvars
import copy
import dataclasses
import json
import re
import threading
from collections.abc import Iterable, Iterator, Mapping
from types import MappingProxyType
from typing import Any, Callable, Optional, Protocol, Union

from ._expression import (
    EvaluationError,
    ExpressionError,
    Node,
    Scope,
    Values,
    check,
    evaluate,
    field_schema,
    parse,
    parse_path,
    plain,
    text_of,
)

REF = "$ref"
EXPR = "$expr"
# What a volatile field reads as, where the result is returned as it is.
VOLATILE_NOTE = "(volatile: compare it in observe, or bind it)"
# The mark of a stored handle: its value and the volatile field it came from.
_STORED = "toolspec.handle"

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_KEY = re.compile(r"[A-Za-z0-9_]+\Z")

OBSERVATION_RULES = """\
Other work changes the database while you work. A value a tool returns to you must
still be the same when your work commits; if it changed, your steps after it are done
again. So read as little as you can:
- With observe, ask only for what you need to decide. Where you would only compare a
  number, ask for the comparison: seats >= 2, not seats.
- If you already know which row you want, select it with where.
- A value you only pass on to another tool: do not read it. Keep it with bind and pass
  its handle. To pass a value computed from it, write {"$expr": "..."}.
- A value the customer must be told and you do not need: write {{handle}} in your answer.

How to write them:
- observe: a list of named expressions, for example \
[{"name": "seats_for_2", "expr": "available_seats.economy >= 2"}]. observe null \
returns the result as it is, with volatile fields hidden; observe [] returns only \
row keys and handles.
- where: a condition on a row, for example "flight_number == 'HAT271'".
- bind: a list of fields to keep, for example [{"name": "fare", "path": \
"prices.economy"}]; the result shows {"$ref": "<handle>"} in their place. Pass \
{"$ref": "<handle>"} where the value goes, or {"$expr": "<handle> * 2"} for a \
value computed from handles.
- {{<handle>}} or {{<expression over handles>}} in your answer is filled in \
before the customer gets it.
- A field marked volatile can be compared or bound, never read.
- inspect evaluates expressions over handles, for example \
[{"name": "needs_review", "expr": "order_id_1 >= 50"}].
- Expressions are CEL: field paths (prices.economy, items[0]); this is the \
whole row or result; 'strings', numbers, true, false, null, [lists]; \
== != < <= > >=; in; + - * / %; && || !; c ? a : b; \
list.all(x, <condition>) and list.exists(x, <condition>)."""


class ToolInputError(ValueError):
    """A call's arguments, handles or expressions that cannot be used: the
    tool does not run and the model gets the message."""


class ObservationError(Exception):
    """An expression that failed on the data of a tool that writes: the
    call fails, so that its writes are undone and its handles dropped."""


class RenderError(ValueError):
    """A {{...}} of a reply that cannot be resolved."""


class StepEnvironment(Protocol):
    """The handles of the transaction a call runs in, as the call sees them.
    bound raises LookupError for an ID the transaction does not hold."""

    def bind(self, handle_id: str, value: Any) -> None: ...

    def bound(self, handle_id: str) -> Any: ...

    def ids(self) -> list[str]: ...

    def step_number(self) -> int: ...


# --- stored handles ------------------------------------------------------------


def stored(value: Any, volatile: Optional[str]) -> dict[str, Any]:
    """What an environment holds for a handle: the value and the volatile
    field it was read from (None when it carries no mark)."""
    return {_STORED: 1, "value": value, "volatile": volatile}


def handle_value(held: Any) -> Any:
    """The value of a stored handle (a value bound by other code as itself)."""
    if isinstance(held, Mapping) and held.get(_STORED) == 1:
        return held.get("value")
    return held


def handle_mark(held: Any) -> Optional[str]:
    if isinstance(held, Mapping) and held.get(_STORED) == 1:
        mark = held.get("volatile")
        return mark if isinstance(mark, str) else None
    return None


class _Marks(Mapping[str, Optional[str]]):
    """The handles of an environment, each with its volatile mark, read only
    when an expression names one."""

    def __init__(self, ids: list[str], read: Callable[[str], Any]) -> None:
        self._ids = ids
        self._read = read

    def __getitem__(self, handle_id: str) -> Optional[str]:
        if handle_id not in self._ids:
            raise KeyError(handle_id)
        return handle_mark(self._read(handle_id))

    def __iter__(self) -> Iterator[str]:
        return iter(self._ids)

    def __len__(self) -> int:
        return len(self._ids)

    def __contains__(self, handle_id: object) -> bool:
        return handle_id in self._ids


def _marks(env: Optional[StepEnvironment]) -> Mapping[str, Optional[str]]:
    if env is None:
        return {}
    return _Marks(env.ids(), env.bound)


def _lookup(env: Optional[StepEnvironment]) -> Callable[[str], Any]:
    def handle(handle_id: str) -> Any:
        if env is None:
            raise LookupError(handle_id)
        return handle_value(env.bound(handle_id))

    return handle


# --- the request environment (without Dory) ------------------------------------


class RequestEnvironment:
    """Handles for a request run without Dory: one environment for the
    whole request, its calls numbered from 1 in the order they run. A
    call's new handles join it when the call returns and are dropped when
    it fails."""

    def __init__(self) -> None:
        self._values: dict[str, Any] = {}
        self._calls = 0
        self._lock = threading.Lock()

    @property
    def values(self) -> Mapping[str, Any]:
        """The handles bound so far, read only (for render)."""
        return MappingProxyType(self._values)

    @contextlib.contextmanager
    def step(self) -> Iterator[StepEnvironment]:
        """One call of a tool: its number, and its handles kept only when it returns."""
        with self._lock:
            self._calls += 1
            number = self._calls
        scope = _RequestStep(self, number)
        yield scope
        with self._lock:
            self._values.update(scope.new)


@dataclasses.dataclass(eq=False)
class _RequestStep:
    request: RequestEnvironment
    number: int
    new: dict[str, Any] = dataclasses.field(default_factory=dict)

    def bind(self, handle_id: str, value: Any) -> None:
        if handle_id in self.new or handle_id in self.request._values:
            raise ToolInputError(f"handle {handle_id} is bound already")
        self.new[handle_id] = copy.deepcopy(value)

    def bound(self, handle_id: str) -> Any:
        if handle_id in self.new:
            return copy.deepcopy(self.new[handle_id])
        if handle_id in self.request._values:
            return copy.deepcopy(self.request._values[handle_id])
        raise LookupError(f"no handle {handle_id}")

    def ids(self) -> list[str]:
        return sorted({*self.request._values, *self.new})

    def step_number(self) -> int:
        return self.number


_request: contextvars.ContextVar[Optional[RequestEnvironment]] = contextvars.ContextVar(
    "toolspec_request_environment", default=None
)


@contextlib.contextmanager
def request_environment() -> Iterator[RequestEnvironment]:
    """Handles for one request run without Dory (by the SDK's own runner,
    or in one long transaction: a new one for every attempt). The wrapped
    tools the request calls in this context use it."""
    env = RequestEnvironment()
    token = _request.set(env)
    try:
        yield env
    finally:
        _request.reset(token)


def current_environment() -> Optional[RequestEnvironment]:
    """The request environment of this context, if any."""
    return _request.get()


# --- one call ------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class _Plan:
    observe: Optional[tuple[tuple[str, Node], ...]]
    where: Optional[Node]
    bind: tuple[tuple[str, tuple[str, ...], Optional[str]], ...]  # name, path, volatile mark


def _pairs(given: Any, value_key: str, what: str) -> Optional[list[tuple[str, Optional[str]]]]:
    """observe or bind as (name, text) pairs: a list of {name, expr|path}
    objects, or a map name -> text."""
    if given is None:
        return None
    if isinstance(given, Mapping):
        return [(str(k), v) for k, v in given.items()]
    if not isinstance(given, (list, tuple)):
        raise ExpressionError(f"{what}: a list of {{name, {value_key}}}, not {type(given).__name__}")
    pairs: list[tuple[str, Optional[str]]] = []
    for item in given:
        if isinstance(item, str) and value_key == "path":
            pairs.append((item, None))  # a bare field: bound under its own name
            continue
        if isinstance(item, Mapping):
            name, value = item.get("name"), item.get(value_key)
        else:
            name, value = getattr(item, "name", None), getattr(item, value_key, None)
        if not isinstance(name, str):
            raise ExpressionError(f"{what}: each item has a name and a {value_key}")
        pairs.append((name, value))
    return pairs


class Observed:
    """A tool's declared result, and how its calls are reduced.

        name       the tool's name, for messages
        returns    the JSON Schema of the result: for a list, "key" names
                   the field that keys a row; any field may be marked
                   "volatile": true
        read_only  whether the tool only reads: an expression that fails
                   on the data is then the call's result, not its failure
    """

    def __init__(self, name: str, returns: Mapping[str, Any], read_only: bool = False) -> None:
        if not isinstance(returns, Mapping):
            raise TypeError("returns is the JSON Schema of the tool's result")
        self.name = name
        self.returns = returns
        self.read_only = read_only
        kinds = _kinds(returns)
        self.is_list = kinds == {"array"}
        self.is_text = kinds == {"string"}
        items = returns.get("items") if self.is_list else None
        self.row: Optional[Mapping[str, Any]] = (
            items if isinstance(items, Mapping) else None
        ) if self.is_list else returns
        key = returns.get("key")
        if key is not None and not self.is_list:
            raise ValueError(f"{name}: only a list result has a row key")
        self.key: Optional[str] = key

    # --- what the model is told -----------------------------------------------

    def describe(self) -> str:
        """A sentence for the tool's description: the shape of its result,
        volatile fields marked."""
        if self.is_list:
            shape = _shape(self.row)
            if self.key:
                return f"Returns rows keyed by {self.key}: {shape}."
            return f"Returns a list of {shape}."
        if _kinds(self.returns) - {"object"} and not _properties_of(self.returns):
            kind = " or ".join(sorted(_kinds(self.returns))) or "value"
            article = "an" if kind[0] in "aeiou" else "a"
            return f"Returns {article} {kind}{' (volatile)' if self.returns.get('volatile') else ''}."
        return f"Returns {_shape(self.returns)}."

    # --- a call ---------------------------------------------------------------

    def plan(self, observe: Any, where: Any, bind: Any, env: Optional[StepEnvironment]) -> _Plan:
        """observe, where and bind checked against the declared result and
        the handles there are; ExpressionError when one cannot be used."""
        marks = _marks(env)
        scope = Scope.of_row(self.row, marks)
        names: set[str] = set()

        def named(name: str, what: str) -> str:
            if not _NAME.match(name):
                raise ExpressionError(f"{what}: {name!r} is not a name (letters, digits and _)")
            if name in names:
                raise ExpressionError(f"{what}: the name {name} is used twice")
            if self.key is not None and name == self.key:
                raise ExpressionError(f"{what}: {name} is the row key")
            names.add(name)
            return name

        observed: Optional[list[tuple[str, Node]]] = None
        pairs = _pairs(observe, "expr", "observe")
        if pairs is not None:
            observed = []
            for name, text in pairs:
                node = _parsed(text, "observe")
                mark = _checked(node, scope, "observe")
                if mark is not None:
                    raise ExpressionError(f"{mark} is volatile: compare it (for example >= 2) or bind it")
                observed.append((named(name, "observe"), node))
        condition: Optional[Node] = None
        if where is not None:
            if not self.is_list:
                raise ExpressionError("where: the result is not a list")
            condition = _parsed(where, "where")
            mark = _checked(condition, scope, "where")
            if mark is not None:
                raise ExpressionError(f"{mark} is volatile: compare it (for example >= 2) or bind it")
        kept: list[tuple[str, tuple[str, ...], Optional[str]]] = []
        for name, path in _pairs(bind, "path", "bind") or []:
            if env is None:
                raise ExpressionError("bind: handles need an environment (a Dory run, or request_environment())")
            if self.is_list and self.key is None:
                raise ExpressionError("bind: the rows of this result have no key")
            text = name if path is None else path
            try:
                steps = parse_path(text)
            except ExpressionError as exc:
                raise ExpressionError(f"bind: {exc}") from None
            mark = _path_mark(self.row, steps, text)
            kept.append((named(name, "bind"), steps, mark))
        return _Plan(None if observed is None else tuple(observed), condition, tuple(kept))

    def resolve(self, value: Any, env: Optional[StepEnvironment]) -> Any:
        """An argument with its handles and expressions replaced by their
        values in the call's transaction; ToolInputError when one cannot be."""
        if isinstance(value, Mapping):
            keys = set(value)
            if keys == {REF}:
                handle_id = value[REF]
                if env is None:
                    raise ToolInputError(f"no handle {handle_id}: handles need an environment")
                try:
                    return handle_value(env.bound(str(handle_id)))
                except LookupError:
                    ids = ", ".join(env.ids()) or "none"
                    raise ToolInputError(f"no handle {handle_id}; the handles are {ids}") from None
            if keys == {EXPR}:
                try:
                    node = _parsed(value[EXPR], "$expr")
                    _checked(node, Scope(handles=_marks(env)), "$expr")
                    return plain(evaluate(node, Values(_lookup(env))))
                except (ExpressionError, EvaluationError) as exc:
                    raise ToolInputError(f"$expr {value[EXPR]!r}: {exc}") from None
            return {k: self.resolve(v, env) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.resolve(v, env) for v in value]
        return value

    def reduce(self, plan: _Plan, result: Any, env: Optional[StepEnvironment]) -> Any:
        """What the model gets of the tool's result: the rows where keeps,
        each reduced to observe's values and bind's handles (or, without
        observe, as it is with volatile fields hidden). EvaluationError when
        an expression fails on the data."""
        if self.is_list:
            if not isinstance(result, list):
                if isinstance(result, Mapping) and "error" in result:
                    return self._row(plan, result, env, keyed=False)  # the tool's own error
                raise EvaluationError(f"{self.name} returned {type(result).__name__}, not a list")
            rows = result
            if plan.where is not None:
                rows = [row for row in rows if self._keeps(plan.where, row, env)]
            return [self._row(plan, row, env, keyed=True) for row in rows]
        return self._row(plan, result, env, keyed=False)

    def run(
        self,
        function: Callable[..., Any],
        arguments: Mapping[str, Any],
        *,
        observe: Any = None,
        where: Any = None,
        bind: Any = None,
        env: Optional[StepEnvironment] = None,
        validate: Optional[Callable[[dict[str, Any]], dict[str, Any]]] = None,
        text: bool = False,
    ) -> Any:
        """One call, start to end (the module's docstring has the order).
        function takes the tool's own arguments as keywords; validate, the
        host's, checks the resolved ones against the tool's parameter types
        and may convert them (ToolInputError when they do not fit); text:
        the tool returns JSON text, and so does the call."""
        try:
            plan = self.plan(observe, where, bind, env)
            resolved = {name: self.resolve(value, env) for name, value in arguments.items()}
            if validate is not None:
                resolved = validate(resolved)
        except (ExpressionError, ToolInputError) as exc:
            return _form({"error": str(exc)}, text)
        result = function(**resolved)
        as_text = isinstance(result, str) and not self.is_text
        value = json.loads(result) if as_text else result
        try:
            reduced = self.reduce(plan, value, env)
        except (EvaluationError, ExpressionError) as exc:
            if self.read_only:
                return _form({"error": str(exc)}, as_text)
            raise ObservationError(f"{self.name}: {exc}") from None
        return _form(reduced, as_text)

    # --- inside ---------------------------------------------------------------

    def _keeps(self, where: Node, row: Any, env: Optional[StepEnvironment]) -> bool:
        kept = evaluate(where, Values(_lookup(env), this=row))
        if not isinstance(kept, bool):
            raise EvaluationError("where gives true or false")
        return kept

    def _row(self, plan: _Plan, row: Any, env: Optional[StepEnvironment], keyed: bool) -> Any:
        refs: dict[str, dict[str, str]] = {}
        paths: dict[tuple[str, ...], dict[str, str]] = {}
        key = row.get(self.key) if keyed and self.key is not None and isinstance(row, Mapping) else None
        if plan.bind:
            assert env is not None
            if keyed and (key is None or not _KEY.match(str(key))):
                raise EvaluationError(
                    f"row key {key!r}: a handle ID takes a key of letters, digits and _ only"
                )
            number = env.step_number()
            for name, steps, mark in plan.bind:
                handle_id = f"{name}_{number}" + (f"_{key}" if keyed else "")
                env.bind(handle_id, stored(_at(row, steps), mark))
                refs[name] = paths[steps] = {REF: handle_id}
        if plan.observe is None:
            return _masked(row, self.row, (), paths)
        out: dict[str, Any] = {}
        if keyed and self.key is not None:
            out[self.key] = key
        for name, node in plan.observe:
            out[name] = plain(evaluate(node, Values(_lookup(env), this=row)))
        out.update(refs)
        return out


def _form(value: Any, text: bool) -> Any:
    return json.dumps(value, sort_keys=True) if text else value


def _parsed(text: Any, what: str) -> Node:
    try:
        return parse(text)
    except ExpressionError as exc:
        raise ExpressionError(f"{what}: {exc}") from None


def _checked(node: Node, scope: Scope, what: str) -> Optional[str]:
    try:
        return check(node, scope).volatile
    except ExpressionError as exc:
        raise ExpressionError(f"{what}: {exc}") from None


def _path_mark(schema: Optional[Mapping[str, Any]], steps: tuple[str, ...], text: str) -> Optional[str]:
    """The volatile mark of a field path in the declared schema;
    ExpressionError when the schema says it has no such field."""
    mark = "this" if schema is not None and schema.get("volatile") is True else None
    walked: list[str] = []
    for step in steps:
        where = ".".join(walked) or "the result"
        if step.isdigit():
            items = schema.get("items") if schema is not None else None
            schema = items if isinstance(items, Mapping) else None
        else:
            try:
                schema = field_schema(schema, step, where)
            except ExpressionError as exc:
                raise ExpressionError(f"bind {text}: {exc}") from None
        walked.append(step)
        if mark is None and schema is not None and schema.get("volatile") is True:
            mark = ".".join(walked)
    return mark


def _at(value: Any, steps: tuple[str, ...]) -> Any:
    for step in steps:
        if isinstance(value, list) and step.isdigit() and int(step) < len(value):
            value = value[int(step)]
        elif isinstance(value, Mapping) and step in value:
            value = value[step]
        else:
            raise EvaluationError(f"no field {'.'.join(steps)} in the result")
    return value


def _child(schema: Optional[Mapping[str, Any]], step: Union[str, int]) -> Optional[Mapping[str, Any]]:
    if schema is None:
        return None
    if isinstance(step, int):
        items = schema.get("items")
        return items if isinstance(items, Mapping) else None
    props = _properties_of(schema)
    if props is not None and step in props:
        return props[step]
    extra = schema.get("additionalProperties")
    return extra if isinstance(extra, Mapping) else None


def _masked(
    value: Any, schema: Optional[Mapping[str, Any]], path: tuple[str, ...], refs: Mapping[tuple[str, ...], Any]
) -> Any:
    """The value as it is, but for volatile fields (a note in their place)
    and bound fields (their handles)."""
    if path in refs:
        return refs[path]
    if schema is not None and schema.get("volatile") is True:
        return VOLATILE_NOTE
    if isinstance(value, Mapping):
        return {k: _masked(v, _child(schema, k), (*path, k), refs) for k, v in value.items()}
    if isinstance(value, list):
        return [_masked(v, _child(schema, i), (*path, str(i)), refs) for i, v in enumerate(value)]
    return value


def _kinds(schema: Mapping[str, Any]) -> set[str]:
    kind = schema.get("type")
    if isinstance(kind, str):
        return {kind}
    if isinstance(kind, (list, tuple)):
        return {str(k) for k in kind} - {"null"}
    return set()


def _properties_of(schema: Optional[Mapping[str, Any]]) -> Optional[Mapping[str, Any]]:
    if schema is None:
        return None
    props = schema.get("properties")
    return props if isinstance(props, Mapping) else None


def _shape(schema: Optional[Mapping[str, Any]], depth: int = 0) -> str:
    """{a, b: {c}, d (volatile): {e}} for an object; [..] for a list."""
    if schema is None or depth > 4:
        return "{...}"
    kinds = _kinds(schema)
    if "array" in kinds:
        items = schema.get("items")
        return f"[{_shape(items if isinstance(items, Mapping) else None, depth + 1)}]"
    props = _properties_of(schema)
    if props is None:
        extra = schema.get("additionalProperties")
        if isinstance(extra, Mapping):
            return "{<key>: " + _shape(extra, depth + 1) + "}"
        return "{...}" if "object" in kinds or not kinds else next(iter(sorted(kinds)))
    parts = []
    for name, child in props.items():
        label = f"{name} (volatile)" if isinstance(child, Mapping) and child.get("volatile") is True else name
        nested = isinstance(child, Mapping) and (
            _properties_of(child) is not None
            or "array" in _kinds(child)
            or isinstance(child.get("additionalProperties"), Mapping)
        )
        parts.append(f"{label}: {_shape(child, depth + 1)}" if nested else label)
    return "{" + ", ".join(parts) + "}"


# --- inspect and render --------------------------------------------------------


def inspect_handles(observe: Any, env: Optional[StepEnvironment]) -> dict[str, Any]:
    """inspect's result: each named expression over handles evaluated in
    the call's transaction, or {"error": ...}. A handle bound from a
    volatile field cannot be shown raw here either."""
    if env is None:
        return {"error": "inspect: handles need an environment (a Dory run, or request_environment())"}
    try:
        pairs = _pairs(observe, "expr", "inspect")
        scope = Scope(handles=_marks(env))
        out: dict[str, Any] = {}
        seen: set[str] = set()
        for name, text in pairs or []:
            if not _NAME.match(name) or name in seen:
                raise ExpressionError(f"inspect: {name!r} is not a name, or is used twice")
            seen.add(name)
            node = _parsed(text, "inspect")
            mark = _checked(node, scope, "inspect")
            if mark is not None:
                raise ExpressionError(f"{mark} is volatile: compare it (for example >= 2)")
            out[name] = plain(evaluate(node, Values(_lookup(env))))
        return out
    except (ExpressionError, EvaluationError) as exc:
        return {"error": str(exc)}


_TEMPLATE = re.compile(r"\{\{(.*?)\}\}", re.DOTALL)


def render(text: str, env: Mapping[str, Any]) -> str:
    """A reply with each {{expression over handles}} replaced by its value
    in env (handle ID -> stored value). With no handles at all the text
    stays as it is; with some, any {{...}} that cannot be resolved raises
    RenderError."""
    if not env or not isinstance(text, str):
        return text
    marks = {handle_id: handle_mark(held) for handle_id, held in env.items()}

    def handle(handle_id: str) -> Any:
        return handle_value(env[handle_id])

    def one(match: re.Match[str]) -> str:
        source = match.group(1).strip()
        try:
            node = parse(source)
            check(node, Scope(handles=marks))
            return text_of(evaluate(node, Values(handle)))
        except (ExpressionError, EvaluationError) as exc:
            raise RenderError(f"{{{{{source}}}}}: {exc}") from None

    return _TEMPLATE.sub(one, text)


def handle_refs(value: Any) -> set[str]:
    """The handle IDs a tool's result shows the model, {"$ref": id} at any
    depth (a result as a JSON value, or its text)."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return set()
    found: set[str] = set()
    if isinstance(value, Mapping):
        if set(value) == {REF} and isinstance(value[REF], str):
            found.add(value[REF])
        else:
            for item in value.values():
                found |= handle_refs(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            found |= handle_refs(item)
    return found


def reply_problem(text: str, handle_ids: Iterable[str]) -> Optional[str]:
    """Why a reply's {{...}} cannot be filled in from these handles, or None:
    each must parse and name only these IDs. Checked without the values,
    before the run commits, so the model can write the reply again; render
    can then fail only on the data (a division by zero, say)."""
    if not isinstance(text, str):
        return None
    scope = Scope(handles={handle_id: None for handle_id in handle_ids})
    for match in _TEMPLATE.finditer(text):
        source = match.group(1).strip()
        try:
            check(parse(source), scope)
        except ExpressionError as exc:
            return f"{{{{{source}}}}}: {exc}"
    return None
