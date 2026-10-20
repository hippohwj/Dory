"""P1 end to end: the refund example of the design (§5) on PostgreSQL, through
DBOS. Another workflow commits a refund for the same customer while the first
attempt is in prepare, so the first validate misses at read_refund_total,
repair continues from there, and the second validate commits 20000."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Iterator

import pytest
import sqlalchemy as sa

from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource

CAP_CENTS = 50_000


@pytest.fixture
def tenant() -> str:
    return f"tenant-{uuid.uuid4().hex[:8]}"


@pytest.fixture
def dbos(database_url: str, tenant: str, tmp_path: Path) -> Iterator[None]:
    DBOS.destroy(destroy_registry=True)
    DBOS(
        config={
            "name": "aod-refund-test",
            "system_database_url": f"sqlite:///{tmp_path / 'system.sqlite'}",
            "aod": {"database_url": database_url, "tenant_id": tenant},
        }
    )
    try:  # the test launches DBOS once its datasource and functions exist
        yield
    finally:
        DBOS.destroy(destroy_registry=True)


def test_refund_agent_deviates_repairs_and_commits(
    dbos: None, database_url: str, engine: sa.Engine, schema: str, tenant: str
) -> None:
    orders, refunds = f"{schema}.orders", f"{schema}.refunds"
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {orders} (id text PRIMARY KEY, customer_id text, amount_cents int)")
        conn.exec_driver_sql(f"CREATE TABLE {refunds} (workflow_id text PRIMARY KEY, customer_id text, amount_cents int)")
        conn.exec_driver_sql(f"INSERT INTO {orders} VALUES ('o-42', 'c-17', 40000)")

    ds = SQLAlchemyDatasource.create(database_url)
    reviews: list[int] = []

    @ds.transaction()
    def read_order(order_id: str) -> dict[str, Any]:
        row = ds.sql_session().execute(
            sa.text(f"SELECT customer_id, amount_cents FROM {orders} WHERE id = :id"), {"id": order_id}
        ).one()
        return row._asdict()

    @ds.transaction()
    def create_refund(workflow_id: str, customer_id: str, amount_cents: int) -> None:
        ds.sql_session().execute(
            sa.text(f"INSERT INTO {refunds} VALUES (:w, :c, :a)"),
            {"w": workflow_id, "c": customer_id, "a": amount_cents},
        )

    @ds.transaction()
    def read_refund_total(customer_id: str) -> int:
        return int(
            ds.sql_session()
            .execute(
                sa.text(f"SELECT COALESCE(SUM(amount_cents), 0) FROM {refunds} WHERE customer_id = :c"),
                {"c": customer_id},
            )
            .scalar_one()
        )

    @ds.transaction()
    def adjust_refund(workflow_id: str, amount_cents: int) -> None:
        ds.sql_session().execute(
            sa.text(f"UPDATE {refunds} SET amount_cents = :a WHERE workflow_id = :w"),
            {"a": amount_cents, "w": workflow_id},
        )

    @DBOS.step(aod={"version": "proposal-v1"})
    def propose_refund(order: dict[str, Any]) -> dict[str, Any]:
        return {"amount_cents": order["amount_cents"]}

    @DBOS.step(aod={"version": "review-v1"})
    def review_refund(proposal: dict[str, Any], total_cents: int) -> dict[str, Any]:
        reviews.append(total_cents)
        if len(reviews) == 1:
            # Meanwhile another workflow commits a refund for the same customer.
            with engine.begin() as conn:
                conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('other-workflow', 'c-17', 30000)")
        others = total_cents - proposal["amount_cents"]
        return {"amount_cents": max(0, min(proposal["amount_cents"], CAP_CENTS - others))}

    @DBOS.workflow(aod=True)
    def refund_agent(customer_id: str, order_id: str) -> dict[str, Any]:
        wid = DBOS.workflow_id
        assert wid is not None
        order = read_order(order_id)
        proposal = propose_refund(order)
        create_refund(wid, customer_id, proposal["amount_cents"])
        total = read_refund_total(customer_id)
        decision = review_refund(proposal, total)
        if decision["amount_cents"] != proposal["amount_cents"]:
            adjust_refund(wid, decision["amount_cents"])
        return decision

    DBOS.launch()
    wid = f"refund-{uuid.uuid4().hex[:8]}"
    with SetWorkflowID(wid):
        assert refund_agent("c-17", "o-42") == {"amount_cents": 20000}
    # prepare reviewed against 40000; repair, after the miss, against 70000.
    assert reviews == [40000, 70000]

    with engine.connect() as conn:
        assert dict(conn.exec_driver_sql(f"SELECT workflow_id, amount_cents FROM {refunds}").all()) == {
            wid: 20000,
            "other-workflow": 30000,
        }
        status = conn.execute(
            sa.text("SELECT * FROM aod_meta.workflow_status WHERE tenant_id = :t AND workflow_id = :w"),
            {"t": tenant, "w": wid},
        ).one()
        memo = conn.execute(
            sa.text(
                "SELECT step_id, kind, function_name FROM aod_meta.memo"
                " WHERE tenant_id = :t AND workflow_id = :w ORDER BY step_id"
            ),
            {"t": tenant, "w": wid},
        ).all()
    assert (status.status, status.attempts_used, status.step_executions_used) == ("SUCCESS", 1, 3)
    # Functions defined in a test are named by their qualified name.
    assert [(r.step_id, r.kind, r.function_name.rsplit(".", 1)[-1]) for r in memo] == [
        (0, "db", "read_order"),
        (1, "compute", "propose_refund"),
        (2, "db", "create_refund"),
        (3, "db", "read_refund_total"),
        (4, "compute", "review_refund"),
        (5, "db", "adjust_refund"),
    ]

    # Running the workflow again returns the committed outcome and runs nothing.
    with SetWorkflowID(wid):
        assert refund_agent("c-17", "o-42") == {"amount_cents": 20000}
    assert reviews == [40000, 70000]
