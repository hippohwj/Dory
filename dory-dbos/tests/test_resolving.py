"""When Dory cannot tell whether V committed (design §8.5). PostgreSQL only:
the in-memory store of SQLite cannot tell what happened.

RESOLVING after the acknowledgement of V's COMMIT is lost: Dory ends V's
session on the server if it is still open, which commits it if it ran
COMMIT and rolls it back otherwise, then reads the workflow's row. A V whose
rollback after a deviation is not confirmed is ended the same way. When the
outcome stays unknown, DBOS leaves the workflow PENDING and runs it again
under the same workflow ID, which returns the committed outcome or commits
once."""

from __future__ import annotations

import dataclasses
import threading
import time
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any, Iterator

import pytest
import sqlalchemy as sa

from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from dory._binding import _LIFT_GUARD, BusinessTx, DatabaseBinding
from dory._errors import DoryError, Reason
from dory._status import PostgresWorkflowStatusManager
from dory._types import Outcome, WorkflowStatus

from conftest import system_database
from test_workflow_status import init, make


def test_resolve_waits_for_the_lost_v_and_reads_its_outcome(
    engine: sa.Engine, database_url: str
) -> None:
    s = make(engine, database_url)
    for commits in (True, False):
        wid = f"wf-{commits}"
        e = init(s, wid, "x1")
        v = s.binding.begin()
        s.status.update_outcome_in(v, e, WorkflowStatus.SUCCESS, Outcome("output", b"7"), None)
        result: list[Any] = []
        t = threading.Thread(target=lambda: result.append(s.status.resolve_commit(e)))
        t.start()
        time.sleep(0.3)
        assert result == []  # V still holds the row, so resolve waits
        if commits:
            v.connection.exec_driver_sql(_LIFT_GUARD)  # as DatabaseBinding.commit does
            v.transaction.commit()
        else:
            v.transaction.rollback()
        v.connection.close()
        t.join(5)
        assert result == ([Outcome("output", b"7")] if commits else [None])


def test_resolve_gives_up_when_the_row_stays_locked(engine: sa.Engine, database_url: str) -> None:
    s = make(engine, database_url, resolve_timeout_seconds=0.3)
    e = init(s, "wf", "x1")
    v = s.binding.begin()
    s.status.update_outcome_in(v, e, WorkflowStatus.SUCCESS, Outcome("output", b"7"), None)
    try:
        with pytest.raises(DoryError) as info:
            s.status.resolve_commit(e)
        assert info.value.reason is Reason.UNKNOWN_OUTCOME
    finally:
        s.binding.rollback(v)


def test_resolve_after_a_takeover(engine: sa.Engine, database_url: str) -> None:
    s = make(engine, database_url)
    old = init(s, "wf", "x1")
    init(s, "wf", "x2")
    with pytest.raises(DoryError) as info:
        s.status.resolve_commit(old)
    assert info.value.reason is Reason.LOST_OWNERSHIP


def test_end_session_ends_that_session_only(engine: sa.Engine, database_url: str) -> None:
    s = make(engine, database_url)
    e = init(s, "wf", "x1")
    v = s.binding.begin()
    s.status.update_outcome_in(v, e, WorkflowStatus.SUCCESS, Outcome("output", b"7"), None)
    assert v.backend is not None
    pid, started = v.backend
    try:
        # A session under the same pid but started at another time, as after
        # the pid was reused: V's own session is gone, the other is left alone.
        reused = dataclasses.replace(v, backend=(pid, started - timedelta(seconds=1)))
        assert s.binding.end_session(reused) is True
        v.connection.exec_driver_sql("SELECT 1")  # V is untouched
        assert s.binding.end_session(v) is True
        assert s.status.resolve_commit(e) is None  # V ended without committing
        with pytest.raises(sa.exc.DBAPIError):
            v.connection.exec_driver_sql("SELECT 1")
    finally:
        s.binding.rollback(v)


def test_taking_over_a_held_row_gives_unknown_outcome(engine: sa.Engine, database_url: str) -> None:
    s = make(engine, database_url, resolve_timeout_seconds=0.3)
    init(s, "wf", "x1")
    with engine.connect() as holder:  # stands in for an earlier execution's lost V
        holder.execute(
            sa.text(
                "SELECT 1 FROM dory_meta.workflow_status"
                " WHERE tenant_id = :t AND workflow_id = 'wf' FOR UPDATE"
            ),
            {"t": s.config.tenant_id},
        )
        with pytest.raises(DoryError) as info:
            s.status.init_workflow("wf", "refund_agent", b"in", "x2")
        holder.rollback()
    assert info.value.reason is Reason.UNKNOWN_OUTCOME
    assert init(s, "wf", "x2").execution_id == "x2"  # once the row is free


# --- end to end, with V's first COMMIT or ROLLBACK lost ------------------------


class LostAcknowledgement:
    """Stands in for V's transaction: COMMIT reaches the server (which commits
    it, or rolls it back), then the connection breaks before the answer."""

    def __init__(self, real: Any, server_commits: bool) -> None:
        self._real = real
        self._server_commits = server_commits

    def commit(self) -> None:
        if self._server_commits:
            self._real.commit()
        else:
            self._real.rollback()
        raise lost("COMMIT")

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)


class LostNetwork:
    """Stands in for V's transaction: the network to the server goes at
    COMMIT (which reaches the server or not) or at ROLLBACK (which does not).
    The server keeps V's session open; until something ends it, V holds
    what it locked."""

    def __init__(self, tx: BusinessTx, at: str, lost_sessions: list[Any]) -> None:
        self._tx = tx
        self._real = tx.transaction
        self._at = at
        self._lost_sessions = lost_sessions
        self._lost = False

    @property
    def is_active(self) -> bool:
        return not self._lost and bool(self._real.is_active)

    def commit(self) -> None:
        if self._at == "COMMIT reaches the server":
            self._real.commit()
        if self._at.startswith("COMMIT"):
            self._lose()
            raise lost("COMMIT")
        self._real.commit()

    def rollback(self) -> None:
        if self._at == "ROLLBACK":
            self._lose()
            raise lost("ROLLBACK")
        self._real.rollback()

    def _lose(self) -> None:
        self._lost = True
        self._lost_sessions.append(self._tx.connection)  # kept open, unreachable
        self._tx.connection = LostConnection()  # type: ignore[assignment]


class LostConnection:
    invalidated = True

    def invalidate(self, exception: Any = None) -> None:
        pass

    def close(self) -> None:
        pass


def lost(statement: str) -> sa.exc.OperationalError:
    return sa.exc.OperationalError(
        statement, None, ConnectionError("server closed the connection unexpectedly"),
        connection_invalidated=True,
    )


def start_on_postgres(database_url: str, tmp_path: Path, **settings: object) -> str:
    tenant = f"tenant-{uuid.uuid4().hex[:8]}"
    DBOS.destroy(destroy_registry=True)
    DBOS(
        config={
            "name": "dory-resolving-test",
            **system_database(tmp_path),  # type: ignore[typeddict-item]
            "dory": {"database_url": database_url, "tenant_id": tenant, **settings},  # type: ignore[typeddict-item]
        }
    )
    return tenant


@pytest.fixture
def dbos_on_postgres(database_url: str, tmp_path: Path) -> Iterator[str]:
    try:
        yield start_on_postgres(database_url, tmp_path)
    finally:
        DBOS.destroy(destroy_registry=True)


def lose_first_v(monkeypatch: pytest.MonkeyPatch, wrap: Any) -> list[BusinessTx]:
    """Make wrap(tx) the transaction of the first V; return every V begun."""
    vs: list[BusinessTx] = []
    real_begin = DatabaseBinding.begin

    def begin(self: DatabaseBinding, *, outside_v: bool = False) -> Any:
        tx = real_begin(self, outside_v=outside_v)
        if not outside_v:
            vs.append(tx)
            if len(vs) == 1:
                tx.transaction = wrap(tx)
        return tx

    monkeypatch.setattr(DatabaseBinding, "begin", begin)
    return vs


def define_refund(database_url: str, refunds: str) -> tuple[Any, list[int]]:
    ds = SQLAlchemyDatasource.create(database_url)
    decisions: list[int] = []

    @DBOS.step(dory={"version": "decide-v1"})
    def decide(amount: int) -> int:
        decisions.append(amount)
        return amount // 2

    @ds.transaction()
    def create_refund(workflow_id: str, amount: int) -> None:
        ds.sql_session().execute(
            sa.text(f"INSERT INTO {refunds} VALUES (:w, :a)"), {"w": workflow_id, "a": amount}
        )

    @DBOS.workflow(dory=True)
    def refund(amount: int) -> int:
        wid = DBOS.workflow_id
        assert wid is not None
        decision = decide(amount)
        create_refund(wid, decision)
        return decision

    return refund, decisions


def refunds_table(engine: sa.Engine, schema: str) -> str:
    refunds = f"{schema}.refunds"
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {refunds} (workflow_id text PRIMARY KEY, amount_cents int)")
    return refunds


def check_committed_once(engine: sa.Engine, refunds: str, tenant: str, wid: str) -> None:
    with engine.connect() as conn:
        assert conn.exec_driver_sql(f"SELECT workflow_id, amount_cents FROM {refunds}").all() == [
            (wid, 20000)
        ]
        status = conn.execute(
            sa.text(
                "SELECT status FROM dory_meta.workflow_status"
                " WHERE tenant_id = :t AND workflow_id = :w"
            ),
            {"t": tenant, "w": wid},
        ).scalar_one()
    assert status == "SUCCESS"


def session_count(engine: sa.Engine, backend: Any) -> int:
    with engine.connect() as conn:
        return int(
            conn.execute(
                sa.text("SELECT count(*) FROM pg_stat_activity WHERE pid = :p AND backend_start = :s"),
                {"p": backend[0], "s": backend[1]},
            ).scalar_one()
        )


@pytest.mark.parametrize("server_commits", [True, False])
def test_a_lost_commit_acknowledgement_is_resolved(
    dbos_on_postgres: str,
    database_url: str,
    engine: sa.Engine,
    schema: str,
    monkeypatch: pytest.MonkeyPatch,
    server_commits: bool,
) -> None:
    refunds = refunds_table(engine, schema)
    vs = lose_first_v(monkeypatch, lambda tx: LostAcknowledgement(tx.transaction, server_commits))
    refund, decisions = define_refund(database_url, refunds)
    DBOS.launch()
    wid = f"refund-{uuid.uuid4().hex[:8]}"
    with SetWorkflowID(wid):
        assert refund(40000) == 20000
    # Committed: RESOLVING returns the recorded outcome. Not committed: validate
    # runs again on the same memo. The model step runs once either way.
    assert len(vs) == (1 if server_commits else 2)
    assert decisions == [40000]
    check_committed_once(engine, refunds, dbos_on_postgres, wid)


@pytest.mark.parametrize("at", ["COMMIT reaches the server", "COMMIT is lost on the way"])
def test_a_lost_v_still_open_on_the_server_is_ended(
    dbos_on_postgres: str,
    database_url: str,
    engine: sa.Engine,
    schema: str,
    monkeypatch: pytest.MonkeyPatch,
    at: str,
) -> None:
    """The server keeps the lost V's session, and with it the workflow's
    row: RESOLVING ends that session instead of waiting resolve_timeout
    (30 s) for it and giving up."""
    refunds = refunds_table(engine, schema)
    lost_sessions: list[Any] = []
    vs = lose_first_v(monkeypatch, lambda tx: LostNetwork(tx, at, lost_sessions))
    refund, decisions = define_refund(database_url, refunds)
    DBOS.launch()
    wid = f"refund-{uuid.uuid4().hex[:8]}"
    began = time.monotonic()
    try:
        with SetWorkflowID(wid):
            assert refund(40000) == 20000
        assert session_count(engine, vs[0].backend) == 0  # ended, though the client kept it
    finally:
        for conn in lost_sessions:
            conn.invalidate()
    assert time.monotonic() - began < 10
    assert len(vs) == (1 if at == "COMMIT reaches the server" else 2)
    assert decisions == [40000]
    check_committed_once(engine, refunds, dbos_on_postgres, wid)


def test_an_unconfirmed_rollback_of_v_is_ended_on_the_server(
    dbos_on_postgres: str,
    database_url: str,
    engine: sa.Engine,
    schema: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """validate misses, and the network goes while V rolls back. Ending V's
    session confirms the rollback (V never ran COMMIT), so repair runs."""
    refunds = refunds_table(engine, schema)
    with engine.begin() as conn:
        conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('earlier', 10000)")
    lost_sessions: list[Any] = []
    vs = lose_first_v(monkeypatch, lambda tx: LostNetwork(tx, "ROLLBACK", lost_sessions))
    ds = SQLAlchemyDatasource.create(database_url)
    totals: list[int] = []

    @ds.transaction()
    def total() -> int:
        return int(ds.sql_session().execute(sa.text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one())

    @DBOS.step(dory={"version": "decide-v1"})
    def decide(total_cents: int) -> int:
        totals.append(total_cents)
        if len(totals) == 1:  # meanwhile another refund commits
            with engine.begin() as conn:
                conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('other', 10000)")
        return 50000 - total_cents

    @ds.transaction()
    def record(workflow_id: str, amount: int) -> None:
        ds.sql_session().execute(sa.text(f"INSERT INTO {refunds} VALUES (:w, :a)"), {"w": workflow_id, "a": amount})

    @DBOS.workflow(dory=True)
    def refund() -> int:
        wid = DBOS.workflow_id
        assert wid is not None
        amount = decide(total())
        record(wid, amount)
        return amount

    DBOS.launch()
    wid = f"refund-{uuid.uuid4().hex[:8]}"
    try:
        with SetWorkflowID(wid):
            assert refund() == 30000
        assert session_count(engine, vs[0].backend) == 0  # ended, though the client kept it
    finally:
        for conn in lost_sessions:
            conn.invalidate()
    assert totals == [10000, 20000]  # prepare, then repair after the miss
    assert len(vs) == 2


@pytest.mark.parametrize("server_commits", [True, False])
def test_an_unknown_outcome_leaves_the_workflow_pending_and_runs_it_again(
    database_url: str,
    engine: sa.Engine,
    schema: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    server_commits: bool,
) -> None:
    """The acknowledgement of V's COMMIT is lost and the database stays out
    of reach while Dory resolves: UNKNOWN_OUTCOME. DBOS records nothing and
    runs the workflow again under the same ID, which returns the committed
    outcome, or takes the workflow over and commits it once. The caller of
    the first execution gets that outcome."""
    tenant = start_on_postgres(database_url, tmp_path, recovery_delay_seconds=0.2)
    try:
        refunds = refunds_table(engine, schema)
        lose_first_v(monkeypatch, lambda tx: LostAcknowledgement(tx.transaction, server_commits))
        resolutions: list[str] = []

        def unreachable(self: Any, execution: Any) -> Any:
            resolutions.append(execution.execution_id)
            raise DoryError(Reason.UNKNOWN_OUTCOME, "not resolved in time")

        monkeypatch.setattr(DatabaseBinding, "end_session", lambda self, tx: False)
        monkeypatch.setattr(PostgresWorkflowStatusManager, "resolve_commit", unreachable)
        refund, decisions = define_refund(database_url, refunds)
        DBOS.launch()
        wid = f"refund-{uuid.uuid4().hex[:8]}"
        with SetWorkflowID(wid):
            assert refund(40000) == 20000
        assert len(resolutions) == 1
        assert decisions == [40000]  # the second execution takes the recorded decision
        check_committed_once(engine, refunds, tenant, wid)
        status = DBOS.get_workflow_status(wid)
        assert status is not None and status.status == "SUCCESS"
    finally:
        DBOS.destroy(destroy_registry=True)
