"""DBOS's adapter to the AoD Runtime (AoD design §6): the one place where
DBOS's own data structures meet AoD.

dbos/_aod/ imports nothing from DBOS. DBOS calls it only through the
functions below, and converts its own data on the way:

    the function of an @DBOS.workflow(aod=...) workflow  → AodRuntime.run
        DBOSContext.workflow_id                         → workflow_id
        DBOSContext.owner_xid                           → execution_id
    SQLAlchemyDatasource.run_tx_step in an attempt        → aod.run_db_step
        the @ds.transaction() function                  → an invoker that
                                                          binds ds.sql_session()
        the datasource's engine                         → database_url
    the @DBOS.step wrapper, DBOS.run_step in an attempt   → aod.run_compute_step
        @DBOS.step(aod=...) and its retry options       → AodStepOptions, RetryPolicy
    any other DBOS operation in an attempt                → aod.refuse

So an @ds.transaction() function is a db step of the AoD workflow, and an
@DBOS.step(aod={"version": v}) function a compute step.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Optional

from ._aod import _runtime as aod
from ._aod._errors import AodError, Reason
from ._aod._types import AodStepOptions, AodWorkflowOptions, RetryPolicy

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine
    from sqlalchemy.orm import Session

    from ._aod._runtime import AodRuntime
    from ._context import DBOSContext


def in_attempt() -> bool:
    """Whether an AoD attempt is running: then the calls below replace
    DBOS's own handling of transactions and steps."""
    return aod.in_attempt()


def run_workflow(
    runtime: AodRuntime,
    ctx: DBOSContext,
    name: str,
    func: Callable[..., Any],
    options: AodWorkflowOptions,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> Any:
    """Run the AoD workflow's function: DBOS's workflow ID and owner_xid are
    AoD's workflow ID and execution ID. DBOS writes a new owner_xid for every
    execution (first run, recovery, dequeue), so the newest execution owns
    the workflow in AoD too."""
    assert ctx.owner_xid is not None, "DBOS sets owner_xid before a workflow runs"
    return runtime.run(ctx.workflow_id, ctx.owner_xid, name, func, args, kwargs, options)


def run_tx_step(
    ctx: DBOSContext,
    engine: Engine,
    name: str,
    func: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> Any:
    """An @ds.transaction() call inside an AoD attempt: a db step. AoD runs
    it on its own session; ds.sql_session() returns that session while the
    function runs."""

    def invoke(session: Session, a: tuple[Any, ...], kw: dict[str, Any]) -> Any:
        ctx.sync_ds_session = session
        try:
            return func(*a, **kw)
        finally:
            ctx.sync_ds_session = None

    url = engine.url.render_as_string(hide_password=True)
    return aod.run_db_step(name, invoke, args, kwargs, url)


def run_step(
    name: str,
    options: Optional[AodStepOptions],
    func: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    retry: RetryPolicy,
) -> Any:
    """An @DBOS.step call inside an AoD attempt: a compute step. Only a step
    declared with aod={"version": v} is allowed (AoD Appendix A.4)."""
    if options is None or "version" not in options:
        raise AodError(
            Reason.UNSUPPORTED,
            f'{name}: a step in an AoD workflow needs @DBOS.step(aod={{"version": ...}})',
        )
    return aod.run_compute_step(name, options, func, args, kwargs, retry)


def refuse_operation() -> None:
    """Any other DBOS operation in an AoD attempt: a child workflow, enqueue,
    send, recv, sleep, set_event, ... They all have effects outside V."""
    aod.refuse(
        "DBOS operations other than @ds.transaction() and @DBOS.step(aod=...)"
    )
