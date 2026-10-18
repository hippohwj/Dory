"""aod.stable_id (design §2.2, Appendix A.2)."""

from __future__ import annotations

import uuid

from .._context import get_local_dbos_context
from ._errors import AodError, Reason
from ._types import StepKind

_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "aod:stable_id")


def stable_id(label: str) -> uuid.UUID:
    """A UUID derived from tenant, request, the running db step's key and
    label. The same in every round and every replay, unlike uuid4()."""
    ctx = get_local_dbos_context()
    rnd = ctx.aod if ctx is not None else None
    call = rnd.executing if rnd is not None else None
    if rnd is None or call is None or call.kind is not StepKind.DB:
        raise AodError(Reason.UNSUPPORTED, "stable_id() outside a db step of an AoD workflow")
    handle = rnd.handle
    return uuid.uuid5(
        _NAMESPACE,
        "\x1f".join((handle.tenant_id, handle.request_id, str(call.key), label)),
    )
