"""AoD Runtime interface (design §2.4, §6): the only way a host framework
uses AoD. Every argument is a plain Python value or an AoD type; nothing
of the host's own (its context, status types, decorators) crosses it.

    AodRuntime.run         run one execution of an AoD workflow
    AodRuntime.cancel      cancel a workflow
    in_attempt             whether an attempt is running in this context
    run_db_step            a db step the running workflow function called
    run_compute_step       a compute step the running workflow function called
    refuse                 any other host operation the function started

The host calls AodRuntime.run in place of the workflow function. While the
function runs, the host sends each step call it makes to run_db_step or
run_compute_step. For DBOS all of this is in dbos/_aod_adapter.py.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

import sqlalchemy as sa

from ._attempt import Attempt, current_attempt
from ._binding import DatabaseBinding
from ._codec import Canonicalizer, Projector, TaggedJsonCodec
from ._config import AodConfig, AodSettings
from ._errors import AodError, Reason
from ._lifecycle import LifecycleController
from ._status import InMemoryWorkflowStatusStore, PostgresWorkflowStatusStore, WorkflowStatusStore
from ._memo_store import InMemoryMemoStore, MemoStore, PostgresMemoStore
from ._types import (
    AodStepOptions,
    AodWorkflowOptions,
    DbStepInvoker,
    RetryPolicy,
    WorkflowSpec,
    WorkflowStatus,
)

# Semantic projection rules (§7.2), registered with aod.register_projection
# before or after the runtime is created.
projector = Projector()


class AodRuntime:
    def __init__(self, settings: AodSettings) -> None:
        config = AodConfig.from_settings(settings)
        self.config = config
        self._canon = Canonicalizer(
            TaggedJsonCodec(),
            projector,
            max_input_bytes=config.max_input_bytes,
            max_result_bytes=config.max_result_bytes,
        )
        engine = sa.create_engine(config.database_url)
        codec = self._canon.codec.name
        self._status: WorkflowStatusStore
        self._memo_store: MemoStore
        if engine.dialect.name == "postgresql":
            # The aod_meta tables on the business database (Appendix B).
            pg = PostgresWorkflowStatusStore(engine, config, self._canon.digest, codec)
            self._status, self._memo_store = pg, PostgresMemoStore(pg, codec)
        else:
            # FAKE: for trying the examples on SQLite; nothing survives the process.
            self._status = InMemoryWorkflowStatusStore(config, self._canon.digest)
            self._memo_store = InMemoryMemoStore(self._status)
        self._binding = DatabaseBinding(
            config, engine=engine, canon=self._canon, status=self._status
        )
        self._controller = LifecycleController(
            config=config,
            binding=self._binding,
            memo_store=self._memo_store,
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
        options: Optional[AodWorkflowOptions] = None,
    ) -> Any:
        """Run one execution of the AoD workflow workflow_id and return its
        committed output, or raise AodError. The host calls it in place of
        the workflow function, every time it runs the workflow.

        workflow_id   the workflow's identity, the same in every execution;
                      the workflow commits at most once
        execution_id  this execution's identity, new for every execution;
                      the newest one owns the workflow (§8.2)
        name          the workflow's name, recorded with its ID
        function      the workflow function
        args, kwargs  its arguments; their canonical encoding is bound to
                      workflow_id (another input under the same ID: INPUT_MISMATCH)
        options       AodWorkflowOptions: business_errors (§8.4)"""
        if current_attempt() is not None:
            raise AodError(Reason.UNSUPPORTED, "nested AoD workflows (§1.3)")
        options = options or {}
        spec = WorkflowSpec(name, function, tuple(options.get("business_errors", ())))
        return self._controller.run(spec, workflow_id, execution_id, args, dict(kwargs))

    def cancel(self, workflow_id: str) -> WorkflowStatus:
        """Mark the workflow CANCELLED in aod_meta.workflow_status, so that no
        execution of it can commit any more (§8.2). A finished workflow stays
        as it is."""
        return self._status.cancel(workflow_id)

    def migrate(self) -> None:
        """Create the aod_meta tables if they do not exist (Appendix B)."""
        self._binding.migrate()

    def destroy(self) -> None:
        self._binding.dispose()


# --- calls made while the workflow function runs ------------------------------
# They go to the attempt that is running it in this context.


def in_attempt() -> bool:
    """Whether an AoD attempt is running in this context. The host checks it
    before it runs a step call itself."""
    return current_attempt() is not None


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
                  SQL going through session, a session AoD controls
    args, kwargs  the call's arguments
    database_url  the database the step function expects; it must be the
                  business database"""
    return _attempt().run_db_step(name, invoke, args, kwargs, database_url)


def run_compute_step(
    name: str,
    options: Optional[AodStepOptions],
    fn: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    retry: RetryPolicy,
) -> Any:
    """A compute step the workflow function called; returns its result.

    name          the step function's name, part of its step key (§3.3)
    options       AodStepOptions: version, the step's contract version (§7.1)
    fn            the step function, called as fn(*args, **kwargs)
    retry         how to retry it when it raises (§7.3)"""
    return _attempt().run_compute_step(name, options, fn, args, kwargs, retry)


def refuse(operation: str) -> None:
    """The workflow function started a host operation other than a step call
    (a child workflow, a message, a sleep, ...). Raises AodError UNSUPPORTED."""
    _attempt().refuse(operation)


def _attempt() -> Attempt:
    attempt = current_attempt()
    if attempt is None:
        raise AodError(Reason.UNSUPPORTED, "a step call outside an AoD attempt")
    return attempt
