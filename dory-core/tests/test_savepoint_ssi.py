"""A premise of the core on PostgreSQL.

A Data call that fails in V is rolled back to its savepoint, and its error is
its result. That is correct only if the reads the call made before the
rollback still count as V's SIREAD dependencies: otherwise a concurrent
transaction could change what the call read and both could commit.

Each case builds the classic write skew. V reads x (how depends on the case)
and writes y; a concurrent transaction T reads y and writes x. When V's read
of x counts, the two form a dangerous structure and one of them fails with
40001; when V never reads x, both commit.
"""

from __future__ import annotations

from typing import Callable, Optional

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import Connection

from support import Db


def _sqlstate(exc: BaseException) -> Optional[str]:
    orig = getattr(exc, "orig", None)
    return getattr(orig, "sqlstate", None)


def read_x_in_v(conn: Connection, schema: str) -> None:
    conn.exec_driver_sql(f"SELECT count(*) FROM {schema}.x").scalar_one()


def read_none(conn: Connection, schema: str) -> None:
    pass


def read_in_savepoint_rolled_back(conn: Connection, schema: str) -> None:
    sp = conn.begin_nested()
    read_x_in_v(conn, schema)
    sp.rollback()


def read_in_savepoint_then_error(conn: Connection, schema: str) -> None:
    """The case Dory relies on: a Data call reads, then fails, and V rolls back
    to the call's savepoint."""
    sp = conn.begin_nested()
    read_x_in_v(conn, schema)
    with pytest.raises(sa.exc.DBAPIError) as info:
        conn.exec_driver_sql("SELECT 1 / 0")
    assert _sqlstate(info.value) == "22012"
    sp.rollback()


def read_in_savepoint_released(conn: Connection, schema: str) -> None:
    sp = conn.begin_nested()
    read_x_in_v(conn, schema)
    sp.commit()


CASES: dict[str, tuple[Callable[[Connection, str], None], bool]] = {
    # name: (how V reads x, whether a 40001 is expected)
    "no read": (read_none, False),
    "read in V": (read_x_in_v, True),
    "read in a savepoint, rolled back": (read_in_savepoint_rolled_back, True),
    "read in a savepoint, error, rolled back": (read_in_savepoint_then_error, True),
    "read in a savepoint, released": (read_in_savepoint_released, True),
}


@pytest.mark.parametrize("case", list(CASES))
def test_reads_before_rollback_to_savepoint_still_conflict(db: Db, case: str) -> None:
    if db.backend != "postgresql":
        pytest.skip("PostgreSQL's predicate locks")
    engine, schema = db.engine, db.schema
    assert schema is not None
    read_x, conflict_expected = CASES[case]
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {schema}.x (k text PRIMARY KEY, v int)")
        conn.exec_driver_sql(f"CREATE TABLE {schema}.y (k text PRIMARY KEY, v int)")
        conn.exec_driver_sql(f"INSERT INTO {schema}.x VALUES ('a', 1)")
        conn.exec_driver_sql(f"INSERT INTO {schema}.y VALUES ('a', 1)")

    v = engine.connect().execution_options(isolation_level="SERIALIZABLE")
    t = engine.connect().execution_options(isolation_level="SERIALIZABLE")
    failures: list[str] = []

    def step(who: str, fn: Callable[[], object]) -> bool:
        try:
            fn()
            return True
        except sa.exc.DBAPIError as exc:
            assert _sqlstate(exc) == "40001", exc
            failures.append(who)
            return False

    try:
        v_tx = v.begin()
        read_x(v, schema)                                                    # V reads x (or not)
        t_tx = t.begin()
        t.exec_driver_sql(f"SELECT count(*) FROM {schema}.y").scalar_one()   # T reads y
        t.exec_driver_sql(f"INSERT INTO {schema}.x VALUES ('t', 1)")        # T writes x
        v_ok = step("V", lambda: v.exec_driver_sql(f"INSERT INTO {schema}.y VALUES ('v', 1)"))
        step("T", t_tx.commit)
        if v_ok:
            step("V", v_tx.commit)
    finally:
        v.close()
        t.close()

    if conflict_expected:
        assert len(failures) == 1, failures
    else:
        assert failures == []
