"""The database's errors as Dory reads them: which are a conflict, a timing
error or a lost connection, after which a transaction is run again, and which
are the result of a Data call. They are PostgreSQL's SQLSTATEs; a binding whose
driver reports errors in another way says how they come as these
(register_driver)."""

from __future__ import annotations

from typing import Optional

import sqlalchemy as sa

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


class Driver:
    """How a driver's errors are read. This one reads an exception that has its
    SQLSTATE, as psycopg's have, and any other exception."""

    def sqlstate(self, orig: BaseException, invalidated: bool) -> Optional[str]:
        """invalidated: SQLAlchemy took the error for a lost connection."""
        code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
        if code:
            return str(code)
        return CONNECTION_LOST if invalidated else None

    def canonical_error(self, orig: BaseException, sqlstate: Optional[str]) -> CanonicalError:
        """Only stable fields; no pids, timestamps or driver objects."""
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


_ANY = Driver()
_drivers: dict[str, Driver] = {}


def register_driver(module: str, driver: Driver) -> None:
    """The errors whose class is of this Python package are read by driver."""
    _drivers[module] = driver


def _driver_of(orig: BaseException) -> Driver:
    return _drivers.get(type(orig).__module__.partition(".")[0], _ANY)


def sqlstate_of(exc: BaseException) -> Optional[str]:
    orig = getattr(exc, "orig", None) or exc  # SQLAlchemy wraps the driver's error
    invalidated = isinstance(exc, sa.exc.DBAPIError) and exc.connection_invalidated
    return _driver_of(orig).sqlstate(orig, invalidated)


def canonical_error(exc: BaseException, sqlstate: Optional[str]) -> CanonicalError:
    orig = getattr(exc, "orig", None) or exc
    return _driver_of(orig).canonical_error(orig, sqlstate)
