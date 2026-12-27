"""At most once for a workflow ID, and cancelling: an optional wrapper around
Dory.run, for an adapter whose framework names its workflows or makes them
durable (Section 3.5).

    once = Once(dory)
    once.run(workflow_id, input, call)

Dory itself keeps nothing in the database. This module keeps one row for each
workflow that has completed, dory_meta.completion, which is written in V, so
it commits together with what the workflow wrote:

    before the run     a row for the workflow ID? Then the workflow is done:
                       return the recorded output, and run nothing
    after call         in V only (Dory.run's finish), one more Data call
                       inserts the row with the workflow's output
    two executions     both insert the same key. One commits; the other's
                       insert fails, its V is rolled back, and it returns the
                       output the first one recorded
    cancel             inserts a row that says CANCELLED, so no execution can
                       insert its own any more

This is the paper's transactional step (Section 3.5): V, whose completion is
recorded in the same database transaction. A failure is not recorded: the
same workflow ID may run again.
"""

from __future__ import annotations

import inspect
import threading
import uuid
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any, Optional

import sqlalchemy as sa
from sqlalchemy.engine import Connection

from ._errors import DoryError, Reason
from ._function import executing_call, refuse
from ._runtime import Dory, current
from ._sessions import sql_session
from ._types import Call, CallKind, Execute, Step

SUCCESS, CANCELLED = "SUCCESS", "CANCELLED"

# (tenant ID, workflow ID) of the workflow that Once runs in this context.
_workflow: ContextVar[Optional[tuple[str, str]]] = ContextVar("dory_workflow", default=None)
_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "dory:stable_id")


def current_workflow_id() -> Optional[str]:
    """The ID of the workflow that Once runs in this context."""
    workflow = _workflow.get()
    return None if workflow is None else workflow[1]


def stable_id(label: str) -> uuid.UUID:
    """In a Data call: a UUID made from the tenant, the workflow ID, the call
    and label. The same in every run of the workflow function, unlike
    uuid4()."""
    workflow, call = _workflow.get(), executing_call()
    if workflow is None or call is None or call.kind is not CallKind.DATA:
        raise DoryError(Reason.UNSUPPORTED, "stable_id() outside a Data call of a Dory workflow")
    return uuid.uuid5(_NAMESPACE, "\x1f".join((*workflow, str(call), label)))


class Once:
    def __init__(self, dory: Dory, tenant_id: str = "default") -> None:
        self.dory = dory
        self.tenant_id = tenant_id
        self._db = dory._db  # the table's SQL is the binding's
        self._ready = False  # the table exists
        self._lock = threading.Lock()

    def run(
        self,
        workflow_id: str,
        input: Any,
        call: Callable[[Any], Any],
        *,
        finish: Optional[Callable[[Any], Any]] = None,
        step: Optional[Step] = None,
        name: Optional[str] = None,
    ) -> Any:
        """Dory.run, at most once for workflow_id. An async call has to be a
        coroutine function here: for a workflow that has completed it is not
        invoked, and nothing else would say that this is to be awaited.
        Returns the output as it is recorded: a copy with what the canonical
        encoding keeps. name (the callback's without it) and a digest of the
        input are recorded too: another name or input under the same ID is
        refused with INPUT_MISMATCH. finish and step are Dory.run's."""
        this = _Execution(self, workflow_id, input, call, finish, step, name)
        if inspect.iscoroutinefunction(call):
            return self._run_async(this, input, call)
        done = this.recorded()
        if done is not None:
            return done[0]
        token = _workflow.set((self.tenant_id, workflow_id))
        try:
            output = self.dory.run(input, call, finish=this.finish, step=this.step, name=workflow_id)
            if inspect.iscoroutine(output):
                output.close()
                raise TypeError("Once.run: an async workflow function is given as an async def")
            return output
        except Exception as exc:
            return this.after(exc)
        finally:
            _workflow.reset(token)

    async def _run_async(self, this: _Execution, input: Any, call: Callable[[Any], Any]) -> Any:
        done = this.recorded()
        if done is not None:
            return done[0]
        token = _workflow.set((self.tenant_id, this.workflow_id))
        try:
            return await self.dory.run(
                input, call, finish=this.finish, step=this.step, name=this.workflow_id
            )
        except Exception as exc:
            return this.after(exc)
        finally:
            _workflow.reset(token)

    def cancel(self, workflow_id: str) -> str:
        """Cancel the workflow, also one that has not begun. Returns CANCELLED,
        or SUCCESS when it had committed before: that stays."""
        try:
            with self._connect() as conn:
                conn.execute(self._db.insert_completion, self.row(workflow_id, CANCELLED))
                conn.commit()
        except sa.exc.IntegrityError:
            pass  # it has a row
        found = self.find(workflow_id)
        return CANCELLED if found is None else str(found.status)

    def find(self, workflow_id: str) -> Any:
        """The workflow's row (name, input_digest, status, output), or None.
        On SQL Server this waits for a V that has inserted it and not ended."""
        with self._connect() as conn:
            row = conn.execute(
                self._db.find_completion, {"tenant": self.tenant_id, "workflow": workflow_id}
            ).one_or_none()
            conn.rollback()
        return row

    def row(
        self, workflow_id: str, status: str, name: str = "", digest: str = "", output: bytes = b""
    ) -> dict[str, Any]:
        """The row's values, for the binding's insert_completion."""
        return {
            "tenant": self.tenant_id,
            "workflow": workflow_id,
            "name": name,
            "digest": digest,
            "status": status,
            "codec": self.dory.canon.codec.name,
            "output": output,
        }

    def insert(self, row: dict[str, Any]) -> None:
        """In a Data call."""
        sql_session().execute(self._db.insert_completion, row)

    def digest(self, input: Any) -> str:
        """A hex digest of a workflow's input. An adapter can make workflow
        IDs from it."""
        canon = self.dory.canon
        return canon.digest(canon.input_bytes(input)).hex()

    def migrate(self) -> None:
        """Create the table if it does not exist. The first use does it too."""
        with self._lock:
            if not self._ready:
                self._db.create_completion_table()
                self._ready = True

    def _connect(self) -> Connection:
        if not self._ready:
            self.migrate()
        return self._db.connect()


class _Execution:
    """One execution of a workflow: the finish and the step Dory.run gets,
    with what Once adds to them, and the workflow's recorded output."""

    def __init__(
        self,
        once: Once,
        workflow_id: str,
        input: Any,
        call: Callable[[Any], Any],
        finish: Optional[Callable[[Any], Any]],
        step: Optional[Step],
        name: Optional[str],
    ) -> None:
        if current() is not None:
            refuse("a Dory workflow")
        self._once = once
        self.workflow_id = workflow_id
        self._name = name or getattr(call, "__name__", type(call).__name__)
        self._digest = once.digest(input)
        self._finish = finish
        self._step = step
        once._db.check_key(once.tenant_id, workflow_id)

    def finish(self, output: Any) -> Any:
        """Record the completion in V, with the output as the caller's finish
        makes it: the insert fails when another execution has completed the
        workflow, or it was cancelled, and so V is rolled back."""
        if self._finish is not None:
            output = self._finish(output)
        canon = self._once.dory.canon
        payload = canon.result_bytes(output)
        row = self._once.row(self.workflow_id, SUCCESS, self._name, self._digest, payload)
        self._once.dory.data_call((), lambda: self._once.insert(row), name="dory.complete")
        return canon.decode(payload)

    def step(self, call: Call, execute: Execute) -> Any:
        """The framework's step, if there is one. An LLM is not called any more
        for a workflow that was cancelled, or completed by another execution."""
        if call.kind is CallKind.REASON and self._once.find(self.workflow_id) is not None:
            raise DoryError(Reason.CANCELLED, "the workflow was cancelled or has completed")
        return execute() if self._step is None else self._step(call, execute)

    def recorded(self) -> Optional[tuple[Any]]:
        """The output, when the workflow has completed; None when it has not.
        Raises CANCELLED, INPUT_MISMATCH, and UNKNOWN_OUTCOME when the database
        does not answer."""
        workflow_id = self.workflow_id
        try:
            row = self._once.find(workflow_id)
        except sa.exc.DBAPIError as exc:
            message = f"the workflow's record could not be read: {exc.orig}"
            raise DoryError(Reason.UNKNOWN_OUTCOME, message, workflow_id=workflow_id) from exc
        if row is None:
            return None
        if row.status == CANCELLED:
            raise DoryError(Reason.CANCELLED, workflow_id=workflow_id)
        if (row.name, row.input_digest) != (self._name, self._digest):
            raise DoryError(Reason.INPUT_MISMATCH, workflow_id=workflow_id)
        return (self._once.dory.canon.decode(bytes(row.output)),)

    def after(self, exc: Exception) -> Any:
        """Dory.run failed. The workflow may have completed all the same, by
        another execution, or by this one whose connection was lost at
        COMMIT: then its output is returned. Otherwise the failure stands."""
        if isinstance(exc, DoryError):
            exc.workflow_id = self.workflow_id
        try:
            done = self.recorded()
        except DoryError as other:
            if other.reason is Reason.UNKNOWN_OUTCOME:
                raise exc
            raise other from exc
        if done is None:
            raise exc
        return done[0]


def migrate(database_url: str, engine_kwargs: Optional[dict[str, Any]] = None) -> None:
    """Create the table on this business database, at deployment, where the
    application's own role may not."""
    dory = Dory(database_url, engine_kwargs=engine_kwargs or {})
    try:
        Once(dory).migrate()
    finally:
        dory.close()
