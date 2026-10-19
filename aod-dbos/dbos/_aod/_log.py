"""Step log and trace (design §2.4, §3.1, §4.3).

The step log records every step call of one run of the workflow function,
transactions and steps alike: its key, kind, function name, version,
canonical input and canonical result. When the run ends the log becomes a
trace: what validate checks. Every entry is also recorded in the step
outputs (aod_meta.step_outputs).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ._types import Outcome, StepCall, StepKind, StepResult


@dataclass(frozen=True)
class LogEntry:
    call: StepCall
    result: StepResult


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
    """The step calls of the run in progress, in call order."""

    def __init__(self, trace_no: int) -> None:
        self.trace_no = trace_no
        self._entries: list[LogEntry] = []

    def __len__(self) -> int:
        return len(self._entries)

    def add(self, call: StepCall, result: StepResult) -> LogEntry:
        entry = LogEntry(call, result)
        self._entries.append(entry)
        return entry

    def transactions(self) -> list[StepCall]:
        """This run's transaction calls so far, in call order; a transaction
        outside V re-executes them first (§4.5)."""
        return [e.call for e in self._entries if e.call.kind is StepKind.TRANSACTION]

    def snapshot(self, outcome: Optional[Outcome]) -> Trace:
        return Trace(self.trace_no, tuple(self._entries), outcome)
