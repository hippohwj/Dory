"""The refund agent of design §5: an ordinary DBOS application with Dory on.

Compared with a plain DBOS application, three things differ:
DBOSConfig["dory"], @DBOS.workflow(dory=True) on the agent, and
dory={"version": ...} on the model steps. Database access is DBOS's
own @ds.transaction() with ds.sql_session(). In Dory's terms each
@ds.transaction() call is a db step and each model step a compute step. The scripted model reproduces
§5's answers: propose 40000, then review against the customer's cumulative
refunds under a 50000 cap.

Needs the DBOS with Dory in this directory: pip install -e dory-dbos.
"""

from __future__ import annotations

import os
from typing import Any

from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from sqlalchemy import text

CAP_CENTS = 50_000
SYS_DB = os.environ.get("DORY_SYSTEM_DATABASE_URL", "sqlite:///refund_sys.sqlite")
DSN = os.environ.get("DORY_DATABASE_URL", "sqlite:///refund_business.sqlite")

DBOS(
    config={
        "name": "refund-agent",
        "system_database_url": SYS_DB,
        "dory": {"database_url": DSN, "tenant_id": "shop", "max_attempts": 3},
    }
)
ds = SQLAlchemyDatasource.create(DSN)


@ds.transaction()
def read_order(order_id: str) -> dict[str, Any]:
    row = ds.sql_session().execute(
        text("SELECT customer_id, amount_cents FROM orders WHERE id = :id"),
        {"id": order_id},
    ).one()
    return row._asdict()


@DBOS.step(dory={"version": "proposal-v1"})
def propose_refund(order: dict[str, Any]) -> dict[str, Any]:
    return {"amount_cents": order["amount_cents"]}  # stand-in for an LLM call


@ds.transaction()
def create_refund(workflow_id: str, customer_id: str, amount_cents: int) -> None:
    ds.sql_session().execute(
        text(
            "INSERT INTO refunds (workflow_id, customer_id, amount_cents)"
            " VALUES (:w, :c, :a)"
        ),
        {"w": workflow_id, "c": customer_id, "a": amount_cents},
    )


@ds.transaction()
def read_refund_total(customer_id: str) -> int:
    return int(
        ds.sql_session()
        .execute(
            text(
                "SELECT COALESCE(SUM(amount_cents), 0) FROM refunds"
                " WHERE customer_id = :c"
            ),
            {"c": customer_id},
        )
        .scalar_one()
    )


@DBOS.step(dory={"version": "review-v1"})
def review_refund(proposal: dict[str, Any], total_cents: int) -> dict[str, Any]:
    # total_cents already includes this workflow's own proposed refund.
    others = total_cents - proposal["amount_cents"]
    return {"amount_cents": max(0, min(proposal["amount_cents"], CAP_CENTS - others))}


@ds.transaction()
def adjust_refund(workflow_id: str, amount_cents: int) -> None:
    ds.sql_session().execute(
        text("UPDATE refunds SET amount_cents = :a WHERE workflow_id = :w"),
        {"a": amount_cents, "w": workflow_id},
    )


@DBOS.workflow(dory=True)
def refund_agent(customer_id: str, order_id: str) -> dict[str, Any]:
    wid = DBOS.workflow_id
    assert wid is not None
    order = read_order(order_id)  # step 0, db step
    proposal = propose_refund(order)  # step 1, compute step
    create_refund(wid, customer_id, proposal["amount_cents"])  # step 2, db step, write
    total = read_refund_total(customer_id)  # step 3, db step
    decision = review_refund(proposal, total)  # step 4, compute step
    if decision["amount_cents"] != proposal["amount_cents"]:
        adjust_refund(wid, decision["amount_cents"])  # step 5, db step, write
    return decision


def create_schema() -> None:
    with ds.engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS refunds"))
        conn.execute(text("DROP TABLE IF EXISTS orders"))
        conn.execute(
            text(
                "CREATE TABLE orders (id TEXT PRIMARY KEY,"
                " customer_id TEXT NOT NULL, amount_cents INTEGER NOT NULL)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE refunds (workflow_id TEXT PRIMARY KEY,"
                " customer_id TEXT NOT NULL, amount_cents INTEGER NOT NULL)"
            )
        )
        conn.execute(text("INSERT INTO orders VALUES ('o-42', 'c-17', 40000)"))


if __name__ == "__main__":
    DBOS.launch()
    create_schema()
    with SetWorkflowID("refund-0001"):
        print(refund_agent("c-17", "o-42"))
    DBOS.destroy()
