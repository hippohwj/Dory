"""Recorded step outputs: every step call's input and result (design §7).

DBOS checkpoints each step's output in its system database (the
operation_outputs table) and, on recovery, returns it by the step's
position. AoD instead records every call the workflow function makes,
transactions and steps alike, in aod_meta.step_outputs on the business
database. Each trace is recorded under its own trace number, so the table
holds every call of every prepare and repair.

The records are the run's history, not a cache: prepare and repair look
nothing up. Repair takes the calls before the deviation from the trace and
executes everything from there on again (§4.4).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Optional, Protocol

from ._status import WorkflowStatusStore
from ._types import StepCall, StepKind, StepResult, WorkflowExecution


@dataclass(frozen=True)
class StepOutput:
    """One recorded call: aod_meta.step_outputs (Appendix B)."""

    trace_no: int
    step_id: int
    kind: StepKind
    function_name: str
    contract_version: Optional[str]  # steps: version|AoD version|codec (§7.1)
    input_hash: bytes
    input_bytes: bytes
    result: StepResult


class StepOutputStore(Protocol):
    def new_trace(self, execution: WorkflowExecution) -> int:
        """The number under which the next trace of this workflow is recorded."""
        ...

    def record(
        self,
        execution: WorkflowExecution,
        trace_no: int,
        call: StepCall,
        contract_version: Optional[str],
        input_hash: bytes,
        result: StepResult,
    ) -> None:
        """Persist one call before its result goes back to the workflow
        function. Rejected once the execution no longer owns the workflow."""
        ...


class InMemoryStepOutputStore:
    """FAKE: a list per workflow. The real store is aod_meta.step_outputs,
    written in short metadata transactions that check the owner_xid."""

    def __init__(self, status: WorkflowStatusStore) -> None:
        self._status = status
        self._lock = threading.Lock()
        self._rows: dict[str, list[StepOutput]] = {}
        self._traces: dict[str, int] = {}

    def new_trace(self, execution: WorkflowExecution) -> int:
        with self._lock:
            n = self._traces.get(execution.workflow_id, 0) + 1
            self._traces[execution.workflow_id] = n
            return n

    def record(
        self,
        execution: WorkflowExecution,
        trace_no: int,
        call: StepCall,
        contract_version: Optional[str],
        input_hash: bytes,
        result: StepResult,
    ) -> None:
        self._status.check_owner(execution)
        with self._lock:
            self._rows.setdefault(execution.workflow_id, []).append(
                StepOutput(
                    trace_no,
                    call.key.step_id,
                    call.kind,
                    call.function_name,
                    contract_version,
                    input_hash,
                    call.input_bytes,
                    result,
                )
            )
