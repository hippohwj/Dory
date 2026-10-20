"""P3: the controlled session of a db step (design Appendix A.3, §4.6).

A db step's function gets ds.sql_session(), a session on its savepoint.
Ending or reconfiguring Dory's transaction is refused, even when the
function catches the refusal; savepoints inside the step's own, close(),
and ORM writes work as usual. The tests run on SQLite and PostgreSQL unless
they say otherwise.
"""

from __future__ import annotations

import uuid
from typing import Any, Callable

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from conftest import Business
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from dbos._dory._errors import DoryError, Reason, StepError


def make_table(business: Business, name: str, ddl: str) -> str:
    table = f"{business.prefix}{name}"
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {table} ({ddl})")
    return table


def rows(business: Business, table: str) -> list[Any]:
    with business.engine.connect() as conn:
        return [r[0] for r in conn.exec_driver_sql(f"SELECT k FROM {table} ORDER BY k")]


def new_id() -> str:
    return f"wf-{uuid.uuid4().hex[:8]}"


VIOLATIONS: dict[str, Callable[[Session], Any]] = {
    "Session.commit": lambda s: s.commit(),
    "Session.rollback": lambda s: s.rollback(),
    "Session.begin": lambda s: s.begin(),
    "Session.invalidate": lambda s: s.invalidate(),
    "Connection.commit": lambda s: s.connection().commit(),
    "Connection.rollback": lambda s: s.connection().rollback(),
    "Connection.get_transaction": lambda s: s.connection().get_transaction(),
    "DBAPI connection": lambda s: s.connection().connection,
    "engine": lambda s: s.connection().engine,
    "isolation level of connection()": lambda s: s.connection(
        execution_options={"isolation_level": "READ COMMITTED"}
    ),
    "isolation level of execute()": lambda s: s.execute(
        sa.text("SELECT 1"), execution_options={"isolation_level": "READ COMMITTED"}
    ),
    # Not refused when called, found when the step returns:
    "begin_nested() left open": lambda s: s.begin_nested(),
    "COMMIT in SQL": lambda s: s.execute(sa.text("COMMIT")),
}


@pytest.mark.parametrize("violation", VIOLATIONS)
def test_ending_or_reconfiguring_the_transaction_fails_the_workflow(
    dbos: None, business: Business, violation: str
) -> None:
    table = make_table(business, "notes", "k text PRIMARY KEY")
    ds = SQLAlchemyDatasource.create(business.url)

    @ds.transaction()
    def write(key: str) -> None:
        ds.sql_session().execute(sa.text(f"INSERT INTO {table} VALUES (:k)"), {"k": key})

    @ds.transaction()
    def misbehave() -> None:
        try:
            VIOLATIONS[violation](ds.sql_session())
        except Exception:
            pass  # the step fails all the same

    @DBOS.workflow(dory=True)
    def notes() -> str:
        write("before")
        misbehave()
        return "done"

    DBOS.launch()
    with SetWorkflowID(new_id()), pytest.raises(DoryError) as info:
        notes()
    assert info.value.reason is Reason.UNSUPPORTED
    if violation == "COMMIT in SQL":
        # The COMMIT ran in prepare, after the step outside V had re-executed
        # write("before"): that write is committed. Dory parses no SQL, so it
        # can only find the ended transaction afterwards (Appendix A.3).
        assert rows(business, table) == ["before"]
    else:
        assert rows(business, table) == []


def test_a_refusal_the_function_does_not_catch(dbos: None, business: Business) -> None:
    ds = SQLAlchemyDatasource.create(business.url)

    @ds.transaction()
    def commit_early() -> None:
        ds.sql_session().commit()

    @DBOS.workflow(dory=True)
    def wf() -> None:
        commit_early()

    DBOS.launch()
    with SetWorkflowID(new_id()), pytest.raises(DoryError) as info:
        wf()
    assert info.value.reason is Reason.UNSUPPORTED
    assert "Session.commit()" in str(info.value)


def test_savepoints_inside_the_step_and_close(dbos: None, business: Business) -> None:
    table = make_table(business, "notes", "k text PRIMARY KEY")
    ds = SQLAlchemyDatasource.create(business.url)
    insert = sa.text(f"INSERT INTO {table} VALUES (:k)")

    @ds.transaction()
    def write_notes() -> list[str]:
        s = ds.sql_session()
        s.execute(insert, {"k": "a"})
        nested = s.begin_nested()
        s.execute(insert, {"k": "b"})
        nested.rollback()
        with s.begin_nested():
            s.execute(insert, {"k": "c"})
        conn = s.connection()
        inner = conn.begin_nested()
        conn.execute(insert, {"k": "d"})
        inner.rollback()
        conn.close()  # the logical handle only
        s.close()  # likewise: the step's savepoint stays open
        s.execute(insert, {"k": "e"})
        return [r[0] for r in s.execute(sa.text(f"SELECT k FROM {table} ORDER BY k"))]

    @DBOS.workflow(dory=True)
    def wf() -> list[str]:
        return write_notes()

    DBOS.launch()
    with SetWorkflowID(new_id()):
        assert wf() == ["a", "c", "e"]
    assert rows(business, table) == ["a", "c", "e"]


def test_orm_writes_are_flushed_and_entities_stay_in_their_step(
    dbos: None, business: Business
) -> None:
    schema = business.prefix.rstrip(".") or None
    make_table(business, "orm_notes", "k text PRIMARY KEY")

    class Base(DeclarativeBase):
        pass

    class Note(Base):
        __tablename__ = "orm_notes"
        __table_args__ = {"schema": schema}
        k: Mapped[str] = mapped_column(primary_key=True)

    ds = SQLAlchemyDatasource.create(business.url)

    @ds.transaction()
    def add_note(key: str) -> None:
        ds.sql_session().add(Note(k=key))  # no flush: Dory flushes before the step returns

    @ds.transaction()
    def count_notes() -> int:
        return int(ds.sql_session().scalar(sa.select(sa.func.count()).select_from(Note)) or 0)

    @ds.transaction()
    def get_note(key: str) -> Any:
        return ds.sql_session().get(Note, key)

    @DBOS.workflow(dory=True)
    def add() -> int:
        add_note("n1")
        return count_notes()

    @DBOS.workflow(dory=True)
    def leak() -> Any:
        return get_note("n1")

    DBOS.launch()
    with SetWorkflowID(new_id()):
        assert add() == 1
    with business.engine.connect() as conn:
        assert conn.exec_driver_sql(f"SELECT k FROM {business.prefix}orm_notes").all() == [("n1",)]
    with SetWorkflowID(new_id()), pytest.raises(DoryError) as info:
        leak()
    assert info.value.reason is Reason.UNSUPPORTED


def test_deferred_constraints_are_checked_per_step_and_keep_their_mode(
    pg_dbos: None, pg_business: Business
) -> None:
    """PostgreSQL only: SQLite checks deferred constraints at COMMIT."""
    business = pg_business
    parent = make_table(business, "parent", "k text PRIMARY KEY")
    child = make_table(
        business,
        "child",
        f"k text PRIMARY KEY, parent_k text REFERENCES {parent} DEFERRABLE INITIALLY DEFERRED",
    )
    ds = SQLAlchemyDatasource.create(business.url)

    @ds.transaction()
    def add_family(c: str, p: str) -> None:
        s = ds.sql_session()
        # The child first: valid only because the foreign key is deferred
        # until the step returns, in this step as in the step before it.
        s.execute(sa.text(f"INSERT INTO {child} VALUES (:c, :p)"), {"c": c, "p": p})
        s.execute(sa.text(f"INSERT INTO {parent} VALUES (:p)"), {"p": p})

    @ds.transaction()
    def add_orphan(c: str) -> None:
        ds.sql_session().execute(sa.text(f"INSERT INTO {child} VALUES (:c, 'nobody')"), {"c": c})

    @DBOS.workflow(dory=True)
    def families() -> str:
        add_family("c1", "p1")
        add_family("c2", "p2")
        try:
            add_orphan("c3")
        except StepError as exc:  # checked when the step returns, not at COMMIT
            return str(exc.sqlstate)
        return "no error"

    DBOS.launch()
    with SetWorkflowID(new_id()):
        assert families() == "23503"
    assert rows(business, parent) == ["p1", "p2"]
    assert rows(business, child) == ["c1", "c2"]


def test_a_lost_connection_is_not_a_step_result(pg_dbos: None, pg_business: Business) -> None:
    """PostgreSQL only. The first execution of the db step loses its
    connection (57P01): outside V that is tried again, not recorded."""
    ds = SQLAlchemyDatasource.create(pg_business.url)
    kills: list[int] = []

    @ds.transaction()
    def read_answer() -> int:
        s = ds.sql_session()
        if not kills:
            kills.append(1)
            s.execute(sa.text("SELECT pg_terminate_backend(pg_backend_pid())"))
        return int(s.execute(sa.text("SELECT 42")).scalar_one())

    @DBOS.workflow(dory=True)
    def wf() -> int:
        return read_answer()

    DBOS.launch()
    with SetWorkflowID(new_id()):
        assert wf() == 42
    assert kills == [1]
