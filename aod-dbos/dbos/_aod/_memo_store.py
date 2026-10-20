"""Memo store: the memo on the business database, aod_meta.memo (design §7).

AoD writes every memo entry, db and compute steps alike, to aod_meta.memo
on the business database: one row per (workflow, step_id). A new value
replaces the old one: prepare starts from an empty memo, and repair drops
the rows from the deviation on before it writes them again. There are no
versions.

Nothing reads the rows back while the workflow runs: an attempt works on
its memo in memory, and a new execution after a crash prepares again from
an empty memo. The rows are the durable record of the latest run.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Optional, Protocol

from ._status import WorkflowStatusStore
from ._types import StepCall, StepKind, StepResult, WorkflowExecution


@dataclass(frozen=True)
class MemoRow:
    """One row of aod_meta.memo (Appendix B)."""

    step_id: int
    kind: StepKind
    function_name: str
    contract_version: Optional[str]  # compute steps: version|AoD version|codec (§7.1)
    input_hash: bytes
    input_bytes: bytes
    result: StepResult


class MemoStore(Protocol):
    def write(
        self,
        execution: WorkflowExecution,
        call: StepCall,
        contract_version: Optional[str],
        input_hash: bytes,
        result: StepResult,
    ) -> None:
        """Write the memo entry of call, replacing the row with its step_id,
        before its result goes back to the workflow function. Rejected once
        the execution no longer owns the workflow."""
        ...

    def truncate(self, execution: WorkflowExecution, keep: int) -> None:
        """Drop the rows from step_id keep on: prepare keeps none, repair the
        ones before the deviation. Rejected like write."""
        ...


class InMemoryMemoStore:
    """FAKE: a dict per workflow. The real store is aod_meta.memo, written in
    short metadata transactions that check the execution ID."""

    def __init__(self, status: WorkflowStatusStore) -> None:
        self._status = status
        self._lock = threading.Lock()
        self._rows: dict[str, dict[int, MemoRow]] = {}

    def write(
        self,
        execution: WorkflowExecution,
        call: StepCall,
        contract_version: Optional[str],
        input_hash: bytes,
        result: StepResult,
    ) -> None:
        self._status.check_owner(execution)
        with self._lock:
            self._rows.setdefault(execution.workflow_id, {})[call.key.step_id] = MemoRow(
                call.key.step_id,
                call.kind,
                call.function_name,
                contract_version,
                input_hash,
                call.input_bytes,
                result,
            )

    def truncate(self, execution: WorkflowExecution, keep: int) -> None:
        self._status.check_owner(execution)
        with self._lock:
            rows = self._rows.get(execution.workflow_id, {})
            for step_id in [s for s in rows if s >= keep]:
                del rows[step_id]
