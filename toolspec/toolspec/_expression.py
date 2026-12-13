"""Expressions: the small language a model writes in observe, where, $expr,
inspect and {{...}} (observation reduction with views and handles).

The spelling is a subset of CEL:

    field paths and indexes   prices.economy, payment_history[0].amount, this
    literals                  2, 1.5, 'HAT271', "x", true, false, null, [1, 2]
    comparison and membership ==  !=  <  <=  >  >=, x in [...], 'error' in this
    arithmetic                +  -  *  /  %  and unary -
    logic and choice          &&  ||  !  c ? a : b
    a row's lists             order_lines.all(l, l.quantity <= 10), .exists(...)

Nothing else: no assignment, loop, function definition, I/O, clock or
randomness, so an expression is a pure function of the values it names. An
expression is at most MAX_LENGTH characters and MAX_DEPTH levels deep.
Numbers are decimals (Decimal): integers and fractions mix exactly, and an
integral result comes out as an int.

Two layers: parse() turns text into a tree, and both check() (before a tool
runs: names, fields against the declared output schema, volatile marks) and
evaluate() (on the data) work on the tree only. Another spelling would be
another parser over the same tree.

check() follows the volatile marks of the schema: a value read from a field
marked "volatile": true carries the mark, arithmetic and choice keep it, and
comparison, membership, logic and the list tests drop it. The caller decides
what a marked result means (a tool wrapper refuses to show one to the model).
"""

from __future__ import annotations

import dataclasses
import decimal
import json
import re
from collections.abc import Mapping
from typing import Any, Callable, Optional, Union

MAX_LENGTH = 500
MAX_DEPTH = 32

_CONTEXT = decimal.Context(prec=34, traps=[decimal.InvalidOperation, decimal.DivisionByZero, decimal.Overflow])


class ExpressionError(ValueError):
    """An expression that cannot be used as written: its syntax, a name or
    field it does not have, a size past the limits, or (from the caller) a
    volatile value shown raw. Found before any data is read."""


class EvaluationError(ValueError):
    """An expression that failed on the data: a missing field, an index out
    of range, a division by zero, a comparison of things that do not compare."""


# --- the tree ------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Literal:
    value: Any  # Decimal, str, bool or None


@dataclasses.dataclass(frozen=True)
class Name:
    name: str


@dataclasses.dataclass(frozen=True)
class Field:
    target: Node
    name: str


@dataclasses.dataclass(frozen=True)
class Index:
    target: Node
    index: Node


@dataclasses.dataclass(frozen=True)
class ListOf:
    items: tuple[Node, ...]


@dataclasses.dataclass(frozen=True)
class Unary:
    op: str  # "!" or "-"
    operand: Node


@dataclasses.dataclass(frozen=True)
class Binary:
    op: str
    left: Node
    right: Node


@dataclasses.dataclass(frozen=True)
class Choice:
    test: Node
    then: Node
    other: Node


@dataclasses.dataclass(frozen=True)
class Test:
    """target.all(var, body) or target.exists(var, body)."""

    target: Node
    kind: str
    var: str
    body: Node


Node = Union[Literal, Name, Field, Index, ListOf, Unary, Binary, Choice, Test]

_ARITHMETIC = ("+", "-", "*", "/", "%")
_COMPARISON = ("==", "!=", "<", "<=", ">", ">=")
_LOGIC = ("&&", "||")
_KEYWORDS = {"true": True, "false": False, "null": None}
_TESTS = ("all", "exists")

# --- parsing -------------------------------------------------------------------

_TOKEN = re.compile(
    r"""
    (?P<space>\s+)
  | (?P<number>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)
  | (?P<string>'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op>==|!=|<=|>=|&&|\|\||[<>+\-*/%!?:.,()\[\]])
    """,
    re.VERBOSE,
)
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", "'": "'", '"': '"'}


def _tokens(text: str) -> list[tuple[str, Any, int]]:
    found: list[tuple[str, Any, int]] = []
    at = 0
    while at < len(text):
        match = _TOKEN.match(text, at)
        if match is None:
            raise ExpressionError(f"unexpected {text[at]!r} at {at} in {text!r}")
        kind = match.lastgroup
        word = match.group()
        if kind == "number":
            found.append(("value", decimal.Decimal(word), at))
        elif kind == "string":
            body = word[1:-1]
            found.append(("value", re.sub(r"\\(.)", lambda m: _ESCAPES.get(m.group(1), m.group(1)), body), at))
        elif kind == "name":
            if word in _KEYWORDS:
                found.append(("value", _KEYWORDS[word], at))
            elif word == "in":
                found.append(("op", "in", at))
            else:
                found.append(("name", word, at))
        elif kind == "op":
            found.append(("op", word, at))
        at = match.end()
    found.append(("end", None, len(text)))
    return found


class _Parser:
    def __init__(self, text: str) -> None:
        self.text = text
        self.tokens = _tokens(text)
        self.at = 0
        self.depth = 0

    def peek(self) -> tuple[str, Any, int]:
        return self.tokens[self.at]

    def take(self) -> tuple[str, Any, int]:
        token = self.tokens[self.at]
        self.at += 1
        return token

    def is_op(self, *ops: str) -> bool:
        kind, value, _ = self.peek()
        return kind == "op" and value in ops

    def expect(self, op: str) -> None:
        kind, value, at = self.take()
        if kind != "op" or value != op:
            raise ExpressionError(f"expected {op!r} at {at} in {self.text!r}")

    def deeper(self) -> None:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise ExpressionError(f"an expression nests at most {MAX_DEPTH} levels deep")

    def parse(self) -> Node:
        node = self.choice()
        kind, value, at = self.peek()
        if kind != "end":
            raise ExpressionError(f"unexpected {value!r} at {at} in {self.text!r}")
        return node

    def choice(self) -> Node:
        self.deeper()
        try:
            test = self.logic("||")
            if not self.is_op("?"):
                return test
            self.take()
            then = self.choice()
            self.expect(":")
            other = self.choice()
            return Choice(test, then, other)
        finally:
            self.depth -= 1

    def logic(self, op: str) -> Node:
        lower = (lambda: self.logic("&&")) if op == "||" else self.relation
        node = lower()
        while self.is_op(op):
            self.take()
            node = Binary(op, node, lower())
        return node

    def relation(self) -> Node:
        node = self.sum()
        if self.is_op(*_COMPARISON, "in"):
            op = self.take()[1]
            node = Binary(op, node, self.sum())
            if self.is_op(*_COMPARISON, "in"):
                raise ExpressionError(f"put comparisons in parentheses or join them with && in {self.text!r}")
        return node

    def sum(self) -> Node:
        node = self.product()
        while self.is_op("+", "-"):
            op = self.take()[1]
            node = Binary(op, node, self.product())
        return node

    def product(self) -> Node:
        node = self.unary()
        while self.is_op("*", "/", "%"):
            op = self.take()[1]
            node = Binary(op, node, self.unary())
        return node

    def unary(self) -> Node:
        if self.is_op("!", "-"):
            op = self.take()[1]
            self.deeper()
            try:
                return Unary(op, self.unary())
            finally:
                self.depth -= 1
        return self.member()

    def member(self) -> Node:
        node = self.primary()
        while True:
            if self.is_op("."):
                self.take()
                kind, name, at = self.take()
                if kind != "name":
                    raise ExpressionError(f"expected a field name at {at} in {self.text!r}")
                if self.is_op("("):
                    node = self.test(node, name, at)
                else:
                    node = Field(node, name)
            elif self.is_op("["):
                self.take()
                index = self.choice()
                self.expect("]")
                node = Index(node, index)
            else:
                return node

    def test(self, target: Node, kind: str, at: int) -> Node:
        if kind not in _TESTS:
            raise ExpressionError(f"unknown function {kind!r} at {at} in {self.text!r}: only all and exists")
        self.expect("(")
        name_kind, var, var_at = self.take()
        if name_kind != "name":
            raise ExpressionError(f"{kind}( takes a variable name first, at {var_at} in {self.text!r}")
        self.expect(",")
        body = self.choice()
        self.expect(")")
        return Test(target, kind, var, body)

    def primary(self) -> Node:
        kind, value, at = self.take()
        if kind == "value":
            return Literal(value)
        if kind == "name":
            if self.is_op("("):
                raise ExpressionError(f"unknown function {value!r} at {at} in {self.text!r}")
            return Name(value)
        if kind == "op" and value == "(":
            node = self.choice()
            self.expect(")")
            return node
        if kind == "op" and value == "[":
            items: list[Node] = []
            if not self.is_op("]"):
                items.append(self.choice())
                while self.is_op(","):
                    self.take()
                    items.append(self.choice())
            self.expect("]")
            return ListOf(tuple(items))
        if kind == "end":
            raise ExpressionError(f"{self.text!r} ends too early")
        raise ExpressionError(f"unexpected {value!r} at {at} in {self.text!r}")


def parse(text: str) -> Node:
    """The tree of an expression; ExpressionError when it is not one."""
    if not isinstance(text, str) or not text.strip():
        raise ExpressionError("an expression is a non-empty string")
    if len(text) > MAX_LENGTH:
        raise ExpressionError(f"an expression has at most {MAX_LENGTH} characters, this one {len(text)}")
    return _Parser(text).parse()


def parse_path(text: str) -> tuple[str, ...]:
    """A field path (prices.economy, flights[0].price, this) as its steps,
    an index as a str of digits; () for this. ExpressionError for anything
    that is not a plain path."""
    node = parse(text)
    steps: list[str] = []
    while True:
        if isinstance(node, Field):
            steps.append(node.name)
            node = node.target
        elif isinstance(node, Index) and isinstance(node.index, Literal) and _is_number(node.index.value):
            steps.append(str(node.index.value))
            node = node.target
        elif isinstance(node, Name):
            if node.name != "this":
                steps.append(node.name)
            return tuple(reversed(steps))
        else:
            raise ExpressionError(f"{text!r} is not a field path")


# --- names ---------------------------------------------------------------------


def names(node: Node) -> set[str]:
    """The free names an expression uses (fields, handles, this)."""
    found: set[str] = set()

    def walk(n: Node, bound: frozenset[str]) -> None:
        if isinstance(n, Name):
            if n.name not in bound:
                found.add(n.name)
        elif isinstance(n, Field):
            walk(n.target, bound)
        elif isinstance(n, Index):
            walk(n.target, bound)
            walk(n.index, bound)
        elif isinstance(n, ListOf):
            for item in n.items:
                walk(item, bound)
        elif isinstance(n, Unary):
            walk(n.operand, bound)
        elif isinstance(n, Binary):
            walk(n.left, bound)
            walk(n.right, bound)
        elif isinstance(n, Choice):
            walk(n.test, bound)
            walk(n.then, bound)
            walk(n.other, bound)
        elif isinstance(n, Test):
            walk(n.target, bound)
            walk(n.body, bound | {n.var})

    walk(node, frozenset())
    return found


# --- the static check ----------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Static:
    """What check() knows of a value before the data: its schema, when the
    declared output gives one, and the path of the volatile field it was
    read from, when it carries the mark."""

    schema: Optional[Mapping[str, Any]]
    volatile: Optional[str] = None


@dataclasses.dataclass(frozen=True)
class Scope:
    """The names an expression may use. row: the declared schema of this
    (None: an expression over handles only, as in $expr, inspect and
    {{...}}); handles: the handle IDs there are, each with the volatile
    field it was bound from, if any."""

    row: Optional[Mapping[str, Any]] = None
    handles: Mapping[str, Optional[str]] = dataclasses.field(default_factory=dict)
    has_row: bool = False

    @classmethod
    def of_row(cls, row: Optional[Mapping[str, Any]], handles: Mapping[str, Optional[str]]) -> Scope:
        return cls(row=row, handles=handles, has_row=True)


def _properties(schema: Optional[Mapping[str, Any]]) -> Optional[Mapping[str, Any]]:
    if schema is None:
        return None
    props = schema.get("properties")
    return props if isinstance(props, Mapping) else None


def _types(schema: Optional[Mapping[str, Any]]) -> set[str]:
    if schema is None:
        return set()
    kind = schema.get("type")
    if isinstance(kind, str):
        return {kind}
    if isinstance(kind, (list, tuple)):
        return {str(k) for k in kind}
    return set()


def _mark(schema: Optional[Mapping[str, Any]], path: str, outer: Optional[str]) -> Optional[str]:
    if outer is not None:
        return outer
    if schema is not None and schema.get("volatile") is True:
        return path
    return None


def field_schema(schema: Optional[Mapping[str, Any]], name: str, where: str) -> Optional[Mapping[str, Any]]:
    """The declared schema of a field; ExpressionError when the schema
    declares its fields and this is not one of them."""
    if schema is None:
        return None
    props = _properties(schema)
    extra = schema.get("additionalProperties")
    if props is not None and name in props:
        return props[name]
    if isinstance(extra, Mapping):
        return extra
    if props is not None:
        raise ExpressionError(f"no field {name} in {where}; the fields are {', '.join(props) or 'none'}")
    kinds = _types(schema)
    if kinds and "object" not in kinds:
        raise ExpressionError(f"{where} is {' or '.join(sorted(kinds))}, not an object with field {name}")
    return None


def check(node: Node, scope: Scope) -> Static:
    """What the expression gives, as far as the schema says, and whether it
    carries a volatile mark; ExpressionError for a name or field it does
    not have."""
    return _check(node, scope, {})


def _check(node: Node, scope: Scope, local: dict[str, Static]) -> Static:
    if isinstance(node, Literal):
        return Static(None)
    if isinstance(node, Name):
        if node.name in local:
            return local[node.name]
        if scope.has_row and node.name == "this":
            return Static(scope.row, _mark(scope.row, "this", None))
        if scope.has_row:
            props = _properties(scope.row)
            extra = scope.row.get("additionalProperties") if scope.row is not None else None
            if props is not None and node.name in props:
                child = props[node.name]
                return Static(child, _mark(child, node.name, _mark(scope.row, "this", None)))
            if isinstance(extra, Mapping) and node.name not in scope.handles:
                return Static(extra, _mark(extra, node.name, _mark(scope.row, "this", None)))
        if node.name in scope.handles:
            return Static(None, scope.handles[node.name])
        if scope.has_row:
            props = _properties(scope.row)
            kinds = _types(scope.row)
            if props is None and kinds and "object" not in kinds:
                raise ExpressionError(f"no field {node.name}: the result is {' or '.join(sorted(kinds))}; use this")
            if props is None:
                return Static(None, _mark(scope.row, "this", None))  # fields not declared
            fields = ", ".join(props) or "none"
            handles = f"; the handles are {', '.join(sorted(scope.handles))}" if scope.handles else ""
            raise ExpressionError(f"no field {node.name}; the fields are {fields}{handles}")
        handles = ", ".join(sorted(scope.handles)) or "none"
        raise ExpressionError(f"no handle {node.name}; the handles are {handles}")
    if isinstance(node, Field):
        target = _check(node.target, scope, local)
        child = field_schema(target.schema, node.name, _describe(node.target))
        return Static(child, _mark(child, _describe(node), target.volatile))
    if isinstance(node, Index):
        target = _check(node.target, scope, local)
        _check(node.index, scope, local)
        child = None
        if target.schema is not None:
            items = target.schema.get("items")
            extra = target.schema.get("additionalProperties")
            child = items if isinstance(items, Mapping) else extra if isinstance(extra, Mapping) else None
        return Static(child, _mark(child, _describe(node), target.volatile))
    if isinstance(node, ListOf):
        marks = [_check(item, scope, local).volatile for item in node.items]
        return Static(None, next((m for m in marks if m is not None), None))
    if isinstance(node, Unary):
        operand = _check(node.operand, scope, local)
        return Static(None, operand.volatile if node.op == "-" else None)
    if isinstance(node, Binary):
        left = _check(node.left, scope, local)
        right = _check(node.right, scope, local)
        if node.op in _ARITHMETIC:
            return Static(None, left.volatile or right.volatile)
        return Static({"type": "boolean"})
    if isinstance(node, Choice):
        test = _check(node.test, scope, local)
        then = _check(node.then, scope, local)
        other = _check(node.other, scope, local)
        return Static(None, then.volatile or other.volatile or test.volatile)
    if isinstance(node, Test):
        target = _check(node.target, scope, local)
        kinds = _types(target.schema)
        if kinds and "array" not in kinds:
            raise ExpressionError(f"{_describe(node.target)} is not a list: {node.kind} needs one")
        items = target.schema.get("items") if target.schema is not None else None
        item = Static(items if isinstance(items, Mapping) else None, target.volatile)
        _check(node.body, scope, {**local, node.var: item})
        return Static({"type": "boolean"})
    raise ExpressionError(f"unknown expression {node!r}")


def _describe(node: Node) -> str:
    if isinstance(node, Name):
        return node.name
    if isinstance(node, Field):
        return f"{_describe(node.target)}.{node.name}"
    if isinstance(node, Index):
        index = node.index.value if isinstance(node.index, Literal) else "..."
        return f"{_describe(node.target)}[{index}]"
    return "the value"


# --- evaluation ----------------------------------------------------------------

_MISSING = object()


@dataclasses.dataclass(frozen=True)
class Values:
    """What the names of an expression stand for on the data: this (absent
    for an expression over handles only) and a lookup of handles, which
    raises LookupError for an ID it does not hold."""

    handle: Callable[[str], Any]
    this: Any = _MISSING

    @property
    def has_row(self) -> bool:
        return self.this is not _MISSING


def evaluate(node: Node, values: Values) -> Any:
    """The expression's value on the data, numbers as Decimal;
    EvaluationError when it fails there."""
    with decimal.localcontext(_CONTEXT):
        return _eval(node, values, {})


def _eval(node: Node, values: Values, local: dict[str, Any]) -> Any:
    if isinstance(node, Literal):
        return node.value
    if isinstance(node, Name):
        if node.name in local:
            return local[node.name]
        if values.has_row:
            if node.name == "this":
                return values.this
            if isinstance(values.this, Mapping) and node.name in values.this:
                return values.this[node.name]
        try:
            return values.handle(node.name)
        except LookupError:
            pass
        if values.has_row:
            raise EvaluationError(f"no field {node.name}")
        raise EvaluationError(f"no handle {node.name}")
    if isinstance(node, Field):
        target = _eval(node.target, values, local)
        if not isinstance(target, Mapping):
            raise EvaluationError(f"{_describe(node.target)} is {_kind(target)}, not an object with field {node.name}")
        if node.name not in target:
            raise EvaluationError(f"no field {node.name} in {_describe(node.target)}")
        return target[node.name]
    if isinstance(node, Index):
        target = _eval(node.target, values, local)
        index = _eval(node.index, values, local)
        if isinstance(target, list):
            if not _is_number(index) or _number(index) != _number(index).to_integral_value():
                raise EvaluationError(f"{_describe(node.target)} is a list: its index is a whole number")
            at = int(_number(index))
            if at < 0 or at >= len(target):
                raise EvaluationError(f"index {at} out of range: {_describe(node.target)} has {len(target)}")
            return target[at]
        if isinstance(target, Mapping):
            if not isinstance(index, str):
                raise EvaluationError(f"{_describe(node.target)} is an object: its index is a string")
            if index not in target:
                raise EvaluationError(f"no field {index} in {_describe(node.target)}")
            return target[index]
        raise EvaluationError(f"{_describe(node.target)} is {_kind(target)}: it has no index")
    if isinstance(node, ListOf):
        return [_eval(item, values, local) for item in node.items]
    if isinstance(node, Unary):
        operand = _eval(node.operand, values, local)
        if node.op == "!":
            return not _boolean(operand, "!")
        return -_numeric(operand, "-")
    if isinstance(node, Binary):
        if node.op in _LOGIC:
            left = _boolean(_eval(node.left, values, local), node.op)
            if node.op == "&&" and not left:
                return False
            if node.op == "||" and left:
                return True
            return _boolean(_eval(node.right, values, local), node.op)
        left = _eval(node.left, values, local)
        right = _eval(node.right, values, local)
        return _binary(node.op, left, right)
    if isinstance(node, Choice):
        test = _boolean(_eval(node.test, values, local), "?")
        return _eval(node.then if test else node.other, values, local)
    if isinstance(node, Test):
        target = _eval(node.target, values, local)
        if not isinstance(target, list):
            raise EvaluationError(f"{_describe(node.target)} is {_kind(target)}: {node.kind} needs a list")
        results = (_boolean(_eval(node.body, values, {**local, node.var: item}), node.kind) for item in target)
        return all(results) if node.kind == "all" else any(results)
    raise EvaluationError(f"unknown expression {node!r}")


def _binary(op: str, left: Any, right: Any) -> Any:
    if op == "==":
        return equal(left, right)
    if op == "!=":
        return not equal(left, right)
    if op == "in":
        if isinstance(right, list):
            return any(equal(left, item) for item in right)
        if isinstance(right, Mapping):
            if not isinstance(left, str):
                raise EvaluationError(f"'in' an object takes a string key, not {_kind(left)}")
            return left in right
        raise EvaluationError(f"'in' takes a list or an object, not {_kind(right)}")
    if op in ("<", "<=", ">", ">="):
        if _is_number(left) and _is_number(right):
            a, b = _number(left), _number(right)
        elif isinstance(left, str) and isinstance(right, str):
            a, b = left, right  # type: ignore[assignment]
        else:
            raise EvaluationError(f"cannot compare {_kind(left)} {op} {_kind(right)}")
        return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]
    if op == "+":
        if isinstance(left, str) and isinstance(right, str):
            return left + right
        if isinstance(left, list) and isinstance(right, list):
            return left + right
    a, b = _numeric(left, op), _numeric(right, op)
    try:
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if op == "/":
            return a / b
        return a % b
    except ZeroDivisionError:
        raise EvaluationError("division by zero") from None
    except decimal.DecimalException as exc:
        if b == 0:
            raise EvaluationError("division by zero") from None
        raise EvaluationError(f"{_plain_number(a)} {op} {_plain_number(b)}: {type(exc).__name__}") from None


def equal(left: Any, right: Any) -> bool:
    """CEL's equality on JSON values: numbers by value (1 == 1.0), a boolean
    never equal to a number, lists and objects member by member."""
    if _is_number(left) and _is_number(right):
        return _number(left) == _number(right)
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left == right
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(equal(a, b) for a, b in zip(left, right))
    if isinstance(left, Mapping) and isinstance(right, Mapping):
        return set(left) == set(right) and all(equal(left[k], right[k]) for k in left)
    if type(left) is not type(right) and not (isinstance(left, str) and isinstance(right, str)):
        return False
    return bool(left == right)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float, decimal.Decimal)) and not isinstance(value, bool)


def _number(value: Any) -> decimal.Decimal:
    if isinstance(value, decimal.Decimal):
        return value
    if isinstance(value, int):
        return decimal.Decimal(value)
    return decimal.Decimal(repr(value))


def _numeric(value: Any, op: str) -> decimal.Decimal:
    if not _is_number(value):
        raise EvaluationError(f"{op} takes numbers, not {_kind(value)}")
    if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
        raise EvaluationError(f"{op} takes finite numbers")
    return _number(value)


def _boolean(value: Any, op: str) -> bool:
    if not isinstance(value, bool):
        raise EvaluationError(f"{op} takes true or false, not {_kind(value)}")
    return value


def _kind(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "a boolean"
    if _is_number(value):
        return "a number"
    if isinstance(value, str):
        return "a string"
    if isinstance(value, list):
        return "a list"
    if isinstance(value, Mapping):
        return "an object"
    return type(value).__name__


def _plain_number(value: decimal.Decimal) -> Union[int, float]:
    if value == value.to_integral_value():
        return int(value)
    return float(value)


def plain(value: Any) -> Any:
    """A value as JSON gives it: a Decimal as an int when it is whole, else
    as a float; lists and objects member by member."""
    if isinstance(value, decimal.Decimal):
        return _plain_number(value)
    if isinstance(value, list):
        return [plain(v) for v in value]
    if isinstance(value, Mapping):
        return {k: plain(v) for k, v in value.items()}
    return value


def text_of(value: Any) -> str:
    """A value as it reads in text: a number without a needless fraction,
    a string as it is, anything else as JSON."""
    value = plain(value)
    if isinstance(value, str):
        return value
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    return json.dumps(value, sort_keys=True)
