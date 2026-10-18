"""Database binding: the only component that opens and ends business
transactions (design §2.4, §4.6, §8.3). Each implementation lives in its own
module, so only the driver in use is imported:

    SqlAlchemyBinding  _sqlalchemy_binding.py  AoD(engine=...)    aod.sql_session()
    PsycopgBinding     _psycopg_binding.py     AoD(conninfo=...)  aod.cursor()
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Optional, Protocol

from ._errors import CanonicalError, Reason
from ._types import (
    IsolationLevel,
    Outcome,
    RequestHandle,
    RequestStatus,
    TaskCall,
    TaskResult,
)

# Runs the task function with the binding's db handle bound: a
# ControlledSession or a ControlledConnection (supplied by PhaseContext).
TaskRunner = Callable[[Any], Any]

_CONFLICT = frozenset({"40001", "40P01"})
_TIMING = frozenset({"55P03", "57014"})


def is_retryable_sqlstate(sqlstate: str) -> bool:
    """Not task results: they end the round (§4.6)."""
    return sqlstate in _CONFLICT or sqlstate in _TIMING or sqlstate.startswith("53")


def is_conflict_sqlstate(sqlstate: str) -> bool:
    return sqlstate in _CONFLICT


@dataclass(eq=False)
class BusinessTx:
    """One physical business transaction: V or a W segment. Each binding
    subclasses it with its driver's connection objects."""

    label: str  # "V", "W1", "W2", ...
    level: IsolationLevel
    after_commit: list[Callable[[], None]] = field(default_factory=list)
    active: bool = True


class DatabaseBinding(Protocol):
    # How a db task reaches the database: aod.sql_session() or aod.cursor().
    accessor: Literal["sql_session", "cursor"]

    def begin(self, level: IsolationLevel, *, label: str) -> BusinessTx: ...

    def run_in_savepoint(
        self, tx: BusinessTx, call: TaskCall, runner: TaskRunner
    ) -> TaskResult:
        """Run one db task in its own savepoint. Task errors roll back the
        savepoint and come back as error results; conflict and timing errors
        raise RetryableDbError (§4.6)."""
        ...

    def savepoint(self, tx: BusinessTx, name: str) -> None: ...

    def rollback_to_savepoint(self, tx: BusinessTx, name: str) -> None: ...

    def rollback(self, tx: BusinessTx) -> None:
        """Best-effort rollback (W segments, abandoned V)."""
        ...

    def rollback_confirmed(self, tx: BusinessTx) -> None:
        """Roll V back before a real compute; raise UNKNOWN_OUTCOME when the
        rollback cannot be confirmed (§4.4, §8.5)."""
        ...

    def commit(
        self,
        tx: BusinessTx,
        handle: RequestHandle,
        status: RequestStatus,
        outcome: Outcome,
        failure_reason: Optional[Reason] = None,
    ) -> None:
        """Check epoch, write the terminal state and COMMIT, all in V (§8.3)."""
        ...

    def run_outside(self, isolation_level: str, runner: TaskRunner) -> Any:
        """A db task called outside an AoD transaction: a transaction of its
        own at isolation_level, committed when runner returns."""
        ...

    def migrate(self) -> None: ...


def sqlstate_of(exc: BaseException) -> Optional[str]:
    orig = getattr(exc, "orig", None) or exc  # SQLAlchemy wraps the driver error
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if code:
        return str(code)
    if "database is locked" in str(orig):  # FAKE: SQLite stand-in for 55P03
        return "55P03"
    return None


def canonical_error(exc: BaseException, sqlstate: Optional[str]) -> CanonicalError:
    """Only stable PostgreSQL error fields; no pids, timestamps or driver objects (§3.4)."""
    orig = getattr(exc, "orig", None) or exc
    diag = getattr(orig, "diag", None)
    text = str(orig).strip()
    message = getattr(diag, "message_primary", None) or (
        text.splitlines()[0] if text else type(orig).__name__
    )
    return CanonicalError(
        category=type(orig).__name__,
        sqlstate=sqlstate,
        constraint=getattr(diag, "constraint_name", None),
        object_name=getattr(diag, "table_name", None),
        message=message,
    )
