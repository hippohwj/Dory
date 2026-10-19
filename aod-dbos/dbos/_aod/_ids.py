"""aod.stable_id (design §2.2, Appendix A.2)."""

from __future__ import annotations

import uuid

from .._context import get_local_dbos_context
from ._errors import AodError, Reason
from ._types import StepKind

_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "aod:stable_id")


def stable_id(label: str) -> uuid.UUID:
    """A UUID derived from tenant, workflow ID, the running transaction's
    step key and label. The same in every run of the workflow function,
    unlike uuid4()."""
    ctx = get_local_dbos_context()
    attempt = ctx.aod if ctx is not None else None
    call = attempt.executing if attempt is not None else None
    if attempt is None or call is None or call.kind is not StepKind.TRANSACTION:
        raise AodError(Reason.UNSUPPORTED, "stable_id() outside a transaction of an AoD workflow")
    execution = attempt.execution
    return uuid.uuid5(
        _NAMESPACE,
        "\x1f".join((execution.tenant_id, execution.workflow_id, str(call.key), label)),
    )
