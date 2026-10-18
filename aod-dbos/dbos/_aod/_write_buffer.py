"""Local write buffer: where prepare runs db steps (design §4.5).

prepare must see its own writes (read-your-own-writes) without them ever
reaching the database. The buffer gives it exactly that: run(call) executes
one db step against the business data plus this run's earlier writes, and
nothing it does is ever committed.

How it is built is internal. The buffer is a REPEATABLE READ transaction
that is always rolled back. It must not stay open across a model call, so
discard() rolls it back before each one, and the next run() opens a new
segment and first replays this run's writes into it. Callers see one
buffer; segments, their numbering and the replay are not part of its
interface.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from ._binding import BusinessTx, is_conflict_sqlstate
from ._errors import EarlyEnd, RetryableDbError
from ._types import IsolationLevel, StepCall, StepResult

if TYPE_CHECKING:
    from ._round import Round


class LocalWriteBuffer:
    def __init__(self, rnd: Round) -> None:
        self._rnd = rnd
        self._segment: Optional[BusinessTx] = None
        self._segments = 0

    def run(self, call: StepCall) -> StepResult:
        """Execute one db step in the buffer. A conflicting segment is
        reopened once; a second failure, or a replayed write that no longer
        gives its recorded result, ends prepare early (EarlyEnd)."""
        for attempt in range(2):
            try:
                return self._rnd.execute_db(self._open(), call)
            except RetryableDbError as exc:
                self.discard()
                if attempt == 0 and is_conflict_sqlstate(exc.sqlstate):
                    continue
                raise EarlyEnd(f"write buffer failed with {exc.sqlstate}") from exc
        raise AssertionError("unreachable")

    def discard(self) -> None:
        """Roll the current segment back. Called before every real compute
        and when prepare ends; the next run() rebuilds the buffer."""
        if self._segment is not None:
            tx, self._segment = self._segment, None
            self._rnd.binding.rollback(tx)

    def _open(self) -> BusinessTx:
        if self._segment is not None:
            return self._segment
        rnd = self._rnd
        self._segments += 1
        label = f"W{self._segments}"
        rnd.event("PREPARE", f"open write buffer ({label})")
        tx = self._segment = rnd.binding.begin(IsolationLevel.REPEATABLE_READ, label=label)
        try:
            for entry in rnd.log.write_entries():
                out = rnd.execute_db(tx, entry.call)
                if not out.same_as(entry.result):
                    rnd.event("PREPARE", "replayed write differs", entry.call)
                    rnd.deviations.record(entry.call)
                    raise EarlyEnd(f"replayed write {entry.call.key} differs")
        except BaseException:
            self.discard()
            raise
        return tx
