"""Dory's own value types. The core uses only these, plain Python values and
SQLAlchemy; no type of an agent framework reaches it.

    workflow       a function f. Its external calls take effect once, together,
                   or not at all
    call           one external call f makes: a Data call (SQL on the business
                   database) or a Reason call (one LLM call)
    position       a call's index in one run of f, from 0
    trace          the calls of one run of f with their results (_trace.py)
"""

from __future__ import annotations

import enum
import hashlib
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from typing import Any, Awaitable, Callable, Optional, Union

from ._errors import CanonicalError


class CallKind(str, enum.Enum):
    """The two kinds of external call a workflow makes."""

    DATA = "data"
    REASON = "reason"


# What performs a call: the closure the workflow function passes with it, which
# takes no arguments. The core invokes it when and where the protocol requires,
# or not at all.
Callback = Callable[[], Any]


@dataclass(frozen=True)
class Call:
    """One external call of the workflow function. Two calls are the same
    when position, kind, name and canonical input are; for a Reason call the
    input is the complete request to the LLM."""

    position: int
    name: str
    kind: CallKind
    input_bytes: bytes = field(repr=False)  # canonical encoding of the input
    callback: Callback = field(compare=False, repr=False)
    # A Data call's number in its run: 1 for the first, Reason calls not
    # counted. The same in every run that made the same calls. None for
    # Reason calls.
    number: Optional[int] = field(default=None, compare=False, repr=False)
    # The row locks a Data call took when it was last executed, each a statement
    # with its parameters. Only PostgreSQL's binding keeps and uses them.
    row_locks: list[tuple[str, Any]] = field(default_factory=list, compare=False, repr=False)

    @property
    def digest(self) -> str:
        """A digest of the canonical input, for a framework that records the
        call and has to know it again."""
        return hashlib.sha256(self.input_bytes).hexdigest()

    def __str__(self) -> str:
        return f"{self.position}:{self.name}"


@dataclass(frozen=True)
class Result:
    """What a call returned, in canonical bytes, or the error it ended with.
    Results are equal when these are, byte for byte.

    awaited    whether it is an async Reason call's. A run that takes the
               result does not invoke the callback, and learns it from here.
    overtaken  an async Reason call's: how many calls started while it ran. A
               run that takes the result lets as many start first, so that
               the calls after it are numbered alike.
    left       a Data call's: whether it left something in its transaction that
               a later Data call can see, rows it changed or variables it bound.
               Measured with the setting skip_read_only; None where it was not
               or could not be, which counts as yes."""

    output: Optional[bytes] = None
    error: Optional[CanonicalError] = None
    awaited: bool = field(default=False, compare=False)
    overtaken: int = field(default=0, compare=False)
    left: Optional[bool] = field(default=None, compare=False)

    def to_dict(self) -> dict[str, Any]:
        """The result as JSON values, for a framework to record."""
        return {
            "output": None if self.output is None else self.output.decode("utf-8"),
            "error": None if self.error is None else asdict(self.error),
            "awaited": self.awaited,
            "overtaken": self.overtaken,
        }

    @staticmethod
    def from_dict(data: Mapping[str, Any]) -> Result:
        output, error = data["output"], data["error"]
        return Result(
            None if output is None else output.encode("utf-8"),
            None if error is None else CanonicalError(**error),
            data.get("awaited", False),
            data.get("overtaken", 0),
        )


# A durable framework's step (Section 3.5; Dory.run's step, and the adapters'):
# (call, execute) -> the call's result as JSON values (Result.to_dict). It
# returns what it recorded for the call in an earlier execution of the
# workflow, or calls execute and records what that returns; what execute raises
# is no result, and passes through it. For an async Reason call execute is a
# coroutine function, and what the step returns is awaited. A callback that is
# async without being a coroutine function, a lambda around an async call, is
# only found out when it is invoked: the first execute then raises, and the
# step is called again with the coroutine function.
Execute = Callable[[], Union[dict[str, Any], Awaitable[dict[str, Any]]]]
Step = Callable[[Call, Execute], Any]


@dataclass(frozen=True)
class Current:
    """The Dory run in the calling context (dory.current())."""

    # The code runs in V, the transaction that commits. V skips the function's
    # glue code while the Data calls return the same, so what is to happen in V
    # alone does not go behind this in the function, but into finish
    # (Dory.run).
    in_v: bool
