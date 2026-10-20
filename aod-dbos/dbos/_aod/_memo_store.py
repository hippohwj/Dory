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

import dataclasses
import json
import threading
from dataclasses import dataclass
from typing import Optional, Protocol

import sqlalchemy as sa

from ._status import PostgresWorkflowStatusStore, WorkflowStatusStore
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
    """FAKE, for SQLite only: a dict per workflow. On PostgreSQL the runtime
    uses PostgresMemoStore."""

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


class PostgresMemoStore:
    """aod_meta.memo on the business database (design §7.3, Appendix B).
    Each write and truncate is a short metadata transaction that first locks
    the workflow's status row and checks the execution ID, so an execution
    that a newer one has replaced cannot write."""

    def __init__(self, status: PostgresWorkflowStatusStore, codec_name: str) -> None:
        self._status = status
        self._codec = codec_name

    def write(
        self,
        execution: WorkflowExecution,
        call: StepCall,
        contract_version: Optional[str],
        input_hash: bytes,
        result: StepResult,
    ) -> None:
        error = None
        if result.error is not None:
            error = json.dumps(
                dataclasses.asdict(result.error), sort_keys=True, separators=(",", ":")
            ).encode()
        with self._status.metadata_tx() as conn:
            self._status.lock_owned(conn, execution)
            conn.execute(
                sa.text(
                    "INSERT INTO aod_meta.memo (tenant_id, workflow_id, step_id, kind,"
                    " function_name, contract_version, input_hash, input_bytes,"
                    " output_codec, output_bytes, error_bytes, written_at)"
                    " VALUES (:tenant, :workflow, :step_id, :kind, :function_name,"
                    " :contract_version, :input_hash, :input_bytes, :codec, :output,"
                    " :error, now())"
                    " ON CONFLICT (tenant_id, workflow_id, step_id) DO UPDATE SET"
                    " kind = EXCLUDED.kind, function_name = EXCLUDED.function_name,"
                    " contract_version = EXCLUDED.contract_version,"
                    " input_hash = EXCLUDED.input_hash, input_bytes = EXCLUDED.input_bytes,"
                    " output_codec = EXCLUDED.output_codec,"
                    " output_bytes = EXCLUDED.output_bytes,"
                    " error_bytes = EXCLUDED.error_bytes, written_at = EXCLUDED.written_at"
                ),
                {
                    "tenant": execution.tenant_id,
                    "workflow": execution.workflow_id,
                    "step_id": call.key.step_id,
                    "kind": call.kind.value,
                    "function_name": call.function_name,
                    "contract_version": contract_version,
                    "input_hash": input_hash,
                    "input_bytes": call.input_bytes,
                    "codec": self._codec if result.output is not None else None,
                    "output": result.output,
                    "error": error,
                },
            )

    def truncate(self, execution: WorkflowExecution, keep: int) -> None:
        with self._status.metadata_tx() as conn:
            self._status.lock_owned(conn, execution)
            conn.execute(
                sa.text(
                    "DELETE FROM aod_meta.memo WHERE tenant_id = :tenant"
                    " AND workflow_id = :workflow AND step_id >= :keep"
                ),
                {"tenant": execution.tenant_id, "workflow": execution.workflow_id, "keep": keep},
            )

