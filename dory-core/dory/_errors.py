"""The errors an application sees, and the signals the core uses inside."""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from ._trace import Trace


class Reason(str, enum.Enum):
    """Why Dory ended a workflow. Carried by DoryError. Whatever the reason,
    but for UNKNOWN_OUTCOME, nothing the workflow wrote was published."""

    ATTEMPTS_EXHAUSTED = "ATTEMPTS_EXHAUSTED"  # K validations failed (Algorithm 1, line 9)
    DEADLINE_EXCEEDED = "DEADLINE_EXCEEDED"
    UNSUPPORTED = "UNSUPPORTED"  # the workflow did what it cannot do under Dory
    SIZE_LIMIT = "SIZE_LIMIT"  # an input or a result larger than the settings allow
    COMMIT_FAILED = "COMMIT_FAILED"
    UNKNOWN_OUTCOME = "UNKNOWN_OUTCOME"  # the connection was lost at COMMIT
    CANCELLED = "CANCELLED"  # dory.Once.cancel
    INPUT_MISMATCH = "INPUT_MISMATCH"  # dory.Once: the workflow ID was used with another input


@dataclass(frozen=True)
class CanonicalError:
    """A call's error result. For a Data call it is built from the database's
    error fields only, so that it compares equal across executions."""

    category: str
    sqlstate: Optional[str]
    constraint: Optional[str]
    object_name: Optional[str]
    message: str


class DoryError(Exception):
    """Dory ended the workflow. It is raised to the workflow's caller, also
    when the workflow function catches it."""

    def __init__(
        self,
        reason: Reason,
        message: str = "",
        *,
        workflow_id: Optional[str] = None,
        sqlstate: Optional[str] = None,
    ) -> None:
        super().__init__(f"{reason.value}: {message}" if message else reason.value)
        self.reason = reason
        self.message = message
        self.workflow_id = workflow_id
        self.sqlstate = sqlstate

    def __reduce__(self) -> tuple[Any, ...]:
        # A framework may record a workflow's error by pickling it; keep every field.
        return (DoryError, (self.reason, self.message), self.__dict__)


class _CallError(Exception):
    """A call ended with an error. Built only from the canonical fields, never
    from the exception itself, so that the workflow function cannot branch on
    anything that differs from run to run."""

    def __init__(self, error: CanonicalError, call: Optional[str] = None) -> None:
        code = f"[{error.sqlstate}]" if error.sqlstate is not None else ""
        super().__init__(f"{error.category}{code}: {error.message}")
        self.error = error
        self.call = call  # "<position>:<name>"

    def __reduce__(self) -> tuple[Any, ...]:
        return (type(self), (self.error, self.call))


class DataCallError(_CallError):
    """Raised to the workflow function when a Data call ended with an error."""

    @property
    def sqlstate(self) -> Optional[str]:
        return self.error.sqlstate


class ReasonCallError(_CallError):
    """Raised to the workflow function when a Reason call ended with an error."""


class RetryableDbError(Exception):
    """Conflict and timing errors (40001, 40P01, 55P03, 57014, class 53, a
    lost connection). They are not results of a call."""

    def __init__(self, sqlstate: str, message: str = "") -> None:
        super().__init__(f"{sqlstate}: {message}")
        self.sqlstate = sqlstate


# Signals derive from BaseException so that workflow code that catches
# Exception cannot swallow them.


class DorySignal(BaseException):
    """Ends the running run of the workflow function."""


class ReturnedAwaitable(DorySignal):
    """A callback that is no coroutine function, such as a lambda around an
    async call, returned an awaitable: it is async all the same. Raised where
    the callback was invoked as a sync one; value is the awaitable."""

    def __init__(self, value: Any) -> None:
        super().__init__("the callback is async")
        self.value = value


class VAborted(DorySignal):
    """The DBMS aborted V: a serialization failure, a deadlock, a timing error
    or a lost connection. Validate runs again on the same trace."""

    def __init__(self, sqlstate: str) -> None:
        super().__init__(sqlstate)
        self.sqlstate = sqlstate


class CommitOutcomeUnknown(DorySignal):
    """The connection was lost while V committed (_protocol.py)."""


class Deviated(DorySignal):
    """A Reason call in V had another request than the one recorded at its
    position. V is rolled back. trace is what Algorithm 1 returns with the
    position, for Repair: the calls before it with the results V gave them."""

    trace: Trace

    def __init__(self, position: int) -> None:
        super().__init__(f"deviation at call {position}")
        self.position = position


class DeviatedEarly(Deviated):
    """Early validation: outside V, the Data call at position returned another
    result than the trace's when it was replayed."""
