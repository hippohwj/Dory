"""The refund example of the design (§5) end to end, through DBOS. Another
workflow commits a refund for the same customer while the first attempt is in
prepare, so the first validate misses at read_refund_total, repair continues
from there, and the second validate commits 20000.

It runs on SQLite, where the workflow status is in memory, and
on PostgreSQL (with DORY_TEST_DATABASE_URL), where the workflow status is
dory_meta.workflow_status and the test also checks it."""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa

from conftest import Business, Events, in_order
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource

CAP_CENTS = 50_000


def test_refund_agent_deviates_repairs_and_commits(
    dbos: None, business: Business, tenant: str, events: Events
) -> None:
    engine = business.engine
    orders, refunds = f"{business.prefix}orders", f"{business.prefix}refunds"
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {orders} (id text PRIMARY KEY, customer_id text, amount_cents int)")
        conn.exec_driver_sql(f"CREATE TABLE {refunds} (workflow_id text PRIMARY KEY, customer_id text, amount_cents int)")
        conn.exec_driver_sql(f"INSERT INTO {orders} VALUES ('o-42', 'c-17', 40000)")

    ds = SQLAlchemyDatasource.create(business.url)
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

    @DBOS.step(dory={"version": "proposal-v1"})
    def propose_refund(order: dict[str, Any]) -> dict[str, Any]:
        return {"amount_cents": order["amount_cents"]}

    @DBOS.step(dory={"version": "review-v1"})
    def review_refund(proposal: dict[str, Any], total_cents: int) -> dict[str, Any]:
        reviews.append(total_cents)
        if len(reviews) == 1:
            # Meanwhile another workflow commits a refund for the same customer.
            with engine.begin() as conn:
                conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('other-workflow', 'c-17', 30000)")
        others = total_cents - proposal["amount_cents"]
        return {"amount_cents": max(0, min(proposal["amount_cents"], CAP_CENTS - others))}

    @DBOS.step(dory={"version": "cap-v1"})
    def apply_cap(proposal: dict[str, Any], total_cents: int, decision: dict[str, Any], cap_cents: int) -> int:
        allowed = max(0, cap_cents - (total_cents - proposal["amount_cents"]))
        return min(decision["amount_cents"], allowed)

    @DBOS.workflow(dory=True)
    def refund_agent(customer_id: str, order_id: str) -> dict[str, Any]:
        wid = DBOS.workflow_id
        assert wid is not None
        order = read_order(order_id)
        proposal = propose_refund(order)
        create_refund(wid, customer_id, proposal["amount_cents"])
        total = read_refund_total(customer_id)
        decision = review_refund(proposal, total)
        amount = apply_cap(proposal, total, decision, CAP_CENTS)
        if amount != proposal["amount_cents"]:
            adjust_refund(wid, amount)
        return {"amount_cents": amount}

    DBOS.launch()
    wid = f"refund-{uuid.uuid4().hex[:8]}"
    with SetWorkflowID(wid):
        assert refund_agent("c-17", "o-42") == {"amount_cents": 20000}
    # prepare reviewed against 40000; repair, after the miss, against 70000.
    assert reviews == [40000, 70000]
    story = events.of(wid, strip=f"{test_refund_agent_deviates_repairs_and_commits.__name__}.<locals>.")
    assert in_order(
        story,
        [
            "taken by execution ",
            "a1 PREPARE run outside V 3:read_refund_total: 40000",
            "a1 VALIDATE miss 3:read_refund_total: recorded 40000, now 70000",
            "a1 VALIDATE deviation at step 3: roll back V",
            "a1 REPAIR run the function, deviations at steps 3",
            "a1 REPAIR run outside V 3:read_refund_total: 70000",
            'a1 REPAIR result 4:review_refund: {"amount_cents":20000}',
            "a1 REPAIR result 5:apply_cap: 20000",
            "a1 REPAIR run outside V 6:adjust_refund: null",
            "a1 VALIDATE commit",
            "committed SUCCESS in attempt 1",
        ],
    ), story

    with engine.connect() as conn:
        assert dict(conn.exec_driver_sql(f"SELECT workflow_id, amount_cents FROM {refunds}").all()) == {
            wid: 20000,
            "other-workflow": 30000,
        }
    if business.backend == "postgresql":
        check_dory_meta(engine, tenant, wid)

    # Running the workflow again returns the committed outcome and runs nothing.
    with SetWorkflowID(wid):
        assert refund_agent("c-17", "o-42") == {"amount_cents": 20000}
    assert reviews == [40000, 70000]


def check_dory_meta(engine: sa.Engine, tenant: str, wid: str) -> None:
    with engine.connect() as conn:
        status = conn.execute(
            sa.text("SELECT * FROM dory_meta.workflow_status WHERE tenant_id = :t AND workflow_id = :w"),
            {"t": tenant, "w": wid},
        ).one()
    assert (status.status, status.attempts_used, status.step_executions_used) == ("SUCCESS", 1, 5)
