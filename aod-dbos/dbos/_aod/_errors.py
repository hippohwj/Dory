"""Errors visible to applications, and internal control signals (design §8.6)."""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Any, Optional


class Reason(str, enum.Enum):
    """Why an AoD workflow failed. Carried by AodError."""

    BUSINESS_ERROR = "BUSINESS_ERROR"  # committed in V (§8.4)
    WORKFLOW_ERROR = "WORKFLOW_ERROR"  # any other exception, confirmed by validate
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    DEADLINE_EXCEEDED = "DEADLINE_EXCEEDED"
    NONDETERMINISTIC_STEP = "NONDETERMINISTIC_STEP"  # same input keeps giving another result
    NONDETERMINISTIC_WORKFLOW = "NONDETERMINISTIC_WORKFLOW"  # repair could not claim the prefix, twice
    UNSUPPORTED = "UNSUPPORTED"  # violates Appendix A
    CANCELLED = "CANCELLED"
    INPUT_MISMATCH = "INPUT_MISMATCH"  # same workflow ID, different input
    SIZE_LIMIT = "SIZE_LIMIT"
    LOST_OWNERSHIP = "LOST_OWNERSHIP"  # another execution of the workflow took it over
    RUNNING_ELSEWHERE = "RUNNING_ELSEWHERE"
    UNKNOWN_OUTCOME = "UNKNOWN_OUTCOME"  # commit acknowledgement lost (§8.5)
    COMMIT_FAILED = "COMMIT_FAILED"


@dataclass(frozen=True)
class CanonicalError:
    """A step's error result (§3.4). For a transaction it is built from
    PostgreSQL error fields only, so that it compares equal across
    executions."""

    category: str
    sqlstate: Optional[str]
    constraint: Optional[str]
    object_name: Optional[str]
    message: str


class AodError(Exception):
    """An AoD workflow failed. The workflow raises this to its caller (§2.2, §8.6)."""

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
        # DBOS records a workflow's error by serializing it; keep every field.
        return (AodError, (self.reason, self.message), self.__dict__)


class StepError(Exception):
    """Raised to the workflow function when a transaction ended with an
    error (§4.6).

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


class RetryableDbError(Exception):
    """Conflict and timing errors (40001, 40P01, 55P03, 57014, class 53).
    They are not step results (§4.6)."""

    def __init__(self, sqlstate: str, message: str = "") -> None:
        super().__init__(f"{sqlstate}: {message}")
        self.sqlstate = sqlstate


# Control signals derive from BaseException so that workflow code that
# catches Exception cannot swallow them.


class AodSignal(BaseException):
    """Ends what the attempt is doing; LifecycleController decides what
    comes next."""


class ValidationConflict(AodSignal):
    """Serialization failure, deadlock or timing error while V is open.
    V is rolled back; validate runs again on the same trace (§4.7)."""

    def __init__(self, sqlstate: str) -> None:
        super().__init__(sqlstate)
        self.sqlstate = sqlstate


class EarlyEnd(AodSignal):
    """A transaction outside V failed twice with a conflict or timing error.
    The partial log becomes an incomplete trace (§4.5)."""


class Nondeterminism(AodSignal):
    """The workflow function did not call the trace's steps in the same
    order with the same inputs during repair (§4.3)."""
