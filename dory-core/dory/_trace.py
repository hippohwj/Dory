"""The trace: the calls one run of the workflow function made, in order, each
with its input and its result.

Every run writes a trace of its own and reads the one before it: Validate
checks each Reason call against Speculate's or the last Repair's, and Repair
takes the results before the deviation from Validate's (_protocol.py). A call is
compared only with the entry at its own position, and a trace lives in the
memory of the process only.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from typing import Any, Optional

from ._types import Call, CallKind, Result


@dataclass(frozen=True)
class Entry:
    call: Call
    result: Optional[Result]  # None: an async Reason call that has not returned yet
    cancelled: bool = False  # an async Reason call the function cancelled

    @property
    def awaited(self) -> bool:
        """Whether it is an async call's: its caller gets a coroutine."""
        return self.result is None or self.result.awaited

    def holds(self, call: Call) -> bool:
        """Whether this is the entry of the same call, with its result."""
        return self.result is not None and self.call == call


class Trace:
    """One run's trace. When the run ended at a deviation, `rest` holds what
    the trace it was checked against had from there on: only the optimizations
    look at that (selective reuse and early repair). `returned` holds what the
    function returned at the end of the trace, for a V that skips the glue
    code (Validate.run_calls); None when it raised, or the run ended before."""

    def __init__(self, entries: tuple[Entry, ...] = (), rest: tuple[Entry, ...] = ()) -> None:
        self._entries = list(entries)
        self._rest = rest
        self.returned: Optional[tuple[Any]] = None

    def __len__(self) -> int:
        return len(self._entries)

    def __getitem__(self, position: int) -> Entry:
        return self._entries[position]

    def at(self, position: int) -> Optional[Entry]:
        """The entry at this position, one of the rest included."""
        if position < len(self._entries):
            return self._entries[position]
        i = position - len(self._entries)
        return self._rest[i] if i < len(self._rest) else None

    def cut(self, position: int, old: Trace) -> Trace:
        """This trace up to a deviation at position. The rest is this run's
        own entries from there on, then those of old, the trace it read."""
        own = tuple(self._entries)
        after = (*old._entries, *old._rest)[max(position, len(own)) :]
        return Trace(own[:position], (*own[position:], *after))

    def add(self, entry: Entry) -> Entry:
        # A call's position is its index: each is added right after the one before it.
        assert entry.call.position == len(self._entries), (str(entry.call), len(self._entries))
        self._entries.append(entry)
        return entry

    def change(self, position: int, **values: Any) -> None:
        self._entries[position] = dataclasses.replace(self._entries[position], **values)

    def data_calls(self) -> list[Entry]:
        """The Data calls so far: a private execution replays them first."""
        return [e for e in self._entries if e.call.kind is CallKind.DATA]
