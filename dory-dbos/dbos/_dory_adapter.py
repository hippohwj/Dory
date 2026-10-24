"""DBOS's adapter to the Dory Runtime (Dory design §6): the one place where
DBOS's own data structures meet Dory.

The dory package imports nothing from DBOS. DBOS calls it only through the
functions below, and converts its own data on the way:

    the function of an @DBOS.workflow(dory=...) workflow  → DoryRuntime.run,
                                                          or run_async
        DBOSContext.workflow_id                         → workflow_id
        DBOSContext.owner_xid                           → execution_id
        DBOS's CANCELLED status                         → cancelled()
    a DoryError UNKNOWN_OUTCOME                           → the workflow stays
                                                          PENDING and is
                                                          re-enqueued
    SQLAlchemyDatasource.run_tx_step in an attempt        → dory.run_db_step
        the @ds.transaction() function                  → an invoker that
                                                          binds ds.sql_session()
        the datasource's engine                         → database_url
    the @DBOS.step wrapper, DBOS.run_step in an attempt   → dory.run_compute_step
        @DBOS.step(dory=True or {...}) and its retry      → DoryStepOptions, RetryPolicy
        options
    dory_parents=[...] in a call of a step or a        → parents, as step names
    transaction function
    an AsyncSQLAlchemyDatasource transaction, and any
    other DBOS operation in an attempt                    → dory.refuse

So an @ds.transaction() function is a db step of the Dory workflow, and an
@DBOS.step(dory=True) function a compute step. A call of either may name
its parents with dory_parents: the step functions whose latest calls it
reads (Dory design §3.1); dory_parents=[] for none. DBOS takes the keyword
out of the call, in a Dory workflow or not.
"""

from __future__ import annotations

import inspect
import logging
import threading
from typing import TYPE_CHECKING, Any, Callable, Optional, Union

from dory import _runtime as dory
from dory._errors import DoryError, Reason
from dory._types import DoryStepOptions, DoryWorkflowOptions, RetryPolicy

from ._utils import INTERNAL_QUEUE_NAME, GlobalParams

if TYPE_CHECKING:
    from dory._runtime import DoryRuntime
    from sqlalchemy.engine import Engine
    from sqlalchemy.orm import Session

    from ._context import DBOSContext
    from ._dbos import DBOS
    from ._sys_db import SystemDatabase


class _ToDbosLogger(logging.Handler):
    """Hands Dory's log records to DBOS's logger, so they appear with DBOS's
    own and reach its handlers (console, OTLP)."""

    def __init__(self, dbos_logger: logging.Logger) -> None:
        super().__init__()
        self.dbos_logger = dbos_logger

    def emit(self, record: logging.LogRecord) -> None:
        self.dbos_logger.handle(record)


_log_handler: Optional[_ToDbosLogger] = None
_set_level = False


def share_logger(dbos_logger: logging.Logger) -> None:
    """At launch: Dory logs to the "dory" logger; under DBOS its records go
    through DBOS's logger, at DBOS's log level unless the application has set
    a level on the "dory" logger itself."""
    global _log_handler, _set_level
    unshare_logger()
    dory_logger = logging.getLogger("dory")
    if dory_logger.level == logging.NOTSET:
        dory_logger.setLevel(dbos_logger.level)
        _set_level = True
    _log_handler = _ToDbosLogger(dbos_logger)
    dory_logger.addHandler(_log_handler)


def unshare_logger() -> None:
    global _log_handler, _set_level
    dory_logger = logging.getLogger("dory")
    if _log_handler is not None:
        dory_logger.removeHandler(_log_handler)
        _log_handler = None
    if _set_level:
        dory_logger.setLevel(logging.NOTSET)
        _set_level = False


# The keyword with which a call of a step or transaction function names its
# parents (Dory design §3.1).
PARENTS_KEYWORD = "dory_parents"


def take_parents(kwargs: dict[str, Any]) -> Any:
    """Take dory_parents out of a call's keyword arguments, before the step
    function gets them; None when the call names no parents."""
    return kwargs.pop(PARENTS_KEYWORD, None)


def _parent_names(name: str, parents: Any) -> Optional[list[str]]:
    """The step names of the parents a call named: step and transaction
    functions, or their names."""
    if parents is None:
        return None
    if not isinstance(parents, (list, tuple)):
        raise DoryError(Reason.UNSUPPORTED, f"{name}: dory_parents must be a list of step functions")
    from ._registrations import get_dbos_func_name  # _registrations imports DBOS's context

    return [
        p if isinstance(p, str) else str(getattr(p, "dory_step_name", None) or get_dbos_func_name(p))
        for p in parents
    ]


def in_attempt() -> bool:
    """Whether a Dory attempt is running: then the calls below replace
    DBOS's own handling of transactions and steps."""
    return dory.in_attempt()


def run_workflow(
    runtime: DoryRuntime,
    ctx: DBOSContext,
    name: str,
    func: Callable[..., Any],
    options: DoryWorkflowOptions,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    sys_db: SystemDatabase,
) -> Any:
    """Run the Dory workflow's function: DBOS's workflow ID and owner_xid are
    Dory's workflow ID and execution ID. DBOS writes a new owner_xid for every
    execution (first run, recovery, dequeue), so the newest execution owns
    the workflow in Dory too. Once Dory has taken the workflow it asks
    whether DBOS has cancelled it: a cancel before Dory's status row existed
    had no row to mark."""
    assert ctx.owner_xid is not None, "DBOS sets owner_xid before a workflow runs"
    return runtime.run(
        ctx.workflow_id, ctx.owner_xid, name, func, args, kwargs, options,
        cancelled=_cancelled(sys_db, ctx.workflow_id),
    )


async def run_workflow_async(
    runtime: DoryRuntime,
    ctx: DBOSContext,
    name: str,
    func: Callable[..., Any],
    options: DoryWorkflowOptions,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    sys_db: SystemDatabase,
) -> Any:
    """run_workflow for an async workflow function."""
    assert ctx.owner_xid is not None, "DBOS sets owner_xid before a workflow runs"
    return await runtime.run_async(
        ctx.workflow_id, ctx.owner_xid, name, func, args, kwargs, options,
        cancelled=_cancelled(sys_db, ctx.workflow_id),
    )


def leave_pending(dbos: DBOS, workflow_id: str, error: BaseException) -> bool:
    """Whether DBOS must leave the workflow PENDING instead of recording
    error as its outcome: Dory could not tell whether the workflow committed
    (UNKNOWN_OUTCOME, Dory design §8.5). Then the workflow is re-enqueued
    after recovery_delay_seconds, as a recovery would, so that a new
    execution under the same workflow ID finds out: it returns the committed
    outcome, or takes the workflow over and runs it again. Each dispatch
    counts against DBOS's limit on recovery attempts."""
    runtime = dbos._dory_runtime
    if runtime is None or not isinstance(error, DoryError):
        return False
    if error.reason is not Reason.UNKNOWN_OUTCOME:
        return False
    sys_db, executor_id = dbos._sys_db, GlobalParams.executor_id

    delay = runtime.config.recovery_delay_seconds

    def reenqueue() -> None:
        try:
            sys_db.reenqueue_for_recovery(workflow_id, [executor_id], INTERNAL_QUEUE_NAME)
        except Exception as exc:
            dbos.logger.error(f"Could not re-enqueue Dory workflow {workflow_id}: {exc}")
        else:
            dbos.logger.debug(f"Dory {workflow_id} re-enqueued")

    dbos.logger.debug(f"Dory {workflow_id} left PENDING: running it again in {delay:g}s")
    timer = threading.Timer(delay, reenqueue)
    timer.daemon = True
    timer.start()
    return True


def _cancelled(sys_db: SystemDatabase, workflow_id: str) -> Callable[[], bool]:
    from ._sys_db import WorkflowStatusString  # _sys_db imports DBOS's context

    def cancelled() -> bool:
        status = sys_db.get_workflow_status(workflow_id)
        return status is not None and status["status"] == WorkflowStatusString.CANCELLED.value

    return cancelled


def run_tx_step(
    ctx: DBOSContext,
    engine: Engine,
    name: str,
    func: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    parents: Any = None,
) -> Any:
    """An @ds.transaction() call inside a Dory attempt: a db step. Dory runs
    it on its own session; ds.sql_session() returns that session while the
    function runs."""

    def invoke(session: Session, a: tuple[Any, ...], kw: dict[str, Any]) -> Any:
        ctx.sync_ds_session = session
        try:
            return func(*a, **kw)
        finally:
            ctx.sync_ds_session = None

    url = engine.url.render_as_string(hide_password=True)
    return dory.run_db_step(name, invoke, args, kwargs, url, _parent_names(name, parents))


def run_step(
    name: str,
    options: Union[bool, DoryStepOptions, None],
    func: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    retry: RetryPolicy,
    parents: Any = None,
) -> Any:
    """An @DBOS.step call inside a Dory attempt: a compute step. Only a step
    declared with dory=True or dory={...} is allowed (Dory Appendix A.4)."""
    if options is None or options is False:
        dory.refuse(f"{name}: a step without @DBOS.step(dory=True)")
    step_options: DoryStepOptions = {} if options is True else options  # type: ignore[assignment]
    return dory.run_compute_step(
        name, step_options, func, args, kwargs, retry, _parent_names(name, parents)
    )


async def run_step_async(
    name: str,
    options: Union[bool, DoryStepOptions, None],
    func: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    retry: RetryPolicy,
    parents: Any = None,
) -> Any:
    """DBOS.run_step_async in a Dory attempt: a compute step, sync or async."""
    result = run_step(name, options, func, args, kwargs, retry, parents)
    return await result if inspect.isawaitable(result) else result


def refuse_async_transaction(name: str) -> None:
    """An AsyncSQLAlchemyDatasource transaction in a Dory attempt. Dory's
    db steps run on a sync session; this one would commit outside V."""
    dory.refuse(f"{name}: an AsyncSQLAlchemyDatasource transaction (use SQLAlchemyDatasource)")


def refuse_operation() -> None:
    """Any other DBOS operation in a Dory attempt: a child workflow, enqueue,
    send, recv, sleep, set_event, ... They all have effects outside V."""
    dory.refuse(
        "DBOS operations other than @ds.transaction() and @DBOS.step(dory=...)"
    )
