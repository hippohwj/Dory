"""Step log and trace (design §2.4, §3.1, §4.3).

The step log records every step call of one run of the workflow function,
transactions and steps alike: its key, kind, function name, version,
canonical input, canonical result and parent steps. When the run ends the
log becomes a trace: what validate checks. Every entry is also recorded in
the step outputs (aod_meta.step_outputs), without its parent steps.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Optional

from ._types import Outcome, StepCall, StepKey, StepKind, StepResult


@dataclass(frozen=True)
class LogEntry:
    call: StepCall
    result: StepResult
    # Earlier steps whose results the call's arguments contain (§3.1). For
    # diagnosis only: validate and repair never read it.
    parents: tuple[StepKey, ...] = ()


@dataclass(frozen=True)
class Trace:
    """One run of the workflow function: its step calls in order, and its
    outcome when it ran to the end (§3.1). Incomplete when the run ended
    early (§4.5). Kept in process memory; its entries are also recorded as
    step outputs under trace_no."""

    trace_no: int
    entries: tuple[LogEntry, ...]
    outcome: Optional[Outcome]

    @property
    def complete(self) -> bool:
        return self.outcome is not None


class StepLog:
    """The step calls of the run in progress, in call order, and which step
    each value handed to the function came from."""

    def __init__(self, trace_no: int) -> None:
        self.trace_no = trace_no
        self._entries: list[LogEntry] = []
        self._origin: dict[int, StepKey] = {}  # id of a handed value -> its step
        self._handed: list[Any] = []  # keeps those values alive, so their ids stay theirs

    def __len__(self) -> int:
        return len(self._entries)

    def add(
        self, call: StepCall, result: StepResult, parents: tuple[StepKey, ...] = ()
    ) -> LogEntry:
        entry = LogEntry(call, result, parents)
        self._entries.append(entry)
        return entry

    def handed(self, value: Any, key: StepKey) -> Any:
        """Note that the function receives value as the result of step key,
        and return it."""
        self._handed.append(value)
        for v in _values(value):
            if not _shared(v):
                self._origin[id(v)] = key
        return value

    def parents_of(self, args: tuple[Any, ...], kwargs: dict[str, Any]) -> tuple[StepKey, ...]:
        """The steps whose results, or values inside them, the arguments
        contain as the same objects. Not seen: values the function computes
        from a result (total + 1, an f-string), shared objects such as None,
        booleans and small ints, and dependencies through a branch or
        through the database (§3.1)."""
        found = {self._origin[id(v)] for v in _values((args, kwargs)) if id(v) in self._origin}
        return tuple(sorted(found))

    def transactions(self) -> list[StepCall]:
        """This run's transaction calls so far, in call order; a transaction
        outside V re-executes them first (§4.5)."""
        return [e.call for e in self._entries if e.call.kind is StepKind.TRANSACTION]

    def snapshot(self, outcome: Optional[Outcome]) -> Trace:
        return Trace(self.trace_no, tuple(self._entries), outcome)


def _values(root: Any) -> Iterator[Any]:
    """root and every value inside it: items of lists, tuples and sets,
    values of dicts, and fields of dataclasses and pydantic models."""
    stack, seen = [root], set()
    while stack:
        v = stack.pop()
        if id(v) in seen:
            continue
        seen.add(id(v))
        yield v
        if isinstance(v, dict):
            stack.extend(v.values())
        elif isinstance(v, (list, tuple, set, frozenset)):
            stack.extend(v)
        elif dataclasses.is_dataclass(v) and not isinstance(v, type):
            stack.extend(getattr(v, f.name) for f in dataclasses.fields(v))
        elif hasattr(type(v), "model_fields"):  # pydantic
            stack.extend(getattr(v, name) for name in type(v).model_fields)


def _shared(v: Any) -> bool:
    """Objects CPython also hands to unrelated code: their identity says
    nothing about where they came from."""
    if v is None or isinstance(v, bool):
        return True
    if isinstance(v, int):
        return -5 <= v <= 256
    if isinstance(v, (str, bytes)):
        return len(v) <= 1
    return isinstance(v, tuple) and not v
