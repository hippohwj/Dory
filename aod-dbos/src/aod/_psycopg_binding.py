"""DatabaseBinding over plain psycopg 3 connections to PostgreSQL, and the
controlled connection a db task reaches through aod.cursor() (Appendix A.3).
AoD(conninfo=...); needs the `postgres` extra.

V and every W segment run on connections of their own in autocommit mode,
so every transaction-control statement is AoD's own: BEGIN ISOLATION LEVEL,
SAVEPOINT, RELEASE, ROLLBACK TO, COMMIT, ROLLBACK. A db task only gets
cursors, which refuse transaction-control statements and do not expose the
connection. The refusal checks statement keywords; it is not SQL parsing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable, Iterator, Literal, NoReturn, Optional

import psycopg
from psycopg import sql

from ._binding import (
    BusinessTx,
    TaskRunner,
    canonical_error,
    is_conflict_sqlstate,
    is_retryable_sqlstate,
    sqlstate_of,
)
from ._codec import Canonicalizer
from ._config import AodConfig
from ._errors import AodError, EndRound, Reason, RetryableDbError, RoundSignal
from ._requests import RequestManager
from ._schema import DDL
from ._types import (
    IsolationLevel,
    Outcome,
    RequestHandle,
    RequestStatus,
    TaskCall,
    TaskResult,
)

_BEGIN = {
    "SERIALIZABLE": sql.SQL("BEGIN ISOLATION LEVEL SERIALIZABLE"),
    "REPEATABLE READ": sql.SQL("BEGIN ISOLATION LEVEL REPEATABLE READ"),
    "READ COMMITTED": sql.SQL("BEGIN ISOLATION LEVEL READ COMMITTED"),
}
_TASK_SAVEPOINT = sql.Identifier("aod_task")
# Statements a db task must not run, at the start of a statement.
_TX_CONTROL = re.compile(
    r"(?:^|;)\s*(?:(?:--[^\n]*\n|/\*.*?\*/)\s*)*"
    r"(BEGIN|START\s+TRANSACTION|COMMIT|END|ROLLBACK|ABORT|SAVEPOINT|RELEASE"
    r"|PREPARE\s+TRANSACTION|SET\s+TRANSACTION|SET\s+SESSION\s+CHARACTERISTICS)\b",
    re.IGNORECASE | re.DOTALL,
)


@dataclass(eq=False, kw_only=True)
class PsycopgTx(BusinessTx):
    connection: psycopg.Connection[Any]


class ControlledConnection:
    """What a db task gets with the psycopg binding: cursors on V or the
    current W segment, and nothing else. The cursors stop working when the
    task ends."""

    def __init__(self, conn: psycopg.Connection[Any]) -> None:
        self._conn: Optional[psycopg.Connection[Any]] = conn

    def cursor(self) -> ControlledCursor:
        return ControlledCursor(self, self._open().cursor())

    def _open(self) -> psycopg.Connection[Any]:
        if self._conn is None:
            raise AodError(Reason.UNSUPPORTED, "cursor used after its db task ended")
        return self._conn

    def _aod_close(self) -> None:
        self._conn = None


class ControlledCursor:
    """A psycopg cursor that refuses transaction control and does not expose
    its connection. Fetching and every other attribute are the psycopg
    cursor's own."""

    def __init__(self, owner: ControlledConnection, cursor: psycopg.Cursor[Any]) -> None:
        self._owner = owner
        self._cursor = cursor

    def execute(self, query: Any, params: Any = None, **kwargs: Any) -> ControlledCursor:
        self._check(query)
        self._cursor.execute(query, params, **kwargs)
        return self

    def executemany(self, query: Any, params_seq: Iterable[Any], **kwargs: Any) -> None:
        self._check(query)
        self._cursor.executemany(query, params_seq, **kwargs)

    def stream(self, query: Any, params: Any = None, **kwargs: Any) -> Iterator[Any]:
        self._check(query)
        return self._cursor.stream(query, params, **kwargs)

    def copy(self, statement: Any, params: Any = None, **kwargs: Any) -> Any:
        self._check(statement)
        return self._cursor.copy(statement, params, **kwargs)

    @property
    def connection(self) -> NoReturn:
        raise AodError(Reason.UNSUPPORTED, "the connection of an AoD db task is not exposed")

    def __getattr__(self, name: str) -> Any:
        return getattr(self._cursor, name)

    def __iter__(self) -> Iterator[Any]:
        return iter(self._cursor)

    def __enter__(self) -> ControlledCursor:
        return self

    def __exit__(self, *exc: object) -> None:
        self._cursor.close()

    def _check(self, query: Any) -> None:
        conn = self._owner._open()
        if isinstance(query, sql.Composable):
            text = query.as_string(conn)
        elif isinstance(query, bytes):
            text = query.decode(errors="replace")
        else:
            text = str(query)
        found = _TX_CONTROL.search(text)
        if found:
            raise AodError(
                Reason.UNSUPPORTED, f"{found.group(1).upper()} inside an AoD task"
            )


class PsycopgBinding:
    """Binding over psycopg 3 connections to PostgreSQL.

    FAKE: a new connection for V and for each W segment, without a pool.
    Every db task counts as a write until write detection is designed,
    which only costs extra W replay (§4.5).
    """

    accessor: Literal["sql_session", "cursor"] = "cursor"

    def __init__(
        self,
        conninfo: str,
        *,
        canon: Canonicalizer,
        requests: RequestManager,
        config: AodConfig,
    ) -> None:
        self._conninfo = conninfo
        self._canon = canon
        self._requests = requests
        self._config = config

    def begin(self, level: IsolationLevel, *, label: str) -> BusinessTx:
        conn = self._connect()
        try:
            conn.execute(_BEGIN[level.value])
            if level is IsolationLevel.REPEATABLE_READ:
                conn.execute(
                    sql.SQL("SET LOCAL lock_timeout = {}").format(
                        sql.Literal(int(self._config.w_lock_timeout_ms))
                    )
                )
                conn.execute(
                    sql.SQL("SET LOCAL statement_timeout = {}").format(
                        sql.Literal(int(self._config.w_statement_timeout_ms))
                    )
                )
        except Exception:
            conn.close()
            raise
        return PsycopgTx(label, level, connection=conn)

    def run_in_savepoint(
        self, tx: BusinessTx, call: TaskCall, runner: TaskRunner
    ) -> TaskResult:
        conn = _pg(tx).connection
        conn.execute(sql.SQL("SAVEPOINT {}").format(_TASK_SAVEPOINT))
        task_db = ControlledConnection(conn)
        try:
            value = runner(task_db)
            # §4.6. FAKE: the real binding restores each constraint's initial mode afterwards.
            conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
            payload = self._canon.result_bytes(value)
            conn.execute(sql.SQL("RELEASE SAVEPOINT {}").format(_TASK_SAVEPOINT))
        except (RoundSignal, AodError):
            _abort_task(conn)
            raise
        except Exception as exc:
            _abort_task(conn)
            sqlstate = sqlstate_of(exc)
            if sqlstate is not None and is_retryable_sqlstate(sqlstate):
                raise RetryableDbError(sqlstate, str(exc)) from exc
            return TaskResult(error=canonical_error(exc, sqlstate))
        finally:
            task_db._aod_close()
        return TaskResult(value=payload, wrote=True)

    def savepoint(self, tx: BusinessTx, name: str) -> None:
        _pg(tx).connection.execute(sql.SQL("SAVEPOINT {}").format(sql.Identifier(name)))

    def rollback_to_savepoint(self, tx: BusinessTx, name: str) -> None:
        _pg(tx).connection.execute(
            sql.SQL("ROLLBACK TO SAVEPOINT {}").format(sql.Identifier(name))
        )

    def rollback(self, tx: BusinessTx) -> None:
        pg_tx = _pg(tx)
        if not pg_tx.active:
            return
        pg_tx.active = False
        try:
            pg_tx.connection.execute("ROLLBACK")
        except Exception:
            pass  # closing the connection ends the transaction as well
        finally:
            pg_tx.connection.close()

    def rollback_confirmed(self, tx: BusinessTx) -> None:
        pg_tx = _pg(tx)
        if not pg_tx.active:
            return
        pg_tx.active = False
        try:
            pg_tx.connection.execute("ROLLBACK")
        except Exception as exc:
            raise AodError(
                Reason.UNKNOWN_OUTCOME, f"rollback of {pg_tx.label} not confirmed"
            ) from exc
        finally:
            pg_tx.connection.close()

    def commit(
        self,
        tx: BusinessTx,
        handle: RequestHandle,
        status: RequestStatus,
        outcome: Outcome,
        failure_reason: Optional[Reason] = None,
    ) -> None:
        pg_tx = _pg(tx)
        conn = pg_tx.connection
        try:
            self._requests.finalize_in(pg_tx, handle, status, outcome, failure_reason)
            _commit(conn)
        except AodError:
            raise
        except Exception as exc:
            broken = conn.broken
            self.rollback(pg_tx)
            sqlstate = sqlstate_of(exc)
            if sqlstate is not None and is_conflict_sqlstate(sqlstate):
                raise EndRound(sqlstate) from exc
            if broken:
                # FAKE: RESOLVING (§8.5) is not implemented; the outcome stays unknown.
                raise AodError(Reason.UNKNOWN_OUTCOME, "commit acknowledgement lost") from exc
            raise AodError(Reason.COMMIT_FAILED, str(exc), sqlstate=sqlstate) from exc
        pg_tx.active = False
        conn.close()
        for hook in pg_tx.after_commit:
            hook()

    def run_outside(self, isolation_level: str, runner: TaskRunner) -> Any:
        begin = _BEGIN.get(isolation_level.upper().replace("_", " "))
        if begin is None:
            raise AodError(Reason.UNSUPPORTED, f"isolation level {isolation_level!r}")
        with self._connect() as conn:
            conn.execute(begin)
            task_db = ControlledConnection(conn)
            try:
                result = runner(task_db)
            except BaseException:
                if not conn.broken:
                    conn.execute("ROLLBACK")
                raise
            finally:
                task_db._aod_close()
            _commit(conn)
            return result

    def migrate(self) -> None:
        """Create the aod_meta tables. FAKE: no versioned upgrades, grants or
        retention jobs yet (Appendix B)."""
        with self._connect() as conn:
            conn.execute(DDL)  # several statements; allowed without parameters

    def _connect(self) -> psycopg.Connection[Any]:
        return psycopg.connect(self._conninfo, autocommit=True)


def _commit(conn: psycopg.Connection[Any]) -> None:
    """COMMIT, refusing the silent ROLLBACK PostgreSQL answers when the
    transaction was already aborted."""
    if conn.execute("COMMIT").statusmessage != "COMMIT":
        raise AodError(Reason.COMMIT_FAILED, "the transaction was aborted; COMMIT rolled back")


def _abort_task(conn: psycopg.Connection[Any]) -> None:
    conn.execute(sql.SQL("ROLLBACK TO SAVEPOINT {}").format(_TASK_SAVEPOINT))
    conn.execute(sql.SQL("RELEASE SAVEPOINT {}").format(_TASK_SAVEPOINT))


def _pg(tx: BusinessTx) -> PsycopgTx:
    assert isinstance(tx, PsycopgTx), f"{tx.label} was not begun by PsycopgBinding"
    return tx
