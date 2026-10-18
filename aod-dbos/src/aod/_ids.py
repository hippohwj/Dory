"""aod.stable_id (design §2.2, Appendix A.2)."""

from __future__ import annotations

import uuid

from ._errors import AodError, Reason
from ._scope import current_scope
from ._types import TaskKind

_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "aod:stable_id")


def stable_id(label: str) -> uuid.UUID:
    """A UUID derived from tenant, request, the running db task's key and
    label. The same in every round and every replay, unlike uuid4()."""
    scope = current_scope()
    call = scope.state.executing if scope is not None else None
    if scope is None or call is None or call.kind is not TaskKind.DB:
        raise AodError(Reason.UNSUPPORTED, "stable_id() outside an AoD db task")
    handle = scope.state.handle
    return uuid.uuid5(
        _NAMESPACE,
        "\x1f".join((handle.tenant_id, handle.request_id, str(call.key), label)),
    )
