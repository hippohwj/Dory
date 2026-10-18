"""Errors visible to applications, and internal round signals (design §8.6)."""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Optional


class Reason(str, enum.Enum):
    """Why an AoD request failed. Carried by AodError."""

    BUSINESS_ERROR = "BUSINESS_ERROR"  # committed through V (§8.4)
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    DEADLINE_EXCEEDED = "DEADLINE_EXCEEDED"
    NONDETERMINISTIC_TASK = "NONDETERMINISTIC_TASK"  # same input keeps deviating
    NONDETERMINISTIC_BODY = "NONDETERMINISTIC_BODY"  # log not reclaimed in order, twice
    UNSUPPORTED = "UNSUPPORTED"  # violates Appendix A
    CANCELLED = "CANCELLED"
    INPUT_MISMATCH = "INPUT_MISMATCH"  # same request identity, different input
    SIZE_LIMIT = "SIZE_LIMIT"
    MEMO_CONFLICT = "MEMO_CONFLICT"  # hash hit, different input bytes (§7.3)
    LOST_OWNERSHIP = "LOST_OWNERSHIP"  # a newer epoch took the request over
    RUNNING_ELSEWHERE = "RUNNING_ELSEWHERE"
    UNKNOWN_OUTCOME = "UNKNOWN_OUTCOME"  # RESOLVING (§8.5)
    COMMIT_FAILED = "COMMIT_FAILED"
    BODY_ERROR = "BODY_ERROR"  # unhandled non-business error in VALIDATE


@dataclass(frozen=True)
class CanonicalError:
    """A db task's error result (§3.4). Built from PostgreSQL error fields only,
    so that it compares equal across executions."""

    category: str
    sqlstate: Optional[str]
    constraint: Optional[str]
    object_name: Optional[str]
    message: str


class AodError(Exception):
    """A request failed. The workflow raises this to its caller (§2.2, §8.6)."""

    def __init__(
        self,
        reason: Reason,
        message: str = "",
        *,
        request_id: Optional[str] = None,
        round_no: Optional[int] = None,
        task_key: Optional[str] = None,
        sqlstate: Optional[str] = None,
        detail: object = None,
    ) -> None:
        super().__init__(f"{reason.value}: {message}" if message else reason.value)
        self.reason = reason
        self.request_id = request_id
        self.round_no = round_no
        self.task_key = task_key
        self.sqlstate = sqlstate
        self.detail = detail


class TaskError(Exception):
    """Raised to the body when a db task ended with an error (§4.6).

    Built only from the canonical fields, never from the driver's exception,
    so the body cannot branch on anything replay does not compare (§3.4).
    """

    def __init__(self, error: CanonicalError, task_key: Optional[str] = None) -> None:
        super().__init__(f"{error.category}[{error.sqlstate}]: {error.message}")
        self.error = error
        self.task_key = task_key

    @property
    def sqlstate(self) -> Optional[str]:
        return self.error.sqlstate


class RetryableDbError(Exception):
    """Conflict and timing errors (40001, 40P01, 55P03, 57014, class 53).
    They end the round instead of becoming task results (§4.6)."""

    def __init__(self, sqlstate: str, message: str = "") -> None:
        super().__init__(f"{sqlstate}: {message}")
        self.sqlstate = sqlstate


# Round signals derive from BaseException so that application code that
# catches Exception cannot swallow them.


class RoundSignal(BaseException):
    """Ends the current round; LifecycleController decides what comes next."""


class EndRound(RoundSignal):
    """Serialization failure, deadlock or timing error while V is open.
    V is rolled back; the next round reuses the round-start trace (§4.7)."""

    def __init__(self, sqlstate: str) -> None:
        super().__init__(sqlstate)
        self.sqlstate = sqlstate


class EarlyEnd(RoundSignal):
    """W replay deviated or a W segment failed twice. The partial log
    becomes an incomplete candidate (§4.5)."""


class Nondeterminism(RoundSignal):
    """The body did not reclaim this round's log in order (§4.3)."""


class NeedsPrepare(RoundSignal):
    """A compute missed during repair. V is already rolled back; the body
    stops here and PreparePhase runs it again from the top (§4.4)."""
