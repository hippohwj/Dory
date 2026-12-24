"""At most once for a workflow ID, and cancelling: an optional wrapper around
Dory.run, for an adapter whose framework names its workflows.

    once = Once(dory)
    once.run(workflow_id, f, args, kwargs)

Dory itself keeps nothing in the database. This module keeps one row for each
workflow that has completed, dory_meta.completion, which is written in V, so
it commits together with what the workflow wrote:

    before the run     a row for the workflow ID? Then the workflow is done:
                       return the recorded output, and run nothing
    at the end of f    in V only, one more Data call inserts the row with
                       f's output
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
from sqlalchemy.engine import Connection, Engine

from . import _mssql as mssql
from ._binding import business_engine
from ._errors import DoryError, Reason
from ._function import executing_call
from ._runtime import Dory, current, data_call, refuse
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
        self._dialect = dory.engine.dialect.name
        self._ready = False  # the table exists
        self._lock = threading.Lock()

    def run(
        self,
        workflow_id: str,
        f: Callable[..., Any],
        args: tuple[Any, ...] = (),
        kwargs: Optional[dict[str, Any]] = None,
        *,
        step: Optional[Step] = None,
        name: Optional[str] = None,
    ) -> Any:
        """Dory.run, at most once for workflow_id. Returns the output as it
        is recorded: a copy with what the canonical encoding keeps. name (f's
        without it) and a digest of the input are recorded too: another name
        or input under the same ID is refused with INPUT_MISMATCH."""
        this = _Execution(self, workflow_id, f, args, kwargs or {}, step, name)
        done = this.recorded()
        if done is not None:
            return done[0]
        token = _workflow.set((self.tenant_id, workflow_id))
        try:
            return self.dory.run(this.function, args, kwargs, step=this.step, name=workflow_id)
        except Exception as exc:
            return this.after(exc)
        finally:
            _workflow.reset(token)

    async def run_async(
        self,
        workflow_id: str,
        f: Callable[..., Any],
        args: tuple[Any, ...] = (),
        kwargs: Optional[dict[str, Any]] = None,
        *,
        step: Optional[Step] = None,
        name: Optional[str] = None,
    ) -> Any:
        """Dory.run_async, at most once for workflow_id."""
        this = _Execution(self, workflow_id, f, args, kwargs or {}, step, name)
        done = this.recorded()
        if done is not None:
            return done[0]
        token = _workflow.set((self.tenant_id, workflow_id))
        try:
            return await self.dory.run_async(
                this.function, args, kwargs, step=this.step, name=workflow_id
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
                conn.execute(sa.text(_INSERT[self._dialect]), self.row(workflow_id, CANCELLED))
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
                sa.text(_FIND[self._dialect]), {"tenant": self.tenant_id, "workflow": workflow_id}
            ).one_or_none()
            conn.rollback()
        return row

    def row(
        self, workflow_id: str, status: str, name: str = "", digest: str = "", output: bytes = b""
    ) -> dict[str, Any]:
        """What _INSERT writes."""
        return {
            "tenant": self.tenant_id,
            "workflow": workflow_id,
            "name": name,
            "digest": digest,
            "status": status,
            "codec": self.dory.canon.codec.name,
            "output": output,
        }

    def insert(self, session: Any, row: dict[str, Any]) -> None:
        session.execute(sa.text(_INSERT[self._dialect]), row)

    def digest(self, args: tuple[Any, ...], kwargs: dict[str, Any]) -> str:
        """A hex digest of a workflow's input. An adapter can make workflow
        IDs from it."""
        canon = self.dory.canon
        return canon.digest(canon.input_bytes({"args": list(args), "kwargs": kwargs})).hex()

    def migrate(self) -> None:
        """Create the table if it does not exist. The first use does it too."""
        with self._lock:
            if not self._ready:
                _create_table(self.dory.engine)
                self._ready = True

    def _connect(self) -> Connection:
        if not self._ready:
            self.migrate()
        conn = self.dory.engine.connect()
        if self._dialect != "sqlite":
            conn.execution_options(isolation_level="READ COMMITTED")
        if self._dialect == mssql.NAME:  # both stay on the session: set them each time
            mssql.set_statement_timeout(conn, None)
            wait = int(self.dory.config.resolve_timeout_seconds * 1000)
            conn.exec_driver_sql(f"SET LOCK_TIMEOUT {mssql.lock_wait(wait)}")
        return conn


class _Execution:
    """One execution of a workflow: the function and the step Dory.run gets,
    with what Once adds to them, and the workflow's recorded output."""

    def __init__(
        self,
        once: Once,
        workflow_id: str,
        f: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        step: Optional[Step],
        name: Optional[str],
    ) -> None:
        if current() is not None:
            refuse("a Dory workflow")
        self._once = once
        self._workflow_id = workflow_id
        self._name = name or getattr(f, "__name__", type(f).__name__)
        self._digest = once.digest(args, kwargs)
        self._step = step
        if once.dory.engine.dialect.name == mssql.NAME:
            for what, value, limit in (
                ("workflow ID", workflow_id, _MAX_WORKFLOW_ID),
                ("tenant ID", once.tenant_id, _MAX_TENANT_ID),
            ):
                if len(value) > limit:
                    message = f"a {what} of {len(value)} characters; on SQL Server at most {limit}"
                    raise DoryError(Reason.UNSUPPORTED, message, workflow_id=workflow_id)
        if inspect.iscoroutinefunction(f):

            async def function(*args: Any, **kwargs: Any) -> Any:
                return self._complete(await f(*args, **kwargs))

        else:

            def function(*args: Any, **kwargs: Any) -> Any:
                return self._complete(f(*args, **kwargs))

        self.function: Callable[..., Any] = function

    def _complete(self, output: Any) -> Any:
        """The end of the function. In V, record the completion there: the
        insert fails when another execution has completed the workflow, or it
        was cancelled, and so V is rolled back."""
        canon = self._once.dory.canon
        payload = canon.result_bytes(output)
        now = current()
        if now is not None and now.in_v:
            row = self._once.row(self._workflow_id, SUCCESS, self._name, self._digest, payload)
            data_call("dory.complete", lambda session, _: self._once.insert(session, row))
        return canon.decode(payload)

    def step(self, call: Call, execute: Execute) -> Any:
        """The framework's step, if there is one. An LLM is not called any more
        for a workflow that was cancelled, or completed by another execution."""
        if call.kind is CallKind.REASON and self._once.find(self._workflow_id) is not None:
            raise DoryError(Reason.CANCELLED, "the workflow was cancelled or has completed")
        return execute() if self._step is None else self._step(call, execute)

    def recorded(self) -> Optional[tuple[Any]]:
        """The output, when the workflow has completed; None when it has not.
        Raises CANCELLED, INPUT_MISMATCH, and UNKNOWN_OUTCOME when the database
        does not answer."""
        workflow_id = self._workflow_id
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
            exc.workflow_id = self._workflow_id
        try:
            done = self.recorded()
        except DoryError as other:
            if other.reason is Reason.UNKNOWN_OUTCOME:
                raise exc
            raise other from exc
        if done is None:
            raise exc
        return done[0]


# --- the table ------------------------------------------------------------------

_MAX_TENANT_ID, _MAX_WORKFLOW_ID = 128, 255  # SQL Server: an index's keys are bounded
_COLUMNS = "(tenant_id, workflow_id, name, input_digest, status, codec, output, completed_at)"
_TABLE = "dory_meta.completion"
_SQLITE_TABLE = "dory_meta_completion"

_INSERT = {
    dialect: f"INSERT INTO {table} {_COLUMNS} VALUES"
    f" (:tenant, :workflow, :name, :digest, :status, :codec, :output, {now})"
    for dialect, table, now in (
        ("postgresql", _TABLE, "now()"),
        (mssql.NAME, _TABLE, "SYSDATETIMEOFFSET()"),
        ("sqlite", _SQLITE_TABLE, "CURRENT_TIMESTAMP"),
    )
}
_FIND = {
    dialect: f"SELECT name, input_digest, status, output FROM {table}"
    " WHERE tenant_id = :tenant AND workflow_id = :workflow"
    for dialect, table in (
        ("postgresql", _TABLE),
        (mssql.NAME, f"{_TABLE} WITH (READCOMMITTEDLOCK)"),
        ("sqlite", _SQLITE_TABLE),
    )
}

_CREATE = f"""
CREATE SCHEMA IF NOT EXISTS dory_meta;
CREATE TABLE IF NOT EXISTS {_TABLE} (
  tenant_id text NOT NULL,
  workflow_id text NOT NULL,
  name text NOT NULL,
  input_digest text NOT NULL,
  status text NOT NULL CHECK (status IN ('SUCCESS', 'CANCELLED')),
  codec text NOT NULL,
  output bytea NOT NULL,
  completed_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, workflow_id)
)
"""
_SQLITE_CREATE = f"""
CREATE TABLE IF NOT EXISTS {_SQLITE_TABLE} (
  tenant_id text NOT NULL, workflow_id text NOT NULL, name text NOT NULL,
  input_digest text NOT NULL, status text NOT NULL, codec text NOT NULL,
  output blob NOT NULL, completed_at text NOT NULL,
  PRIMARY KEY (tenant_id, workflow_id)
)
"""
_EXACT = "COLLATE Latin1_General_100_BIN2"
_MSSQL_CREATE = (
    # Only one process creates it.
    """
DECLARE @taken int;
EXEC @taken = sp_getapplock @Resource = N'dory_meta', @LockMode = N'Exclusive',
    @LockOwner = N'Transaction', @LockTimeout = 60000;
IF @taken < 0 THROW 50000, N'dory_meta: another migration holds the lock', 1;
""",
    "IF SCHEMA_ID(N'dory_meta') IS NULL EXEC(N'CREATE SCHEMA dory_meta')",
    f"""
IF OBJECT_ID(N'{_TABLE}', N'U') IS NULL
CREATE TABLE {_TABLE} (
  tenant_id NVARCHAR({_MAX_TENANT_ID}) {_EXACT} NOT NULL,
  workflow_id NVARCHAR({_MAX_WORKFLOW_ID}) {_EXACT} NOT NULL,
  name NVARCHAR(MAX) NOT NULL,
  input_digest NVARCHAR(64) NOT NULL,
  status NVARCHAR(16) NOT NULL CHECK (status IN (N'SUCCESS', N'CANCELLED')),
  codec NVARCHAR(64) NOT NULL,
  output VARBINARY(MAX) NOT NULL,
  completed_at DATETIMEOFFSET NOT NULL,
  PRIMARY KEY (tenant_id, workflow_id)
)
""",
)


def migrate(database_url: str, engine_kwargs: Optional[dict[str, Any]] = None) -> None:
    """Create the table on this business database, at deployment, where the
    application's own role may not."""
    engine = business_engine(database_url, engine_kwargs or {})
    try:
        _create_table(engine)
    finally:
        engine.dispose()


def _create_table(engine: Engine) -> None:
    dialect = engine.dialect.name
    with engine.begin() as conn:
        if dialect == "sqlite":
            conn.exec_driver_sql(_SQLITE_CREATE)
        elif dialect == mssql.NAME:
            for statement in _MSSQL_CREATE:
                conn.exec_driver_sql(statement)
        elif conn.exec_driver_sql(f"SELECT to_regclass('{_TABLE}')").scalar() is None:
            conn.exec_driver_sql("SELECT pg_advisory_xact_lock(hashtext('dory_meta'))")
            conn.exec_driver_sql(_CREATE)
