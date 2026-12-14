"""Dory's own value types (design §2.4, §3). The Dory runtime uses only these,
plain Python values and SQLAlchemy; no type of a host framework (DBOS, LangGraph)
reaches it. The host converts its own data at its call sites (§6).

    workflow      one Dory workflow: a function whose step calls commit once,
                  together, or not at all; identified by its workflow ID
    execution     one run of a workflow by the host: the first call, a retry,
                  a recovery after a crash; identified by its execution ID
    attempt       within one execution: prepare, then validate and repair
                  in turn; numbered from 1
    step          one call the workflow function makes to a step function:
                  a db step (SQL on the business database) or a compute step
                  (no database access, usually one model call)
"""

from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Literal, Optional, TypedDict, Union

from ._errors import CanonicalError

if TYPE_CHECKING:
    import asyncio

    from sqlalchemy.orm import Session


class WorkflowStatus(str, enum.Enum):
    """Status of a Dory workflow in dory_meta.workflow_status (§8.1)."""

    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    ERROR = "ERROR"
    CANCELLED = "CANCELLED"


# The export hook: (the recorded output, V's environment) -> the output the
# workflow commits and its caller gets.
ExportHook = Callable[[Any, Mapping[str, Any]], Any]


class DoryWorkflowOptions(TypedDict, total=False):
    """Options of a Dory workflow.

    business_errors: exception types that, raised by the workflow function
    and not handled, are committed as the workflow's ERROR outcome in V,
    with its writes undone (§8.4).

    export: called inside V, after every entry of the memo has hit and
    before the commit, with the workflow function's recorded output and V's
    environment, the handles V's db steps bound (_handles.py); what it
    returns is the output that commits, that the caller gets and that a
    later execution of the workflow returns. The host turns references to
    handles into the values V holds with it. Only an output is exported, not
    a business error or a workflow error. When it raises, V is rolled back
    and the workflow fails with WORKFLOW_ERROR: nothing commits."""

    business_errors: tuple[type[BaseException], ...]
    export: ExportHook


class DoryStepOptions(TypedDict, total=False):
    """Options of a compute step, all optional. version is the step's
    contract version, which marks the prompt, model or logic behind it
    (§7.1). Without it Dory uses a digest of the function's code
    (_contract.code_version); declare one when the step depends on things
    outside its code, such as a prompt file or a configured model."""

    version: str


class StepKind(str, enum.Enum):
    """The two kinds of step a Dory workflow calls."""

    DB = "db"  # SQL on the business database; validate replays it in V
    COMPUTE = "compute"  # no database access, usually one model call


@dataclass(frozen=True, order=True)
class StepKey:
    """Step identity that is stable across runs of the workflow function:
    the step ID (the call's position in one run, from 0) and the function
    name (§3.3)."""

    step_id: int
    function_name: str

    def __str__(self) -> str:
        return f"{self.step_id}:{self.function_name}"


@dataclass(frozen=True)
class RetryPolicy:
    """Retries of a compute step."""

    retries_allowed: bool = False
    interval_seconds: float = 1.0
    max_attempts: int = 3
    backoff_rate: float = 2.0
    # May be async for an async step.
    should_retry: Optional[Callable[[BaseException], Union[bool, Awaitable[bool]]]] = None


# Runs a db step's function with these arguments, its database access going
# through `session`. The host provides it: it knows how its step functions
# get their session (DBOS: ds.sql_session()).
DbStepInvoker = Callable[["Session", tuple[Any, ...], dict[str, Any]], Any]


@dataclass(frozen=True, eq=False)
class Invocation:
    """The callable and arguments of one step call, kept in process memory.
    validate and the executions outside V re-execute db steps from it
    (§4.2, §4.5). For a db step fn is its DbStepInvoker; `retry` is the
    retry policy of a compute step."""

    fn: Callable[..., Any]
    args: tuple[Any, ...]
    kwargs: dict[str, Any]
    retry: Optional[RetryPolicy] = None


@dataclass(frozen=True)
class StepCall:
    """One call the workflow function made to a step function. Equality
    ignores the invocation and the db step's number: two calls are the same
    when key, kind, name, version and canonical input match."""

    key: StepKey
    kind: StepKind
    function_name: str
    version: Optional[str]  # a compute step's contract version; None for db steps
    input_bytes: bytes  # canonical encoding of the projected input (§3.4, §7.2)
    invocation: Invocation = field(compare=False, repr=False)
    # A db step's number in its run: 1 for the run's first db step, compute
    # steps not counted. The same in every replay of the run, it makes the
    # host's handle IDs stable (_handles.py). None for compute steps.
    db_number: Optional[int] = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class StepResult:
    """Canonical result of one execution. Equality of results is byte
    equality of output and error (§3.4).

    effect: whether the db step's execution that gave the result changed
    rows or bound handles, which later db steps of its transaction may read
    (§3.1, §4.5). Measured when a db step runs outside V; None where it was
    not measured or could not be, which counts as an effect."""

    output: Optional[bytes] = None
    error: Optional[CanonicalError] = None
    effect: Optional[bool] = field(default=None, compare=False)

    @property
    def is_error(self) -> bool:
        return self.error is not None

    @property
    def has_effect(self) -> bool:
        """Whether later db steps may read what the execution left: rows it
        changed or handles it bound. Unknown counts as yes."""
        return self.effect is not False

    def same_as(self, other: StepResult) -> bool:
        return self.output == other.output and self.error == other.error


@dataclass(frozen=True)
class Outcome:
    """How the workflow function ended (§8.4):

    output          it returned; committed in V as SUCCESS
    business_error  it raised a business error; committed in V as ERROR,
                    with the workflow's writes undone
    error           it raised any other exception; once validate confirms
                    the memo, the workflow is recorded as ERROR"""

    kind: Literal["output", "business_error", "error"]
    payload: bytes  # canonical bytes


@dataclass(frozen=True)
class WorkflowSpec:
    """The workflow an execution runs, built by DoryRuntime.run from its
    arguments (§2.4):

    name             the workflow's name, recorded with its ID; another
                     name under the same ID is refused (INPUT_MISMATCH)
    function         the workflow function, called once per run; it may
                     be async
    business_errors  from DoryWorkflowOptions (§8.4)
    loop             the event loop an async function runs on (§3.3);
                     None for a sync function
    export           from DoryWorkflowOptions; None: the output commits
                     as recorded"""

    name: str
    function: Callable[..., Any]
    business_errors: tuple[type[BaseException], ...] = ()
    loop: Optional[asyncio.AbstractEventLoop] = None
    export: Optional[ExportHook] = None


@dataclass(frozen=True)
class WorkflowExecution:
    """The execution that owns a workflow (§8.2). Each execution of a
    workflow has a new execution ID, given by the host; the newest one owns
    the workflow, and an older one can no longer take budget or commit."""

    tenant_id: str
    workflow_id: str
    execution_id: str
