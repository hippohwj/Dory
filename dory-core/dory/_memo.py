"""Memo (design §2.4, §3.1, §7): the record of one run of the workflow
function.

It has one entry per step call, by step_id, db and compute steps alike: the
call (its key, kind, function name, version and canonical input), its
canonical result, and for a db step the snapshot it read on.

Every run of the function writes a memo of its own, prepare and repair
outside V and validate in V, and reads the one before it: validate takes the
compute steps' results from it, and repair also the results before the
deviation (_attempt.py). A result is taken only for the same call: the same
position in the run, the same step and version, and an input that is equal
byte for byte. The memo is never looked up by input at another position.

A run that ended before the function did (validate at a deviation, a run
outside V that ended early, §4.5) has entries up to its end only. The
entries the memo before it had from there on are its tail: results that are
still good for a call that turns out to be the same.

The entries are a list whose index is the step_id: every run numbers its
calls from 0, and each call is appended, executed or taken. An async compute
step, which other steps may overtake, reserves its entry when it starts and
fills it when it returns (reserve, fill).

The memo lives in the attempt's process memory only: nothing needs it to
commit correctly. A host that makes workflows durable keeps a record of each
completed step, from which a new execution after a crash prepares again
(_records.py).
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from typing import Optional

from ._types import StepCall, StepKind, StepResult


# The result of a reserved entry whose step has not returned yet.
PENDING = StepResult()


@dataclass(frozen=True)
class MemoEntry:
    call: StepCall
    result: StepResult
    # A db step's: the snapshot of the transaction it ran in (_progress.py).
    snapshot: Optional[str] = None
    # An async step's: how many steps started while it ran, and whether the
    # function cancelled it. A run that takes its result does the same again
    # (Attempt._in_turn).
    overtaken: int = 0
    cancelled: bool = False

    def records(self, call: StepCall) -> bool:
        """Whether this is the entry of the same call, with its result."""
        return self.call == call and self.result is not PENDING


class Memo:
    """The memo of one run of the workflow function, in process memory."""

    def __init__(self, entries: tuple[MemoEntry, ...] = (), tail: tuple[MemoEntry, ...] = ()) -> None:
        self._entries: list[MemoEntry] = list(entries)
        # The entries of the memo before this one from this run's end on, set
        # when the run has ended: tail[0] is at position len(self).
        self.tail = tail
        self.complete = False  # the run reached the function's end

    def __len__(self) -> int:
        return len(self._entries)

    def __getitem__(self, step_id: int) -> MemoEntry:
        return self._entries[step_id]

    @property
    def entries(self) -> tuple[MemoEntry, ...]:
        return tuple(self._entries)

    # --- read by the next run -------------------------------------------------

    def own(self, step_id: int) -> Optional[MemoEntry]:
        """The run's own entry at this position, not one of the tail."""
        return self._entries[step_id] if step_id < len(self._entries) else None

    def past_end(self, step_id: int) -> Optional[MemoEntry]:
        """The tail's entry at this position, past the run's end."""
        i = step_id - len(self._entries)
        return self.tail[i] if 0 <= i < len(self.tail) else None

    def rest(self, step_id: int) -> tuple[MemoEntry, ...]:
        """The entries from this position on, the tail's included."""
        return (*self._entries, *self.tail)[step_id:]

    # --- written by the run ---------------------------------------------------

    def add(self, entry: MemoEntry) -> MemoEntry:
        # The index is the step_id: a call is appended right after the ones before it.
        assert entry.call.key.step_id == len(self._entries), (entry.call.key, len(self._entries))
        self._entries.append(entry)
        return entry

    def reserve(self, call: StepCall) -> None:
        """The entry of a step that has started; fill gives its result."""
        self.add(MemoEntry(call, PENDING))

    def fill(self, step_id: int, result: StepResult, overtaken: int, cancelled: bool) -> None:
        entry = self._entries[step_id]
        assert entry.result is PENDING, entry.call.key
        self._entries[step_id] = dataclasses.replace(
            entry, result=result, overtaken=overtaken, cancelled=cancelled
        )

    def learn(self, step_id: int, left: Optional[bool]) -> None:
        """What a db step left in its transaction, measured when it was
        executed again (StepResult.left)."""
        entry = self._entries[step_id]
        self._entries[step_id] = dataclasses.replace(
            entry, result=dataclasses.replace(entry.result, left=left)
        )

    def db_entries(self) -> list[MemoEntry]:
        """The run's db steps so far, in call order: a db step outside V
        re-executes them first (§4.5), or those of them that left something
        there (Attempt._run_outside_v)."""
        return [e for e in self._entries if e.call.kind is StepKind.DB]
