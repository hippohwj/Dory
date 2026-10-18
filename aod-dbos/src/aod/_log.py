"""Task log and candidate trace (design §2.4, §3.1, §4.3)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ._errors import Nondeterminism
from ._types import Outcome, TaskCall, TaskKind, TaskResult


@dataclass
class LogEntry:
    call: TaskCall
    result: TaskResult
    claimed: bool = True


@dataclass(frozen=True)
class Trace:
    """Candidate trace: the previous round's log, its outcome, and whether
    the body ran to the end (§3.1). Lives only in process memory (§8.1)."""

    entries: tuple[LogEntry, ...] = ()
    outcome: Optional[Outcome] = None
    complete: bool = False

    @staticmethod
    def empty() -> Trace:
        return Trace()


class TaskLog:
    """This round's tasks, in issue order.

    validate appends unclaimed entries; repair must reclaim them in order
    before the body may issue a new task (§4.3). Entries the body issues are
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

    def add(self, call: TaskCall, result: TaskResult) -> LogEntry:
        """Record a task the body just issued and that ran this round."""
        self.require_all_claimed()
        entry = LogEntry(call, result, claimed=True)
        self._entries.append(entry)
        self._next_unclaimed = len(self._entries)
        return entry

    def add_replayed(self, call: TaskCall, result: TaskResult) -> LogEntry:
        """Record a trace entry replayed by validate; repair must claim it."""
        entry = LogEntry(call, result, claimed=False)
        self._entries.append(entry)
        return entry

    def next_unclaimed_matches(self, call: TaskCall) -> bool:
        return self.has_unclaimed and self._entries[self._next_unclaimed].call == call

    def claim(self, call: TaskCall) -> LogEntry:
        if not self.next_unclaimed_matches(call):
            raise Nondeterminism(f"cannot claim {call.key}")
        entry = self._entries[self._next_unclaimed]
        entry.claimed = True
        self._next_unclaimed += 1
        return entry

    def require_all_claimed(self) -> None:
        """Required before a new task, before PREPARE, before commit and
        before a candidate is formed (§4.3)."""
        if self.has_unclaimed:
            pending = self._entries[self._next_unclaimed].call.key
            raise Nondeterminism(f"entry {pending} was not reclaimed")

    def write_entries(self) -> list[LogEntry]:
        """db entries that wrote; a new W segment replays them (§4.5)."""
        return [e for e in self._entries if e.call.kind is TaskKind.DB and e.result.wrote]

    def snapshot(self, outcome: Optional[Outcome], complete: bool) -> Trace:
        self.require_all_claimed()
        return Trace(tuple(self._entries), outcome, complete)
