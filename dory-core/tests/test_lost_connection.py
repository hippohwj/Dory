"""The network goes while V is open, before its COMMIT. The server may keep V's
session, and with it every lock V took, on which the next V would wait. Dory
ends that session (PostgreSQL) before the next V, or repair, begins.

The tests take the connection away from the driver alone: its socket is
replaced by a closed one, and the server's end stays open. What becomes of a
connection lost at COMMIT is in dory-dbos/tests/test_resolving.py.
"""

from __future__ import annotations

import os
import socket
from collections.abc import Iterator
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

import dory
from dory import DoryError, Reason
from dory._binding import DatabaseBinding
from dory._postgresql import PostgreSQLBinding
from support import ALGORITHM_1, Calls, Db, Events, data, reason, run


class Network:
    """The Vs begun, and the server's ends of the connections that were cut."""

    def __init__(self) -> None:
        self.vs: list[Any] = []
        self.kept: list[int] = []

    def cut(self) -> None:
        """The driver finds the last V's connection closed; the server does not."""
        fd = self.vs[-1].connection.connection.dbapi_connection.fileno()
        self.kept.append(os.dup(fd))
        ours, theirs = socket.socketpair()
        theirs.close()
        os.dup2(ours.fileno(), fd)
        ours.close()

    def hang_up(self) -> None:
        """The server notices."""
        while self.kept:
            os.close(self.kept.pop())


@pytest.fixture
def network(db: Db, monkeypatch: pytest.MonkeyPatch) -> Iterator[Network]:
    if db.backend != "postgresql":
        pytest.skip("cuts libpq's socket")
    this, begin = Network(), DatabaseBinding.begin

    def begins(self: DatabaseBinding, *, private: bool = False, calls: Any = ()) -> Any:
        tx = begin(self, private=private, calls=calls)
        if not private:
            this.vs.append(tx)
        return tx

    monkeypatch.setattr(DatabaseBinding, "begin", begins)
    try:
        yield this
    finally:
        this.hang_up()


def cut_at_rollback(network: Network, monkeypatch: pytest.MonkeyPatch, nth: int) -> None:
    """The network goes at the ROLLBACK of the nth V."""
    roll_back = DatabaseBinding._roll_back

    def cuts(self: DatabaseBinding, tx: Any) -> bool:
        if len(network.vs) == nth and tx is network.vs[-1] and not network.kept:
            network.cut()
        return roll_back(self, tx)

    monkeypatch.setattr(DatabaseBinding, "_roll_back", cuts)


def sessions(db: Db, v: Any) -> int:
    """How many sessions the server has for that V: 1 or 0."""
    pid, started = v.backend
    return int(db.scalar(
        "SELECT count(*) FROM pg_stat_activity WHERE pid = :pid AND backend_start = :started",
        pid=pid, started=started,
    ))


class Workflow:
    """Writes a row, so that V holds its lock, then reads another, which others
    change while the LLM answers."""

    def __init__(self, db: Db, asks: bool = True) -> None:
        self.db, self.asks = db, asks
        db.put("stock", 10)
        self.llm = Calls(lambda: db.add("stock", -2))

    def __call__(self) -> int:
        data("next", self.next)
        n = int(data("read", self.db.read, "stock"))
        reason("llm", self.llm, n if self.asks else "the same")
        return n

    def next(self, session: Session) -> None:
        session.execute(sa.text(f"UPDATE {self.db.t('counter')} SET n = n + 1 WHERE name = 'order'"))


# Without early validation, which finds a change before V where it can.
SETTINGS: dict[str, Any] = {**ALGORITHM_1, "deadline_seconds": 8.0}


def test_v_met_another_result_and_its_rollback_is_lost(
    db: Db, network: Network, monkeypatch: pytest.MonkeyPatch, events: Events
) -> None:
    """The V that skipped the glue code. The next one writes the same row."""
    cut_at_rollback(network, monkeypatch, 1)
    workflow = Workflow(db, asks=False)
    assert run(db.dory(**SETTINGS), workflow) == 8
    assert len(network.kept) == 1 and sessions(db, network.vs[0]) == 0
    assert len(network.vs) == 2 and events.count("VALIDATE another result: roll back V") == 1
    assert workflow.llm.n == 1 and db.value("order") == 42


@pytest.mark.parametrize("nth", [1, 2])
def test_a_deviation_and_a_lost_rollback(
    db: Db, network: Network, monkeypatch: pytest.MonkeyPatch, events: Events, nth: int
) -> None:
    """The first V skips the glue code and meets another result, the second
    runs the function and meets the deviation, the third commits."""
    cut_at_rollback(network, monkeypatch, nth)
    workflow = Workflow(db)
    assert run(db.dory(**SETTINGS), workflow) == 8
    assert len(network.kept) == 1 and sessions(db, network.vs[nth - 1]) == 0
    assert len(network.vs) == 3 and events.count("VALIDATE deviation at call 2") == 1
    assert workflow.llm.n == 2 and db.value("order") == 42


def test_the_connection_goes_during_a_statement_of_v(db: Db, network: Network, events: Events) -> None:
    """V has written the row; its next statement finds the connection gone.
    That is a V the database aborted: it runs again on the same trace."""
    workflow = Workflow(db)

    def read(session: Session, name: str) -> int:
        now = dory.current()
        if now is not None and now.in_v and not network.kept:
            network.cut()
        return db.read(session, name)

    llm = Calls()

    def places() -> int:
        data("next", workflow.next)
        return int(reason("llm", llm, data("read", read, "stock")))

    assert run(db.dory(**SETTINGS), places) == 10
    assert len(network.kept) == 1 and sessions(db, network.vs[0]) == 0
    assert len(network.vs) == 2 and events.count("VALIDATE 08006: validate again") == 1
    assert llm.n == 1 and db.value("order") == 42


def test_a_call_failed_and_the_connection_with_it(db: Db, network: Network) -> None:
    """The callback raises an error of its own in V, and the rollback to its
    savepoint finds the connection gone. No statement is left that would say
    so before the changed request: the rollback of V must not count as
    confirmed then."""
    workflow = Workflow(db)

    def read(session: Session) -> int:
        n = db.read(session, "stock")
        now = dory.current()
        if now is not None and now.in_v and n == 8 and not network.kept:
            network.cut()
            raise ValueError("only 8 left")
        return n

    def places() -> Any:
        data("next", workflow.next)
        try:
            n = data("read", read)
        except dory.DataCallError:
            n = -1
        return reason("llm", workflow.llm, n)

    assert run(db.dory(**SETTINGS), places) == 8
    assert len(network.kept) == 1 and sessions(db, network.vs[0]) == 0
    assert db.value("order") == 42


@pytest.mark.parametrize("nth", [1, 2])
def test_the_session_cannot_be_ended(
    db: Db, network: Network, monkeypatch: pytest.MonkeyPatch, nth: int
) -> None:
    """Before another V Dory goes on all the same: the lost V cannot commit.
    Before a repair, which calls an LLM, the workflow ends."""
    cut_at_rollback(network, monkeypatch, nth)

    def cannot(self: PostgreSQLBinding, v: Any) -> bool:
        network.hang_up()  # or the next V would wait for the row
        return False

    monkeypatch.setattr(PostgreSQLBinding, "_end_session", cannot)
    workflow = Workflow(db)
    if nth == 1:
        assert run(db.dory(**SETTINGS), workflow) == 8 and db.value("order") == 42
    else:
        with pytest.raises(DoryError) as failed:
            run(db.dory(**SETTINGS), workflow)
        assert failed.value.reason is Reason.UNKNOWN_OUTCOME
        assert workflow.llm.n == 1 and db.value("order") == 41


def test_a_v_that_kept_its_connection_is_only_rolled_back(
    db: Db, network: Network, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[Any] = []
    monkeypatch.setattr(PostgreSQLBinding, "_end_session", lambda self, v: asked.append(v))
    assert run(db.dory(**SETTINGS), Workflow(db)) == 8
    assert len(network.vs) == 3 and asked == []
