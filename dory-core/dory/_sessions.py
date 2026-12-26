"""The sessions of a Data call.

A Data call's callback is the application's own function: it opens SQLAlchemy
sessions on its own engine, Session(engine) or a sessionmaker's, and commits
them. The core runs it with those sessions bound to the transaction the
protocol chose, V or a private one (run_bound): while the callback runs, a
session it opens gets that transaction's connection in place of a connection
of its engine. Session.get_bind, which SQLAlchemy has for choosing a session's
connection, is wrapped for that (install).

SQLAlchemy joins such a connection with a savepoint, so the application's
transaction is a savepoint in the call: begin sets it, commit releases it and
rollback returns to it, and a function that catches a business error and
returns it as its result works as it does on a transaction of its own. Only
Dory commits.

Three things keep the transaction Dory's while the callback runs, all through
SQLAlchemy's events: a conflict or timing error of the database goes past the
application's handlers to Dory (_Conflict), which tries the call or the
validation again, so a retry loop of the application has nothing to do there;
a commit or rollback of the whole transaction is refused; and so is a
connection the callback opens itself, whose SQL would be outside the
transaction and done again each time Dory runs the callback. The isolation
level is Dory's: one the function asks for on its session's connection is
left out.

The engine must be on Dory's database. A database without savepoints (SQL
Server's memory-optimized tables) leaves a commit of the application nothing
to do and cannot take its rollback: that is refused, so a business error
inside a transaction of a function fails the workflow. The rollback that
follows a conflict is not refused: the conflict goes to Dory there as on any
database.

Two more:

    sql_session()   the transaction itself as a session (ControlledSession),
                    for an adapter whose framework gives its functions a
                    session (DBOS's datasource, a LangGraph node)
    guarded()       around a workflow's function: the application's sessions
                    on Dory's database are refused outside its Data calls
                    (assumption A2), since their work would be committed at
                    once, however the workflow ends
"""

from __future__ import annotations

import contextlib
import dataclasses
import functools
import sys
import threading
from collections.abc import Callable, Iterator, Mapping
from contextvars import ContextVar
from typing import Any, NoReturn, Optional

import sqlalchemy as sa
import sqlalchemy.orm
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from ._errors import DoryError, Reason
from ._function import refuse
from ._sqlstate import is_retryable_sqlstate, sqlstate_of


# --- Dory's transaction as a session -------------------------------------------------


class ControlledSession(Session):
    """The session a Data call's function gets inside a Dory workflow.

    Bound to V or a private transaction with join_transaction_mode=
    "create_savepoint", so the session's own transaction is the call's
    savepoint. Only the runtime ends it:

        commit, rollback, begin, invalidate   refused; the workflow fails
                                              with UNSUPPORTED
        begin_nested                          allowed: a savepoint inside the
                                              call's, to end before returning
        get_transaction,                      a ControlledTransaction; the
        get_nested_transaction                call's own savepoint is Dory's
        an isolation level for a statement    refused; Dory fixes it
        execution options for the connection, refused: the session's
        bind = ..., bind_mapper, bind_table   configuration is frozen
                                              (statements take options)
        close, reset                          end the logical handle only:
                                              ORM objects are detached, the
                                              savepoint stays
        connection, get_bind, bind            a ControlledConnection, not the
                                              physical connection

    A refused call stays refused when the function catches the DoryError:
    the call fails all the same when the function returns. SQLAlchemy's own
    calls of get_bind and bind still get the physical connection.
    """

    _dory_refused: Optional[str] = None
    _dory_root: Any = None

    def commit(self) -> NoReturn:
        self._dory_refuse("Session.commit()")

    def rollback(self) -> NoReturn:
        self._dory_refuse("Session.rollback()")

    def begin(self, nested: bool = False) -> Any:
        if nested:  # begin_nested() calls begin(nested=True)
            return ControlledTransaction(self, super().begin(nested=True))
        self._dory_refuse("Session.begin()")

    def invalidate(self) -> NoReturn:
        self._dory_refuse("Session.invalidate()")

    def get_transaction(self) -> Optional[ControlledTransaction]:  # type: ignore[override]
        return self._dory_controlled(Session.get_transaction(self))

    def get_nested_transaction(self) -> Optional[ControlledTransaction]:  # type: ignore[override]
        return self._dory_controlled(Session.get_nested_transaction(self))

    def get_bind(self, *args: Any, **kwargs: Any) -> Any:
        bind = super().get_bind(*args, **kwargs)
        return bind if _called_by_sqlalchemy() else ControlledConnection(self, bind)

    @property  # type: ignore[override]
    def bind(self) -> Any:
        bind = self.__dict__.get("_dory_bind")
        if bind is None or _called_by_sqlalchemy():
            return bind
        return ControlledConnection(self, bind)

    @bind.setter
    def bind(self, value: Any) -> None:
        if not _called_by_sqlalchemy():  # Session.__init__ sets it
            self._dory_refuse("binding the session to another connection")
        self.__dict__["_dory_bind"] = value

    def bind_mapper(self, *args: Any, **kwargs: Any) -> NoReturn:
        self._dory_refuse("Session.bind_mapper()")

    def bind_table(self, *args: Any, **kwargs: Any) -> NoReturn:
        self._dory_refuse("Session.bind_table()")

    def close(self) -> None:
        """Ends the call's logical handle only; the savepoint stays open."""
        self.expunge_all()

    def reset(self) -> None:
        self.close()

    def connection(  # type: ignore[override]
        self,
        bind_arguments: Optional[dict[str, Any]] = None,
        execution_options: Optional[dict[str, Any]] = None,
    ) -> ControlledConnection:
        if execution_options:  # they would stay on the connection for later calls
            self._dory_refuse("setting execution options on Dory's connection")
        return ControlledConnection(self, super().connection(bind_arguments=bind_arguments))

    def execute(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
        self._dory_check_options(kwargs.get("execution_options"))
        return super().execute(statement, *args, **kwargs)

    def scalar(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
        self._dory_check_options(kwargs.get("execution_options"))
        return super().scalar(statement, *args, **kwargs)

    def scalars(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
        self._dory_check_options(kwargs.get("execution_options"))
        return super().scalars(statement, *args, **kwargs)

    def _dory_refuse(self, what: str) -> NoReturn:
        self._dory_refused = self._dory_refused or what
        raise DoryError(Reason.UNSUPPORTED, f"{what} inside a Dory Data call")

    def _dory_check_options(self, options: Optional[Mapping[str, Any]]) -> None:
        if options and "isolation_level" in options:
            self._dory_refuse("setting the isolation level")

    def _dory_controlled(self, transaction: Any) -> Optional[ControlledTransaction]:
        return None if transaction is None else ControlledTransaction(self, transaction)

    # Used by the binding only.
    def _dory_begin(self) -> None:
        """Begin the session's transaction now: SAVEPOINT on the connection."""
        Session.connection(self)
        self._dory_root = Session.get_transaction(self)

    def _dory_violation(self) -> Optional[str]:
        """What the function did that the call cannot end with, if anything."""
        if self._dory_refused is not None:
            return f"{self._dory_refused} inside a Dory Data call"
        root = self._dory_root
        if Session.get_transaction(self) is not root or not root.is_active:
            return "a Dory Data call ended its savepoint"
        if self.in_nested_transaction():
            return "a savepoint the Data call began with begin_nested() is still open"
        return None

    def _dory_release(self) -> None:
        Session.commit(self)  # RELEASE SAVEPOINT

    def _dory_abort(self) -> None:
        Session.rollback(self)  # ROLLBACK TO SAVEPOINT

    def _dory_close(self) -> None:
        Session.close(self)


class ControlledConnection:
    """What ControlledSession.connection() returns: SQL runs on the call's
    savepoint as before, but the physical connection, its DBAPI connection,
    its engine (whose new connections would be outside it) and the ends of
    its transaction stay with Dory."""

    def __init__(self, session: ControlledSession, connection: Connection) -> None:
        self._session = session
        self._connection = connection

    def execute(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
        self._session._dory_check_options(kwargs.get("execution_options"))
        return self._connection.execute(statement, *args, **kwargs)

    def exec_driver_sql(self, statement: str, *args: Any, **kwargs: Any) -> Any:
        self._session._dory_check_options(kwargs.get("execution_options"))
        return self._connection.exec_driver_sql(statement, *args, **kwargs)

    def scalar(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
        self._session._dory_check_options(kwargs.get("execution_options"))
        return self._connection.scalar(statement, *args, **kwargs)

    def scalars(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
        self._session._dory_check_options(kwargs.get("execution_options"))
        return self._connection.scalars(statement, *args, **kwargs)

    def begin_nested(self) -> ControlledTransaction:
        """A savepoint inside the call's, to end before the call returns."""
        return ControlledTransaction(self._session, self._connection.begin_nested())

    def in_transaction(self) -> bool:
        return True

    def in_nested_transaction(self) -> bool:
        return self._connection.in_nested_transaction()

    def get_isolation_level(self) -> Any:
        return self._connection.get_isolation_level()

    def execution_options(self, **options: Any) -> ControlledConnection:
        """Refused with options: they would stay on the connection for the
        later calls. A statement takes them: execute(..., execution_options=)."""
        if options:
            self._session._dory_refuse("setting execution options on Dory's connection")
        return self

    def get_execution_options(self) -> Any:
        return self._connection.get_execution_options()

    @property
    def dialect(self) -> Any:
        return self._connection.dialect

    def close(self) -> None:
        """Ends the logical handle only."""

    def commit(self) -> NoReturn:
        self._session._dory_refuse("Connection.commit()")

    def rollback(self) -> NoReturn:
        self._session._dory_refuse("Connection.rollback()")

    def begin(self) -> NoReturn:
        self._session._dory_refuse("Connection.begin()")

    def invalidate(self, exception: Optional[BaseException] = None) -> NoReturn:
        self._session._dory_refuse("Connection.invalidate()")

    def detach(self) -> NoReturn:
        self._session._dory_refuse("Connection.detach()")

    def get_transaction(self) -> NoReturn:
        self._session._dory_refuse("Connection.get_transaction()")

    @property
    def connection(self) -> NoReturn:
        self._session._dory_refuse("the DBAPI connection")

    @property
    def engine(self) -> NoReturn:
        self._session._dory_refuse("the engine")

    def __getattr__(self, name: str) -> NoReturn:
        raise AttributeError(f"{name} is not available on a Dory Data call's connection")


class ControlledTransaction:
    """A savepoint as the Data call's function sees it: one it began with
    begin_nested(), which it ends as usual, or the call's own, from
    get_transaction(), which only Dory ends. Neither hands out its
    connection."""

    def __init__(self, session: ControlledSession, transaction: Any) -> None:
        self._session = session
        self._transaction = transaction

    def commit(self) -> None:
        self._dory_check("commit()")
        self._transaction.commit()

    def rollback(self) -> None:
        self._dory_check("rollback()")
        self._transaction.rollback()

    def close(self) -> None:
        self._dory_check("close()")
        self._transaction.close()

    @property
    def is_active(self) -> bool:
        return bool(self._transaction.is_active)

    def __enter__(self) -> ControlledTransaction:
        self._dory_check("a with block")
        self._transaction.__enter__()
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self._transaction.__exit__(*exc_info)

    @property
    def connection(self) -> NoReturn:
        self._session._dory_refuse("a savepoint's connection")

    def __getattr__(self, name: str) -> NoReturn:
        raise AttributeError(f"{name} is not available on a Dory Data call's savepoint")

    def _dory_check(self, what: str) -> None:
        if self._transaction is self._session._dory_root:
            self._session._dory_refuse(f"{what} on the Data call's own savepoint")


def _called_by_sqlalchemy() -> bool:
    """Whether the method that calls this was called by SQLAlchemy itself,
    which needs the physical connection, rather than by the call's function."""
    return str(sys._getframe(2).f_globals.get("__name__", "")).startswith("sqlalchemy.")


# --- a callback's sessions -----------------------------------------------------------


@dataclasses.dataclass(eq=False)
class _Bound:
    """The Data call whose callback runs in this context."""

    session: ControlledSession  # on the call's savepoint
    connection: Connection  # the call's: in V, or in a private transaction
    database_url: str
    sessions: list[Session] = dataclasses.field(default_factory=list)  # the application's, on that connection
    conflict: Optional[BaseException] = None  # the database's first conflict or timing error in the call


@dataclasses.dataclass(frozen=True)
class _Guard:
    """The workflow running in this context, for sessions outside its Data
    calls."""

    database_url: str
    mark: str  # how the application marks what uses the database, for the messages


_bound: ContextVar[Optional[_Bound]] = ContextVar("dory_bound", default=None)
_guard: ContextVar[Optional[_Guard]] = ContextVar("dory_guard", default=None)


def run_bound(session: ControlledSession, database_url: str, callback: Callable[[], Any]) -> Any:
    """Call callback in the Data call that session is of: the sessions it
    opens run in the call's transaction."""
    call = _Bound(session, Session.connection(session), database_url)
    token = _bound.set(call)
    value = None
    try:
        value = callback()
    except (Exception, _Conflict):
        if call.conflict is None:
            raise
    finally:
        _bound.reset(token)
        for opened in reversed(call.sessions):  # what they did not commit is undone
            try:
                opened.close()
            except Exception:
                pass  # the transaction is lost: the call's own error says so
    if call.conflict is not None:
        # Whatever the application's code made of it, Dory gets the
        # database's error.
        raise call.conflict from None
    return value


def sql_session() -> Session:
    """In a Data call: the call's transaction as a session that Dory controls."""
    call = _bound.get()
    if call is None:
        refuse("sql_session() outside a Data call")
    return call.session


@contextlib.contextmanager
def guarded(database_url: str, mark: str) -> Iterator[None]:
    """Around a workflow's function: refuse the application's sessions on the
    workflow's database outside its Data calls."""
    token = _guard.set(_Guard(database_url, mark))
    try:
        yield
    finally:
        _guard.reset(token)


# --- choosing a session's connection ---------------------------------------------


def _bind_of(session: Session, bind: Any) -> Any:
    """What Session.get_bind gives once install was called: in a Data
    call the call's connection for the application's engine, anywhere else
    what SQLAlchemy chose."""
    if isinstance(session, ControlledSession):  # Dory's own
        return bind
    call = _bound.get()
    if call is None:
        guard = _guard.get()
        if guard is not None and isinstance(bind, sa.engine.Engine):
            if _same_database(bind, guard.database_url):
                refuse(f"a database session outside a Data call (what uses the database is marked {guard.mark})")
        return bind
    if bind is call.connection:
        return bind
    if not isinstance(bind, sa.engine.Engine):
        refuse("a session on a connection of its own in a Data call")
    if not _same_database(bind, call.database_url):
        refuse("a session on another database than the workflow's in a Data call")
    if not any(known is session for known in call.sessions):
        call.sessions.append(session)
    return call.connection


_make_url = functools.lru_cache(maxsize=64)(sa.make_url)
_LOCAL = frozenset({None, "", "localhost", "127.0.0.1", "::1"})


def _same_database(bind: Any, database_url: str) -> bool:
    url = getattr(bind, "url", None)
    if url is None:  # no engine to compare
        return True
    want = _make_url(database_url)
    if url.get_backend_name() != want.get_backend_name() or url.database != want.database:
        return False
    if url.host != want.host and not (url.host in _LOCAL and want.host in _LOCAL):
        return False
    return url.port == want.port or url.port is None or want.port is None


# --- what the function does on the call's connection -------------------------------


class _Conflict(BaseException):
    """A conflict or timing error of the database in a Data call, on
    its way to Dory. Not an Exception, so that the application's code, which
    would try its own transaction again, does not catch it; run_bound raises the
    database's error again."""


def _on_error(context: Any) -> Optional[BaseException]:
    """handle_error on Dory's engine. After a conflict the call is over:
    what the application's code runs on its way out (the rollback of its
    transaction, which the database may have ended already) fails as the
    conflict did."""
    call = _bound.get()
    if call is None:
        return None
    if call.conflict is None:
        error = context.sqlalchemy_exception or context.original_exception
        code = sqlstate_of(error)
        if code is None or not is_retryable_sqlstate(code):
            return None
        call.conflict = error
    return _Conflict(str(call.conflict))


_WHOLE_TRANSACTION = (
    "a commit or rollback of the whole transaction in a Data call (on the session's connection,"
    " or a rollback on a database without savepoints)"
)


def _on_commit(connection: Any) -> None:
    """commit on Dory's engine: of the whole transaction, not of a savepoint."""
    if _bound.get() is not None:
        refuse(_WHOLE_TRANSACTION)


def _on_rollback(connection: Any) -> None:
    """rollback on Dory's engine: of the whole transaction, not of a
    savepoint. After a conflict it is not refused: on a database without
    savepoints the application's transaction is the call's own, and its
    code rolls it back on its way out. The database has ended that
    transaction already, or Dory ends it, and Dory tries the call or the
    validation again."""
    call = _bound.get()
    if call is not None and call.conflict is None:
        refuse(_WHOLE_TRANSACTION)


def _on_options(connection: Any, options: dict[str, Any]) -> None:
    """set_connection_execution_options on Dory's engine."""
    if _bound.get() is not None:
        options.pop("isolation_level", None)


def _on_connect(connection: Any) -> None:
    """engine_connect, on every engine: a new connection."""
    if _bound.get() is not None:
        connection.close()
        refuse("a database connection of the function's own in a Data call (its SQL goes through a Session)")


# --- installing ----------------------------------------------------------------------

_install_lock = threading.Lock()


def install(engine: sa.engine.Engine) -> None:
    """Let the sessions of an application run in the Data calls of the Dory
    whose own engine this is. Once for the process: Session.get_bind is
    wrapped, around what it is now, and new connections are watched. Outside
    a Dory workflow a session is what it was."""
    with _install_lock:
        current = sa.orm.Session.get_bind
        if not getattr(current, "_dory_bound", False):

            @functools.wraps(current)
            def get_bind(self: Session, *args: Any, **kwargs: Any) -> Any:
                return _bind_of(self, current(self, *args, **kwargs))

            get_bind._dory_bound = True  # type: ignore[attr-defined]
            sa.orm.Session.get_bind = get_bind  # type: ignore[method-assign]
        for target, name, listener in (
            (sa.engine.Engine, "engine_connect", _on_connect),
            (engine, "handle_error", _on_error),
            (engine, "commit", _on_commit),
            (engine, "rollback", _on_rollback),
            (engine, "set_connection_execution_options", _on_options),
        ):
            if not sa.event.contains(target, name, listener):
                sa.event.listen(target, name, listener)
