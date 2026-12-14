"""Handles: values a db step keeps in its business transaction for the later
db steps of that transaction, without returning them (observation reduction:
a value passed on unread).

Each business transaction, V or one outside V, has an environment: a map
from handle ID to value, in memory, empty when the transaction begins and
gone when it ends (BusinessTx.env). A db step binds values in it and reads
the values earlier steps of the same transaction bound. Dory's replay
rebuilds it: a transaction outside V re-executes in order the run's earlier
db steps that changed rows or bound handles (a step that binds one is among
them), and V re-executes all of them, so a producer runs once in every
transaction, at its recorded place, and binds the value that transaction
reads; a consumer gets that value, never one carried over from another
transaction. Only what a step returns is recorded and compared; a bound
value never is.

A step's new bindings take effect when the step ends with a result: when
its savepoint is released (on SQL Server's memory-optimized tables, which
have none, when it returns). A step that fails, or whose savepoint is rolled
back, leaves none.

The handle IDs are the host's (a tool wrapper builds them from a field's
name, the step's number and a row's key); Dory gives the number of the
executing db step, 1 for the run's first, compute steps not counted, which
is the same in every replay.
"""

from __future__ import annotations

import copy
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from typing import Any, Optional

from ._errors import DoryError, Reason


class HandleError(Exception):
    """A handle ID that the transaction does not hold, or one bound twice.
    Raised inside a db step, it is the step's error like any other: recorded,
    and compared when the step is re-executed. Its message names the ID,
    never a value."""


@dataclass(eq=False)
class StepScope:
    """The db step whose function runs in this context: its transaction's
    environment, its number in the run (None for a step called without one,
    as in tests of the binding) and the values it bound so far, which join
    the environment when the step ends with a result."""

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
        """The handle IDs the step can read: its transaction's and its own new ones."""
        return sorted({*self.env, *self.new})

    def step_number(self) -> int:
        if self.number is None:
            raise DoryError(Reason.UNSUPPORTED, "the executing db step has no number")
        return self.number

    def publish(self) -> None:
        """The step ended with a result: its bindings join the environment."""
        self.env.update(self.new)
        self.new = {}


def _check(handle_id: object) -> None:
    if not isinstance(handle_id, str) or not handle_id:
        raise HandleError(f"a handle ID is a non-empty string, not {type(handle_id).__name__}")


# The db step whose function runs in this context (set by
# DatabaseBinding.run_in_savepoint).
_scope: ContextVar[Optional[StepScope]] = ContextVar("dory_step_scope", default=None)


def current() -> Optional[StepScope]:
    return _scope.get()


def enter(scope: StepScope) -> Token[Optional[StepScope]]:
    return _scope.set(scope)


def leave(token: Token[Optional[StepScope]]) -> None:
    _scope.reset(token)
