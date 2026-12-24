"""Errors visible to applications, and internal control signals (design §8.6)."""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Any, Optional


class Reason(str, enum.Enum):
    """Why a Dory workflow failed. Carried by DoryError."""

    BUSINESS_ERROR = "BUSINESS_ERROR"  # committed in V (§8.4)
    WORKFLOW_ERROR = "WORKFLOW_ERROR"  # any other exception, confirmed by validate
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    DEADLINE_EXCEEDED = "DEADLINE_EXCEEDED"
    # The model's requests changed because a db step gave another result, with
    # nothing committed since it read.
    NONDETERMINISTIC_STEP = "NONDETERMINISTIC_STEP"
    STALLED = "STALLED"  # validate kept failing while nothing was committed on the database
    # The workflow function made another request although every db step before
    # it gave the same result.
    NONDETERMINISTIC_WORKFLOW = "NONDETERMINISTIC_WORKFLOW"
    UNSUPPORTED = "UNSUPPORTED"  # violates Appendix A
    CANCELLED = "CANCELLED"
    INPUT_MISMATCH = "INPUT_MISMATCH"  # same workflow ID, different input
    SIZE_LIMIT = "SIZE_LIMIT"
    LOST_OWNERSHIP = "LOST_OWNERSHIP"  # another execution of the workflow took it over
    UNKNOWN_OUTCOME = "UNKNOWN_OUTCOME"  # whether the workflow committed is unknown (§8.5)
    COMMIT_FAILED = "COMMIT_FAILED"


@dataclass(frozen=True)
class CanonicalError:
    """A step's error result (§3.4). For a db step it is built from
    PostgreSQL error fields only, so that it compares equal across
    executions."""

    category: str
    sqlstate: Optional[str]
    constraint: Optional[str]
    object_name: Optional[str]
    message: str


class DoryError(Exception):
    """A Dory workflow failed. The workflow raises this to its caller (§2.2, §8.6)."""

    def __init__(
        self,
        reason: Reason,
        message: str = "",
        *,
        workflow_id: Optional[str] = None,
        attempt: Optional[int] = None,
        step_key: Optional[str] = None,
        sqlstate: Optional[str] = None,
        detail: object = None,
    ) -> None:
        super().__init__(f"{reason.value}: {message}" if message else reason.value)
        self.reason = reason
        self.message = message
        self.workflow_id = workflow_id
        self.attempt = attempt
        self.step_key = step_key
        self.sqlstate = sqlstate
        self.detail = detail

    def __reduce__(self) -> tuple[Any, ...]:
        # A host may record a workflow's error by pickling it; keep every field.
        return (DoryError, (self.reason, self.message), self.__dict__)


class StepError(Exception):
    """Raised to the workflow function when a db step ended with an error
    (§4.6).

    Built only from the canonical fields, never from the driver's exception,
    so the function cannot branch on anything validate does not compare (§3.4).
    """

    def __init__(self, error: CanonicalError, step_key: Optional[str] = None) -> None:
        super().__init__(f"{error.category}[{error.sqlstate}]: {error.message}")
        self.error = error
        self.step_key = step_key

    def __reduce__(self) -> tuple[Any, ...]:
        return (StepError, (self.error, self.step_key))

    @property
    def sqlstate(self) -> Optional[str]:
        return self.error.sqlstate


class ComputeStepError(Exception):
    """Raised to the workflow function when a compute step ended with an
    error after its retries (§7.3).

    Like StepError it is built only from the canonical fields, the class name
    and the first line of the step's exception, never from the exception
    itself (§3.4). It is not a business error (§8.4).
    """

    def __init__(self, error: CanonicalError, step_key: Optional[str] = None) -> None:
        super().__init__(f"{error.category}: {error.message}")
        self.error = error
        self.step_key = step_key

    def __reduce__(self) -> tuple[Any, ...]:
        return (ComputeStepError, (self.error, self.step_key))


class RetryableDbError(Exception):
    """Conflict and timing errors (40001, 40P01, 55P03, 57014, class 53).
    They are not step results (§4.6)."""

    def __init__(self, sqlstate: str, message: str = "") -> None:
        super().__init__(f"{sqlstate}: {message}")
        self.sqlstate = sqlstate


# Control signals derive from BaseException so that workflow code that
# catches Exception cannot swallow them.


class DorySignal(BaseException):
    """Ends what the attempt is doing; LifecycleController decides what
    comes next."""


class ValidationConflict(DorySignal):
    """Serialization failure, deadlock or timing error while V is open,
    raised into the workflow function. V is rolled back; validate runs again
    on the same memo (§4.7)."""

    def __init__(self, sqlstate: str) -> None:
        super().__init__(sqlstate)
        self.sqlstate = sqlstate


class CommitOutcomeUnknown(DorySignal):
    """The connection was lost while V committed, so V may or may not have
    committed. The attempt resolves it before it does anything else (§8.5)."""


class EarlyEnd(DorySignal):
    """A db step outside V failed twice with a conflict or timing error.
    The memo stays incomplete (§4.5)."""


class EarlyDeviation(DorySignal):
    """Early validation (early_validation = "repair"): a transaction outside
    V re-executed an earlier db step of the run and got another result than
    the memo's, others having committed since it read. The run ends where it
    stands and repair starts from that step at once, without V (§4.5)."""

    def __init__(self, step_id: int) -> None:
        super().__init__(f"step {step_id} deviated")
        self.step_id = step_id


class RequestChanged(DorySignal):
    """Validate ends at a deviation (§4.3): the function, running in V, made
    a call for which the memo has no result, a compute step whose request
    changed or that was not made before; or it came to something that must
    not happen while V is open (_runtime.leave_v). V is rolled back, and
    repair starts at step_id."""

    def __init__(self, step_id: int, *, changed: bool, where: str = "") -> None:
        super().__init__(f"deviation at step {step_id}")
        self.step_id = step_id
        self.where = where or f"step {step_id}"  # the call V's run made there
        # The run the memo is of made another call here, or ended: the two
        # runs differ, which is not always so (that run may have ended early).
        self.changed = changed
