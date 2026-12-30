"""The savepoints of a transaction on PostgreSQL, in few round trips.

Every Data call has a savepoint, and so has every session the call opens
(_sessions.py). Sent one by one, they and the checks at the call's end are
most of the statements of a transaction, and a transaction that is open for
longer is likelier to meet a conflict. The savepoints are the same here as
they would be one by one, but:

    SAVEPOINT and RELEASE wait until something else is sent, and go to the
    server with it in one message; a savepoint in which nothing was executed
    is not sent at all

    a savepoint set where nothing was executed since the one around it was set
    is that one: to return to the one is to return to the other

    a call ends in one message: its checks, the release of its savepoint, and
    the savepoint of the next call

    a statement that only reads does not count as executed: there is nothing
    to undo. So a call that only read ends without a message. It has nothing
    to check either, and its savepoint stands for the next call's too

A ROLLBACK TO SAVEPOINT is sent at once.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Optional

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine

_KEY = "dory_savepoints"  # in Connection.info, while a transaction of Dory's is open


class Savepoints:
    """Of one transaction. SQLAlchemy names a savepoint and says when it is
    set, released or returned to (install). reads(statement) says whether a
    statement surely changes nothing, neither rows nor the transaction."""

    def __init__(self, conn: Connection, reads: Callable[[str], bool]) -> None:
        self._conn = conn
        self._reads = reads
        # SQLAlchemy's open savepoints, the outer ones first, each with the
        # server's that stands for it; None once end_call has released that.
        self._open: dict[str, Optional[str]] = {}
        # The server's savepoints, the outer ones first, once what waits is sent.
        self._server: list[str] = []
        self._waiting: list[str] = []
        # Nothing but reads was executed since the innermost of the server's
        # was set; and whether that holds once the statement being executed
        # has gone through. One that fails leaves a transaction that has failed.
        self._unused = False
        self._unused_after = False
        conn.info[_KEY] = self

    def set(self, name: str) -> None:
        if not self._server or not self._unused:
            self._server.append(name)
            self._waiting.append(f"SAVEPOINT {name}")
            self._unused = True
        self._open[name] = self._server[-1]

    def release(self, name: str) -> None:
        server = self._close(name)
        if server is None or server in self._open.values():
            return  # released already, or it is released with the one around it
        if f"SAVEPOINT {server}" in self._waiting:
            del self._waiting[self._waiting.index(f"SAVEPOINT {server}") :]
        else:
            self._waiting.append(f"RELEASE SAVEPOINT {server}")
        del self._server[self._server.index(server) :]
        self._unused = False

    def return_to(self, name: str) -> None:
        server = self._close(name)
        assert server is not None, "the call has ended"
        del self._server[self._server.index(server) + 1 :]
        if f"SAVEPOINT {server}" not in self._waiting:
            self._waiting.clear()  # what waits came after it
            self._conn.exec_driver_sql(f"ROLLBACK TO SAVEPOINT {server}")
        self._unused = True

    def _close(self, name: str) -> Optional[str]:
        """Forget the savepoint, and those set in it; the server's for it."""
        names = list(self._open)
        server = self._open[name]
        for inner in names[names.index(name) :]:
            del self._open[inner]
        return server

    def end_call(self, checks: Sequence[str]) -> None:
        """The end of the Data call whose savepoint is the outermost one open. When
        a check fails the savepoint is still there to return to."""
        name = next(iter(self._open))
        server = self._open[name]
        assert server is not None, "the call has ended"
        if self._unused and self._server[-1] == server:  # the call only read
            self._open[name] = None
            return
        waiting, self._waiting = self._waiting, []
        self._conn.exec_driver_sql(
            "; ".join([*waiting, *checks, f"RELEASE SAVEPOINT {server}", f"SAVEPOINT {server}"])
        )
        self._open[name] = None
        self._server = [server]
        self._unused = True

    def reading(self, statement: str) -> Any:
        """The value of a statement of Dory's own that changes nothing: it
        does not count as executed."""
        unused = self._unused
        value = self._conn.exec_driver_sql(statement).scalar()
        self._unused = unused
        return value

    def _executing(self, statement: str, streams: bool) -> None:
        unused = self._unused and not streams and self._reads(statement)
        waiting, self._waiting = self._waiting, []  # sending them comes here too
        if waiting:
            try:
                self._conn.exec_driver_sql("; ".join(waiting))
            except BaseException:  # the transaction had failed before: none was set
                self._waiting = waiting
                raise
        self._unused, self._unused_after = False, unused

    def _executed(self) -> None:
        self._unused = self._unused_after


def install(engine: Engine) -> None:
    """Let SQLAlchemy set, release and return to savepoints this way on Dory's
    own engine, in a transaction that has Savepoints."""
    dialect: Any = engine.dialect
    dialect.do_savepoint = _instead(dialect.do_savepoint, Savepoints.set)
    dialect.do_release_savepoint = _instead(dialect.do_release_savepoint, Savepoints.release)
    dialect.do_rollback_to_savepoint = _instead(dialect.do_rollback_to_savepoint, Savepoints.return_to)
    sa.event.listen(engine, "before_cursor_execute", _before_statement)
    sa.event.listen(engine, "after_cursor_execute", _after_statement)
    sa.event.listen(engine, "checkin", _transaction_over)


def _instead(usual: Any, ours: Any) -> Any:
    def do(conn: Connection, name: str) -> None:
        savepoints = conn.info.get(_KEY)
        if savepoints is None:
            usual(conn, name)
        else:
            ours(savepoints, name)

    return do


def _before_statement(conn: Connection, cursor: Any, statement: str, parameters: Any, context: Any, *_: Any) -> None:
    savepoints = conn.info.get(_KEY)
    if savepoints is not None:
        # The rows of a server-side cursor come later, and so may its error.
        savepoints._executing(statement, bool(getattr(context, "_is_server_side", False)))


def _after_statement(conn: Connection, *_: Any) -> None:
    savepoints = conn.info.get(_KEY)
    if savepoints is not None:
        savepoints._executed()


def _transaction_over(_: Any, record: Any) -> None:
    record.info.pop(_KEY, None)
