"""Memo (design §2.4, §3.1, §7).

The memo has one entry per step call of the workflow function, by step_id,
db and compute steps alike: its key, kind, function name, version,
canonical input, canonical result and parent steps; and the function's
outcome once a run reached the end.

prepare starts from an empty memo and writes an entry for every call.
validate checks it entry by entry: a db step hits when V re-executes it
with the recorded input and gets the recorded result; a compute step is
taken as recorded. repair keeps the entries before the deviation, which the
function claims in order, and overwrites the memo from the deviation on.
There are no versions: a new value replaces the old one. The memo is never
looked up by input: a hit only compares the entry at the same position.

The entries are a list whose index is the step_id: every run of the
function numbers its calls from 0, and each executed call is appended. So
"overwrite from the deviation i on" is: drop the entries from i on
(start_run(keep=i)), let the function claim entries 0 to i-1, and append
the calls it makes from step i on (add). An async compute step, which other
steps may overtake, reserves its entry when it starts and fills it when it
returns (reserve, fill).

The memo lives in the attempt's process memory only. Persisting it is
future work: nothing needs it to commit correctly, since a new execution
after a crash prepares again from an empty memo.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Optional

from ._types import Outcome, StepCall, StepKey, StepKind, StepResult


# The result of a reserved entry whose step has not returned yet.
PENDING = StepResult()


@dataclass(frozen=True)
class MemoEntry:
    call: StepCall
    result: StepResult
    # Earlier steps whose results the call's arguments contain (§3.1). For
    # diagnosis only: validate and repair never read it.
    parents: tuple[StepKey, ...] = ()


class Memo:
    """The memo of one attempt, in process memory, and which step each value
    handed to the function in the current run came from."""

    def __init__(self) -> None:
        self._entries: list[MemoEntry] = []
        # Set when a run reached the end; None while the memo is incomplete,
        # as after a run that ended early (§4.5).
        self.outcome: Optional[Outcome] = None
        self._origin: dict[int, StepKey] = {}  # id of a handed value -> its step
        self._handed: list[Any] = []  # keeps those values alive, so their ids stay theirs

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

    def start_run(self, keep: int) -> None:
        """Begin a run of the function: keep the first `keep` entries (repair
        keeps those before the deviation, prepare none) and drop the rest and
        the outcome. The values handed to an earlier run say nothing about
        this one."""
        del self._entries[keep:]
        self.outcome = None
        self._origin.clear()
        self._handed.clear()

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

    def db_steps(self) -> list[StepCall]:
        """The db step calls in the memo, in call order; a db step outside V
        re-executes them first (§4.5). Repair executes nothing before it has
        claimed the kept entries, so these are always this run's earlier db
        steps."""
        return [e.call for e in self._entries if e.call.kind is StepKind.DB]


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
