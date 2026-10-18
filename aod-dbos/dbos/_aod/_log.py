"""Step log and candidate trace (design §2.4, §3.1, §4.3).

The step log records every step of a run of the body, db and compute
alike: its key, kind, name, version, canonical input and canonical result.
validate replays the db entries and compares their results; compute entries
are reused as recorded. Only compute results are also persisted, in the
memo, because only they can be reused without running again.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ._errors import Nondeterminism
from ._types import Outcome, StepCall, StepKind, StepResult


@dataclass
class LogEntry:
    call: StepCall
    result: StepResult
    claimed: bool = True


@dataclass(frozen=True)
class Trace:
    """Candidate trace: the log of the last prepare, its outcome, and whether
    the body ran to the end (§3.1). Lives only in process memory (§8.1)."""

    entries: tuple[LogEntry, ...] = ()
    outcome: Optional[Outcome] = None
    complete: bool = False


class StepLog:
    """This round's steps, in call order.

    validate appends unclaimed entries; repair must reclaim them in order
    before the body may call a new step (§4.3). Entries the body calls are
    claimed when added.
    """

    def __init__(self) -> None:
        self._entries: list[LogEntry] = []
        self._next_unclaimed = 0

    @property
    def entries(self) -> tuple[LogEntry, ...]:
        return tuple(self._entries)

    @property
    def has_unclaimed(self) -> bool:
        return self._next_unclaimed < len(self._entries)

    def add(self, call: StepCall, result: StepResult) -> LogEntry:
        """Record a step the body just called and that ran this round."""
        self.require_all_claimed()
        entry = LogEntry(call, result, claimed=True)
        self._entries.append(entry)
        self._next_unclaimed = len(self._entries)
        return entry

    def add_replayed(self, call: StepCall, result: StepResult) -> LogEntry:
        """Record a trace entry replayed by validate; repair must claim it."""
        entry = LogEntry(call, result, claimed=False)
        self._entries.append(entry)
        return entry

    def next_unclaimed_matches(self, call: StepCall) -> bool:
        return self.has_unclaimed and self._entries[self._next_unclaimed].call == call

    def claim(self, call: StepCall) -> LogEntry:
        if not self.next_unclaimed_matches(call):
            raise Nondeterminism(f"cannot claim {call.key}")
        entry = self._entries[self._next_unclaimed]
        entry.claimed = True
        self._next_unclaimed += 1
        return entry

    def require_all_claimed(self) -> None:
        """Required before a new step, before commit and before a candidate
        is formed (§4.3)."""
        if self.has_unclaimed:
            pending = self._entries[self._next_unclaimed].call.key
            raise Nondeterminism(f"entry {pending} was not reclaimed")

    def write_entries(self) -> list[LogEntry]:
        """db entries that wrote; a new write buffer segment replays them (§4.5)."""
        return [e for e in self._entries if e.call.kind is StepKind.DB and e.result.wrote]

    def snapshot(self, outcome: Optional[Outcome], complete: bool) -> Trace:
        self.require_all_claimed()
        return Trace(tuple(self._entries), outcome, complete)
