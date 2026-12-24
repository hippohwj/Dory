"""Handles: values a Data call keeps in its business transaction for the later
Data calls of that transaction, without returning them (observation reduction:
a value passed on unread).

Each business transaction, V or one outside V, has an environment: a map
from handle ID to value, in memory, empty when the transaction begins and
gone when it ends (BusinessTx.env). A Data call binds values in it and reads
the values earlier calls of the same transaction bound. Every transaction
builds its own: one outside V re-executes the run's earlier Data calls in
order, and in V the workflow function runs all of them. So a producer runs
once in every transaction, at its place, and binds the value that
transaction reads; a consumer gets that value, never one carried over from
another transaction. Only what a call returns is recorded; a bound value
never is.

A call's new bindings take effect when the call ends with a result: when
its savepoint is released (on SQL Server's memory-optimized tables, which
have none, when it returns). A call that fails, or whose savepoint is rolled
back, leaves none.

The handle IDs are the host's (a tool wrapper builds them from a field's
name, the call's number and a row's key); Dory gives the number of the
executing Data call, 1 for the run's first, Reason calls not counted, which
is the same in every run that made the same calls.
"""

from __future__ import annotations

import copy
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from typing import Any, Optional


class HandleError(Exception):
    """A handle ID that the transaction does not hold, or one bound twice.
    Raised inside a Data call, it is the call's error like any other: recorded,
    and compared when the call is re-executed. Its message names the ID,
    never a value."""


@dataclass(eq=False)
class CallScope:
    """The Data call whose function runs in this context: its transaction's
    environment, its number in the run (Call.number) and the values it bound so far, which join
    the environment when the call ends with a result."""

    env: dict[str, Any]
    number: Optional[int]
    new: dict[str, Any] = field(default_factory=dict)

    def bind(self, handle_id: str, value: Any) -> None:
        _check(handle_id)
        if handle_id in self.env or handle_id in self.new:
            raise HandleError(f"handle {handle_id} is bound already")
        self.new[handle_id] = copy.deepcopy(value)

    def bound(self, handle_id: str) -> Any:
        _check(handle_id)
        if handle_id in self.new:
            return copy.deepcopy(self.new[handle_id])
        if handle_id in self.env:
            return copy.deepcopy(self.env[handle_id])
        raise HandleError(f"no handle {handle_id}")

    def ids(self) -> list[str]:
        """The handle IDs the call can read: its transaction's and its own new ones."""
        return sorted({*self.env, *self.new})

    def publish(self) -> None:
        """The call ended with a result: its bindings join the environment."""
        self.env.update(self.new)
        self.new = {}


def _check(handle_id: object) -> None:
    if not isinstance(handle_id, str) or not handle_id:
        raise HandleError(f"a handle ID is a non-empty string, not {type(handle_id).__name__}")


# The Data call whose function runs in this context (set by
# DatabaseBinding.run_in_savepoint).
_scope: ContextVar[Optional[CallScope]] = ContextVar("dory_call_scope", default=None)


def current() -> Optional[CallScope]:
    return _scope.get()


def enter(scope: CallScope) -> Token[Optional[CallScope]]:
    return _scope.set(scope)


def leave(token: Token[Optional[CallScope]]) -> None:
    _scope.reset(token)
