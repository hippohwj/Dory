"""Dory Runtime interface (design §2.4, §6): the only way a host framework
uses Dory. Every argument is a plain Python value or a Dory type; nothing
of the host's own (its context, status types, decorators) crosses it.

    DoryRuntime.run         run one execution of a Dory workflow
    DoryRuntime.run_async   the same for an async workflow function
    DoryRuntime.cancel      cancel a workflow
    DoryRuntime.input_digest  the digest of a workflow input, to derive IDs from
    in_attempt             whether an attempt is running in this context
    current_workflow_id    the workflow ID of the running attempt
    run_db_step            a db step the running workflow function called
    run_compute_step       a compute step the running workflow function called
    refuse                 any other host operation the function started
    validating             whether the function is running in V
    leave_v                the host needs something it must not do in V
    bind, bound            inside a db step: keep a value under a handle ID in
                           the step's business transaction, and read one back
    db_step_number         inside a db step: its number in the run, for
                           handle IDs that are the same in every run

The host calls DoryRuntime.run in place of the workflow function. While the
function runs, the host sends each step call it makes to run_db_step or
run_compute_step, and hands the function the plain value they return. Each
host does this in an adapter of its own (DBOS: dbos/_dory_adapter.py in
dory-dbos; LangGraph: dory_langgraph/_adapter.py in dory-langgraph; the
OpenAI Agents SDK: dory_openai_agents/_adapter.py in dory-openai-agents).

A host that makes workflows durable gives DoryRuntime.run its records of the
workflow's completed steps (_records.py): Dory saves every step prepare and
repair complete, and an execution after a crash goes on from them.

Dory runs the workflow function at least twice: outside V to prepare, and in
V, the transaction that commits, to validate (_attempt.py). In V a compute
step does not execute, it takes the recorded result of the same request, so
no step waits for a model while V is open. The function's own code runs
there too, and the host's around it: neither may call a model or another
service. A host that would have to asks leave_v first.

A db step can pass a value on to the later db steps of its transaction
without returning it (_handles.py): it binds the value under a handle ID
and returns only the ID, and a later step reads the value its own
transaction holds. Each transaction's db steps bind their values from that
transaction's reads, so V uses V's values, and only the IDs are compared.
The workflow option export (DoryWorkflowOptions) turns the output of the
function's run in V into the one that commits, with the values V holds.
"""

from __future__ import annotations

import asyncio
import contextvars
import threading
from typing import Any, Callable, Optional

from sqlalchemy.engine import Connection

from ._attempt import VALIDATE, Attempt, current_attempt
from . import _handles as handles
from . import _mssql as mssql
from ._binding import DatabaseBinding, business_engine
from ._codec import Canonicalizer, Projector, TaggedJsonCodec
from ._config import DoryConfig, DorySettings
from ._errors import DoryError, Reason
from ._lifecycle import LifecycleController
from ._records import StepRecords
from ._status import InMemoryWorkflowStatusManager, PostgresWorkflowStatusManager, WorkflowStatusManager
from ._types import (
    DoryStepOptions,
    DoryWorkflowOptions,
    DbStepInvoker,
    RetryPolicy,
    WorkflowSpec,
    WorkflowStatus,
)

# Semantic projection rules (§7.2), registered with dory.register_projection
# before or after the runtime is created.
projector = Projector()


class DoryRuntime:
    def __init__(self, settings: DorySettings) -> None:
        config = DoryConfig.from_settings(settings)
        self.config = config
        self._canon = Canonicalizer(
            TaggedJsonCodec(),
            projector,
            max_input_bytes=config.max_input_bytes,
            max_result_bytes=config.max_result_bytes,
        )
        engine = business_engine(config.database_url, config.engine_kwargs)
        codec = self._canon.codec.name
        self._status: WorkflowStatusManager
        if engine.dialect.name == "postgresql":
            # dory_meta.workflow_status on the business database (Appendix B).
            self._status = PostgresWorkflowStatusManager(engine, config, self._canon.digest, codec)
        elif engine.dialect.name == mssql.NAME:
            self._status = mssql.SqlServerWorkflowStatusManager(
                engine, config, self._canon.digest, codec
            )
        else:
            # FAKE: for trying the examples on SQLite; nothing survives the process.
            self._status = InMemoryWorkflowStatusManager(config, self._canon.digest)
        self._binding = DatabaseBinding(
            config, engine=engine, canon=self._canon, status=self._status
        )
        self._controller = LifecycleController(
            config=config,
            binding=self._binding,
            status=self._status,
            canon=self._canon,
        )

    def run(
        self,
        workflow_id: str,
        execution_id: str,
        name: str,
        function: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        options: Optional[DoryWorkflowOptions] = None,
        *,
        cancelled: Optional[Callable[[], bool]] = None,
        records: Optional[StepRecords] = None,
    ) -> Any:
        """Run one execution of the Dory workflow workflow_id and return its
        committed output, or raise DoryError. The host calls it in place of
        the workflow function, every time it runs the workflow.

        workflow_id   the workflow's identity, the same in every execution;
                      the workflow commits at most once
        execution_id  this execution's identity, new for every execution;
                      the newest one owns the workflow (§8.2)
        name          the workflow's name, recorded with its ID
        function      the workflow function
        args, kwargs  its arguments; their canonical encoding is bound to
                      workflow_id (another input under the same ID: INPUT_MISMATCH)
        options       DoryWorkflowOptions: business_errors (§8.4), and
                      export, the hook that turns the function's output
                      into the one that commits, with V's handles
        cancelled     asked once, when this execution has taken the workflow:
                      whether the host has cancelled it. A host that marks
                      its own status before it calls cancel loses no cancel
                      to an execution that starts at the same time (§2.2)
        records       where a host that makes workflows durable keeps the
                      steps this execution completes in prepare and repair;
                      an execution after a crash takes their results
                      instead of executing them again (_records.py)"""
        return self._run(
            self._spec(name, function, options, None, records),
            workflow_id, execution_id, args, kwargs, cancelled,
        )

    async def run_async(
        self,
        workflow_id: str,
        execution_id: str,
        name: str,
        function: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        options: Optional[DoryWorkflowOptions] = None,
        *,
        cancelled: Optional[Callable[[], bool]] = None,
        records: Optional[StepRecords] = None,
    ) -> Any:
        """run for an async workflow function, which may call async compute
        steps in parallel (§3.3). In prepare and repair the function runs
        on this event loop; the attempt, with its blocking database work,
        runs in a thread of its own, which waits for each run of the
        function and in V runs it itself, on an event loop of its own."""
        loop = asyncio.get_running_loop()
        spec = self._spec(name, function, options, loop, records)
        done: asyncio.Future[Any] = loop.create_future()

        def settle(result: Any, exc: Optional[BaseException]) -> None:
            if done.cancelled():
                return
            if exc is not None:
                done.set_exception(exc)
            else:
                done.set_result(result)

        def execute() -> None:
            try:
                result = self._run(spec, workflow_id, execution_id, args, kwargs, cancelled)
            except BaseException as exc:
                loop.call_soon_threadsafe(settle, None, exc)
            else:
                loop.call_soon_threadsafe(settle, result, None)

        context = contextvars.copy_context()
        threading.Thread(
            target=context.run, args=(execute,), name=f"dory-{workflow_id}", daemon=True
        ).start()
        return await done

    def _spec(
        self,
        name: str,
        function: Callable[..., Any],
        options: Optional[DoryWorkflowOptions],
        loop: Optional[asyncio.AbstractEventLoop],
        records: Optional[StepRecords],
    ) -> WorkflowSpec:
        options = options or {}
        return WorkflowSpec(
            name, function, tuple(options.get("business_errors", ())), loop, options.get("export"),
            records,
        )

    def _run(
        self,
        spec: WorkflowSpec,
        workflow_id: str,
        execution_id: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        cancelled: Optional[Callable[[], bool]],
    ) -> Any:
        if current_attempt() is not None:
            raise DoryError(Reason.UNSUPPORTED, "nested Dory workflows (§1.3)")
        return self._controller.run(
            spec, workflow_id, execution_id, args, dict(kwargs), cancelled
        )

    def cancel(self, workflow_id: str) -> WorkflowStatus:
        """Mark the workflow CANCELLED in dory_meta.workflow_status, so that no
        execution of it can commit any more (§8.2). A finished workflow stays
        as it is."""
        return self._status.cancel(workflow_id)

    def input_digest(self, args: tuple[Any, ...], kwargs: dict[str, Any]) -> str:
        """A hex digest of the canonical encoding of these arguments, the
        input that run binds to a workflow ID. A host that derives workflow
        IDs from the input uses it, so that equal inputs give equal IDs."""
        return self._canon.digest(self._canon.input_bytes(args, dict(kwargs))).hex()

    def not_progress(self, conn: Connection) -> None:
        """The host's transaction open on conn is bookkeeping for Dory, such
        as a step record: not to be taken for a commit of others on the
        business database (_progress.py). Called inside that transaction,
        after it wrote. conn may be on any database."""
        self._binding.not_progress(conn)

    def migrate(self) -> None:
        """Create the dory_meta tables if they do not exist (Appendix B)."""
        self._binding.migrate()

    def destroy(self) -> None:
        self._binding.dispose()


# --- calls made while the workflow function runs ------------------------------
# They go to the attempt that is running it in this context.


def in_attempt() -> bool:
    """Whether a Dory attempt is running in this context. The host checks it
    before it runs a step call itself."""
    return current_attempt() is not None


def current_workflow_id() -> str:
    """The workflow ID of the attempt running in this context, the same in
    every run of the workflow function."""
    return _attempt().execution.workflow_id


def run_db_step(
    name: str,
    invoke: DbStepInvoker,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    database_url: str,
) -> Any:
    """A db step the workflow function called; returns its result.

    name          the step function's name, part of its step key (§3.3)
    invoke        runs the step function on (session, args, kwargs), its
                  SQL going through session, a session Dory controls
    args, kwargs  the call's arguments
    database_url  the database the step function expects; it must be the
                  business database"""
    return _attempt().run_db_step(name, invoke, args, kwargs, database_url)


def run_compute_step(
    name: str,
    options: Optional[DoryStepOptions],
    fn: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    retry: RetryPolicy,
) -> Any:
    """A compute step the workflow function called; returns its result, or
    for an async step function a coroutine that does.

    name          the step function's name, part of its step key (§3.3)
    options       DoryStepOptions, possibly empty: the host marked the step as
                  a compute step. version, the step's contract version
                  (§7.1), defaults to a digest of fn's code
    fn            the step function, called as fn(*args, **kwargs)
    args, kwargs  the call's arguments: the whole of what decides its result,
                  for a model call the whole request. The recorded result is
                  taken again as long as they are the same, byte for byte
    retry         how to retry it when it raises (§7.3)"""
    return _attempt().run_compute_step(name, options, fn, args, kwargs, retry)


def refuse(operation: str) -> None:
    """The workflow function started a host operation other than a step call
    (a child workflow, a message, a sleep, ...). Raises DoryError UNSUPPORTED."""
    _attempt().refuse(operation)


def validating() -> bool:
    """Whether the workflow function is running in V in this context."""
    attempt = current_attempt()
    return attempt is not None and attempt.phase == VALIDATE


def leave_v(why: str) -> None:
    """The host has to call a service now (fetch a tool list, say), which must
    not happen while V is open. In V this ends the run as a deviation: V is
    rolled back, and repair comes here again outside V. Anywhere else it does
    nothing. why is for the log. The host keeps what it then fetches, or V
    would be left at the same place again."""
    attempt = current_attempt()
    if attempt is not None:
        attempt.leave_v(why)


# --- handles: calls made inside a db step's function ---------------------------


def bind(handle_id: str, value: Any) -> None:
    """Inside a db step: keep value under handle_id in the step's business
    transaction, for the later db steps of that transaction (_handles.py).
    It takes effect when the step ends with a result and is dropped when
    the step fails. Nothing records the value; only what the step returns
    is compared. An ID bound already in the transaction raises HandleError,
    the step's error."""
    _step_scope("bind").bind(handle_id, value)


def bound(handle_id: str) -> Any:
    """Inside a db step: the value bound under handle_id in this step's
    business transaction, by an earlier db step of it or by this step. An ID
    it does not hold raises HandleError, the step's error."""
    return _step_scope("bound").bound(handle_id)


def handle_ids() -> list[str]:
    """Inside a db step: the handle IDs its business transaction holds, this
    step's own new ones included, sorted (for a host's messages: never values)."""
    return _step_scope("handle_ids").ids()


def db_step_number() -> int:
    """Inside a db step: its number in the run, 1 for the run's first db
    step, compute steps not counted. It is the same in every execution of
    the step, so a handle ID built from it is too."""
    return _step_scope("db_step_number").step_number()


def _step_scope(operation: str) -> handles.StepScope:
    """The db step running in this context. Anywhere else (workflow code, a
    compute step, outside any workflow) the operation is refused: DoryError
    UNSUPPORTED, which fails the function's run even when it is caught."""
    scope = handles.current()
    if scope is not None:
        return scope
    message = f"{operation} outside a db step"
    attempt = current_attempt()
    if attempt is None:
        raise DoryError(Reason.UNSUPPORTED, message)
    attempt.fail_run(message)


def _attempt() -> Attempt:
    attempt = current_attempt()
    if attempt is None:
        raise DoryError(Reason.UNSUPPORTED, "a step call outside a Dory attempt")
    return attempt
