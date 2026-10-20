"""dory.stable_id (design §2.2, Appendix A.2)."""

from __future__ import annotations

import uuid

from ._attempt import current_attempt
from ._errors import DoryError, Reason
from ._types import StepKind

_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "dory:stable_id")


def stable_id(label: str) -> uuid.UUID:
    """A UUID derived from tenant, workflow ID, the running db step's step
    key and label. The same in every run of the workflow function, unlike
    uuid4()."""
    attempt = current_attempt()
    call = attempt.executing if attempt is not None else None
    if attempt is None or call is None or call.kind is not StepKind.DB:
        raise DoryError(Reason.UNSUPPORTED, "stable_id() outside a db step of a Dory workflow")
    execution = attempt.execution
    return uuid.uuid5(
        _NAMESPACE,
        "\x1f".join((execution.tenant_id, execution.workflow_id, str(call.key), label)),
    )
