"""Memo store: compute results keyed by their complete input (design §7)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Protocol

from ._errors import AodError, Reason
from ._requests import RequestManager
from ._types import RequestHandle


@dataclass(frozen=True)
class MemoKey:
    """(tenant, request, task name, contract version, sha256 of input) (§7.1)."""

    tenant_id: str
    request_id: str
    task_name: str
    contract_version: str
    input_hash: bytes


class MemoStore(Protocol):
    def get(
        self, handle: RequestHandle, key: MemoKey, input_bytes: bytes
    ) -> Optional[bytes]:
        """Return the stored output bytes, or None. A hash hit with different
        input bytes fails explicitly (§7.3)."""
        ...

    def put(
        self, handle: RequestHandle, key: MemoKey, input_bytes: bytes, output: bytes
    ) -> bytes:
        """Persist before returning to the body; the first writer wins and
        its output is returned. Rejected once the epoch is stale (§7.3)."""
        ...


@dataclass(frozen=True)
class _Record:
    input_bytes: bytes
    output: bytes


class InMemoryMemoStore:
    """FAKE: a dict. The real store is aod_meta.aod_memo, written in a short
    metadata transaction that checks the epoch, with ON CONFLICT DO NOTHING
    followed by a reload."""

    def __init__(self, requests: RequestManager) -> None:
        self._requests = requests
        self._rows: dict[MemoKey, _Record] = {}

    def get(
        self, handle: RequestHandle, key: MemoKey, input_bytes: bytes
    ) -> Optional[bytes]:
        record = self._rows.get(key)
        if record is None:
            return None
        if record.input_bytes != input_bytes:
            raise AodError(Reason.MEMO_CONFLICT, key.task_name, request_id=key.request_id)
        return record.output

    def put(
        self, handle: RequestHandle, key: MemoKey, input_bytes: bytes, output: bytes
    ) -> bytes:
        self._requests.check_epoch(handle)
        record = self._rows.setdefault(key, _Record(input_bytes, output))
        if record.input_bytes != input_bytes:
            raise AodError(Reason.MEMO_CONFLICT, key.task_name, request_id=key.request_id)
        return record.output
