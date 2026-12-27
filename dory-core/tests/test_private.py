"""Which earlier Data calls a private execution replays (RunWorkflow._exec_private,
DatabaseBinding.run_private): every one, as ExecPrivate says; with the setting
skip_read_only only those that left something in their transaction, rows they
changed or handles they bound.

The SQL functions count their executions: one when the workflow function
makes the call outside V, one in each V, and one more before each later Data
call outside V that replays it.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Callable

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

import dory
from dory._types import Call, CallKind
from support import Calls, Db, Events, data, reason, run


class Counted:
    """Data calls counted under their names."""

    def __init__(self, db: Db) -> None:
        self.runs: Counter[str] = Counter()
        self.read, self.insert, self.count = db.read, db.insert, db.count

    def __call__(self, name: str, fn: Callable[..., Any], *args: Any) -> Any:
        def counted(session: Session, *a: Any) -> Any:
            self.runs[name] += 1
            return fn(session, *a)

        return data(name, counted, *args)


@pytest.mark.parametrize("on", [False, True], ids=["all of them", "writers only"])
def test_reads_are_left_out(db: Db, on: bool) -> None:
    """Two reads, a write, a read. With skip_read_only only the write is
    executed again, before the last read, which sees its row."""
    db.put("b", 5)
    call = Counted(db)

    def workflow() -> list[int]:
        a, b = call("read_a", call.read, "order"), call("read_b", call.read, "b")
        call("insert", call.insert, 7)
        return [a, b, call("count", call.count)]

    assert run(db.dory(early_validation="off", skip_read_only=on), workflow) == [41, 5, 1]
    if on:
        assert call.runs == {"read_a": 2, "read_b": 2, "insert": 3, "count": 2}
    else:
        assert call.runs == {"read_a": 5, "read_b": 4, "insert": 3, "count": 2}
    assert db.orders() == [7]


def test_a_step_that_bound_a_handle_is_executed_again(db: Db) -> None:
    """It changed no row, but the later calls may read the handle: each
    finds the value its own transaction read."""
    call = Counted(db)
    later = Calls(lambda: db.add("order", 9))

    def bind(session: Session) -> str:
        dory.bind("n_1", call.read(session, "order"))
        return "n_1"

    def workflow() -> int:
        call("bind", bind)
        call("count", call.count)
        reason("later", later)
        return int(call("use", lambda session: dory.bound("n_1")))

    assert run(db.dory(early_validation="off"), workflow) == 50
    assert call.runs == {"bind": 4, "count": 2, "use": 2}


def test_what_counts_as_a_write(db: Db) -> None:
    """What a call leaves (Result.left), measured in a private
    transaction. A read in a savepoint of the call's own, a row lock, an
    update of no row and an error leave nothing; a change of rows does,
    also one in such a savepoint."""
    d = db.dory(skip_read_only=True)
    counter = db.t("counter")
    ran: list[Any] = []

    def left(statement: str, how: str = "") -> Any:
        def sql(session: Session, input: Any) -> str:
            if how:
                savepoint = session.begin_nested()
                session.execute(sa.text(statement))
                savepoint.rollback() if how == "rollback" else savepoint.commit()
            else:
                session.execute(sa.text(statement))
            return "done"

        call = Call(0, "call", CallKind.DATA, b"", lambda: sql(dory.sql_session(), None), 1)
        [result] = d._db.run_private([call], {0})
        ran.append(result.error is not None)
        return result.left

    read, update = f"SELECT n FROM {counter}", f"UPDATE {counter} SET n = n + 1 WHERE name = 'order'"
    assert left(read) is False
    assert left(read, "commit") is False
    assert left(read, "rollback") is False
    assert left(update.replace("'order'", "'none'")) is False
    assert left(update) is True
    assert left(update, "commit") is True
    assert left(f"DELETE FROM {counter}") is True
    assert not any(ran)
    if db.backend == "postgresql":
        assert left(f"{read} WHERE name = 'order' FOR UPDATE") is False
        assert left(f"TRUNCATE {counter}") is True
        assert left("CREATE TEMP TABLE made_by_a_call (n INT)") is True
    if db.backend == "mssql":
        assert left(f"SELECT n FROM {counter} WITH (UPDLOCK) WHERE name = 'order'") is False
    if db.backend != "mssql":  # there an error of this kind ends the transaction
        assert left("SELECT nothing FROM nowhere") is False and ran[-1]
    assert db.value("order") == 41


def test_after_a_deviation_v_s_steps_are_measured_once(db: Db, events: Events) -> None:
    """Repair takes the results V gave, and V does not measure. The first
    db call it executes runs all the earlier ones again and learns that they
    only read; the next one leaves them out."""
    db.put("b", 5)
    call = Counted(db)
    model = Calls(lambda: db.add("order", 1))

    def workflow() -> list[int]:
        a, b = call("read_a", call.read, "order"), call("read_b", call.read, "b")
        reason("model", model, a)
        c, d = call("count", call.count), call("again", call.count)
        call("insert", call.insert, 7)
        return [a, b, c, d]

    assert run(db.dory(early_validation="off"), workflow) == [42, 5, 0, 0]
    assert model.n == 2 and events.count("REPAIR claim") == 2
    # read_b: speculate, the first V, once in repair before count, V. read_a
    # once more: the first V begins again there, since it changed.
    # count, again: speculate, repair, V. insert the same.
    assert call.runs == {"read_a": 5, "read_b": 4, "count": 3, "again": 3, "insert": 3}


def test_a_step_that_writes_only_in_v(db: Db) -> None:
    """It read only when it was measured, so the count after it did not see
    a row; in V it writes one, since the data changed. No request holds
    either, and V commits what it saw."""
    call = Counted(db)
    model = Calls(lambda: db.add("order", 100))

    def maybe(session: Session) -> bool:
        if call.read(session, "order") < 100:
            return False
        call.insert(session, 1)
        return True

    def workflow() -> list[Any]:
        wrote = call("maybe", maybe)
        reason("model", model, "x")
        return [wrote, call("count", call.count)]

    assert run(db.dory(early_validation="off"), workflow) == [True, 1]
    assert model.n == 1 and db.orders() == [1]


@pytest.mark.parametrize("early", ["observe", "repair"])
def test_with_early_validation(db: Db, events: Events, early: str) -> None:
    """The two settings together. A replay that is compared executes the read
    too, which another one would leave out, and finds it changed. "repair" asks
    the model again before any V; "observe" leaves it to V."""
    if db.backend == "sqlite":
        pytest.skip("PostgreSQL and SQL Server only")
    call = Counted(db)
    model = Calls(lambda: db.add("order", 1))

    def workflow() -> int:
        n = call("read", call.read, "order")
        reason("model", model, n)
        call("insert", call.insert, 7)
        return n

    assert run(db.dory(skip_read_only=True, early_validation=early), workflow) == 42
    assert events.count(r"SPECULATE early miss 0:read: recorded 41, now 42") == 1
    assert model.n == 2
    if early == "repair":
        # read: speculate, the insert's replay, repair, its insert's replay, V.
        # insert: repair, V.
        assert events.count("VALIDATE begin V") == 1
        assert call.runs == {"read": 5, "insert": 2}
    else:
        # read: speculate, the insert's replay, V, V again since it changed, the
        # replay in the repair, V. insert: speculate, repair, V: the first V
        # ended at the model's request.
        assert events.count("VALIDATE begin V") == 3
        assert call.runs == {"read": 6, "insert": 3}


def test_without_counts_nothing_is_left_out(db: Db) -> None:
    """Where the database cannot be asked what a call wrote, every call
    counts as one that did."""
    call = Counted(db)
    d = db.dory(skip_read_only=True)
    d._db._counts_writes = False  # asked, and the answer was no

    def workflow() -> int:
        call("read", call.read, "order")
        return int(call("count", call.count))

    assert run(d, workflow) == 0
    assert call.runs == {"read": 3, "count": 2}


def test_track_counts_off(db: Db) -> None:
    """PostgreSQL with track_counts off counts 0 for every call: Dory
    notices and leaves nothing out."""
    if db.backend != "postgresql":
        pytest.skip("PostgreSQL only")
    if not db.scalar("SELECT rolsuper FROM pg_roles WHERE rolname = current_user"):
        pytest.skip("only a superuser may set track_counts")
    d = db.dory(
        skip_read_only=True, engine_kwargs={"connect_args": {"options": "-c track_counts=off"}}
    )
    call = Counted(db)

    def workflow() -> int:
        call("insert", call.insert, 7)
        return int(call("count", call.count))

    assert run(d, workflow) == 1
    assert not d._db.counts_writes() and call.runs["insert"] == 3
