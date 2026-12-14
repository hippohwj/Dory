"""Expressions: the small language a model writes in observe, $expr, inspect
and {{...}} (observation reduction with views and handles).

The grammar, whole (EBNF; spaces may stand between any two tokens):

    expr    = and { "||" and } ;
    and     = compare { "&&" compare } ;
    compare = sum [ ( "==" | "!=" | "<" | "<=" | ">" | ">=" ) sum ] ;
    sum     = product { ( "+" | "-" ) product } ;
    product = unary { ( "*" | "/" ) unary } ;
    unary   = "!" unary | primary ;
    primary = number | string | "true" | "false" | "null" | path | "(" expr ")" ;
    path    = name { "." name } ;
    name    = ( letter | "_" ) { letter | digit | "_" } ;   (* not true, false or null *)
    number  = digit { digit } [ "." digit { digit } ] ;
    string  = "'" { any character but "'" } "'" | '"' { any character but '"' } '"' ;

What it means:

    a name     in observe: a field of the row (of the result when it is no
               list), this for the whole of it, else a handle; in $expr,
               inspect and {{...}}: a handle
    a.b        field b of the object a; null when a has no field b; an error
               when a is no object
    == !=      any two values: numbers by value (1 == 1.0), values of two
               kinds never equal, lists and objects member by member
    < <= > >=  two numbers, or two strings by character
    + - * /    two numbers, in decimal arithmetic (an error when / divides by 0)
    ! && ||    true and false; && and || do not evaluate their right side when
               the left decides

Nothing else: no index, list, function, assignment, loop, I/O, clock or
randomness, so an expression is a pure function of the values it names. An
expression is at most MAX_LENGTH characters and MAX_DEPTH levels deep.
Numbers are decimals (Decimal): integers and fractions mix exactly, and an
integral result comes out as an int.

Two layers: parse() turns text into a tree, and both check() (before a tool
runs: names and fields against the declared output schema) and evaluate()
(on the data) work on the tree only.
"""

from __future__ import annotations

import dataclasses
import decimal
import json
import re
from collections.abc import Collection, Mapping
from typing import Any, Callable, Optional, Union

MAX_LENGTH = 500
MAX_DEPTH = 32

_CONTEXT = decimal.Context(prec=34, traps=[decimal.InvalidOperation, decimal.DivisionByZero, decimal.Overflow])

# What an expression may hold, for the message of one that holds something else.
_GRAMMAR = "an expression has field paths, literals, == != < <= > >=, + - * /, && || ! and parentheses"


class ExpressionError(ValueError):
    """An expression that cannot be used as written: its syntax, a name or
    field it does not have, a size past the limits. Found before any data
    is read."""


class EvaluationError(ValueError):
    """An expression that failed on the data: a field of something that is
    no object, a division by zero, an operator given values of the wrong
    kind."""


# --- the tree ------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Literal:
    value: Any  # Decimal, str, bool or None


@dataclasses.dataclass(frozen=True)
class Name:
    name: str


@dataclasses.dataclass(frozen=True)
class Field:
    target: Union[Name, Field]
    name: str


@dataclasses.dataclass(frozen=True)
class Unary:
    op: str  # "!"
    operand: Node


@dataclasses.dataclass(frozen=True)
class Binary:
    op: str
    left: Node
    right: Node


Node = Union[Literal, Name, Field, Unary, Binary]

_ARITHMETIC = ("+", "-", "*", "/")
_COMPARISON = ("==", "!=", "<", "<=", ">", ">=")
_LOGIC = ("&&", "||")
_KEYWORDS = {"true": True, "false": False, "null": None}

# --- parsing -------------------------------------------------------------------

_TOKEN = re.compile(
    r"""
    (?P<space>\s+)
  | (?P<number>\d+(?:\.\d+)?)
  | (?P<string>'[^']*'|"[^"]*")
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op>==|!=|<=|>=|&&|\|\||[<>+\-*/!.()])
    """,
    re.VERBOSE,
)


def _tokens(text: str) -> list[tuple[str, Any, int, str]]:
    """Each token as (kind, value, position, its text)."""
    found: list[tuple[str, Any, int, str]] = []
    at = 0
    while at < len(text):
        match = _TOKEN.match(text, at)
        if match is None:
            raise ExpressionError(f"unexpected {text[at]!r} at {at} in {text!r}: {_GRAMMAR}")
        kind = match.lastgroup
        word = match.group()
        if kind == "number":
            found.append(("value", decimal.Decimal(word), at, word))
        elif kind == "string":
            found.append(("value", word[1:-1], at, word))
        elif kind == "name":
            found.append(("value", _KEYWORDS[word], at, word) if word in _KEYWORDS else ("name", word, at, word))
        elif kind == "op":
            found.append(("op", word, at, word))
        at = match.end()
    found.append(("end", None, len(text), ""))
    return found


class _Parser:
    def __init__(self, text: str) -> None:
        self.text = text
        self.tokens = _tokens(text)
        self.at = 0
        self.depth = 0

    def peek(self) -> tuple[str, Any, int, str]:
        return self.tokens[self.at]

    def take(self) -> tuple[str, Any, int, str]:
        token = self.tokens[self.at]
        self.at += 1
        return token

    def is_op(self, *ops: str) -> bool:
        kind, value, _, _ = self.peek()
        return kind == "op" and value in ops

    def unexpected(self, token: tuple[str, Any, int, str]) -> ExpressionError:
        kind, _, at, word = token
        if kind == "end":
            return ExpressionError(f"{self.text!r} ends too early")
        return ExpressionError(f"unexpected {word!r} at {at} in {self.text!r}: {_GRAMMAR}")

    def deeper(self) -> None:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise ExpressionError(f"an expression nests at most {MAX_DEPTH} levels deep")

    def parse(self) -> Node:
        node = self.expr()
        if self.peek()[0] != "end":
            raise self.unexpected(self.peek())
        return node

    def expr(self) -> Node:
        self.deeper()
        try:
            node = self.conjunction()
            while self.is_op("||"):
                self.take()
                node = Binary("||", node, self.conjunction())
            return node
        finally:
            self.depth -= 1

    def conjunction(self) -> Node:
        node = self.compare()
        while self.is_op("&&"):
            self.take()
            node = Binary("&&", node, self.compare())
        return node

    def compare(self) -> Node:
        node = self.sum()
        if self.is_op(*_COMPARISON):
            op = self.take()[1]
            node = Binary(op, node, self.sum())
            if self.is_op(*_COMPARISON):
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
        while self.is_op("*", "/"):
            op = self.take()[1]
            node = Binary(op, node, self.unary())
        return node

    def unary(self) -> Node:
        if self.is_op("!"):
            self.take()
            self.deeper()
            try:
                return Unary("!", self.unary())
            finally:
                self.depth -= 1
        return self.primary()

    def primary(self) -> Node:
        token = self.take()
        kind, value, _, _ = token
        if kind == "value":
            return Literal(value)
        if kind == "name":
            node: Union[Name, Field] = Name(value)
            while self.is_op("."):
                self.take()
                name_kind, name, _, _ = after = self.take()
                if name_kind != "name":
                    raise self.unexpected(after)
                node = Field(node, name)
            return node
        if kind == "op" and value == "(":
            node = self.expr()
            if not self.is_op(")"):
                raise self.unexpected(self.peek())
            self.take()
            return node
        raise self.unexpected(token)


def parse(text: str) -> Node:
    """The tree of an expression; ExpressionError when it is not one."""
    if not isinstance(text, str) or not text.strip():
        raise ExpressionError("an expression is a non-empty string")
    if len(text) > MAX_LENGTH:
        raise ExpressionError(f"an expression has at most {MAX_LENGTH} characters, this one {len(text)}")
    return _Parser(text).parse()


def parse_path(text: str) -> tuple[str, ...]:
    """A field path (prices.economy, this) as its steps; () for this.
    ExpressionError for anything that is not a plain path."""
    node = parse(text)
    steps: list[str] = []
    while isinstance(node, Field):
        steps.append(node.name)
        node = node.target
    if not isinstance(node, Name):
        raise ExpressionError(f"{text!r} is not a field path")
    if node.name != "this":
        steps.append(node.name)
    return tuple(reversed(steps))


# --- names ---------------------------------------------------------------------


def names(node: Node) -> set[str]:
    """The free names an expression uses (fields, handles, this)."""
    if isinstance(node, Name):
        return {node.name}
    if isinstance(node, Field):
        return names(node.target)
    if isinstance(node, Unary):
        return names(node.operand)
    if isinstance(node, Binary):
        return names(node.left) | names(node.right)
    return set()


# --- the static check ----------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Scope:
    """The names an expression may use. row: the declared schema of this
    (None: an expression over handles only, as in $expr, inspect and
    {{...}}); handles: the handle IDs there are."""

    row: Optional[Mapping[str, Any]] = None
    handles: Collection[str] = frozenset()
    has_row: bool = False

    @classmethod
    def of_row(cls, row: Optional[Mapping[str, Any]], handles: Collection[str]) -> Scope:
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


def check(node: Node, scope: Scope) -> Optional[Mapping[str, Any]]:
    """The declared schema of what the expression gives, as far as the
    schema says (None when it does not); ExpressionError for a name or
    field it does not have."""
    if isinstance(node, Literal):
        return None
    if isinstance(node, Name):
        return _check_name(node.name, scope)
    if isinstance(node, Field):
        return field_schema(check(node.target, scope), node.name, _describe(node.target))
    if isinstance(node, Unary):
        check(node.operand, scope)
        return {"type": "boolean"}
    if isinstance(node, Binary):
        check(node.left, scope)
        check(node.right, scope)
        return None if node.op in _ARITHMETIC else {"type": "boolean"}
    raise ExpressionError(f"unknown expression {node!r}")


def _check_name(name: str, scope: Scope) -> Optional[Mapping[str, Any]]:
    if scope.has_row and name == "this":
        return scope.row
    if scope.has_row:
        props = _properties(scope.row)
        extra = scope.row.get("additionalProperties") if scope.row is not None else None
        if props is not None and name in props:
            return props[name]
        if isinstance(extra, Mapping) and name not in scope.handles:
            return extra
    if name in scope.handles:
        return None
    if scope.has_row:
        props = _properties(scope.row)
        kinds = _types(scope.row)
        if props is None and kinds and "object" not in kinds:
            raise ExpressionError(f"no field {name}: the result is {' or '.join(sorted(kinds))}; use this")
        if props is None:
            return None  # fields not declared
        fields = ", ".join(props) or "none"
        handles = f"; the handles are {', '.join(sorted(scope.handles))}" if scope.handles else ""
        raise ExpressionError(f"no field {name}; the fields are {fields}{handles}")
    handles = ", ".join(sorted(scope.handles)) or "none"
    raise ExpressionError(f"no handle {name}; the handles are {handles}")


def _describe(node: Node) -> str:
    if isinstance(node, Name):
        return node.name
    if isinstance(node, Field):
        return f"{_describe(node.target)}.{node.name}"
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
        return _eval(node, values)


def _eval(node: Node, values: Values) -> Any:
    if isinstance(node, Literal):
        return node.value
    if isinstance(node, Name):
        return _eval_name(node.name, values)
    if isinstance(node, Field):
        target = _eval(node.target, values)
        if not isinstance(target, Mapping):
            raise EvaluationError(f"{_describe(node.target)} is {_kind(target)}, not an object with field {node.name}")
        return target.get(node.name)  # null when the object has no such field
    if isinstance(node, Unary):
        return not _boolean(_eval(node.operand, values), "!")
    if isinstance(node, Binary):
        if node.op in _LOGIC:
            left = _boolean(_eval(node.left, values), node.op)
            if node.op == "&&" and not left:
                return False
            if node.op == "||" and left:
                return True
            return _boolean(_eval(node.right, values), node.op)
        return _binary(node.op, _eval(node.left, values), _eval(node.right, values))
    raise EvaluationError(f"unknown expression {node!r}")


def _eval_name(name: str, values: Values) -> Any:
    if values.has_row:
        if name == "this":
            return values.this
        if isinstance(values.this, Mapping) and name in values.this:
            return values.this[name]
    try:
        return values.handle(name)
    except LookupError:
        pass
    if values.has_row and isinstance(values.this, Mapping):
        return None  # a field this row does not have
    if values.has_row:
        raise EvaluationError(f"no field {name}: the result is {_kind(values.this)}; use this")
    raise EvaluationError(f"no handle {name}")


def _binary(op: str, left: Any, right: Any) -> Any:
    if op == "==":
        return equal(left, right)
    if op == "!=":
        return not equal(left, right)
    if op in ("<", "<=", ">", ">="):
        if _is_number(left) and _is_number(right):
            a, b = _number(left), _number(right)
        elif isinstance(left, str) and isinstance(right, str):
            a, b = left, right  # type: ignore[assignment]
        else:
            raise EvaluationError(f"cannot compare {_kind(left)} {op} {_kind(right)}")
        return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]
    a, b = _numeric(left, op), _numeric(right, op)
    try:
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        return a / b
    except ZeroDivisionError:
        raise EvaluationError("division by zero") from None
    except decimal.DecimalException as exc:
        if b == 0:
            raise EvaluationError("division by zero") from None
        raise EvaluationError(f"{_plain_number(a)} {op} {_plain_number(b)}: {type(exc).__name__}") from None


def equal(left: Any, right: Any) -> bool:
    """Equality on JSON values: numbers by value (1 == 1.0), a boolean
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
