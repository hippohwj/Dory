"""AoD entry point: what an application uses (design §2.2, §2.3).

AoD depends on no framework. A framework integration such as
aod.dbos.DbosAoD subclasses it: it passes its AgentBridge, makes an AoD
transaction one of its workflows whose entry calls `run`, and overrides the
_outside_* hooks so that tasks called outside an AoD transaction behave as
the framework's own steps and transactions.
"""

from __future__ import annotations

import functools
import inspect
import uuid
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, Callable, Optional, TypeVar

from ._binding import DatabaseBinding
from ._bridge import AgentBridge, PlainBridge, call_with_retry
from ._codec import Canonicalizer, Codec, Projector, TaggedJsonCodec
from ._config import AodConfig
from ._errors import AodError, Reason
from ._ids import stable_id
from ._lifecycle import LifecycleController
from ._memo import InMemoryMemoStore, MemoStore
from ._requests import InMemoryRequestManager, LeaseKeeper, RequestManager
from ._scope import RoundScope, current_scope
from ._types import RequestStatus, RetryPolicy, TaskKind, WorkflowSpec

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine
    from sqlalchemy.orm import Session

    from ._psycopg_binding import ControlledCursor

F = TypeVar("F", bound=Callable[..., Any])

# Db handle of a db task called outside an AoD transaction (base hooks only).
_outside_handle: ContextVar[Any] = ContextVar("aod_outside_handle", default=None)


class AoD:
    """One AoD runtime bound to one business database.

    `run` executes an AoD transaction; `compute` and `transaction` declare
    its tasks. Inside an AoD transaction the tasks go to the round in
    progress; outside one they run directly (the _outside_* hooks).
    """

    def __init__(
        self,
        config: Optional[AodConfig] = None,
        /,
        *,
        engine: Optional[Engine] = None,
        conninfo: Optional[str] = None,
        bridge: Optional[AgentBridge] = None,
        codec: Optional[Codec] = None,
        projector: Optional[Projector] = None,
        requests: Optional[RequestManager] = None,
        memo: Optional[MemoStore] = None,
        **settings: Any,
    ) -> None:
        """Pass an AodConfig, or its fields as keywords.

        The business database is either an SQLAlchemy `engine` (db tasks use
        aod.sql_session()) or a psycopg `conninfo` (db tasks use
        aod.cursor()). There is one per AoD: V is one transaction on it, and
        transactions on any other database would commit outside V
        (Appendix A.4). `bridge` is the framework the AoD transactions run
        in, PlainBridge when omitted. `requests` and `memo` default to the
        in-memory fakes."""
        if config is None:
            config = AodConfig(**settings)
        elif settings:
            raise TypeError("pass either an AodConfig or keyword settings")
        self.config = config
        self._canon = Canonicalizer(
            codec or TaggedJsonCodec(),
            projector or Projector(),
            max_input_bytes=config.max_input_bytes,
            max_result_bytes=config.max_result_bytes,
        )
        self._requests = requests or InMemoryRequestManager(config, self._canon.digest)
        self._memo = memo or InMemoryMemoStore(self._requests)
        self._bridge = bridge or PlainBridge()
        self._binding = _new_binding(
            engine, conninfo, canon=self._canon, requests=self._requests, config=config
        )
        self._controller = LifecycleController(
            owner=self,
            config=config,
            binding=self._binding,
            memo=self._memo,
            requests=self._requests,
            canon=self._canon,
            bridge=self._bridge,
            lease_keeper=LeaseKeeper(self._requests),
        )

    @property
    def projector(self) -> Projector:
        """Register semantic projection rules here (§7.2)."""
        return self._canon.projector

    def run(
        self,
        request_id: str,
        body: Callable[..., Any],
        args: tuple[Any, ...] = (),
        kwargs: Optional[dict[str, Any]] = None,
        *,
        name: Optional[str] = None,
        business_errors: tuple[type[BaseException], ...] = (),
    ) -> Any:
        """Execute body(*args, **kwargs) as the AoD transaction request_id and
        return its committed result, or raise AodError.

        Running it again with the same request_id and input is safe: once the
        request has committed, its saved result is returned and nothing runs
        (§1.2). Framework integrations call this from their workflow entry.
        `business_errors` lists exception types that, unhandled, are
        committed as FAILED through V (§8.4).
        """
        if inspect.iscoroutinefunction(body):
            raise AodError(Reason.UNSUPPORTED, "async AoD transactions")
        if current_scope() is not None:
            raise AodError(Reason.UNSUPPORTED, "nested AoD transactions (§1.3)")
        spec = WorkflowSpec(name or body.__qualname__, body, tuple(business_errors))
        return self._controller.run(spec, request_id, args, dict(kwargs or {}))

    def compute(
        self,
        *,
        version: str,
        name: Optional[str] = None,
        retries_allowed: bool = False,
        interval_seconds: float = 1.0,
        max_attempts: int = 3,
        backoff_rate: float = 2.0,
        should_retry: Optional[Callable[[BaseException], bool]] = None,
    ) -> Callable[[F], F]:
        """Declare a compute task (usually one model call). The retry options
        mean what the DBOS step options of the same names mean.

        Inside an AoD transaction it is reused from the memo when its complete
        input is unchanged (§7), and each call is a step of the bridge.
        Outside one it is an ordinary call (a DBOS step under DbosAoD).

        Not named `step`: unlike a DBOS step it runs again whenever its input
        changes, and its result is dropped when the round does not commit,
        so it must compute from its arguments only, with no side effects.
        """
        retry = RetryPolicy(
            retries_allowed, interval_seconds, max_attempts, backoff_rate, should_retry
        )

        def decorator(fn: F) -> F:
            task_name = name or fn.__qualname__

            if inspect.iscoroutinefunction(fn):

                @functools.wraps(fn)
                async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                    scope = current_scope()
                    if scope is None:
                        return await fn(*args, **kwargs)
                    self._check_owner(scope)
                    return await scope.scheduler.call_task_async(
                        TaskKind.COMPUTE, task_name, version, (args, kwargs), fn,
                        retry=retry,
                    )

                return async_wrapper  # type: ignore[return-value]

            outside = self._outside_compute(task_name, fn, retry)

            @functools.wraps(fn)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                scope = current_scope()
                if scope is None:
                    return outside(*args, **kwargs)
                self._check_owner(scope)
                return scope.scheduler.call_task(
                    TaskKind.COMPUTE, task_name, version, (args, kwargs), fn,
                    retry=retry,
                )

            return wrapper  # type: ignore[return-value]

        return decorator

    def transaction(
        self,
        func: Optional[F] = None,
        *,
        name: Optional[str] = None,
        isolation_level: str = "SERIALIZABLE",
    ) -> Any:
        """Declare a db task: one transaction on the business database,
        written with aod.sql_session() or aod.cursor().

        Inside an AoD transaction it runs in V or a W segment at AoD's
        isolation level: SERIALIZABLE in V, REPEATABLE READ in W. Outside one
        it is a transaction of its own at `isolation_level` (a DBOS
        datasource transaction under DbosAoD).
        """

        def decorator(f: F) -> F:
            if inspect.iscoroutinefunction(f):
                raise AodError(Reason.UNSUPPORTED, "async db tasks")
            task_name = name or f.__qualname__
            outside = self._outside_transaction(f, name, isolation_level)

            @functools.wraps(f)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                scope = current_scope()
                if scope is None:
                    return outside(*args, **kwargs)
                self._check_owner(scope)
                return scope.scheduler.call_task(
                    TaskKind.DB, task_name, None, (args, kwargs), f
                )

            return wrapper  # type: ignore[return-value]

        return decorator(func) if func is not None else decorator

    def sql_session(self) -> Session:
        """With an SQLAlchemy engine. Inside a db task of an AoD transaction:
        the controlled session bound to V or the current W segment
        (Appendix A.3). Outside one: the session of the task's own transaction."""
        session: Session = self._db_handle("sql_session")
        return session

    def cursor(self) -> ControlledCursor:
        """With a psycopg conninfo. A cursor on V or the current W segment
        inside a db task of an AoD transaction, on the task's own transaction
        outside one. It refuses transaction control (Appendix A.3)."""
        return self._db_handle("cursor").cursor()  # type: ignore[no-any-return]

    def cancel(self, request_id: str) -> RequestStatus:
        """Cancel an uncommitted request (§8.2). The epoch bump is what stops a
        running executor from committing; a committed request is left as it
        is. Returns the request's status afterwards."""
        return self._requests.cancel(request_id)

    def migrate(self) -> None:
        """Create or upgrade the aod_meta tables (Appendix B)."""
        self._binding.migrate()

    @staticmethod
    def stable_id(label: str) -> uuid.UUID:
        return stable_id(label)

    @staticmethod
    def request_id() -> str:
        """The request id of the AoD transaction running in this context."""
        scope = current_scope()
        if scope is None:
            raise AodError(Reason.UNSUPPORTED, "request_id() outside an AoD transaction")
        return scope.state.handle.request_id

    # Tasks called outside an AoD transaction. Framework integrations override
    # these so that such calls behave as the framework's own steps and transactions.

    def _outside_compute(
        self, name: str, fn: Callable[..., Any], retry: RetryPolicy
    ) -> Callable[..., Any]:
        @functools.wraps(fn)
        def call(*args: Any, **kwargs: Any) -> Any:
            return call_with_retry(lambda: fn(*args, **kwargs), retry)

        return call

    def _outside_transaction(
        self, f: Callable[..., Any], name: Optional[str], isolation_level: str
    ) -> Callable[..., Any]:
        @functools.wraps(f)
        def run(*args: Any, **kwargs: Any) -> Any:
            def runner(db_handle: Any) -> Any:
                token = _outside_handle.set(db_handle)
                try:
                    return f(*args, **kwargs)
                finally:
                    _outside_handle.reset(token)

            return self._binding.run_outside(isolation_level, runner)

        return run

    def _outside_db_handle(self) -> Any:
        """The db handle of the running db task outside an AoD transaction,
        or None outside db tasks."""
        return _outside_handle.get()

    def _db_handle(self, accessor: str) -> Any:
        """What aod.sql_session() and aod.cursor() are built on: the handle
        of the running db task, inside or outside an AoD transaction."""
        if self._binding.accessor != accessor:
            raise AodError(
                Reason.UNSUPPORTED,
                f"{accessor}() does not fit this database; db tasks use "
                f"aod.{self._binding.accessor}()",
            )
        scope = current_scope()
        handle = scope.state.db_handle if scope is not None else self._outside_db_handle()
        if handle is None:
            raise AodError(Reason.UNSUPPORTED, f"{accessor}() outside a db task")
        return handle

    def _check_owner(self, scope: RoundScope) -> None:
        if scope.owner is not self:
            raise AodError(Reason.UNSUPPORTED, "task of another AoD instance")


def _new_binding(
    engine: Optional[Engine], conninfo: Optional[str], **deps: Any
) -> DatabaseBinding:
    """Import only the driver in use: SQLAlchemy or psycopg."""
    if (engine is None) == (conninfo is None):
        raise TypeError("pass exactly one of engine= (SQLAlchemy) or conninfo= (psycopg)")
    if engine is not None:
        from ._sqlalchemy_binding import SqlAlchemyBinding

        return SqlAlchemyBinding(engine, **deps)
    from ._psycopg_binding import PsycopgBinding

    assert conninfo is not None
    return PsycopgBinding(conninfo, **deps)
