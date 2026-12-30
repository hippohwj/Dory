"""Database binding: the only component that opens and ends transactions on
the business database, and runs Data calls in them.

There is one binding for each DBMS, a subclass of DatabaseBinding, and
everything that is particular to a DBMS is in its module:

    _postgresql.py    PostgreSQL
    _mssql.py         SQL Server
    _sqlite.py        SQLite, a stand-in for tests

The protocol (_protocol.py) knows only the methods of DatabaseBinding, so
another DBMS with SERIALIZABLE transactions, whatever its concurrency
control, needs a module like these and its line in _databases.py.

What the bindings share is here. A binding works on its own SQLAlchemy engine
for the business database (the database_url setting). Every business
transaction it opens is SERIALIZABLE, and there are two kinds, which differ
only in how they end: V, in which Validate runs the workflow function,
commits; a private transaction, in which Speculate and Repair execute one Data
call after replaying the ones before it, is always rolled back. Every Data
call runs in a savepoint of one of them.

The call's callback runs with its sessions bound to that savepoint
(_sessions.py), which refuses what would end or reconfigure Dory's
transaction. After the callback returns the binding checks what cannot be
refused beforehand: that no savepoint of the callback is still open, and that
the transaction is still the one it began, which raw COMMIT or ROLLBACK in SQL
would have ended. Dory parses no SQL.
"""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from typing import Any, Callable, ClassVar, Generic, NoReturn, Optional, TypeVar

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine, Transaction

from . import _sessions as sessions
from . import _variables as variables
from ._codec import Canonicalizer
from ._config import DoryConfig
from ._errors import (
    CommitOutcomeUnknown,
    DoryError,
    DorySignal,
    Reason,
    RetryableDbError,
    VAborted,
)
from ._function import executing
from ._sessions import ControlledSession
from ._sqlstate import CONFLICT, CONNECTION_LOST, canonical_error, is_retryable_sqlstate, sqlstate_of
from ._types import Call, Result

_log = logging.getLogger("dory")


@dataclass(eq=False)
class BusinessTx:
    """One physical business transaction: V, or a private one. A binding adds
    what its DBMS needs."""

    connection: Connection
    transaction: Transaction
    active: bool = True
    # The transaction has ended on the server, by an error or by the call's own
    # SQL, and no savepoint is left to return to (DatabaseBinding.has_ended).
    lost: bool = False
    # The variables the transaction's Data calls bound, by name (_variables.py):
    # empty when it begins, cleared when it ends.
    env: dict[str, Any] = field(default_factory=dict)


Tx = TypeVar("Tx", bound=BusinessTx)

# The engine's pool, unless engine_kwargs says otherwise.
POOL: dict[str, Any] = {"pool_size": 20, "max_overflow": 0, "pool_timeout": 30, "pool_pre_ping": True}

ENDED = "a Dory Data call ended Dory's database transaction or its savepoint"
_IN_CALL = "dory_in_call"  # in Connection.info, which belongs to the physical connection


class DatabaseBinding(Generic[Tx]):
    """The part all bindings share, and what each supplies: _open, and
    whichever of the methods and names below its DBMS needs to be another."""

    def __init__(self, config: DoryConfig, canon: Canonicalizer) -> None:
        self._config = config
        self._canon = canon
        self.engine: Engine = self._engine(sa.engine.make_url(config.database_url), dict(config.engine_kwargs))
        sessions.install(self.engine)
        self._counts_writes: Optional[bool] = None  # whether _writes works; asked once
        sa.event.listen(self.engine, "before_cursor_execute", self._refuse_after_end)

    # --- what a DBMS's binding supplies ---------------------------------------

    # Counts the rows the current transaction changed so far (rows_written).
    _writes: ClassVar[str]
    # Why the workflow fails when a call's error could not be undone alone:
    # it ended the transaction, or there are no savepoints.
    ended_by_error: ClassVar[str] = ENDED
    no_savepoints: ClassVar[str] = "a Data call failed, and the database has no savepoint to undo it alone"
    # Whether a conflict is over when it is reported: the other transaction
    # has committed, and a new one of Dory's reads what it wrote. A private
    # transaction then waits after a conflict as V does, not as after a lock
    # that it could not get and that may still be held.
    conflicts_are_over: ClassVar[bool] = False
    # SQLSTATEs that say that the savepoint, or the transaction, is not there.
    _no_savepoint: ClassVar[frozenset[str]] = frozenset()

    def _engine(self, url: sa.engine.URL, kwargs: dict[str, Any]) -> Engine:
        """The engine Dory opens on the business database; kwargs are the
        setting engine_kwargs, and win over a binding's own."""
        return sa.create_engine(url, **{**({} if "poolclass" in kwargs else POOL), **kwargs})

    def _open(self, conn: Connection, private: bool, calls: Sequence[Call]) -> Tx:
        """Begin a SERIALIZABLE transaction on the connection. A private one
        also gets the settings' short lock and statement timeouts, since it
        holds real locks while it runs. calls are the Data calls that are to
        be executed in it, for a DBMS where that matters at the begin."""
        raise NotImplementedError

    @property
    def savepoints(self) -> bool:
        """Whether a Data call has a savepoint, so that its error can be undone
        alone."""
        return True

    def in_transaction(self, conn: Connection) -> Optional[bool]:
        """Whether the driver has a transaction open on the connection; None
        when it cannot tell. Asks the driver, not the server: no round trip."""
        return None

    def has_ended(self, tx: Tx) -> bool:
        """Whether the server has left the transaction that tx began as, where
        the driver does not say so. Sets tx.lost."""
        return tx.lost

    def _refused(self, exc: BaseException) -> Optional[str]:
        """What the call did wrong, when exc comes from a check of the
        binding's own and not from the application's SQL."""
        return None

    def _end_checks(self, tx: Tx) -> None:
        """At the end of a Data call, the last thing before its savepoint is
        released: check what the DBMS would check only at COMMIT."""

    def _before_commit(self, v: Tx) -> None:
        """Right before COMMIT."""

    def _end_session(self, v: Tx) -> bool:
        """After the connection was lost: end V's session on the server, from
        a new connection. Returns whether it is gone; False when that cannot
        be confirmed."""
        return False

    def has_committed(self, v: Tx) -> Optional[bool]:
        """After the connection was lost at COMMIT: whether V committed. None
        when the DBMS cannot be asked, or does not answer."""
        return None

    # The completion record (once.py), in dory_meta.completion.
    completion_table: ClassVar[str] = "dory_meta.completion"
    _completed_at: ClassVar[str]  # the time now
    _find_hint: ClassVar[str] = ""  # beside the table when the row is looked up

    def create_completion_table(self) -> None:
        """Create the table if it does not exist; one process at a time."""
        raise NotImplementedError

    def check_key(self, tenant_id: str, workflow_id: str) -> None:
        """Refuse an ID the table's key cannot hold."""

    def connect(self) -> Connection:
        """A connection for a short statement of Dory's own, outside every
        business transaction."""
        return self.engine.connect().execution_options(isolation_level="READ COMMITTED")

    # --- shared: the completion record's statements ----------------------------

    @property
    def insert_completion(self) -> sa.TextClause:
        return sa.text(
            f"INSERT INTO {self.completion_table}"
            " (tenant_id, workflow_id, name, input_digest, status, codec, output, completed_at) VALUES"
            f" (:tenant, :workflow, :name, :digest, :status, :codec, :output, {self._completed_at})"
        )

    @property
    def find_completion(self) -> sa.TextClause:
        return sa.text(
            f"SELECT name, input_digest, status, output FROM {self.completion_table}{self._find_hint}"
            " WHERE tenant_id = :tenant AND workflow_id = :workflow"
        )

    # --- shared: transactions ----------------------------------------------------

    def begin(self, *, private: bool = False, calls: Sequence[Call] = ()) -> Tx:
        """Open a SERIALIZABLE business transaction, V or a private one, for
        these Data calls. A conflict, a timing error or a lost connection
        raises RetryableDbError."""
        conn = self.engine.connect()
        try:
            return self._open(conn, private, calls)
        except Exception as exc:
            conn.close()
            _raise_retryable(exc)

    def run_private(
        self,
        calls: Sequence[Call],
        measure: Collection[int] = (),
        stop: Optional[Callable[[int, Result], bool]] = None,
    ) -> list[Result]:
        """One private transaction: execute the Data calls in order, each
        seeing the writes of those before it, then roll everything back.
        Returns their results. ExecPrivate gives the run's earlier Data calls
        and then the one to execute.

        measure holds the positions of the calls whose results are to say what
        they left (Result.left). stop, when given, sees each result with its
        index as it comes; when it says so the calls after that one are not
        executed. Conflict and timing errors raise RetryableDbError."""
        if measure:
            self.counts_writes()  # tried once, before the transaction is open
        results: list[Result] = []
        tx = self.begin(private=True, calls=calls)
        try:
            for n, call in enumerate(calls):
                results.append(self.run_in_savepoint(tx, call, measure=call.position in measure))
                if stop is not None and stop(n, results[-1]):
                    break
            return results
        finally:
            self.rollback(tx)

    def counts_writes(self) -> bool:
        """Whether the database can be asked how many rows the current
        transaction changed (rows_written). Tried once, on a connection of
        its own: it may need a permission or a server setting. Without it
        every Data call counts as one that wrote."""
        if self._counts_writes is None:
            why = ""
            try:
                with self.engine.connect() as conn:
                    if conn.exec_driver_sql(self._writes).scalar() is None:
                        why = "the server does not count them"
                    conn.rollback()
            except Exception as exc:
                why = type(exc).__name__
            if why:
                _log.warning(
                    "Dory cannot count a Data call's writes on %s (%s): skip_read_only"
                    " leaves out no call", self.engine.dialect.name, why,
                )
            self._counts_writes = not why
        return self._counts_writes

    def rows_written(self, tx: Tx) -> Optional[int]:
        """How many rows tx changed so far: inserted, updated and deleted.
        Only the difference between two counts means anything. None where it
        cannot be asked."""
        if not self.counts_writes():
            return None
        count = tx.connection.exec_driver_sql(self._writes).scalar()
        return None if count is None else int(count)

    def run_in_savepoint(self, tx: Tx, call: Call, *, measure: bool = False) -> Result:
        """Run one Data call in its own savepoint. Its errors roll back the
        savepoint and come back as error results; conflict, timing and
        connection errors raise RetryableDbError. A call that broke the rules
        of its session fails the workflow with UNSUPPORTED. Where the DBMS has
        no savepoints the call runs in the transaction itself.

        While the callback runs, the call can bind variables in tx's
        environment and read the ones earlier calls of tx bound (_variables.py).
        Its new bindings join the environment only when it ends with a
        result, its savepoint released; an error result or a failure drops
        them.

        With measure, the result says whether the call left something in tx
        for the later Data calls (Result.left): variables it bound, or rows it
        changed, counted inside its savepoint before Dory's own checks. An
        error result left nothing."""
        session = ControlledSession(
            bind=tx.connection,
            join_transaction_mode="create_savepoint" if self.savepoints else "rollback_only",
        )
        scope = variables.CallScope(tx.env, call.number)
        token = variables.enter(scope)
        info = tx.connection.info
        info[_IN_CALL] = True  # see _refuse_after_end
        try:
            try:
                result = self._run_call(tx, session, call, measure)
            except BaseException:
                try:
                    session._dory_close()
                except Exception:
                    pass  # the call failed already: keep its error
                raise
            session._dory_close()
            if result.error is None:  # the savepoint was released
                if measure and scope.new:
                    result = dataclasses.replace(result, left=True)
                scope.publish()
            return result
        finally:
            info.pop(_IN_CALL, None)
            variables.leave(token)

    def _run_call(self, tx: Tx, session: ControlledSession, call: Call, measure: bool) -> Result:
        try:
            session._dory_begin()
        except Exception as exc:
            _raise_retryable(exc)
        try:
            before = self.rows_written(tx) if measure else None
            with executing(call):
                value = sessions.run_bound(session, self._config.database_url, call.callback)
            violation = session._dory_violation()
            if violation is not None:
                raise DoryError(Reason.UNSUPPORTED, violation)
            session.flush()  # unflushed ORM writes are invisible to SQL
            wrote = None if before is None else self.rows_written(tx) != before
            payload = self._canon.result_bytes(value)
            self._end_checks(tx)
        except (DorySignal, DoryError):
            self._end_call(tx, session, release=False)
            raise
        except Exception as exc:
            # A refused call stays refused when the function caught it.
            violation = session._dory_violation()
            self._end_call(tx, session, release=False)
            violation = violation or self._refused(exc)
            if violation is not None:
                raise DoryError(Reason.UNSUPPORTED, violation) from exc
            sqlstate = sqlstate_of(exc)
            if sqlstate is not None and is_retryable_sqlstate(sqlstate):
                raise RetryableDbError(sqlstate, str(exc)) from exc
            if tx.lost:  # no savepoint holds this error
                why = self.ended_by_error if self.savepoints else self.no_savepoints
                raise DoryError(Reason.UNSUPPORTED, why, sqlstate=sqlstate) from exc
            return Result(error=canonical_error(exc, sqlstate), left=False if measure else None)
        self._end_call(tx, session, release=True)
        return Result(output=payload, left=wrote)

    def _end_call(self, tx: Tx, session: ControlledSession, *, release: bool) -> None:
        """Release the call's savepoint, or roll back to it. When that fails
        and the transaction is gone, the call's SQL ended it (raw COMMIT or
        ROLLBACK): UNSUPPORTED. A lost connection is retryable. An error of
        the call may have ended the transaction too: tx.lost says so, and
        _run_call decides what the error means."""
        try:
            if release:
                if self.in_transaction(tx.connection) is False:
                    raise DoryError(Reason.UNSUPPORTED, ENDED)
                if self.has_ended(tx):
                    raise DoryError(Reason.UNSUPPORTED, self.ended_by_error)
                session._dory_release()
            elif not self.savepoints or self.has_ended(tx):
                # The call never had a savepoint, or it went with the
                # transaction. Rolling back to it could only fail: end
                # SQLAlchemy's transaction instead, which ends its savepoints
                # without a statement.
                tx.lost = True
                tx.transaction.rollback()
            else:
                session._dory_abort()
        except DoryError:
            raise
        except Exception as exc:
            sqlstate = sqlstate_of(exc)
            if tx.connection.invalidated or (sqlstate or "").startswith("08"):
                if release:
                    raise RetryableDbError(sqlstate or CONNECTION_LOST, str(exc)) from exc
                return  # the call failed anyway, and its transaction is gone
            if not release and self.has_ended(tx):
                return  # the savepoint went with the transaction
            if self.in_transaction(tx.connection) is False or sqlstate in self._no_savepoint:
                raise DoryError(Reason.UNSUPPORTED, ENDED) from exc
            raise

    def rollback(self, tx: Tx) -> None:
        """Best effort: a private transaction, or an abandoned V. When V's
        connection is lost, its session may stay open on the server, with all
        its locks, and the next V would wait for them: end that session first.
        Whether that works or not, V never ran COMMIT and cannot commit, so
        the next one may begin."""
        if tx.active and not self._roll_back(tx):
            self._end_session(tx)

    def rollback_confirmed(self, v: Tx) -> None:
        """Roll V back before repair may call an LLM. When the connection is
        lost, end V's session on the server: V never ran COMMIT, so that
        rolls it back. Raise UNKNOWN_OUTCOME when neither can be confirmed."""
        if v.active and not self._roll_back(v) and not self._end_session(v):
            raise DoryError(Reason.UNKNOWN_OUTCOME, "rollback of V not confirmed")

    def _roll_back(self, tx: Tx) -> bool:
        """Roll back and give the connection back. False when the connection
        was lost, now or before: the server may still have the transaction
        open. SQLAlchemy's rollback says nothing about one lost before."""
        tx.active = False
        tx.env.clear()
        lost = bool(tx.connection.invalidated)
        try:
            if tx.transaction.is_active:  # not after a COMMIT whose answer was lost
                tx.transaction.rollback()
        except Exception:
            lost = True
            tx.connection.invalidate()
        finally:
            tx.connection.close()
        return not lost

    def commit(self, v: Tx) -> None:
        """COMMIT V; when that fails it is rolled back. Raises VAborted for a
        conflict, CommitOutcomeUnknown when the connection was lost, and
        DoryError COMMIT_FAILED for anything else, such as a deferred
        constraint of the application's."""
        try:
            if self.has_ended(v):  # never commit another transaction than V
                raise DoryError(Reason.UNSUPPORTED, self.ended_by_error)
            self._before_commit(v)
            v.transaction.commit()
        except DoryError:
            self.rollback(v)
            raise
        except Exception as exc:
            sqlstate = sqlstate_of(exc)
            if sqlstate in CONFLICT:
                self.rollback(v)
                raise VAborted(str(sqlstate)) from exc
            if isinstance(exc, sa.exc.DBAPIError) and exc.connection_invalidated:
                self._roll_back(v)  # has_committed ends its session
                raise CommitOutcomeUnknown(str(exc)) from exc
            self.rollback(v)
            raise DoryError(Reason.COMMIT_FAILED, str(exc), sqlstate=sqlstate) from exc
        v.active = False
        v.env.clear()
        v.connection.close()

    def dispose(self) -> None:
        self.engine.dispose()

    def _refuse_after_end(self, conn: Connection, *_: Any) -> None:
        """before_cursor_execute: while a Data call runs, refuse each statement
        once the call's SQL has ended Dory's transaction. The driver would
        begin a new transaction for it, which another COMMIT in the call would
        commit."""
        if conn.info.get(_IN_CALL) and self.in_transaction(conn) is False:
            raise DoryError(Reason.UNSUPPORTED, ENDED)


def _raise_retryable(exc: Exception) -> NoReturn:
    """exc as the RetryableDbError it is, or as itself."""
    sqlstate = sqlstate_of(exc)
    if sqlstate is not None and is_retryable_sqlstate(sqlstate):
        raise RetryableDbError(sqlstate, str(exc)) from exc
    raise exc
