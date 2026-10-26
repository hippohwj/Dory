"""The airline domain on SQL tables answers every tool call as τ²'s own
in-memory tools do, and ends with the same database: for each task's gold
actions and for a few thousand random calls (IDs in other case, with
spaces, unknown, malformed arguments). The tables hold τ²'s database
exactly, order included."""

from __future__ import annotations

import json
import random
from typing import Any

import pytest
import sqlalchemy as sa
from tau2.data_model.message import ToolCall
from tau2.domains.airline.data_model import FlightDB
from tau2.domains.airline.environment import get_environment, get_tasks
from tau2.environment.environment import Environment

from dory_tau2 import airline


def sql_environment(conn: Any, t: airline.AirlineTables) -> Environment:
    return Environment("airline", "", tools=airline.SQLAirlineTools(t, lambda: conn))


def call(env: Environment, name: str, arguments: dict[str, Any], n: int) -> tuple[str, bool]:
    reply = env.get_response(ToolCall(id=f"c{n}", name=name, arguments=arguments))
    return reply.content, reply.error


def dumped(db: FlightDB) -> str:
    return json.dumps(db.model_dump(), sort_keys=False)


def test_the_tables_hold_the_database_in_order(sqlite_airline, airline_db: FlightDB) -> None:
    engine, t = sqlite_airline
    with engine.connect() as conn:
        back = airline.load_db(conn, t)
    assert back.model_dump() == airline_db.model_dump()
    for kind in ("users", "reservations", "flights"):
        ours, theirs = getattr(back, kind), getattr(airline_db, kind)
        assert all(ours[k].model_dump_json() == theirs[k].model_dump_json() for k in theirs), kind


@pytest.mark.parametrize("task", get_tasks(None), ids=lambda task: f"task{task.id}")
def test_gold_actions_match_tau2(task, sqlite_airline, airline_db: FlightDB) -> None:
    engine, t = sqlite_airline
    memory = get_environment(db=airline_db)
    actions = task.evaluation_criteria.actions or []
    with engine.begin() as conn:
        sql = sql_environment(conn, t)
        for n, action in enumerate(actions):
            expected = call(memory, action.name, action.arguments, n)
            assert call(sql, action.name, action.arguments, n) == expected, action.name
        assert airline.load_db(conn, t).model_dump() == memory.tools.db.model_dump()


def random_calls(db: FlightDB, rng: random.Random, count: int) -> list[tuple[str, dict[str, Any]]]:
    """Tool calls a model might make, right and wrong."""
    users, reservations, flights = list(db.users), list(db.reservations), list(db.flights)
    airports = sorted({f.origin for f in db.flights.values()})
    dates = [f"2024-05-{d:02d}" for d in range(1, 31)]

    def variant(key: str) -> Any:
        return rng.choice([key, key, key.upper(), f"  {key} ", key + "x", 7, None])

    def user_with_methods() -> tuple[str, list[str]]:
        uid = rng.choice(users)
        return uid, list(db.users[uid].payment_methods)

    def some_flights() -> list[Any]:
        chosen = []
        for _ in range(rng.choice([1, 1, 2])):
            number = rng.choice(flights)
            date = rng.choice(list(db.flights[number].dates) + dates[:2])
            chosen.append({"flight_number": variant(number), "date": date})
        return chosen + (["junk"] if rng.random() < 0.05 else [])

    calls: list[tuple[str, dict[str, Any]]] = []
    for _ in range(count):
        kind = rng.randrange(14)
        if kind == 0:
            calls.append(("get_user_details", {"user_id": variant(rng.choice(users))}))
        elif kind == 1:
            calls.append(("get_reservation_details", {"reservation_id": variant(rng.choice(reservations))}))
        elif kind == 2:
            o, d = rng.choice(airports), rng.choice(airports)
            calls.append(("search_direct_flight", {"origin": o, "destination": d, "date": rng.choice(dates)}))
        elif kind == 3:
            o, d = rng.choice(airports), rng.choice(airports)
            calls.append(("search_onestop_flight", {"origin": o, "destination": d, "date": rng.choice(dates + ["2024-5-3"])}))
        elif kind == 4:
            number = rng.choice(flights)
            calls.append(("get_flight_status", {"flight_number": variant(number), "date": rng.choice(dates)}))
        elif kind == 5:
            calls.append(("cancel_reservation", {"reservation_id": variant(rng.choice(reservations))}))
        elif kind == 6:
            rid = rng.choice(reservations)
            uid = db.reservations[rid].user_id
            methods = list(db.users[uid].payment_methods) + ["credit_card_0000000"]
            calls.append(("update_reservation_baggages", {
                "reservation_id": variant(rid), "total_baggages": rng.randrange(5),
                "nonfree_baggages": rng.randrange(4), "payment_id": rng.choice(methods)}))
        elif kind == 7:
            rid = rng.choice(reservations)
            uid = db.reservations[rid].user_id
            methods = list(db.users[uid].payment_methods)
            keep = [{"flight_number": f.flight_number, "date": f.date} for f in db.reservations[rid].flights]
            new = keep if rng.random() < 0.3 else some_flights()
            calls.append(("update_reservation_flights", {
                "reservation_id": variant(rid), "cabin": rng.choice(airline.CABINS + ("first",)),
                "flights": new, "payment_id": rng.choice(methods)}))
        elif kind == 8:
            rid = rng.choice(reservations)
            people = [p.model_dump() for p in db.reservations[rid].passengers]
            if rng.random() < 0.7:
                people[0] = {"first_name": "Ada", "last_name": "Lovelace", "dob": "1815-12-10"}
            else:
                people = people[:-1]
            calls.append(("update_reservation_passengers", {"reservation_id": variant(rid), "passengers": people}))
        elif kind == 9:
            uid, methods = user_with_methods()
            calls.append(("send_certificate", {"user_id": variant(uid), "amount": rng.choice([50, 100, 250])}))
        elif kind == 10:
            uid, methods = user_with_methods()
            legs = some_flights()
            cabin = rng.choice(airline.CABINS)
            pay = [{"payment_id": rng.choice(methods), "amount": rng.choice([100, 500, 1000])}]
            calls.append(("book_reservation", {
                "user_id": variant(uid), "origin": "JFK", "destination": "SFO",
                "flight_type": rng.choice(["one_way", "round_trip"]), "cabin": cabin,
                "flights": legs, "passengers": [{"first_name": "A", "last_name": "B", "dob": "2000-01-01"}],
                "payment_methods": pay, "total_baggages": 1, "nonfree_baggages": 0,
                "insurance": rng.choice(["yes", "no"])}))
        elif kind == 11:
            calls.append(("calculate", {"expression": rng.choice(["2 + 2", "100 * 3 / 7", "1/0", "import os"])}))
        elif kind == 12:
            calls.append((rng.choice(["list_all_airports", "transfer_to_human_agents", "no_such_tool"]),
                          {} if rng.random() < 0.5 else {"summary": "help"}))
        else:
            calls.append(("get_user_details", {"user": "missing_argument"}))
    return calls


def book_one(db: FlightDB, rng: random.Random) -> tuple[str, dict[str, Any]]:
    """A booking that succeeds: a user's gift card pays one available flight."""
    while True:
        uid = rng.choice(list(db.users))
        cards = [m for m in db.users[uid].payment_methods.values() if m.source == "gift_card"]
        number = rng.choice(list(db.flights))
        open_dates = [d for d, s in db.flights[number].dates.items() if s.status == "available"]
        if cards and open_dates:
            date = rng.choice(open_dates)
            price = db.flights[number].dates[date].prices["economy"]
            if cards[0].amount >= price:
                return "book_reservation", {
                    "user_id": uid, "origin": db.flights[number].origin,
                    "destination": db.flights[number].destination, "flight_type": "one_way",
                    "cabin": "economy", "flights": [{"flight_number": number, "date": date}],
                    "passengers": [{"first_name": "A", "last_name": "B", "dob": "2000-01-01"}],
                    "payment_methods": [{"payment_id": cards[0].id, "amount": price}],
                    "total_baggages": 0, "nonfree_baggages": 0, "insurance": "no"}


@pytest.mark.parametrize("seed", range(4))
def test_random_calls_match_tau2(seed: int, sqlite_airline, airline_db: FlightDB) -> None:
    engine, t = sqlite_airline
    rng = random.Random(seed)
    memory = get_environment(db=airline_db)
    calls = random_calls(airline_db, rng, 500)
    for i in range(0, len(calls), 50):
        calls.insert(i, book_one(airline_db, rng))  # up to three succeed, then "Too many reservations"
    errors = 0
    with engine.begin() as conn:
        sql = sql_environment(conn, t)
        for n, (name, arguments) in enumerate(calls):
            expected = call(memory, name, arguments, n)
            got = call(sql, name, arguments, n)
            assert got == expected, (n, name, arguments)
            errors += expected[1]
        assert airline.load_db(conn, t).model_dump() == memory.tools.db.model_dump()
    assert 0 < errors < len(calls)  # both kinds were tried
    assert "HATHAV" in memory.tools.db.reservations


def test_tools_write_only_the_rows_that_change(sqlite_airline) -> None:
    engine, t = sqlite_airline
    with engine.begin() as conn:
        tools = airline.SQLAirlineTools(t, lambda: conn)
        tools.use_tool("get_user_details", user_id="mia_li_3668")
        assert tools.rows_written == 0
        tools.use_tool("cancel_reservation", reservation_id="4WQ150")
        # the reservation's status and one refund row
        assert tools.rows_written == 2
        status = conn.execute(
            sa.select(t.reservations.c.status).where(t.reservations.c.reservation_id == "4WQ150")
        ).scalar_one()
        assert status == "cancelled"


def test_postgresql_holds_the_same_database(pg_url: str, pg_schema: str, airline_db: FlightDB) -> None:
    engine = sa.create_engine(pg_url)
    t, copy = airline.tables(pg_schema), airline.tables(f"{pg_schema}_copy")
    try:
        with engine.begin() as conn:
            airline.materialize(conn, t, airline_db)
            airline.copy_tables(conn, t, copy)
        with engine.connect() as conn:
            assert airline.load_db(conn, copy).model_dump() == airline_db.model_dump()
        memory = get_environment(db=airline_db)
        task = next(task for task in get_tasks(None) if task.id == "7")
        with engine.begin() as conn:
            sql = sql_environment(conn, copy)
            for n, action in enumerate(task.evaluation_criteria.actions or []):
                assert call(sql, action.name, action.arguments, n) == call(memory, action.name, action.arguments, n)
            assert airline.load_db(conn, copy).model_dump() == memory.tools.db.model_dump()
    finally:
        engine.dispose()
