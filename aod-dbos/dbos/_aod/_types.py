"""Value types shared by the runtime components (design §2.4, §3).

AoD uses DBOS's words: a workflow calls steps; an @ds.transaction()
function is a transaction (the kind of step that accesses the database),
an @DBOS.step() function a step. A workflow execution has a workflow ID
and, while it runs, an owner_xid token (DBOSContext.owner_xid).
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Optional, TypedDict

from .._sys_db import WorkflowStatusString
from ._errors import CanonicalError

__all__ = ["WorkflowStatusString"]


class AodWorkflowOptions(TypedDict, total=False):
    """@DBOS.workflow(aod=...). aod=True is the same as aod={}.

    business_errors: exception types that, raised by the workflow function
    and not handled, are committed as the workflow's ERROR outcome in V,
    with its writes undone (§8.4)."""

    business_errors: tuple[type[BaseException], ...]


class AodStepOptions(TypedDict):
    """@DBOS.step(aod={"version": v}): a step an AoD workflow may call,
    usually one model call. v is the step's contract version: change it
    when the prompt, model or logic changes (§7.1)."""

    version: str


class StepKind(str, enum.Enum):
    """The two kinds of DBOS step an AoD workflow calls."""

    TRANSACTION = "transaction"  # an @ds.transaction() function
    STEP = "step"  # an @DBOS.step(aod=...) function, usually one model call


class IsolationLevel(str, enum.Enum):
    SERIALIZABLE = "SERIALIZABLE"  # V
    REPEATABLE_READ = "REPEATABLE READ"  # a transaction outside V (§4.5)


@dataclass(frozen=True, order=True)
class StepKey:
    """Step identity that is stable across runs of the workflow function:
    the step ID (the call's position in one run, from 0) and the function
    name (§3.3). DBOS's own function_id is not used: an AoD workflow takes
    none, and it would keep growing as the function runs again."""

    step_id: int
    function_name: str

    def __str__(self) -> str:
        return f"{self.step_id}:{self.function_name}"


@dataclass(frozen=True)
class RetryPolicy:
    """Retries of a step: the retry options of its @DBOS.step."""

    retries_allowed: bool = False
    interval_seconds: float = 1.0
    max_attempts: int = 3
    backoff_rate: float = 2.0
    should_retry: Optional[Callable[[BaseException], bool]] = None


@dataclass(frozen=True, eq=False)
class Invocation:
    """The callable and arguments of one step call, kept in process memory.
    validate and the executions outside V re-execute transactions from it
    (§4.2, §4.5). `retry` is the retry policy of a step."""

    fn: Callable[..., Any]
    args: tuple[Any, ...]
    kwargs: dict[str, Any]
    retry: Optional[RetryPolicy] = None


@dataclass(frozen=True)
class StepCall:
    """One call the workflow function made to a step function. Equality
    ignores the invocation: two calls are the same when key, kind, name,
    version and canonical input match."""

    key: StepKey
    kind: StepKind
    function_name: str
    version: Optional[str]  # the step's aod version; None for transactions
    input_bytes: bytes  # canonical encoding of the projected input (§3.4, §7.2)
    invocation: Invocation = field(compare=False, repr=False)


@dataclass(frozen=True)
class StepResult:
    """Canonical result of one execution. Equality of results is byte
    equality of output and error (§3.4)."""

    output: Optional[bytes] = None
    error: Optional[CanonicalError] = None

    @property
    def is_error(self) -> bool:
        return self.error is not None

    def same_as(self, other: StepResult) -> bool:
        return self.output == other.output and self.error == other.error


@dataclass(frozen=True)
class Outcome:
    """How the workflow function ended (§8.4):

    output          it returned; committed in V as SUCCESS
    business_error  it raised a business error; committed in V as ERROR,
                    with the workflow's writes undone
    error           it raised any other exception; once validate confirms
                    the trace, the workflow is recorded as ERROR"""

    kind: Literal["output", "business_error", "error"]
    payload: bytes  # canonical bytes


@dataclass(frozen=True)
class WorkflowSpec:
    """An AoD workflow: its function plus the exception types it declares
    as business errors (§3.1, §8.4)."""

    name: str
    function: Callable[..., Any]
    business_errors: tuple[type[BaseException], ...] = ()


@dataclass(frozen=True)
class WorkflowExecution:
    """The workflow execution that owns a workflow ID: the owner_xid DBOS
    gave it (§8.2)."""

    tenant_id: str
    workflow_id: str
    owner_xid: str
