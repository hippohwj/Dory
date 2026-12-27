"""DBOS's adapter to Dory: the one place where DBOS's data meets the dory
package, which imports nothing from DBOS.

    DBOSConfig["dory"]                                  → DoryOnDBOS: a
                                                          dory.Dory and a
                                                          dory.Once
    the function of an @DBOS.workflow(dory=True)        → Once.run, under DBOS's
        workflow                                          workflow ID
    an @ds.transaction() function                       → dory.data_call, with
                                                          ds.sql_session() bound
                                                          to Dory's session
    an @DBOS.step(dory=True) function                   → dory.reason_call, with
                                                          the step's own retries
    any other DBOS operation, an unmarked step and an   → dory.refuse
        async datasource's transaction
    operation_outputs, where DBOS records steps         → Dory's step (_Steps)
    DoryError UNKNOWN_OUTCOME                           → the workflow stays
                                                          PENDING and is
                                                          enqueued again

A call of either kind returns its result as DBOS would. Dory runs the workflow
function again in V, the transaction that commits: there the transactions'
SQL runs in V, and a step returns its recorded output as long as its arguments
are the same.
"""

from __future__ import annotations

import asyncio
import copy
import functools
import inspect
import logging
import threading
import time
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Mapping, Optional, TypedDict, Union

import dory
from dory import Call, CallKind, DoryError, DorySettings, Reason, RetryPolicy

from ._dory_version import code_version
from ._registrations import get_dbos_func_name, get_func_info
from ._serialization import DBOSPortableJSON, serialize_value_as
from ._utils import INTERNAL_QUEUE_NAME, GlobalParams

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine

    from ._context import DBOSContext
    from ._dbos import DBOS
    from ._sys_db import SystemDatabase


class DoryOnDBOSSettings(DorySettings, total=False):
    """DBOSConfig["dory"]: Dory's own settings, database_url among them, and
    the adapter's."""

    # One business database may serve several applications: a workflow ID is
    # unique in its tenant.
    tenant_id: str
    # The retry of a step without retries of its own: max_attempts,
    # interval_seconds, backoff_rate. Without it such a step is tried once.
    compute_retry: dict[str, Any]
    # After UNKNOWN_OUTCOME the workflow stays PENDING and runs again, under the
    # same workflow ID, this long after (30 s).
    recovery_delay_seconds: float


class DoryStepOptions(TypedDict, total=False):
    """@DBOS.step(dory={...}); dory=True is the same without any."""

    # What the step's arguments do not show: the prompt, the model or the logic
    # behind it. It is part of the request, so a recorded result of another
    # version is not taken. Without one it is a digest of the function's code.
    version: str


# The adapter whose workflow runs in this context.
_running: ContextVar[Optional[DoryOnDBOS]] = ContextVar("dory_on_dbos", default=None)


class DoryOnDBOS:
    """Dory for one launched DBOS."""

    def __init__(self, settings: Mapping[str, Any], sys_db: SystemDatabase) -> None:
        own = dict(settings)
        tenant_id = own.pop("tenant_id", "default")
        self.recovery_delay_seconds = float(own.pop("recovery_delay_seconds", 30.0))
        self.retry = RetryPolicy.of(own.pop("compute_retry", None))
        self.dory = dory.Dory(own.pop("database_url"), **own)
        self.once = dory.Once(self.dory, tenant_id)
        self._sys_db = sys_db

    def run(
        self,
        ctx: DBOSContext,
        func: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> Any:
        """Run the function of a Dory workflow."""

        def call(input: dict[str, Any]) -> Any:
            return func(*input["args"], **input["kwargs"])

        token = _running.set(self)
        try:
            return self.once.run(
                ctx.workflow_id, {"args": list(args), "kwargs": kwargs}, call,
                step=_Steps(self._sys_db, ctx), name=get_dbos_func_name(func),
            )
        finally:
            _running.reset(token)

    async def run_async(
        self,
        ctx: DBOSContext,
        func: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> Any:
        async def call(input: dict[str, Any]) -> Any:
            return await func(*input["args"], **input["kwargs"])

        token = _running.set(self)
        try:
            return await self.once.run(
                ctx.workflow_id, {"args": list(args), "kwargs": kwargs}, call,
                step=_Steps(self._sys_db, ctx), name=get_dbos_func_name(func),
            )
        finally:
            _running.reset(token)

    def close(self) -> None:
        self.dory.close()


class _Steps:
    """Dory's step (dory.Dory.run) for one execution of a workflow: DBOS's
    operation_outputs. A call that executes outside V is a step of the DBOS
    workflow, and a recovery takes the results of the calls that had completed.

    A repair executes calls again, at positions that have a row already, so
    function_id counts the rows and the position is in the output, with the
    call's digest and its result (dory's Result.to_dict, its error included;
    the column error stays empty). DBOS lists the rows, copies them to a fork
    and deletes them with the workflow, like any others.

    An execution that no longer owns its workflow, because another one replaced
    it or the workflow was cancelled, cannot write a row: DBOS raises, as for
    its own steps, and the run ends there."""

    def __init__(self, sys_db: SystemDatabase, ctx: DBOSContext) -> None:
        assert ctx.owner_xid is not None, "DBOS sets owner_xid before a workflow runs"
        self._sys_db = sys_db
        self._workflow_id = ctx.workflow_id
        self._owner_xid = ctx.owner_xid
        self._lock = threading.Lock()  # parallel async steps are written on other threads
        # What earlier executions recorded: by position, the latest row.
        self._recorded: dict[int, dict[str, Any]] = {}
        self._rows: dict[int, int] = {}  # by position: the function_id of its latest row
        self._last = 0
        for row in sys_db.list_workflow_steps(self._workflow_id):
            self._last = max(self._last, row["function_id"])
            output = row["output"]
            if isinstance(output, dict) and output.get("dory") == _FORMAT:
                self._recorded[output["position"]] = output
                self._rows[output["position"]] = row["function_id"]

    def __call__(self, call: Call, execute: Callable[[], Any]) -> Any:
        started_at = int(time.time() * 1000)
        recorded = self._take(call)
        if inspect.iscoroutinefunction(execute):
            return self._step_async(call, execute, recorded, started_at)
        if recorded is not None:
            return recorded
        result = execute()
        self._save(call, result, started_at)
        return result

    async def _step_async(
        self,
        call: Call,
        execute: Callable[[], Awaitable[dict[str, Any]]],
        recorded: Optional[dict[str, Any]],
        started_at: int,
    ) -> dict[str, Any]:
        if recorded is not None:
            return recorded
        result = await execute()
        await asyncio.to_thread(self._save, call, result, started_at)
        return result

    def _take(self, call: Call) -> Optional[dict[str, Any]]:
        """The result an earlier execution recorded for this call. It is
        given once: when a repair comes to the position, the call is to be
        executed.

        A step's result follows from its arguments. A transaction's follows
        from the calls before it too, so its row counts only when none of
        them has a later one: it was executed again since."""
        position = call.position
        row = self._recorded.pop(position, None)
        if row is None or (row["name"], row["kind"], row["input"]) != (
            call.name, call.kind.value, call.digest
        ):
            return None
        if call.kind is CallKind.DATA and any(
            earlier < position and function_id > self._rows[position]
            for earlier, function_id in self._rows.items()
        ):
            return None
        return dict(row["result"])

    def _save(self, call: Call, result: dict[str, Any], started_at: int) -> None:
        output, serialization = serialize_value_as(
            {
                "dory": _FORMAT,
                "position": call.position,
                "name": call.name,
                "kind": call.kind.value,
                "input": call.digest,
                "result": result,
            },
            DBOSPortableJSON.name(),
            self._sys_db.serializer,
        )
        with self._lock:
            self._sys_db.record_operation_result(
                {
                    "workflow_uuid": self._workflow_id,
                    "function_id": self._last + 1,
                    "function_name": call.name,
                    "output": output,
                    "error": None,
                    "serialization": serialization,
                    "started_at_epoch_ms": started_at,
                    "child_workflow_id": None,
                },
                owner_xid=self._owner_xid,
            )
            self._last += 1
            self._rows[call.position] = self._last


_FORMAT = 2  # of a row's output; a row of another format is not taken


# --- in a Dory workflow: what DBOS calls instead of its own handling ------------


def in_workflow() -> bool:
    """Whether a Dory workflow's function runs here: then the calls below
    replace DBOS's own handling of transactions and steps."""
    return dory.current() is not None


def run_tx_step(
    ctx: DBOSContext,
    engine: Engine,
    name: str,
    func: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> Any:
    """An @ds.transaction() call: a Data call. It runs on Dory's session,
    which ds.sql_session() returns meanwhile."""
    running = _running.get()
    assert running is not None
    if _database(engine.url) != _database(running.dory.engine.url):
        dory.refuse(f"{name}: a datasource of another database than DBOSConfig[\"dory\"]'s")

    # As it is now, and a new one each time: the workflow and the function may
    # change what they hold.
    input = copy.deepcopy({"args": list(args), "kwargs": kwargs})

    def call() -> Any:
        own = copy.deepcopy(input)
        ctx.sync_ds_session = dory.sql_session()
        try:
            return func(*own["args"], **own["kwargs"])
        finally:
            ctx.sync_ds_session = None

    return running.dory.data_call(input, call, name=name)


def _database(url: Any) -> tuple[Any, ...]:
    return url.get_backend_name(), url.host, url.port, url.database


def run_step(
    name: str,
    options: Union[bool, DoryStepOptions, None],
    func: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    retry: Optional[RetryPolicy],
) -> Any:
    """An @DBOS.step call: a Reason call, for an async step a coroutine. Only a
    step marked with dory is accepted: Dory cannot tell one with side effects
    from one whose result follows from its arguments."""
    if options is None or options is False:
        dory.refuse(f"{name}: a step without @DBOS.step(dory=True)")
    running = _running.get()
    assert running is not None
    version = None if options is True else options.get("version")  # type: ignore[union-attr]
    request = {
        "args": list(args),
        "kwargs": kwargs,
        "version": version if version is not None else code_version(func),
    }
    call = functools.partial(func, *args, **kwargs)
    return running.dory.reason_call(request, dory.retrying(call, retry or running.retry), name=name)


async def run_step_async(
    name: str,
    options: Union[bool, DoryStepOptions, None],
    func: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    retry: Optional[RetryPolicy],
) -> Any:
    """run_step for DBOS.run_step_async, whose step may be sync or async."""
    result = run_step(name, options, func, args, kwargs, retry)
    return await result if inspect.isawaitable(result) else result


def refuse_async_transaction(name: str) -> None:
    """An AsyncSQLAlchemyDatasource transaction. Dory's Data calls run on a
    sync session; this one would commit outside V."""
    dory.refuse(f"{name}: an AsyncSQLAlchemyDatasource transaction (use SQLAlchemyDatasource)")


def refuse_operation() -> None:
    """Any other DBOS operation: a child workflow, enqueue, send, recv, sleep,
    set_event, ... They all have effects outside V."""
    dory.refuse("a DBOS operation other than @ds.transaction() and @DBOS.step(dory=True)")


# --- around a Dory workflow --------------------------------------------------------


def cancel_workflows(dbos: DBOS, workflow_ids: list[str]) -> None:
    """DBOS has cancelled these workflows. For the Dory workflows among them
    Dory is told too, so that no V can commit any more: V checks the business
    database, not DBOS's status."""
    host = dbos._dory_field
    if host is None:
        return
    for workflow_id in workflow_ids:
        status = dbos._sys_db.get_workflow_status(workflow_id)
        registered = None if status is None else dbos._registry.workflow_info_map.get(status["name"])
        if registered is not None and is_dory_workflow(registered):
            host.once.cancel(workflow_id)


def is_dory_workflow(func: Callable[..., Any]) -> bool:
    info = get_func_info(func)
    return info is not None and info.dory


def leave_pending(dbos: DBOS, workflow_id: str, error: BaseException) -> bool:
    """Whether DBOS must leave the workflow PENDING instead of recording
    error as its outcome: Dory could not tell whether it committed
    (UNKNOWN_OUTCOME). Then it is enqueued again after recovery_delay_seconds,
    as a recovery would do, and the new execution finds out: it returns the
    committed output, or runs the workflow. Each counts against DBOS's limit
    on recovery attempts."""
    host = dbos._dory_field
    if host is None or not isinstance(error, DoryError):
        return False
    if error.reason is not Reason.UNKNOWN_OUTCOME:
        return False
    sys_db, executor_id = dbos._sys_db, GlobalParams.executor_id

    def reenqueue() -> None:
        try:
            sys_db.reenqueue_for_recovery(workflow_id, [executor_id], INTERNAL_QUEUE_NAME)
        except Exception as exc:
            dbos.logger.error(f"Could not re-enqueue Dory workflow {workflow_id}: {exc}")
        else:
            dbos.logger.debug(f"Dory {workflow_id} re-enqueued")

    delay = host.recovery_delay_seconds
    dbos.logger.debug(f"Dory {workflow_id} left PENDING: running it again in {delay:g}s")
    timer = threading.Timer(delay, reenqueue)
    timer.daemon = True
    timer.start()
    return True


# --- Dory's log ----------------------------------------------------------------------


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
