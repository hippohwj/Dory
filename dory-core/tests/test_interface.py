"""The core's three operations as the paper has them (Section 6.1), called
directly, and the application's own SQLAlchemy sessions in a Data call
(dory/_sessions.py)."""

from __future__ import annotations

import asyncio
import functools
import inspect
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

import dory
from dory import DataCallError, Dory, DoryError, Reason
from support import Calls, Db, Events, data, reason, run


class Refund:
    """A refund program: it reads what was refunded, asks the model for an
    amount, and pays it, at most 500 together. Its functions open sessions on
    the application's engine and know nothing of Dory. While the model is
    asked the first time, others refund `more`."""

    def __init__(self, db: Db, more: int = 0, **settings: Any) -> None:
        db.put("refunded", 300)
        self.db, self.sessions, self.table = db, sessionmaker(db.engine), db.t("counter")
        self.model = Calls(lambda: db.add("refunded", more) if more else None)
        self.dory = db.dory(**settings)

    def read(self, name: str) -> int:
        with self.sessions() as session:
            return int(session.scalar(sa.text(f"SELECT n FROM {self.table} WHERE name = :n"), {"n": name}))

    def pay(self, name: str, amount: int) -> dict[str, int]:
        with self.sessions.begin() as session:  # a transaction of the function's own
            self.add(session, name, amount)
        return {"paid": amount}

    def add(self, session: Session, name: str, amount: int) -> None:
        statement = sa.text(f"UPDATE {self.table} SET n = n + :a WHERE name = :n")
        session.execute(statement, {"a": amount, "n": name})

    def ask(self, request: dict[str, int]) -> int:
        return int(self.model(min(request["left"], request["most"])))

    def workflow(self, name: str, most: int = 200) -> dict[str, int]:
        left = 500 - self.dory.data_call((name,), lambda: self.read(name), name="read")
        request = {"left": left, "most": most}
        amount = self.dory.reason_call(request, lambda: self.ask(request), name="ask")
        paid: dict[str, int] = self.dory.data_call((name, amount), lambda: self.pay(name, amount), name="pay")
        return paid


# --- the three operations -----------------------------------------------------------


@pytest.mark.parametrize("more, asked, paid", [(0, 1, 200), (150, 2, 50)])
def test_a_program_that_calls_the_three_operations(
    db: Db, events: Events, more: int, asked: int, paid: int
) -> None:
    """When others refund in between, the model is asked again with the new
    request, and the two together stay within the limit."""
    refund = Refund(db, more)
    assert run(refund.dory, refund.workflow, "refunded") == {"paid": paid}
    assert db.value("refunded") == 500
    assert refund.model.n == asked
    assert events.count("VALIDATE commit") == 1
    assert events.count("SPECULATE execute 1:ask") == 1


@pytest.mark.parametrize("retried", [False, True])
@pytest.mark.parametrize("changed", [False, True])
def test_lambdas_around_async_calls(db: Db, events: Events, changed: bool, retried: bool) -> None:
    """Two at once, one of which fails its first try when there is a retry
    policy. Outside V each callback is invoked once a try; in V, which runs
    the function when a result has changed, none is, and what the function gets
    is to be awaited all the same."""
    d, asked = db.dory(early_validation="off"), []
    policy = dory.RetryPolicy(max_attempts=2, interval_seconds=0.0) if retried else None

    async def ask(prompt: str) -> str:
        asked.append(prompt)
        await asyncio.sleep(0.01)
        if retried and asked.count("b") == 1 and prompt == "b":
            raise ValueError("busy")
        if prompt == "a" and changed:
            db.add("order", 1)
        return prompt + "!"

    def reason_about(prompt: str) -> Any:
        return d.reason_call(prompt, dory.retrying(lambda: ask(prompt), policy))

    async def workflow(_: None) -> list[Any]:
        n = d.data_call(None, lambda: db.read(dory.sql_session(), "order"))
        return [n, *await asyncio.gather(reason_about("a"), reason_about("b")), await reason_about("c")]

    assert asyncio.run(d.run(None, lambda x: workflow(x))) == [41 + changed, "a!", "b!", "c!"]
    assert sorted(asked) == ["a", "b"] + ["b"] * retried + ["c"]
    assert events.count("VALIDATE begin V") == 1 + changed and events.count("REPAIR") == 0


def test_a_sync_callback_in_an_async_workflow(db: Db) -> None:
    """It returns its value, not something to await."""
    d = db.dory()

    async def workflow(_: None) -> int:
        n: int = d.reason_call("x", lambda: 7)
        return n

    assert asyncio.run(d.run(None, workflow)) == 7


@pytest.mark.parametrize("form", ["async def", "lambda"])
def test_an_async_workflow(db: Db, form: str) -> None:
    refund = Refund(db, 150)

    async def ask(request: dict[str, int]) -> int:
        await asyncio.sleep(0)
        return refund.ask(request)

    async def workflow(name: str) -> Any:
        left = 500 - refund.dory.data_call((name,), lambda: refund.read(name))
        request = {"left": left, "most": 200}
        amount = await refund.dory.reason_call(request, lambda: ask(request))
        return refund.dory.data_call((name, amount), lambda: refund.pay(name, amount))

    # An async def, or anything that returns a coroutine.
    started = refund.dory.run("refunded", workflow if form == "async def" else lambda name: workflow(name))
    assert inspect.iscoroutine(started) and asyncio.run(started) == {"paid": 50}
    assert (db.value("refunded"), refund.model.n) == (500, 2)


def test_what_a_callback_gets(db: Db, events: Events) -> None:
    """run's gets the input, a new copy each time; the other two get nothing.
    A call is named after its callback, or as it says; a lambda has no name."""
    d, seen = db.dory(early_validation="off"), []
    model = Calls(lambda: db.add("order", 1))

    def read() -> int:
        return int(db.read(dory.sql_session(), "order"))

    def workflow(input: dict[str, list[int]]) -> int:
        seen.append(list(input["orders"]))
        input["orders"].append(0)  # the run's own
        n: int = d.data_call(input, read)
        d.reason_call(None, functools.partial(model, n))
        d.reason_call(None, lambda: n, name="last")
        d.reason_call(None, lambda: None)
        return n

    mine = {"orders": [7]}
    assert d.run(mine, workflow) == 42 and mine == {"orders": [7]}
    assert seen == [[7], [7]]
    for call in ("run outside V 0:read", "execute 1:Calls", "execute 2:last", "execute 3:reason_call"):
        assert events.count(f"SPECULATE {call}") == 1


def test_dory_takes_the_engine_or_its_url(db: Db) -> None:
    for business in (db.engine, db.engine.url, db.url):
        d = Dory(business)
        try:
            assert run(d, lambda: d.data_call((), lambda: 1)) == 1
        finally:
            d.close()
    with pytest.raises(TypeError, match="takes the engine"):
        Dory(7)


def test_calls_outside_their_own_workflow_are_refused(db: Db) -> None:
    refund, other = Refund(db), db.dory()
    for call in (refund.dory.data_call, refund.dory.reason_call):
        with pytest.raises(DoryError, match="outside a Dory workflow") as failed:
            call("refunded", lambda: refund.read("refunded"))
        assert failed.value.reason is Reason.UNSUPPORTED
        with pytest.raises(DoryError, match="a call of another Dory"):
            run(other, lambda: call("refunded", lambda: refund.read("refunded")))


def test_workflows_at_the_same_time_keep_the_limit(db: Db) -> None:
    """Eight refunds of 100 at once, of which two fit."""
    refund = Refund(db, engine_kwargs={} if db.backend == "sqlite" else {"pool_size": 10})
    with ThreadPoolExecutor(8) as pool:
        started = [pool.submit(run, refund.dory, refund.workflow, "refunded", 100) for _ in range(8)]
        paid = [workflow.result()["paid"] for workflow in started]
    assert sorted(paid) == [0] * 6 + [100, 100]
    assert db.value("refunded") == 500


# --- the application's sessions -----------------------------------------------------


def test_a_functions_transaction_is_a_savepoint(db: Db) -> None:
    """Its rollback undoes its own transaction, an error it raises the whole
    call, and the workflow goes on."""
    refund = Refund(db)
    d = refund.dory

    def tries() -> str:
        with Session(db.engine) as session:
            with session.begin():
                refund.add(session, "refunded", 1)
            try:
                with session.begin():
                    refund.add(session, "refunded", 50)
                    raise LookupError
            except LookupError:
                return "kept the first"

    def forgets() -> None:
        session = Session(db.engine)
        refund.add(session, "refunded", 7)  # never committed

    def fails() -> None:
        refund.pay("refunded", 100)
        raise ValueError("over the limit")

    def workflow() -> tuple[str, str, int]:
        first, error = d.data_call((), tries), ""
        d.data_call((), forgets)
        try:
            d.data_call((), fails)
        except DataCallError as exc:
            error = str(exc)
        return first, error, d.data_call("refunded", lambda: refund.read("refunded"))

    first, error, value = run(d, workflow)
    assert (first, value) == ("kept the first", 301) and "over the limit" in error
    assert db.value("refunded") == 301


def test_the_sessions_of_a_call_and_sql_session_are_one_transaction(db: Db) -> None:
    refund = Refund(db)

    def both() -> int:
        refund.add(dory.sql_session(), "refunded", 5)
        return refund.read("refunded")

    assert refund.dory.run((), lambda args: refund.dory.data_call(args, both)) == 305
    with pytest.raises(DoryError, match="outside a Data call"):
        dory.sql_session()


def test_what_a_function_may_not_do(db: Db) -> None:
    d = db.dory()

    def connects() -> None:
        with db.engine.connect():
            pass

    def commits_all() -> None:
        with Session(db.engine) as session:
            session.connection().get_transaction().commit()

    def elsewhere() -> None:
        with Session(sa.create_engine("sqlite:///other.sqlite")) as session:
            session.execute(sa.text("SELECT 1"))

    for function, what in ((connects, "connection of the function's own"), (elsewhere, "on another database")):
        with pytest.raises(DoryError, match=what) as failed:
            d.run((), lambda args: d.data_call(args, function))
        assert failed.value.reason is Reason.UNSUPPORTED


def test_a_retry_loop_of_the_application_does_not_see_a_conflict(db: Db, events: Events) -> None:
    """The first time in V the database reports a conflict to the function,
    which would try again on its own: Dory gets it, and validates again."""
    if db.backend != "postgresql":
        pytest.skip("the conflict is raised with PostgreSQL's RAISE")
    refund = Refund(db)
    d, tries = refund.dory, []
    conflict = sa.text("DO $$ BEGIN RAISE EXCEPTION 'conflict' USING ERRCODE = '40001'; END $$")

    def pay() -> str:
        for _ in range(3):
            try:
                with Session(db.engine) as session, session.begin():
                    refund.add(session, "refunded", 10)
                    now = dory.current()
                    if now is not None and now.in_v and not tries:
                        tries.append(1)
                        session.execute(conflict)
                return "paid"
            except Exception:
                tries.append("the loop")
        return "gave up"

    assert d.run((), lambda args: d.data_call(args, pay)) == "paid"
    assert tries == [1] and db.value("refunded") == 310
    assert events.count("VALIDATE begin V") == 2


@pytest.mark.parametrize("how", ["session", "sessionmaker"])
def test_guarded_refuses_sessions_outside_data_calls(db: Db, how: str) -> None:
    """A function that was not passed to data_call: its work would be
    committed at once, however the workflow ends. Nothing is written, also when
    the workflow catches the error."""
    refund = Refund(db)
    d = refund.dory

    def workflow() -> int:
        with dory.guarded(d.config.database_url, "@db_step"):
            before: int = d.data_call("refunded", lambda: refund.read("refunded"))
            try:
                if how == "session":
                    with Session(db.engine) as session, session.begin():
                        refund.add(session, "refunded", 1)
                else:
                    refund.pay("refunded", 1)
            except DoryError:
                pass
            return before

    with pytest.raises(DoryError, match="outside a Data call .what uses the database is marked @db_step") as failed:
        run(d, workflow)
    assert failed.value.reason is Reason.UNSUPPORTED
    assert db.value("refunded") == 300


def test_outside_a_workflow_a_session_is_what_it_was(db: Db) -> None:
    refund = Refund(db)
    assert refund.pay("refunded", 100) == {"paid": 100}
    assert db.value("refunded") == 400


# --- finish: the workflow's last part, for V only --------------------------------------------


class Order:
    """Reads the next order ID, asks an LLM about something else, and places
    the order. While the LLM answers, others take `more` IDs."""

    def __init__(self, db: Db, more: int = 0) -> None:
        self.db = db
        self.llm = Calls(lambda: db.add("order", more) if more else None)

    def __call__(self) -> int:
        n = int(data("read", self.db.read, "order"))
        reason("llm", self.llm, "the same")
        data("insert", self.db.insert, n)
        data("next", self.db.write, "order", n + 1)
        return n


@pytest.mark.parametrize("more", [0, 10])
@pytest.mark.parametrize("sync", [True, False])
def test_finish_runs_in_v_only(db: Db, more: int, sync: bool) -> None:
    """It gets what f returned in V, may make Data calls, and what it returns
    is the workflow's output."""
    order, seen = Order(db, more), []

    async def later() -> int:
        return order()

    def finish(n: int) -> str:
        now = dory.current()
        assert now is not None and now.in_v
        seen.append(n)
        data("log", db.write, "order", 100 + n)
        return f"order {n}"

    d = db.dory(early_validation="off")
    output = run(d, order, finish=finish) if sync else asyncio.run(run(d, later, finish=finish))
    n = 41 + more
    assert output == f"order {n}" and seen == [n]
    assert db.value("order") == 100 + n and db.orders() == [n]


def test_finish_raises_and_nothing_is_committed(db: Db) -> None:
    def finish(_: int) -> None:
        raise ValueError("finish")

    with pytest.raises(ValueError, match="finish"):
        run(db.dory(), Order(db), finish=finish)
    assert db.orders() == [] and db.value("order") == 41
