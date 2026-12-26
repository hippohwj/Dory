"""Variables: values a Data call keeps in its transaction for the later Data
calls of that transaction, without returning them (the paper's opaque variable
bindings, Section 5.1).

Each transaction, V or a private one, has an environment: a map from a
variable's name to its value, in memory, empty when the transaction begins
and gone when it ends (BusinessTx.env). A Data call binds values in it and
reads the values earlier calls of the same transaction bound. Every
transaction builds its own: a private one replays the run's earlier Data calls
in order, and in V the workflow runs all of them. So a value is bound once in
every transaction, at its place, and is the one that transaction read; a later
call gets that value, never one carried over from another transaction. The
trace has only what a call returned, never a bound value.

A call's new variables take effect when the call ends with a result: when its
savepoint is released (on SQL Server's memory-optimized tables, which have
none, when it returns). A call that fails, or whose savepoint is rolled back,
leaves none.

The names are the adapter's.
"""

from __future__ import annotations

import copy
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from typing import Any, Optional


class VariableError(Exception):
    """A variable that the transaction does not hold, or one bound twice.
    Raised inside a Data call, it is the call's error like any other. Its
    message has the name, never a value."""


@dataclass(eq=False)
class CallScope:
    """The Data call whose function runs in this context: its transaction's
    environment, its number in the run (Call.number) and the values it bound so far, which join
    the environment when the call ends with a result."""

    env: dict[str, Any]
    number: Optional[int]
    new: dict[str, Any] = field(default_factory=dict)

    def bind(self, name: str, value: Any) -> None:
        _check(name)
        if name in self.env or name in self.new:
            raise VariableError(f"variable {name} is bound already")
        self.new[name] = copy.deepcopy(value)

    def bound(self, name: str) -> Any:
        _check(name)
        if name in self.new:
            return copy.deepcopy(self.new[name])
        if name in self.env:
            return copy.deepcopy(self.env[name])
        raise VariableError(f"no variable {name}")

    def names(self) -> list[str]:
        """The variables the call can read: its transaction's and its own new ones."""
        return sorted({*self.env, *self.new})

    def publish(self) -> None:
        """The call ended with a result: its bindings join the environment."""
        self.env.update(self.new)
        self.new = {}


def _check(name: object) -> None:
    if not isinstance(name, str) or not name:
        raise VariableError(f"a variable's name is a non-empty string, not {type(name).__name__}")


# The Data call whose function runs in this context (set by
# DatabaseBinding.run_in_savepoint).
_scope: ContextVar[Optional[CallScope]] = ContextVar("dory_call_scope", default=None)


def current() -> Optional[CallScope]:
    return _scope.get()


def enter(scope: CallScope) -> Token[Optional[CallScope]]:
    return _scope.set(scope)


def leave(token: Token[Optional[CallScope]]) -> None:
    _scope.reset(token)
