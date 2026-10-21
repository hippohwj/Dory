"""P2: RESOLVING after the acknowledgement of V's COMMIT is lost (design §8.5).
PostgreSQL only: the in-memory store of SQLite cannot tell what happened."""

from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path
from typing import Any, Iterator

import pytest
import sqlalchemy as sa

from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from dbos._dory._binding import _LIFT_GUARD, DatabaseBinding
from dbos._dory._errors import DoryError, Reason
from dbos._dory._types import Outcome, WorkflowStatus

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


# --- end to end, with the acknowledgement of V's first COMMIT lost ------------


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
        raise sa.exc.OperationalError(
            "COMMIT", None, ConnectionError("server closed the connection unexpectedly"),
            connection_invalidated=True,
        )

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)


@pytest.fixture
def dbos_on_postgres(database_url: str, tmp_path: Path) -> Iterator[str]:
    tenant = f"tenant-{uuid.uuid4().hex[:8]}"
    DBOS.destroy(destroy_registry=True)
    DBOS(
        config={
            "name": "dory-resolving-test",
            "system_database_url": f"sqlite:///{tmp_path / 'system.sqlite'}",
            "dory": {"database_url": database_url, "tenant_id": tenant},
        }
    )
    try:
        yield tenant
    finally:
        DBOS.destroy(destroy_registry=True)


@pytest.mark.parametrize("server_commits", [True, False])
def test_a_lost_commit_acknowledgement_is_resolved(
    dbos_on_postgres: str,
    database_url: str,
    engine: sa.Engine,
    schema: str,
    monkeypatch: pytest.MonkeyPatch,
    server_commits: bool,
) -> None:
    tenant = dbos_on_postgres
    refunds = f"{schema}.refunds"
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {refunds} (workflow_id text PRIMARY KEY, amount_cents int)")

    validations: list[int] = []
    real_begin = DatabaseBinding.begin

    def begin(self: DatabaseBinding, *, outside_v: bool = False) -> Any:
        tx = real_begin(self, outside_v=outside_v)
        if not outside_v:
            validations.append(1)
            if len(validations) == 1:
                tx.transaction = LostAcknowledgement(tx.transaction, server_commits)
        return tx

    monkeypatch.setattr(DatabaseBinding, "begin", begin)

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

    DBOS.launch()
    wid = f"refund-{uuid.uuid4().hex[:8]}"
    with SetWorkflowID(wid):
        assert refund(40000) == 20000

    # Committed: RESOLVING returns the recorded outcome. Not committed: validate
    # runs again on the same memo. The model step runs once either way.
    assert len(validations) == (1 if server_commits else 2)
    assert decisions == [40000]
    with engine.connect() as conn:
        assert conn.exec_driver_sql(f"SELECT workflow_id, amount_cents FROM {refunds}").all() == [
            (wid, 20000)
        ]
        status = conn.execute(
            sa.text(
                "SELECT status, attempts_used FROM dory_meta.workflow_status"
                " WHERE tenant_id = :t AND workflow_id = :w"
            ),
            {"t": tenant, "w": wid},
        ).one()
    assert tuple(status) == ("SUCCESS", 1)
