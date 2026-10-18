"""The refund agent of design §5, written against the AoD API.

Only the decorators differ from a plain DBOS application: @aod.workflow()
for the agent, @aod.compute(...) for model calls and @aod.transaction() with
aod.sql_session() for database transactions. The scripted model
reproduces §5's answers: propose 40000, then review against the customer's
cumulative refunds under a 50000 cap.
"""

from __future__ import annotations

import os
from typing import Any

from dbos import DBOS, DBOSClient, SetWorkflowID, SQLAlchemyDatasource
from sqlalchemy import text

from aod.dbos import DbosAoD

CAP_CENTS = 50_000
SYS_DB = os.environ.get("AOD_SYSTEM_DATABASE_URL", "sqlite:///refund_sys.sqlite")
DSN = os.environ.get("AOD_DATABASE_URL", "sqlite:///refund_business.sqlite")

DBOS(config={"name": "refund-agent", "system_database_url": SYS_DB})
business_db = SQLAlchemyDatasource.create(DSN)
aod = DbosAoD(
    datasource=business_db,
    dbos_client=DBOSClient(system_database_url=SYS_DB),
    tenant_id="shop",
    max_rounds=5,
)


@aod.transaction()
def read_order(order_id: str) -> dict[str, Any]:
    row = aod.sql_session().execute(
        text("SELECT customer_id, amount_cents FROM orders WHERE id = :id"),
        {"id": order_id},
    ).one()
    return row._asdict()


@aod.compute(version="proposal-v1")
def propose_refund(order: dict[str, Any]) -> dict[str, Any]:
    return {"amount_cents": order["amount_cents"]}  # stand-in for an LLM call


@aod.transaction()
def create_refund(request_id: str, customer_id: str, amount_cents: int) -> None:
    aod.sql_session().execute(
        text(
            "INSERT INTO refunds (request_id, customer_id, amount_cents)"
            " VALUES (:r, :c, :a)"
        ),
        {"r": request_id, "c": customer_id, "a": amount_cents},
    )


@aod.transaction()
def read_refund_total(customer_id: str) -> int:
    return int(
        aod.sql_session()
        .execute(
            text(
                "SELECT COALESCE(SUM(amount_cents), 0) FROM refunds"
                " WHERE customer_id = :c"
            ),
            {"c": customer_id},
        )
        .scalar_one()
    )


@aod.compute(version="review-v1")
def review_refund(proposal: dict[str, Any], total_cents: int) -> dict[str, Any]:
    # total_cents already includes this request's own proposed refund.
    others = total_cents - proposal["amount_cents"]
    return {"amount_cents": max(0, min(proposal["amount_cents"], CAP_CENTS - others))}


@aod.transaction()
def adjust_refund(request_id: str, amount_cents: int) -> None:
    aod.sql_session().execute(
        text("UPDATE refunds SET amount_cents = :a WHERE request_id = :r"),
        {"a": amount_cents, "r": request_id},
    )


@aod.workflow()
def refund_agent(customer_id: str, order_id: str) -> dict[str, Any]:
    rid = aod.request_id()
    order = read_order(order_id)  # S1 db
    proposal = propose_refund(order)  # S2 compute
    create_refund(rid, customer_id, proposal["amount_cents"])  # S3 db, write
    total = read_refund_total(customer_id)  # S4 db
    decision = review_refund(proposal, total)  # S5 compute
    if decision["amount_cents"] != proposal["amount_cents"]:
        adjust_refund(rid, decision["amount_cents"])  # S6 db, write
    return decision


def create_schema() -> None:
    with business_db.engine.begin() as conn:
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
                "CREATE TABLE refunds (request_id TEXT PRIMARY KEY,"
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
