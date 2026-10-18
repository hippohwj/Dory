"""Execution rights: request identity, epoch, lease and budget (design §8.1, §8.2).

A request is one AoD workflow run to its committed result, identified by
(tenant, workflow id). A retry or a DBOS recovery of the same workflow id is
the same request. RequestManager keeps one row per request: its status, its
owner and lease, its epoch, its round and compute budgets, and the result
once committed, which a retry gets back without running anything.

The epoch is a fencing token. It goes up whenever the request changes
hands: another executor takes it over after the lease expired, the same
executor re-enters it after a crash, or it is cancelled. Every memo write
and the final commit check that the epoch is still the one this executor
claimed, so an executor that was paused, cut off or cancelled can no longer
write or commit.
"""

from __future__ import annotations

import enum
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Optional, Protocol

from ._config import AodConfig
from ._errors import AodError, Reason
from ._types import Outcome, RequestHandle, RequestStatus

if TYPE_CHECKING:
    from ._binding import BusinessTx


class BudgetKind(enum.Enum):
    ROUND = "round"
    COMPUTE = "compute"


@dataclass(frozen=True)
class Claim:
    """Result of claim(). `handle` is set when this executor now owns a
    RUNNING request; `outcome` holds a committed value or business failure."""

    status: RequestStatus
    handle: Optional[RequestHandle] = None
    outcome: Optional[Outcome] = None
    failure_reason: Optional[Reason] = None


@dataclass(frozen=True)
class BudgetToken:
    """Bound to owner, epoch and a monotonic sequence; a stale epoch's tokens
    are rejected after recovery (Appendix B)."""

    handle: RequestHandle
    kind: BudgetKind
    seq: int


class RequestManager(Protocol):
    def claim(
        self,
        request_id: str,
        workflow_name: str,
        input_bytes: bytes,
        owner_id: str,
    ) -> Claim:
        """Create or lock the request row in a short transaction. Terminal
        requests return their saved state; a takeover bumps the epoch (§8.2)."""
        ...

    def heartbeat(self, handle: RequestHandle) -> None:
        """Extend the lease. Touches aod_lease only, never aod_request."""
        ...

    def check_epoch(self, handle: RequestHandle) -> None:
        """Raise LOST_OWNERSHIP / CANCELLED unless the handle still owns a RUNNING request."""
        ...

    def check_epoch_and_reserve_budget(
        self, handle: RequestHandle, kind: BudgetKind
    ) -> BudgetToken:
        """Before every round and every real compute (§8.2); never while V is open."""
        ...

    def mark_failed(
        self, handle: RequestHandle, reason: Reason, sqlstate: Optional[str] = None
    ) -> None:
        """Record a non-business failure in a short metadata transaction."""
        ...

    def finalize_in(
        self,
        tx: BusinessTx,
        handle: RequestHandle,
        status: RequestStatus,
        outcome: Outcome,
        failure_reason: Optional[Reason],
    ) -> None:
        """Inside V, right before COMMIT: lock the row FOR UPDATE, check epoch,
        owner and RUNNING, then write the terminal state (§8.3)."""
        ...

    def resolve(self, handle: RequestHandle) -> Claim:
        """RESOLVING after a lost commit acknowledgement (§8.5)."""
        ...

    def cancel(self, request_id: str) -> RequestStatus:
        """Bump the epoch and mark CANCELLED unless already terminal (§8.2)."""
        ...


@dataclass
class _RequestRow:
    workflow_name: str
    input_digest: bytes
    input_bytes: bytes
    owner_id: str
    epoch: int
    status: RequestStatus
    deadline_at: float
    lease_expires_at: float
    failure_reason: Optional[Reason] = None
    rounds_used: int = 0
    compute_calls_used: int = 0
    budget_seq: int = 0
    outcome: Optional[Outcome] = None


class InMemoryRequestManager:
    """FAKE: aod_request and aod_lease as dicts behind one lock.

    The real manager uses the metadata connection with short transactions,
    and finalize_in runs its SELECT ... FOR UPDATE / UPDATE on V's own
    connection so the terminal state commits atomically with the business
    writes. Here the row is checked before COMMIT and updated after it.
    """

    def __init__(
        self,
        config: AodConfig,
        digest: Callable[[bytes], bytes],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = config
        self._digest = digest
        self._clock = clock
        self._lock = threading.Lock()
        self._rows: dict[str, _RequestRow] = {}

    def claim(
        self, request_id: str, workflow_name: str, input_bytes: bytes, owner_id: str
    ) -> Claim:
        now = self._clock()
        digest = self._digest(input_bytes)
        with self._lock:
            row = self._rows.get(request_id)
            if row is None:
                row = _RequestRow(
                    workflow_name=workflow_name,
                    input_digest=digest,
                    input_bytes=input_bytes,
                    owner_id=owner_id,
                    epoch=1,
                    status=RequestStatus.RUNNING,
                    deadline_at=now + self._config.deadline_seconds,
                    lease_expires_at=now + self._config.lease_seconds,
                )
                self._rows[request_id] = row
                return Claim(RequestStatus.RUNNING, self._handle(request_id, row))
            if row.input_digest != digest or row.workflow_name != workflow_name:
                raise AodError(Reason.INPUT_MISMATCH, request_id=request_id)
            if row.status is not RequestStatus.RUNNING:
                return Claim(row.status, None, row.outcome, row.failure_reason)
            if row.owner_id != owner_id and row.lease_expires_at > now:
                return Claim(RequestStatus.RUNNING)  # owned elsewhere, lease valid
            # Takeover, or the same owner re-entering (DBOS recovery, retry).
            row.epoch += 1
            row.owner_id = owner_id
            row.lease_expires_at = now + self._config.lease_seconds
            return Claim(RequestStatus.RUNNING, self._handle(request_id, row))

    def heartbeat(self, handle: RequestHandle) -> None:
        with self._lock:
            row = self._owned(handle)
            row.lease_expires_at = self._clock() + self._config.lease_seconds

    def check_epoch(self, handle: RequestHandle) -> None:
        with self._lock:
            self._owned(handle)

    def check_epoch_and_reserve_budget(
        self, handle: RequestHandle, kind: BudgetKind
    ) -> BudgetToken:
        with self._lock:
            row = self._owned(handle)
            if self._clock() > row.deadline_at:
                raise AodError(Reason.DEADLINE_EXCEEDED, request_id=handle.request_id)
            if kind is BudgetKind.ROUND:
                if row.rounds_used >= self._config.max_rounds:
                    raise AodError(Reason.BUDGET_EXHAUSTED, "rounds", request_id=handle.request_id)
                row.rounds_used += 1
            else:
                if row.compute_calls_used >= self._config.max_compute_calls:
                    raise AodError(Reason.BUDGET_EXHAUSTED, "compute calls", request_id=handle.request_id)
                row.compute_calls_used += 1
            row.budget_seq += 1
            return BudgetToken(handle, kind, row.budget_seq)

    def mark_failed(
        self, handle: RequestHandle, reason: Reason, sqlstate: Optional[str] = None
    ) -> None:
        with self._lock:
            row = self._owned(handle)
            row.status = RequestStatus.FAILED
            row.failure_reason = reason

    def finalize_in(
        self,
        tx: BusinessTx,
        handle: RequestHandle,
        status: RequestStatus,
        outcome: Outcome,
        failure_reason: Optional[Reason],
    ) -> None:
        with self._lock:
            self._owned(handle)

        def apply() -> None:
            with self._lock:
                row = self._rows[handle.request_id]
                row.status = status
                row.outcome = outcome
                row.failure_reason = failure_reason

        tx.after_commit.append(apply)

    def resolve(self, handle: RequestHandle) -> Claim:
        # FAKE: commit acknowledgements are never lost in memory.
        with self._lock:
            row = self._rows[handle.request_id]
            return Claim(row.status, None, row.outcome, row.failure_reason)

    def cancel(self, request_id: str) -> RequestStatus:
        with self._lock:
            row = self._rows.get(request_id)
            if row is None or row.status is not RequestStatus.RUNNING:
                return row.status if row is not None else RequestStatus.CANCELLED
            row.epoch += 1
            row.status = RequestStatus.CANCELLED
            return row.status

    def _handle(self, request_id: str, row: _RequestRow) -> RequestHandle:
        return RequestHandle(self._config.tenant_id, request_id, row.owner_id, row.epoch)

    def _owned(self, handle: RequestHandle) -> _RequestRow:
        row = self._rows.get(handle.request_id)
        if row is None:
            raise AodError(Reason.LOST_OWNERSHIP, request_id=handle.request_id)
        if row.status is RequestStatus.CANCELLED:
            raise AodError(Reason.CANCELLED, request_id=handle.request_id)
        if (
            row.status is not RequestStatus.RUNNING
            or row.epoch != handle.epoch
            or row.owner_id != handle.owner_id
        ):
            raise AodError(Reason.LOST_OWNERSHIP, request_id=handle.request_id)
        return row


class LeaseKeeper:
    """Heartbeats the lease while a request runs (§8.2).

    FAKE: one heartbeat on entry, no background thread.
    """

    def __init__(self, requests: RequestManager) -> None:
        self._requests = requests

    @contextmanager
    def keep(self, handle: RequestHandle) -> Iterator[None]:
        self._requests.heartbeat(handle)
        yield
