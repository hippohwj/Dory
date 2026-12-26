"""The database's errors as Dory reads them: which are a conflict, a timing
error or a lost connection, after which a transaction is run again, and which
are the result of a Data call. PostgreSQL's SQLSTATEs; SQL Server's error
numbers come as these (_mssql.py)."""

from __future__ import annotations

from typing import Optional

import sqlalchemy as sa

from . import _mssql as mssql
from ._errors import CanonicalError

DEADLOCK = "40P01"
CONFLICT = frozenset({"40001", DEADLOCK})  # serialization_failure
LOCK_TIMEOUT = "55P03"  # lock_not_available: a lock wait given up
_TIMING = frozenset({LOCK_TIMEOUT, "57014"})
# The server went away: admin_shutdown, crash_shutdown, cannot_connect_now.
_SHUTDOWN = frozenset({"57P01", "57P02", "57P03"})
# A lost connection the driver reports without a SQLSTATE (connection_failure).
CONNECTION_LOST = "08006"


def is_retryable_sqlstate(sqlstate: str) -> bool:
    """Not results of a call: they abort V, and a private transaction is run
    again. Besides conflicts and timeouts these are resource errors (class
    53) and a lost connection (class 08)."""
    return (
        sqlstate in CONFLICT
        or sqlstate in _TIMING
        or sqlstate in _SHUTDOWN
        or sqlstate.startswith(("53", "08"))
    )


def sqlstate_of(exc: BaseException) -> Optional[str]:
    orig = getattr(exc, "orig", None) or exc  # SQLAlchemy wraps the driver error
    if mssql.is_driver_error(orig):
        # SQL Server: by its error number, under the SQLSTATEs used here.
        code = mssql.sqlstate(orig)
        if isinstance(exc, sa.exc.DBAPIError) and exc.connection_invalidated:
            if not (code and is_retryable_sqlstate(code)):
                return CONNECTION_LOST
        return code
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if code:
        return str(code)
    if isinstance(exc, sa.exc.DBAPIError) and exc.connection_invalidated:
        return CONNECTION_LOST
    if "database is locked" in str(orig):  # FAKE: SQLite stand-in for 55P03
        return LOCK_TIMEOUT
    return None


def canonical_error(exc: BaseException, sqlstate: Optional[str]) -> CanonicalError:
    """Only stable PostgreSQL error fields; no pids, timestamps or driver objects.
    From SQL Server, the server's message with its error number."""
    orig = getattr(exc, "orig", None) or exc
    if mssql.is_driver_error(orig):
        return mssql.canonical_error(orig, sqlstate)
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
