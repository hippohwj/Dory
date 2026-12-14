"""Memo (design §2.4, §3.1, §7).

The memo has one entry per step call of the workflow function, by step_id,
db and compute steps alike: its key, kind, function name, version,
canonical input, canonical result (with whether a db step's execution
changed rows or bound handles) and parent steps; and the function's outcome
once a run reached the end.

prepare starts from an empty memo and writes an entry for every call.
validate checks it entry by entry: a db step hits when V re-executes it
with the recorded input and gets the recorded result; a compute step is
taken as recorded. A step that deviates makes its descendants affected,
through the parents of the entries, and validate skips those. repair runs
the function again on a new memo: the entries of steps that are not
affected are claimed from the old memo, an affected compute step whose
input did not change reuses its old output, and the other calls execute
(§4.4). There are no versions: a run writes the memo anew. A run that
ends early (§4.5) writes the entries up to its end; the old ones past it
stay, and the next repair compares its calls there with them, while
validate checks only the run's own entries. The memo is never looked up by
input elsewhere than at the same position.

The entries are a list whose index is the step_id: every run of the
function numbers its calls from 0, and each call is appended, executed or
claimed. An async compute step, which other steps may overtake, reserves
its entry when it starts and fills it when it returns (reserve, fill).

The memo lives in the attempt's process memory only. Persisting it is
future work: nothing needs it to commit correctly, since a new execution
after a crash prepares again from an empty memo.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Collection
from dataclasses import dataclass
from typing import Optional

from ._types import Outcome, StepCall, StepKey, StepKind, StepResult


# The result of a reserved entry whose step has not returned yet.
PENDING = StepResult()


@dataclass(frozen=True)
class MemoEntry:
    call: StepCall
    result: StepResult
    # The earlier steps whose results or database writes the call reads
    # (§3.1): those its arguments came from and those the host gave, and for
    # a db step the run's latest earlier db step that changed rows or bound
    # handles.
    parents: tuple[StepKey, ...] = ()

    def depends_on(self, affected: Collection[int]) -> bool:
        """Whether a parent of the call is among the affected step_ids."""
        return depends_on(self.parents, affected)


def depends_on(parents: tuple[StepKey, ...], affected: Collection[int]) -> bool:
    """Whether a step with these parents is affected by the affected earlier
    steps."""
    return any(p.step_id in affected for p in parents)


class Memo:
    """The memo of one attempt, in process memory."""

    def __init__(self) -> None:
        self._entries: list[MemoEntry] = []
        # Set when a run reached the end; None while the memo is incomplete,
        # as after a run that ended early (§4.5).
        self.outcome: Optional[Outcome] = None
        # The entries the current run started from (start_run), and after a
        # run that ended early, those of them past its end.
        self._old: tuple[MemoEntry, ...] = ()
        self._past_end: tuple[MemoEntry, ...] = ()

    def __len__(self) -> int:
        return len(self._entries)

    def __getitem__(self, step_id: int) -> MemoEntry:
        return self._entries[step_id]

    @property
    def entries(self) -> tuple[MemoEntry, ...]:
        return tuple(self._entries)

    @property
    def complete(self) -> bool:
        return self.outcome is not None

    def start_run(self) -> tuple[MemoEntry, ...]:
        """Begin a run of the function: drop the entries and the outcome, and
        return the entries the run may claim (repair) or ignore (prepare):
        the last run's, and when it ended early, the old ones past its end."""
        self._old = tuple(self._entries) + self._past_end
        self._entries.clear()
        self._past_end = ()
        self.outcome = None
        return self._old

    def end_early(self) -> None:
        """The run ended early (§4.5): keep the entries it started from that
        lie past its end, for the next run to compare with."""
        self._past_end = self._old[len(self._entries):]

    def add(
        self, call: StepCall, result: StepResult, parents: tuple[StepKey, ...] = ()
    ) -> MemoEntry:
        # The index is the step_id: a call is appended right after the ones before it.
        assert call.key.step_id == len(self._entries), (call.key, len(self._entries))
        entry = MemoEntry(call, result, parents)
        self._entries.append(entry)
        return entry

    def reserve(self, call: StepCall, parents: tuple[StepKey, ...] = ()) -> None:
        """The entry of a step that has started; fill gives its result."""
        self.add(call, PENDING, parents)

    def fill(self, step_id: int, result: StepResult) -> None:
        entry = self._entries[step_id]
        assert entry.result is PENDING, entry.call.key
        self._entries[step_id] = dataclasses.replace(entry, result=result)

    def effect_entries(self) -> list[MemoEntry]:
        """The entries of the db steps in the memo whose execution changed
        rows or bound handles (StepResult.has_effect), in call order: a db
        step outside V re-executes them first, so that it reads what they
        left (§4.5); a db step that left nothing is not re-executed. These
        are always this run's earlier db steps, executed or claimed, with
        the results the run took: what early validation compares the
        re-executed steps with."""
        return [
            e for e in self._entries if e.call.kind is StepKind.DB and e.result.has_effect
        ]
