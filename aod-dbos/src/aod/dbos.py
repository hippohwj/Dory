"""AoD on DBOS, and the only module that imports dbos (the `dbos` extra).
Public DBOS APIs only, the same way DBOS's own integrations (Pydantic AI,
OpenAI Agents SDK) attach to it.

    aod = DbosAoD(datasource=SQLAlchemyDatasource.create(DSN),
                  dbos_client=DBOSClient(system_database_url=SYS_DB),
                  tenant_id="shop")

    @aod.transaction()                   # db task, written with aod.sql_session()
    @aod.compute(version="review-v1")    # compute task (model call)
    @aod.workflow()                      # AoD transaction = one DBOS workflow

Every task call AoD handles is recorded as a DBOS step named
"AoD r<round> <PHASE> <action> <task key>", so DBOS shows which phase each
call ran in. These records are a log of what was executed, not of what was
committed, and AoD never relies on DBOS replaying them: after a crash,
fast_forward walks past them before the new execution starts.
"""

from __future__ import annotations

import functools
import inspect
from typing import Any, Callable, Optional, TypeVar

from dbos import DBOS, DBOSClient, SQLAlchemyDatasource, StepOptions

from ._api import AoD
from ._config import AodConfig
from ._errors import AodError, Reason
from ._types import RequestStatus, RetryPolicy

F = TypeVar("F", bound=Callable[..., Any])
R = TypeVar("R")

STEP_PREFIX = "AoD "


class DbosAoD(AoD):
    """AoD whose transactions are DBOS workflows. DBOS assigns the request id
    (the workflow id), reruns unfinished requests after a crash, and shows
    every task call as a step. Tasks called outside an AoD workflow are
    ordinary DBOS steps and DBOS datasource transactions."""

    def __init__(
        self,
        config: Optional[AodConfig] = None,
        /,
        *,
        datasource: SQLAlchemyDatasource,
        dbos_client: DBOSClient,
        **kwargs: Any,
    ) -> None:
        """`datasource` is the DBOS datasource of the business database.
        `dbos_client` reads the DBOS steps recorded for a workflow: needed
        after recovery and before every commit. Other keywords as for AoD."""
        self._datasource = datasource
        super().__init__(
            config, engine=datasource.engine, bridge=DbosBridge(dbos_client), **kwargs
        )

    def workflow(
        self,
        *,
        name: Optional[str] = None,
        business_errors: tuple[type[BaseException], ...] = (),
    ) -> Callable[[F], F]:
        """Declare an AoD transaction. Replaces @DBOS.workflow(aod=True).

        The returned function is a DBOS workflow: call it under SetWorkflowID
        to fix the request identity, or start or enqueue it like any DBOS
        workflow. It returns the committed result or raises AodError.
        `business_errors` lists exception types that, unhandled, are
        committed as FAILED through V (§8.4).
        """

        def decorator(body: F) -> F:
            if inspect.iscoroutinefunction(body):
                raise AodError(Reason.UNSUPPORTED, "async AoD workflows")
            workflow_name = name or body.__qualname__

            @functools.wraps(body)
            def entry(*args: Any, **kwargs: Any) -> Any:
                request_id = DBOS.workflow_id
                if request_id is None or DBOS.step_id is not None:
                    raise AodError(Reason.UNSUPPORTED, "an AoD workflow runs as a DBOS workflow")
                return self.run(
                    request_id, body, args, kwargs,
                    name=workflow_name, business_errors=business_errors,
                )

            return DBOS.workflow(name=workflow_name)(entry)  # type: ignore[return-value]

        return decorator

    def cancel(self, request_id: str) -> RequestStatus:
        """As AoD.cancel, then cancel the DBOS workflow too. Use this rather
        than DBOS.cancel_workflow alone: only the epoch bump stops a running
        executor from committing."""
        status = super().cancel(request_id)
        if status is RequestStatus.CANCELLED:
            DBOS.cancel_workflow(request_id)
        return status

    def _outside_compute(
        self, name: str, fn: Callable[..., Any], retry: RetryPolicy
    ) -> Callable[..., Any]:
        """An ordinary DBOS step inside a DBOS workflow, a plain call elsewhere
        (DBOS.run_step decides)."""
        options: StepOptions = {**_step_options(retry), "name": name}

        @functools.wraps(fn)
        def call(*args: Any, **kwargs: Any) -> Any:
            return DBOS.run_step(options, fn, *args, **kwargs)

        return call

    def _outside_transaction(
        self, f: Callable[..., Any], name: Optional[str], isolation_level: str
    ) -> Callable[..., Any]:
        return self._datasource.transaction(name=name, isolation_level=isolation_level)(f)

    def _outside_db_handle(self) -> Any:
        return self._datasource.sql_session()


class _NotReplayed(Exception):
    """fast_forward expected DBOS to replay a recorded step, but it ran."""


class DbosBridge:
    """AgentBridge on DBOS: every step is the DBOS step "AoD <name>"."""

    def __init__(self, client: DBOSClient) -> None:
        self._client = client

    def executor_id(self) -> str:
        return DBOS.executor_id

    def start_request(self, request_id: str) -> None:
        # After a crash DBOS reruns the workflow: skip the AoD steps the
        # previous execution recorded so that none of them is replayed.
        self.fast_forward(request_id)

    def step(
        self, name: str, fn: Callable[[], R], retry: Optional[RetryPolicy] = None
    ) -> R:
        """Run fn as the DBOS step "AoD <name>" (DBOS.run_step). DBOS records
        its output or error, and applies the retry policy if any."""
        return DBOS.run_step({**_step_options(retry), "name": STEP_PREFIX + name}, fn)

    def record(self, name: str) -> None:
        self.step(name, lambda: None)

    def check_before_commit(self, request_id: str) -> None:
        self.assert_only_aod_steps(request_id)

    def fast_forward(self, workflow_id: str) -> int:
        """After DBOS recovery, walk the steps the previous execution recorded,
        by name and in order. DBOS replays them without running anything, so
        the new execution's steps start at fresh positions. Without this DBOS
        would answer them from the old records by position, or raise
        DBOSUnexpectedStepError when a name differs. Returns the count."""
        recorded = self._client.list_workflow_steps(workflow_id, load_output=False)
        for s in recorded:
            try:
                DBOS.run_step({"name": s["function_name"]}, _not_replayed)
            except _NotReplayed as exc:
                raise AodError(
                    Reason.UNSUPPORTED,
                    f"step {s['function_id']} was not replayed by DBOS",
                    request_id=workflow_id,
                ) from exc
            except Exception:
                pass  # a recorded error is raised again on replay
        return len(recorded)

    def assert_only_aod_steps(self, workflow_id: str) -> None:
        """Before commit: any DBOS operation that is not an AoD step (a plain
        @DBOS.step, a child workflow, send, recv, sleep, set_event) violates
        Appendix A.4. Detected after the fact; its effect cannot be undone.
        Uses DBOSClient because DBOS.list_workflow_steps called inside a
        workflow is itself recorded as a step."""
        steps = self._client.list_workflow_steps(workflow_id, load_output=False)
        foreign = [
            s["function_name"]
            for s in steps
            if not s["function_name"].startswith(STEP_PREFIX)
        ]
        if foreign:
            raise AodError(
                Reason.UNSUPPORTED,
                f"DBOS recorded non-AoD operations: {', '.join(foreign[:3])}",
                request_id=workflow_id,
            )


def _step_options(retry: Optional[RetryPolicy]) -> StepOptions:
    if retry is None:
        return {}
    options: StepOptions = {
        "retries_allowed": retry.retries_allowed,
        "interval_seconds": retry.interval_seconds,
        "max_attempts": retry.max_attempts,
        "backoff_rate": retry.backoff_rate,
    }
    if retry.should_retry is not None:
        options["should_retry"] = retry.should_retry
    return options


def _not_replayed() -> None:
    raise _NotReplayed()
