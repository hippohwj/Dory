"""Observation reduction for the tools marked @db_step (the paper's Section
5.1, declared as Section 6.2 has it): predicates and opaque variable bindings.

    @db_step(predicate={"seats_for_2": "seats >= 2"})
    def search_direct_flight(flight): ...      # {"price": 174, "seats": 10}
                                               # → {"price": 174, "seats_for_2": true}
    @db_step(bind=["order_id"])
    def place_new_order(items): ...            # {"order_id": 3001, "status": "PLACED"}
                                               # → {"order_id": "$order_id", "status": "PLACED"}

Each framework's adapter has its own @db_step, and this module is what they
share. The adapter applies both inside the Data call (Reduction.reduce), so the
trace and the model get only the reduced result. A predicate is an expression of
toolspec's small language over the fields of the result, and its outcome takes
the place of the fields it tests. A bound field's value stays in the
transaction, under a variable of the field's name (order_id_2 for the next one
in the same transaction), and the variable takes its place. The result is an
object, or a list of objects, each reduced; a tool that returns JSON text
returns JSON text. An object without a declared field, such as an error the
tool returns, stays as it is there, and a null is not bound.

Where the model writes a variable, its value is put in (filled): in the
arguments of a later db tool, inside that Data call, and at the end of V, in
the reply. For that the db tools of a run in which a tool binds take a variable
wherever they take a number (accepting_variables).
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Iterable, Mapping
from typing import Any, Optional, Protocol

from ._expression import (
    Binary,
    Field,
    Name,
    Node,
    Unary,
    Values,
    evaluate,
    parse,
    parse_path,
    plain,
    text_of,
)

Path = tuple[str, ...]  # a field of a row: ("seats",), or ("prices", "economy")

_VARIABLE = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)")
_QUOTED = re.compile(r"""(['"])\$([A-Za-z_][A-Za-z0-9_]*)\1""")


class Scope(Protocol):
    """Where the bound values stay: the transaction of the Data call that runs.
    The dory module is one."""

    def bind(self, name: str, value: Any) -> None: ...

    def variables(self) -> list[str]: ...


class Reduction:
    """What @db_step's predicate and bind say of one tool's result."""

    def __init__(self, predicate: Optional[Mapping[str, str]], bind: Optional[Iterable[str]]) -> None:
        if isinstance(bind, str) or (predicate is not None and not isinstance(predicate, Mapping)):
            raise TypeError('@db_step(predicate={"seats_for_2": "seats >= 2"}, bind=["order_id"])')
        self.texts = dict(predicate or {})
        self._predicates: list[tuple[str, Node, list[Path]]] = []
        for name, text in self.texts.items():
            node = parse(text)
            tested = _fields(node)
            if not tested or () in tested:
                raise ValueError(f"predicate {name!r}: {text!r} tests no field of the result")
            self._predicates.append((name, node, tested))
        self.bound = [parse_path(field) for field in bind or ()]
        if () in self.bound:
            raise ValueError("bind names fields of the result")
        self.declared = bool(self._predicates or self.bound)

    # --- in the Data call ---

    def reduce(self, result: Any, scope: Scope) -> Any:
        """The tool's result, JSON values or a JSON text, as the trace and the
        model get it."""
        if not self.declared:
            return result
        if isinstance(result, str):
            try:
                data = json.loads(result)
            except ValueError:
                return result
            return json.dumps(self._rows(data, scope), ensure_ascii=False) if isinstance(data, (dict, list)) else result
        return self._rows(result, scope)

    def _rows(self, data: Any, scope: Scope) -> Any:
        if isinstance(data, list):
            return [self._row(item, scope) if isinstance(item, dict) else item for item in data]
        return self._row(data, scope) if isinstance(data, dict) else data

    def _row(self, row: dict[str, Any], scope: Scope) -> dict[str, Any]:
        instead: dict[Path, dict[str, Any]] = {}  # a declared field → what stands in its place
        for name, node, tested in self._predicates:
            present = [path for path in tested if _has(row, path)]
            if not present:
                continue
            outcome = plain(evaluate(node, Values(_no_variable, row)))
            for path in present:
                instead.setdefault(path, {})
            instead[present[0]][name] = outcome
        for path in self.bound:
            value = _get(row, path)
            if value is not None:
                instead[path] = {path[-1]: _bind(path[-1], value, scope), **instead.get(path, {})}
        return _replaced(row, (), instead)

    # --- what the model is told ---

    def variables_in(self, reduced: Any) -> set[str]:
        """The variables a reduced result shows the model."""
        if not self.bound:
            return set()
        if isinstance(reduced, str):
            try:
                reduced = json.loads(reduced)
            except ValueError:
                return set()
        rows = reduced if isinstance(reduced, list) else [reduced]
        shown = [_get(row, path) for row in rows if isinstance(row, dict) for path in self.bound]
        return {value[1:] for value in shown if isinstance(value, str) and _VARIABLE.fullmatch(value)}

    def describe(self) -> str:
        """The sentences the tool's description gets."""
        said = [f"In the result, {name} is the outcome of {text}." for name, text in self.texts.items()]
        for path in self.bound:
            said.append(
                f"In the result, {'.'.join(path)} is a variable, such as ${path[-1]}: write the variable, as it is,"
                " wherever its value belongs, in a later tool call or in your reply."
            )
        return " ".join(said)


def _fields(node: Node) -> list[Path]:
    """The fields an expression reads, in its order."""
    if isinstance(node, (Name, Field)):
        steps: list[str] = []
        while isinstance(node, Field):
            steps.append(node.name)
            node = node.target
        assert isinstance(node, Name)
        return [tuple(reversed(steps if node.name == "this" else [*steps, node.name]))]
    if isinstance(node, Unary):
        return _fields(node.operand)
    if isinstance(node, Binary):
        left = _fields(node.left)
        return [*left, *(path for path in _fields(node.right) if path not in left)]
    return []


def _no_variable(name: str) -> Any:
    raise LookupError(name)


def _has(row: Any, path: Path) -> bool:
    for step in path:
        if not isinstance(row, dict) or step not in row:
            return False
        row = row[step]
    return True


def _get(row: Any, path: Path) -> Any:
    for step in path:
        row = row.get(step) if isinstance(row, dict) else None
    return row


def _replaced(row: dict[str, Any], at: Path, instead: dict[Path, dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in row.items():
        path = (*at, key)
        if path in instead:
            out.update(instead[path])
        elif isinstance(value, dict) and any(field[: len(path)] == path for field in instead):
            out[key] = _replaced(value, path, instead)
        else:
            out[key] = value
    return out


def _bind(field: str, value: Any, scope: Scope) -> str:
    """Keep value in the call's transaction under the first free name of its
    field, and return the variable."""
    taken, name, n = set(scope.variables()), field, 1
    while name in taken:
        n += 1
        name = f"{field}_{n}"
    scope.bind(name, value)
    return f"${name}"


# --- putting values in ------------------------------------------------------------


def filled(value: Any, values: Mapping[str, Any]) -> Any:
    """value with the variables in it replaced by their values: a text that is
    one variable by the value itself, one inside a text by the value's text.
    A name that is not bound stays as it is written."""
    if isinstance(value, str):
        whole = _VARIABLE.fullmatch(value)
        if whole is not None and whole.group(1) in values:
            return copy.deepcopy(values[whole.group(1)])
        return _VARIABLE.sub(lambda found: _text(found.group(1), found.group(0), values), value)
    if isinstance(value, dict):
        return {key: filled(item, values) for key, item in value.items()}
    if isinstance(value, list):
        return [filled(item, values) for item in value]
    return value


def _text(name: str, written: str, values: Mapping[str, Any]) -> str:
    known = name
    while known not in values and known.endswith("_"):  # _$order_id_ in Markdown
        known = known[:-1]
    return text_of(values[known]) + name[len(known) :] if known in values else written


def filled_item(item: Any, values: Mapping[str, Any]) -> Any:
    """An item of the conversation with its variables replaced. In the texts
    that hold data, a call's arguments and a tool's output, a value that is no
    text loses the quotes its variable had."""

    def bare(found: re.Match[str]) -> str:
        value = values.get(found.group(2))
        return found.group(0) if value is None or isinstance(value, str) else text_of(value)

    if isinstance(item, dict):
        item = {
            key: _QUOTED.sub(bare, text) if key in ("arguments", "output") and isinstance(text, str) else text
            for key, text in item.items()
        }
    return _as_text(item, values)


def _as_text(value: Any, values: Mapping[str, Any]) -> Any:
    """filled, with a text staying a text: an item's fields have their types."""
    if isinstance(value, str):
        return _VARIABLE.sub(lambda found: _text(found.group(1), found.group(0), values), value)
    if isinstance(value, dict):
        return {key: _as_text(item, values) for key, item in value.items()}
    if isinstance(value, list):
        return [_as_text(item, values) for item in value]
    return value


def variables_of(text: str, known: Iterable[str]) -> list[str]:
    """The variables among known that a text names, sorted."""
    return sorted({name for name in _VARIABLE.findall(text)} & set(known))


# --- a tool's parameters -------------------------------------------------------------

_TEXT = {"type": "string", "description": "a variable, such as $order_id"}
_NARROW = ("enum", "const", "pattern", "format")


def accepting_variables(schema: Any) -> Any:
    """A tool's JSON schema in which a variable may stand for every value that
    is not already any text."""
    if not isinstance(schema, dict):
        return schema
    if _takes_no_text(schema):
        outer = {key: schema[key] for key in ("title", "description", "default") if key in schema}
        inner = {key: value for key, value in schema.items() if key not in outer}
        return {**outer, "anyOf": [inner, dict(_TEXT)]}
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key in ("properties", "$defs", "definitions") and isinstance(value, dict):
            out[key] = {name: accepting_variables(item) for name, item in value.items()}
        elif key in ("anyOf", "oneOf") and isinstance(value, list):
            out[key] = _one_of(value)
        elif key in ("items", "additionalProperties"):
            out[key] = accepting_variables(value)
        elif key in ("prefixItems", "allOf") and isinstance(value, list):
            out[key] = [accepting_variables(item) for item in value]
        else:
            out[key] = value
    return out


def _one_of(members: list[Any]) -> list[Any]:
    """The members, with one more for a variable when a value among them takes
    no text."""
    if any(_takes_no_text(member) for member in members):
        any_text = any(member == {"type": "string"} for member in members)
        return [*members, *([] if any_text else [dict(_TEXT)])]
    return [accepting_variables(member) for member in members]


def _takes_no_text(schema: Any) -> bool:
    if not isinstance(schema, dict):
        return False
    kind = schema.get("type")
    kinds = set(kind) if isinstance(kind, list) else {kind}
    return bool(kinds & {"integer", "number", "boolean"}) or any(key in schema for key in _NARROW)
