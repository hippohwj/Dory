"""Step records: what a host that makes workflows durable, such as DBOS,
keeps of a Dory workflow, so that a new execution after a crash goes on where
the last one stopped (the paper's Section 3.5, crash recovery).

Dory persists no steps itself. In prepare and repair every step call is a
step of the host's: when it has completed, Dory hands the host a StepRecord
(StepRecords.save), and the host writes it down. After a crash the host runs
the workflow again under the same ID, as a new execution. Its prepare is
another run of the function outside V, which takes the recorded results of
the calls it makes, as repair takes the memo's, and executes the first call
that had not completed. The recorded results may be out of date; nothing
trusts them. validate runs every db step in V and compares every request, as
always.

The records are one memo: the latest result at each position. Repair gives
some positions new results, those V had read before the deviation and those
it executes, and each is recorded again; one that is the recorded one
already is not. While V is open nothing is recorded, and V itself needs no
record: its outcome commits with it (dory_meta.workflow_status), and an
execution that finds the outcome returns it and runs nothing.

A record is taken only for the same call: the same position, step, version
and input. It keeps the input's digest, not the input, which for a model
call is the whole conversation. That is enough for a compute step, whose
output depends on its input alone. A db step also reads the database and what
the calls before it wrote, so its record is taken only when no earlier position
has a later record: one has when an earlier call was executed again since, by a
repair that had not come to this one when the process ended, or just now, by
the prepare that asks.
"""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Optional, Protocol

from ._errors import CanonicalError, DoryError
from ._memo import MemoEntry
from ._types import StepCall, StepKind, StepResult

logger = logging.getLogger("dory")

# In every record; a record of another format is not read.
FORMAT = 1


@dataclass(frozen=True)
class StepRecord:
    """One completed step call. The host keeps function_name and the data of
    to_dict, strings and numbers only, and builds the record again with
    from_dict."""

    step_id: int  # the call's position in its run
    function_name: str
    kind: str  # "db" or "compute"
    version: Optional[str]  # a compute step's contract version
    input: str  # digest of the canonical input, in hex
    output: Optional[str]  # the canonical result, or None with an error
    error: Optional[CanonicalError] = None
    overtaken: int = 0  # MemoEntry.overtaken

    def to_dict(self) -> dict[str, Any]:
        return {"dory": FORMAT, **dataclasses.asdict(self)}

    @staticmethod
    def from_dict(data: Any) -> Optional[StepRecord]:
        """The record, or None when the data is not one of this format."""
        if not isinstance(data, Mapping) or data.get("dory") != FORMAT:
            return None
        values = {k: v for k, v in data.items() if k != "dory"}
        if values["error"] is not None:
            values["error"] = CanonicalError(**values["error"])
        return StepRecord(**values)


class StepRecords(Protocol):
    """The records of one workflow, as one execution uses them. The host
    makes one for each execution (DoryRuntime.run's records)."""

    def load(self) -> Iterable[StepRecord]:
        """Every record of the workflow, in the order they were saved, those
        of earlier executions included. Asked once, when the execution
        begins."""
        ...

    def save(self, record: StepRecord) -> None:
        """Write one record down; it is durable when this returns. Raises
        DoryError LOST_OWNERSHIP or CANCELLED when the execution no longer
        owns the workflow. Any other error is logged and the workflow goes
        on: without the record a crash costs that step again, nothing
        more."""
        ...


class RecordedSteps:
    """The latest record at each position: what this execution takes results
    from after a crash, and compares with before it saves."""

    def __init__(
        self,
        host: Optional[StepRecords],
        digest: Callable[[bytes], bytes],
        workflow_id: str,
    ) -> None:
        self._host = host
        self._digest = digest
        self._workflow_id = workflow_id
        self._latest: dict[int, StepRecord] = {}
        self._order: dict[int, int] = {}  # by position: when its latest record was saved
        if host is not None:
            try:
                for record in host.load():
                    self._add(record)
            except DoryError:
                raise
            except Exception as exc:
                logger.warning(f"Dory {workflow_id} step records could not be read: {exc!r}")

    def __len__(self) -> int:
        """How many positions have a record."""
        return len(self._latest)

    def _add(self, record: StepRecord) -> None:
        self._latest[record.step_id] = record
        self._order[record.step_id] = max(self._order.values(), default=0) + 1

    def find(self, call: StepCall) -> Optional[MemoEntry]:
        """The recorded entry of the same call, or None."""
        i = call.key.step_id
        r = self._latest.get(i)
        if r is None or not self._same_call(r, call):
            return None
        if call.kind is StepKind.DB and any(
            j < i and saved > self._order[i] for j, saved in self._order.items()
        ):
            return None  # an earlier call was executed again since
        output = None if r.output is None else r.output.encode("utf-8")
        return MemoEntry(call, StepResult(output, r.error), overtaken=r.overtaken)

    def keep(self, entry: MemoEntry) -> None:
        """Hand a completed call to the host, unless the latest record of
        its position is the same."""
        if self._host is None or entry.cancelled:
            return  # a step the function cancelled has no result
        call, result = entry.call, entry.result
        output = None if result.output is None else result.output.decode("utf-8")
        was = self._latest.get(call.key.step_id)
        if was is not None and (was.output, was.error) == (output, result.error) and (
            self._same_call(was, call)
        ):
            return
        record = StepRecord(
            call.key.step_id, call.function_name, call.kind.value, call.version,
            self._digest(call.input_bytes).hex(), output, result.error, entry.overtaken,
        )
        try:
            self._host.save(record)
        except DoryError:
            raise
        except Exception as exc:
            logger.warning(f"Dory {self._workflow_id} {call.key} was not recorded: {exc!r}")
        self._add(record)

    def _same_call(self, r: StepRecord, call: StepCall) -> bool:
        return (r.function_name, r.kind, r.version) == (
            call.function_name, call.kind.value, call.version
        ) and r.input == self._digest(call.input_bytes).hex()
