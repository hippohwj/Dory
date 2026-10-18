"""Value types shared by the runtime components (design §2.4, §3)."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Optional, TypedDict

from ._errors import CanonicalError


class AodWorkflowOptions(TypedDict, total=False):
    """@DBOS.workflow(aod=...). aod=True is the same as aod={}.

    business_errors: exception types that, raised by the body and not
    handled, are committed as FAILED through V (§8.4)."""

    business_errors: tuple[type[BaseException], ...]


class AodStepOptions(TypedDict):
    """@DBOS.step(aod={"kind": "compute", "version": v}): a compute step,
    reused from the memo while its complete input is unchanged (§7.1)."""

    kind: Literal["compute"]
    version: str


class StepKind(str, enum.Enum):
    DB = "db"  # an @ds.transaction() function
    COMPUTE = "compute"  # an @DBOS.step(aod=...) function, usually one model call


class IsolationLevel(str, enum.Enum):
    SERIALIZABLE = "SERIALIZABLE"  # V
    REPEATABLE_READ = "REPEATABLE READ"  # the local write buffer


class RequestStatus(str, enum.Enum):
    RUNNING = "RUNNING"
    COMMITTED = "COMMITTED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True, order=True)
class StepKey:
    """Step identity that is stable across rounds: the call's sequence number
    within one run of the body plus the function name (§3.3). DBOS
    function_id is not used: an AoD workflow takes none."""

    seq: int
    name: str

    def __str__(self) -> str:
        return f"{self.seq}:{self.name}"


@dataclass(frozen=True)
class RetryPolicy:
    """Retries of a compute step: the retry options of its @DBOS.step."""

    retries_allowed: bool = False
    interval_seconds: float = 1.0
    max_attempts: int = 3
    backoff_rate: float = 2.0
    should_retry: Optional[Callable[[BaseException], bool]] = None


@dataclass(frozen=True, eq=False)
class Invocation:
    """The callable and arguments of one step call, kept in process memory.
    validate and the local write buffer re-execute db steps from it (§4.2,
    §4.5). `retry` is the retry policy of a compute step."""

    fn: Callable[..., Any]
    args: tuple[Any, ...]
    kwargs: dict[str, Any]
    retry: Optional[RetryPolicy] = None


@dataclass(frozen=True)
class StepCall:
    """One step the body called. Equality ignores the invocation: two calls
    are the same step when key, kind, name, version and canonical input match."""

    key: StepKey
    kind: StepKind
    name: str
    version: Optional[str]  # contract version; None for db steps
    input_bytes: bytes  # canonical encoding of the projected input (§3.4, §7.2)
    invocation: Invocation = field(compare=False, repr=False)


@dataclass(frozen=True)
class StepResult:
    """Canonical result of one execution. Equality of results is byte
    equality of value and error (§3.4); `wrote` is not compared."""

    value: Optional[bytes] = None
    error: Optional[CanonicalError] = None
    wrote: bool = False  # db steps only; unknown counts as a write (§4.5)

    @property
    def is_error(self) -> bool:
        return self.error is not None

    def same_as(self, other: StepResult) -> bool:
        return self.value == other.value and self.error == other.error


@dataclass(frozen=True)
class Outcome:
    """Final result of the body: a return value, or a business failure that
    is committed as FAILED through V (§8.4)."""

    kind: Literal["value", "business_error"]
    payload: bytes  # canonical bytes


@dataclass(frozen=True)
class WorkflowSpec:
    """An AoD workflow: its body plus the exception types it declares as
    business failures (§3.1, §8.4)."""

    name: str
    body: Callable[..., Any]
    business_errors: tuple[type[BaseException], ...] = ()


@dataclass(frozen=True)
class RequestHandle:
    """Execution rights of this executor on one request (§8.2)."""

    tenant_id: str
    request_id: str
    owner_id: str
    epoch: int
