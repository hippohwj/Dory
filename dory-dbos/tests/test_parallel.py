"""Async Dory workflows and parallel groups.

An async workflow function runs on the caller's event loop and may run its
async steps concurrently, with asyncio.gather or a TaskGroup. Each
step gets its position when it starts, in the order asyncio started the
tasks, so repair claims the members of a group by position although they
finished in another order. Transactions stay sync and run one at a time. The
tests run on SQLite and PostgreSQL unless they say otherwise.
"""

from __future__ import annotations

import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
import sqlalchemy as sa

from conftest import Business
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from dory import DoryError, Reason, ReasonCallError

CAP_CENTS = 50_000


def new_id() -> str:
    return f"wf-{uuid.uuid4().hex[:8]}"


def run(coro: Any) -> Any:
    """Run coro on a new event loop. Not asyncio.run: closing the loop shuts
    down its default executor, which DBOS sets to its own."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.set_default_executor(ThreadPoolExecutor(1))  # close() shuts it down
        loop.close()


def make_refunds(business: Business, *rows: tuple[str, int]) -> str:
    refunds = f"{business.prefix}refunds"
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {refunds} (workflow_id text PRIMARY KEY, amount_cents int)")
        for wid, cents in rows:
            conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('{wid}', {cents})")
    return refunds


def test_an_async_workflow_deviates_repairs_and_commits(dbos: None, business: Business) -> None:
    """The refund example, with async steps."""
    engine = business.engine
    orders = f"{business.prefix}orders"
    refunds = f"{business.prefix}refunds"
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {orders} (id text PRIMARY KEY, customer_id text, amount_cents int)")
        conn.exec_driver_sql(f"CREATE TABLE {refunds} (workflow_id text PRIMARY KEY, customer_id text, amount_cents int)")
        conn.exec_driver_sql(f"INSERT INTO {orders} VALUES ('o-42', 'c-17', 40000)")
    ds = SQLAlchemyDatasource.create(business.url)
    reviews: list[int] = []

    @ds.transaction()
    def read_order(order_id: str) -> dict[str, Any]:
        return ds.sql_session().execute(
            sa.text(f"SELECT customer_id, amount_cents FROM {orders} WHERE id = :id"), {"id": order_id}
        ).one()._asdict()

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
            .execute(sa.text(f"SELECT COALESCE(SUM(amount_cents), 0) FROM {refunds} WHERE customer_id = :c"), {"c": customer_id})
            .scalar_one()
        )

    @ds.transaction()
    def adjust_refund(workflow_id: str, amount_cents: int) -> None:
        ds.sql_session().execute(
            sa.text(f"UPDATE {refunds} SET amount_cents = :a WHERE workflow_id = :w"),
            {"a": amount_cents, "w": workflow_id},
        )

    @DBOS.step(dory={"version": "proposal-v1"})
    async def propose_refund(order: dict[str, Any]) -> dict[str, Any]:
        await asyncio.sleep(0.01)
        return {"amount_cents": order["amount_cents"]}

    @DBOS.step(dory={"version": "review-v1"})
    async def review_refund(proposal: dict[str, Any], total_cents: int) -> dict[str, Any]:
        reviews.append(total_cents)
        if len(reviews) == 1:
            with engine.begin() as conn:  # meanwhile another workflow commits a refund
                conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('other-workflow', 'c-17', 30000)")
        await asyncio.sleep(0.01)
        others = total_cents - proposal["amount_cents"]
        return {"amount_cents": max(0, min(proposal["amount_cents"], CAP_CENTS - others))}

    @DBOS.workflow(dory=True)
    async def refund_agent(customer_id: str, order_id: str) -> dict[str, Any]:
        wid = DBOS.workflow_id
        assert wid is not None
        order = read_order(order_id)
        proposal = await propose_refund(order)
        create_refund(wid, customer_id, proposal["amount_cents"])
        decision = await review_refund(proposal, read_refund_total(customer_id))
        if decision["amount_cents"] != proposal["amount_cents"]:
            adjust_refund(wid, decision["amount_cents"])
        return decision

    DBOS.launch()
    wid = new_id()

    async def main() -> Any:
        with SetWorkflowID(wid):
            return await refund_agent("c-17", "o-42")

    assert run(main()) == {"amount_cents": 20000}
    assert reviews == [40000, 70000]
    with engine.connect() as conn:
        assert dict(conn.exec_driver_sql(f"SELECT workflow_id, amount_cents FROM {refunds}").all()) == {
            wid: 20000,
            "other-workflow": 30000,
        }
    assert run(main()) == {"amount_cents": 20000}  # the committed outcome; nothing runs
    assert reviews == [40000, 70000]


def test_a_parallel_group_is_claimed_by_position(dbos: None, business: Business) -> None:
    """Three reviews run at once and finish out of order; V then finds
    the total after them changed, and repair claims all three."""
    refunds = make_refunds(business, ("earlier", 10000))
    ds = SQLAlchemyDatasource.create(business.url)
    started: list[str] = []
    finished: list[str] = []
    running = [0, 0]  # now, at most
    summaries: list[int] = []

    @DBOS.step(dory={"version": "review-v1"})
    async def review(reviewer: str, amount_cents: int) -> dict[str, Any]:
        started.append(reviewer)
        running[0] += 1
        running[1] = max(running)
        await asyncio.sleep({"a": 0.3, "b": 0.05, "c": 0.15}[reviewer])
        running[0] -= 1
        finished.append(reviewer)
        return {"reviewer": reviewer, "approve": amount_cents <= 20000}

    @ds.transaction()
    def total() -> int:
        return int(ds.sql_session().execute(sa.text(f"SELECT SUM(amount_cents) FROM {refunds}")).scalar_one())

    @DBOS.step(dory={"version": "summary-v1"})
    async def summarize(verdicts: list[dict[str, Any]], total_cents: int) -> int:
        summaries.append(total_cents)
        if len(summaries) == 1:
            with business.engine.begin() as conn:  # meanwhile another refund commits
                conn.exec_driver_sql(f"INSERT INTO {refunds} VALUES ('other', 10000)")
        approvals = sum(v["approve"] for v in verdicts)
        return 20000 if approvals >= 2 and total_cents + 20000 <= CAP_CENTS else 0

    @ds.transaction()
    def record(workflow_id: str, amount_cents: int) -> None:
        ds.sql_session().execute(sa.text(f"INSERT INTO {refunds} VALUES (:w, :a)"), {"w": workflow_id, "a": amount_cents})

    @DBOS.workflow(dory=True)
    async def agent() -> int:
        wid = DBOS.workflow_id
        assert wid is not None
        verdicts = await asyncio.gather(review("a", 20000), review("b", 20000), review("c", 20000))
        assert [v["reviewer"] for v in verdicts] == ["a", "b", "c"]
        amount = await summarize(verdicts, total())
        record(wid, amount)
        return amount

    DBOS.launch()
    wid = new_id()

    async def main() -> Any:
        with SetWorkflowID(wid):
            return await agent()

    assert run(main()) == 20000
    assert started == ["a", "b", "c"]  # each review ran once, numbered as started
    assert finished == ["b", "c", "a"]
    assert running[1] == 3  # all three at once
    assert summaries == [10000, 20000]  # before V, then in the repair
    with business.engine.connect() as conn:
        assert conn.exec_driver_sql(f"SELECT amount_cents FROM {refunds} WHERE workflow_id = '{wid}'").scalar_one() == 20000


def test_a_failing_task_group_member(dbos: None, business: Business) -> None:
    """One member fails; the TaskGroup cancels the other. V takes the error
    and cancels the other member again, and the caller gets the group's
    exception. No step runs twice."""
    calls = {"a": 0, "b": 0}

    @DBOS.step(dory={"version": "fetch-v1"})
    async def fetch(name: str) -> str:
        calls[name] += 1
        if name == "b":
            await asyncio.sleep(0.05)
            raise RuntimeError("flaky")
        await asyncio.sleep(0.3)
        return name.upper()

    @DBOS.workflow(dory=True)
    async def agent() -> list[str]:
        async with asyncio.TaskGroup() as group:
            a = group.create_task(fetch("a"))
            b = group.create_task(fetch("b"))
        return [a.result(), b.result()]

    DBOS.launch()

    async def main() -> Any:
        with SetWorkflowID(new_id()):
            return await agent()

    with pytest.raises(ExceptionGroup) as failed:
        run(main())
    [error] = failed.value.exceptions
    assert isinstance(error, ReasonCallError) and "flaky" in str(error)
    assert calls == {"a": 1, "b": 1}


def test_step_calls_from_another_thread_are_refused(dbos: None, business: Business) -> None:
    ds = SQLAlchemyDatasource.create(business.url)

    @ds.transaction()
    def answer() -> int:
        return 42

    @DBOS.workflow(dory=True)
    async def agent() -> int:
        return await asyncio.to_thread(answer)

    DBOS.launch()

    async def main() -> Any:
        with SetWorkflowID(new_id()):
            return await agent()

    with pytest.raises(DoryError) as info:
        run(main())
    assert info.value.reason is Reason.UNSUPPORTED
    assert "another thread" in str(info.value)


def test_an_async_datasource_transaction_is_refused(pg_dbos: None, pg_business: Business) -> None:
    """PostgreSQL only (psycopg's async driver). Dory's Data calls are sync;
    an AsyncSQLAlchemyDatasource transaction would commit outside V."""
    pytest.importorskip("greenlet")
    from dbos import AsyncSQLAlchemyDatasource

    refunds = make_refunds(pg_business)
    ads = run(AsyncSQLAlchemyDatasource.create(pg_business.url))

    @ads.transaction()
    async def write() -> None:
        await ads.sql_session().execute(sa.text(f"INSERT INTO {refunds} VALUES ('x', 1)"))

    @DBOS.workflow(dory=True)
    async def agent() -> None:
        await write()

    DBOS.launch()

    async def main() -> Any:
        with SetWorkflowID(new_id()):
            return await agent()

    with pytest.raises(DoryError) as info:
        run(main())
    assert info.value.reason is Reason.UNSUPPORTED
    with pg_business.engine.connect() as conn:
        assert conn.exec_driver_sql(f"SELECT count(*) FROM {refunds}").scalar_one() == 0
