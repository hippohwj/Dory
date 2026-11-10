"""
Task 8 benchmark: the fixtures and the manifest (task8_common).

The manifest tests need nothing else. The database tests need the server
connect_db() uses (TAU2_POSTGRES_*, through psqlODBC for the colleague's
loader) and use their own database, TASK8_DATABASE (tau2_task8_test), whose
template is built from db.json once and kept. connect_db() reads its
database once per process, so run this file on its own:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m pytest -q tests/test_task8.py
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import threading
import time
import types

os.environ.setdefault("TASK8_DATABASE", "tau2_task8_test")

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from premise_bench import task8_common as t8


# ============================================================
# Manifest
# ============================================================

def test_manifest_is_reproducible():
    first = t8.make_manifest(40, "hotspot:0.9", seed=0)
    again = t8.make_manifest(40, "hotspot:0.9", seed=0)
    other = t8.make_manifest(40, "hotspot:0.9", seed=1)

    assert first == again
    assert first["sha256"] != other["sha256"]
    assert len(first["requests"]) == 160

    # Worker w's task t is fixture w * 4 + t + 1, with all of its IDs.
    for request in first["requests"]:
        n = request["worker_id"] * 4 + request["task_number"] + 1
        assert {k: request[k] for k in t8.fixture_ids(n)} == t8.fixture_ids(n)
    assert len({r["request_id"] for r in first["requests"]}) == 160


def test_seats_are_in_the_manifest_only_when_given():
    plain = t8.make_manifest(4, "hotspot:1", seed=0, requests_per_worker=1)
    capacity = t8.make_manifest(4, "hotspot:1", seed=0, requests_per_worker=1, seats=3)

    assert "seats" not in plain and t8.initial_seats(plain) == t8.TARGET_SEATS
    assert capacity["seats"] == 3 and t8.initial_seats(capacity) == 3
    assert capacity["requests"] == plain["requests"]
    assert capacity["sha256"] != plain["sha256"]


def test_private_gives_each_request_its_own_group():
    manifest = t8.make_manifest(40, "private", seed=0)
    groups = [r["target_group"] for r in manifest["requests"]]

    assert len(set(groups)) == 160
    assert all(t8.SHARED_GROUPS <= g < t8.SHARED_GROUPS + t8.PRIVATE_GROUPS for g in groups)


@pytest.mark.parametrize("h", [0.0, 0.5, 0.9, 1.0])
def test_hotspot_share_of_group_0(h):
    groups = [
        r["target_group"]
        for seed in range(200)
        for r in t8.make_manifest(40, f"hotspot:{h}", seed)["requests"]
    ]

    assert all(0 <= g < t8.SHARED_GROUPS for g in groups)
    share = groups.count(0) / len(groups)
    # 32,000 draws: one standard deviation is at most 0.003.
    assert abs(share - t8.hotspot_share(h)) < 0.012


def test_zipf_shares_match_the_design():
    # The design doc's table: theta -> group 0's share, the top 4 groups' share.
    table = {
        0.0: (1.6, 6.2),
        0.5: (6.8, 19.1),
        0.99: (20.7, 43.3),
        1.2: (29.3, 55.4),
        1.5: (42.3, 70.7),
        2.0: (61.4, 87.4),
    }
    for theta, (first, top4) in table.items():
        shares = t8.zipf_shares(theta)
        assert round(shares[0] * 100, 1) == first
        assert round(sum(shares[:4]) * 100, 1) == top4

    groups = [
        r["target_group"]
        for seed in range(200)
        for r in t8.make_manifest(40, "zipf:1.2", seed)["requests"]
    ]
    assert abs(groups.count(0) / len(groups) - t8.zipf_shares(1.2)[0]) < 0.012


def test_request_text_names_the_trip():
    request = t8.make_manifest(1, "hotspot:1", seed=0)["requests"][0]
    person = request["companion"]

    assert request["date"] == "2024-06-01"
    assert "on June 1, 2024" in request["request_text"]
    assert "my May 10 flight" in request["request_text"]
    assert f"{person['first_name']} {person['last_name']}, DOB {person['dob']}" in request["request_text"]


@pytest.mark.parametrize("policy", ["hotspot:1.5", "hotspot", "zipf:-1", "uniform", "private:1"])
def test_bad_policies_are_refused(policy):
    with pytest.raises(ValueError):
        t8.make_manifest(1, policy, seed=0)


def test_more_requests_than_fixtures_are_refused():
    with pytest.raises(ValueError):
        t8.make_manifest(41, "private", seed=0)


# ============================================================
# Template (database)
# ============================================================

needs_database = pytest.mark.skipif(
    not os.environ.get("TAU2_POSTGRES_HOST"),
    reason="needs TAU2_POSTGRES_HOST",
)


@pytest.fixture(scope="module")
def database():
    try:
        t8.odbc_config()
    except RuntimeError as e:
        pytest.skip(str(e))
    t8.build_template()
    t8.reset_business_database()
    return t8.TASK8_DATABASE


@pytest.fixture
def engine(database):
    engine = sa.create_engine(t8.database_url(database))
    yield engine
    engine.dispose()


@needs_database
def test_fixture_counts(engine):
    from premise_bench.task7_dory_common import source_db

    # Exact IDs, not LIKE patterns: db.json has its own certificate_... and
    # credit_card_... payment methods.
    ids = {
        key: [t8.fixture_ids(n)[key] for n in range(1, 161)]
        for key in t8.fixture_ids(1)
    }

    with engine.connect() as conn:
        def count(sql: str, key: str) -> int:
            return conn.scalar(sa.text(sql), {"ids": ids[key]})

        assert count("SELECT count(*) FROM users WHERE user_id = ANY(:ids)", "customer_id") == 160
        assert count(
            "SELECT count(*) FROM user_payment_methods "
            "WHERE payment_method_id = ANY(:ids) AND source = 'certificate' AND amount = 500",
            "certificate_id",
        ) == 160
        assert count(
            "SELECT count(*) FROM user_payment_methods "
            "WHERE payment_method_id = ANY(:ids) AND source = 'credit_card'",
            "credit_card_id",
        ) == 160

        # One past one-way trip on HAT271 on May 10 per customer.
        history = "historical_reservation_id"
        assert count("SELECT count(*) FROM reservations WHERE reservation_id = ANY(:ids)", history) == 160
        assert count(
            "SELECT count(*) FROM reservation_flights "
            "WHERE reservation_id = ANY(:ids) AND flight_index = 0 "
            f"AND flight_number = '{t8.TARGET_FLIGHT}' AND date = '{t8.PAST_DATE}'",
            history,
        ) == 160
        assert count("SELECT count(*) FROM reservation_passengers WHERE reservation_id = ANY(:ids)", history) == 160
        assert count("SELECT count(*) FROM reservation_payments WHERE reservation_id = ANY(:ids)", history) == 160

        # 224 groups of the three ORD->PHL flights.
        dates = [t8.group_date(g) for g in range(t8.SHARED_GROUPS + t8.PRIVATE_GROUPS)]
        rows = conn.execute(
            sa.text("SELECT * FROM flight_dates WHERE date = ANY(:dates)"),
            {"dates": dates},
        ).mappings().all()
        assert len(rows) == 224 * 3
        assert {r["flight_number"] for r in rows} == set(t8.candidate_flights(source_db))
        for r in rows:
            source = source_db.flights[r["flight_number"]].dates[t8.SOURCE_DATE]
            if r["flight_number"] == t8.TARGET_FLIGHT:
                assert (r["available_economy"], r["price_economy"]) == (t8.TARGET_SEATS, t8.TARGET_PRICE)
            else:
                assert r["available_economy"] == source.available_seats["economy"]
                assert r["price_economy"] == source.prices["economy"]
            assert r["available_business"] == source.available_seats["business"]
            assert r["status"] == "available"

        assert conn.scalar(sa.text("SELECT count(*) FROM booking_audit")) == 0
        assert conn.scalar(sa.text("SELECT version FROM task8_fixture")) == t8.FIXTURE_VERSION


@needs_database
def test_physical_design(engine):
    """PHYSICAL_DESIGN is in place: the predicate locks the tools take stay off unrelated requests."""

    from premise_bench.task7_dory_common import source_db

    def plan(conn, sql: str) -> str:
        return "\n".join(conn.scalars(sa.text(f"EXPLAIN (COSTS OFF) {sql}")).all())

    with engine.connect() as conn:
        assert conn.scalar(sa.text(
            "SELECT am.amname FROM pg_class c JOIN pg_am am ON am.oid = c.relam "
            "WHERE c.relname = 'reservations_user_id'"
        )) == "hash"
        assert "fillfactor=30" in conn.scalar(sa.text(
            "SELECT array_to_string(reloptions, ',') FROM pg_class WHERE relname = 'flight_dates'"
        ))
        # A date's three flights on three pages: a search takes row locks only.
        pages = conn.scalar(sa.text(
            "SELECT count(DISTINCT (ctid::text::point)[0]) FROM flight_dates WHERE date = :date"
        ), {"date": t8.group_date(0)})
        assert pages == len(t8.candidate_flights(source_db))

        # No lookup the tools make scans a table that bookings write.
        lookups = [
            "SELECT reservation_id FROM reservations WHERE user_id = 'customer_0001' "
            "ORDER BY reservation_id",
            "SELECT request_id, arguments FROM booking_audit WHERE booking_id = 'booking_0001'",
            "SELECT * FROM user_payment_methods WHERE user_id = 'customer_0001' "
            "ORDER BY payment_method_id",
            f"SELECT * FROM flight_dates WHERE date = '{t8.group_date(0)}' "
            f"AND flight_number = '{t8.TARGET_FLIGHT}'",
        ]
        # get_reservation_details' reads of a reservation's rows (the
        # colleague's SQL), each through its table's hash index.
        children = {
            "reservation_flights": "SELECT flight_number, origin, destination, date, price "
            "FROM reservation_flights WHERE reservation_id = 'history_0001' ORDER BY flight_index",
            "reservation_passengers": "SELECT first_name, last_name, dob FROM reservation_passengers "
            "WHERE reservation_id = 'history_0001' ORDER BY passenger_index",
            "reservation_payments": "SELECT payment_id, amount FROM reservation_payments "
            "WHERE reservation_id = 'history_0001' ORDER BY payment_index",
        }
        lookups += list(children.values())
        for sql in lookups:
            assert "Seq Scan" not in plan(conn, sql), sql

        # Both hash indexes have their HASH_BUCKETS buckets (a metapage and
        # a bitmap page besides). booking_audit's lookup goes through its
        # hash index; the table is empty but keeps its pages, and autovacuum
        # leaves it unanalyzed.
        for index in (
            "reservations_user_id", "reservations_reservation_id_hash", "booking_audit_booking_id_hash",
            *(f"{table}_reservation_id_hash" for table in children),
        ):
            assert conn.scalar(sa.text(
                "SELECT pg_relation_size(:index) / current_setting('block_size')::int"
            ), {"index": index}) >= t8.HASH_BUCKETS + 2, index
        assert "booking_audit_booking_id_hash" in plan(conn, lookups[1])
        assert "reservations_user_id" in plan(conn, lookups[0])
        for table, sql in children.items():
            assert f"{table}_reservation_id_hash" in plan(conn, sql), plan(conn, sql)
        # The lookup a foreign key to reservations makes.
        assert "reservations_reservation_id_hash" in plan(
            conn,
            "SELECT 1 FROM ONLY reservations x WHERE reservation_id = 'booking_0001' FOR KEY SHARE OF x",
        )
        assert conn.scalar(sa.text("SELECT count(*) FROM booking_audit")) == 0
        assert conn.scalar(sa.text("SELECT pg_relation_size('booking_audit')")) > 0
        options = conn.scalar(sa.text(
            "SELECT array_to_string(reloptions, ',') FROM pg_class WHERE relname = 'booking_audit'"
        ))
        assert "autovacuum_enabled=false" in options and "vacuum_truncate=false" in options


@needs_database
def test_every_group_searches_the_same_candidates(engine):
    from sqlalchemy.orm import Session

    from premise_bench.task7_dory_common import SessionAirlineTools, source_db, to_json_value

    def search(session, date):
        tools = SessionAirlineTools(source_db, session)
        return to_json_value(tools.search_direct_flight(t8.ORIGIN, t8.DESTINATION, date))

    with Session(engine) as session:
        expected = None
        for group in range(t8.SHARED_GROUPS + t8.PRIVATE_GROUPS):
            date = t8.group_date(group)
            first = search(session, date)
            assert search(session, date) == first  # the same rows, in the same order
            found = sorted(first, key=lambda f: f["flight_number"])
            if expected is None:
                expected = found
            assert found == expected

    assert [f["flight_number"] for f in expected] == ["HAT139", "HAT271", "HAT289"]
    target = expected[1]
    assert target["available_seats"]["economy"] == t8.TARGET_SEATS
    assert target["prices"]["economy"] == t8.TARGET_PRICE


@needs_database
def test_fixture_ids_are_new(engine):
    from premise_bench.task7_dory_common import source_db

    ids = [v for n in range(1, 161) for v in t8.fixture_ids(n).values()]
    assert len(ids) == len(set(ids))

    known = (
        set(source_db.users)
        | set(source_db.reservations)
        | {m for u in source_db.users.values() for m in u.payment_methods}
    )
    assert not known & set(ids)

    with engine.connect() as conn:
        bookings = [t8.fixture_ids(n)["new_booking_id"] for n in range(1, 161)]
        assert conn.scalar(
            sa.text("SELECT count(*) FROM reservations WHERE reservation_id = ANY(:ids)"),
            {"ids": bookings},
        ) == 0


@needs_database
def test_template_holds_no_execution_records(database):
    assert t8.schemas(t8.TASK8_TEMPLATE) == ["public"]
    assert set(t8.table_hashes(t8.TASK8_TEMPLATE)) == {
        "booking_audit", "flight_dates", "flights", "reservation_flights",
        "reservation_passengers", "reservation_payments", "reservations",
        "task8_fixture", "user_payment_methods", "user_saved_passengers", "users",
    }


@needs_database
def test_reset_restores_every_table(engine):
    before = t8.table_hashes(t8.TASK8_DATABASE)
    assert before == t8.table_hashes(t8.TASK8_TEMPLATE)

    with engine.begin() as conn:
        conn.execute(sa.text(
            "UPDATE flight_dates SET available_economy = available_economy - 2 "
            f"WHERE flight_number = '{t8.TARGET_FLIGHT}' AND date = '{t8.group_date(0)}'"
        ))
        conn.execute(sa.text(
            "DELETE FROM user_payment_methods WHERE payment_method_id = 'certificate_0001'"
        ))
        conn.execute(sa.text(
            "INSERT INTO booking_audit VALUES "
            "('request_0001', 'booking_0001', 'HAT271', '2024-06-01', 400, 398, 2, 348, '{}')"
        ))
    engine.dispose()

    changed = t8.table_hashes(t8.TASK8_DATABASE)
    assert {t for t in before if before[t] != changed[t]} == {
        "flight_dates", "user_payment_methods", "booking_audit",
    }

    t8.reset_business_database()
    assert t8.table_hashes(t8.TASK8_DATABASE) == before


# ============================================================
# Database tools (database)
# ============================================================

@pytest.fixture
def fresh(database):
    """The business database as the template has it, and an engine on it."""

    t8.reset_business_database()
    engine = sa.create_engine(t8.database_url(database))
    yield engine
    engine.dispose()


@contextlib.contextmanager
def serializable(engine):
    with Session(engine) as session, session.begin():
        session.connection(execution_options={"isolation_level": "SERIALIZABLE"})
        yield session


def booking_args(n: int, group: int, passengers: int = 2) -> dict:
    ids = t8.fixture_ids(n)
    people = [t8.customer(n), t8.companion(n)][:passengers]
    return {
        "user_id": ids["customer_id"],
        "origin": t8.ORIGIN,
        "destination": t8.DESTINATION,
        "flight_type": "one_way",
        "cabin": "economy",
        "flights": [{"flight_number": t8.TARGET_FLIGHT, "date": t8.group_date(group)}],
        "passengers": people,
        "payment_methods": [
            {"payment_id": ids["certificate_id"], "amount": t8.TARGET_PRICE * len(people)}
        ],
        "total_baggages": 0,
        "nonfree_baggages": 0,
        "insurance": "no",
    }


def book(engine, n: int, group: int, passengers: int = 2) -> dict:
    ids = t8.fixture_ids(n)
    with serializable(engine) as session:
        return t8.book_reservation(
            session,
            booking_args(n, group, passengers),
            ids["request_id"],
            ids["new_booking_id"],
        )


def seats(engine, group: int) -> int:
    with engine.connect() as conn:
        return conn.scalar(
            sa.text(
                "SELECT available_economy FROM flight_dates "
                "WHERE flight_number = :f AND date = :d"
            ),
            {"f": t8.TARGET_FLIGHT, "d": t8.group_date(group)},
        )


def rows(engine, sql: str, **params) -> list[dict]:
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(sa.text(sql), params).mappings()]


@needs_database
def test_reads_return_the_fixtures(fresh):
    with serializable(fresh) as session:
        user = t8.get_user_details(session, "customer_0001")
        past = t8.get_reservation_details(session, "history_0001")
        found = t8.search_direct_flight(session, t8.ORIGIN, t8.DESTINATION, t8.group_date(0))
        assert t8.search_direct_flight(session, t8.ORIGIN, t8.DESTINATION, t8.group_date(0)) == found

    assert user["reservations"] == ["history_0001"]
    assert user["payment_methods"]["certificate_0001"]["amount"] == 500
    assert user["payment_methods"]["credit_card_0001"]["source"] == "credit_card"
    assert [(f["flight_number"], f["date"]) for f in past["flights"]] == [(t8.TARGET_FLIGHT, t8.PAST_DATE)]
    assert [f["flight_number"] for f in found] == ["HAT139", "HAT271", "HAT289"]


@needs_database
def test_booking_has_every_effect(fresh):
    args = booking_args(1, group=0)
    reservation = book(fresh, 1, group=0)

    assert reservation["reservation_id"] == "booking_0001"
    assert reservation["created_at"] == t8.FROZEN_NOW
    assert [(f["flight_number"], f["date"], f["price"]) for f in reservation["flights"]] == [
        (t8.TARGET_FLIGHT, t8.group_date(0), t8.TARGET_PRICE)
    ]
    assert reservation["passengers"] == args["passengers"]
    assert reservation["payment_history"] == [{"payment_id": "certificate_0001", "amount": 348}]

    assert seats(fresh, 0) == 398
    methods = {r["payment_method_id"] for r in rows(
        fresh, "SELECT payment_method_id FROM user_payment_methods WHERE user_id = 'customer_0001'"
    )}
    assert methods == {"credit_card_0001"}  # the certificate is consumed whole
    assert rows(fresh, "SELECT * FROM booking_audit") == [{
        "request_id": "request_0001",
        "booking_id": "booking_0001",
        "flight_number": t8.TARGET_FLIGHT,
        "date": t8.group_date(0),
        "seats_before": 400,
        "seats_after": 398,
        "passengers": 2,
        "charge": 348,
        "arguments": t8.canonical_arguments(args),
    }]


@needs_database
def test_booking_is_idempotent_on_its_id(fresh):
    first = book(fresh, 1, group=0)
    assert book(fresh, 1, group=0) == first
    assert seats(fresh, 0) == 398
    assert len(rows(fresh, "SELECT * FROM booking_audit")) == 1

    with pytest.raises(t8.BookingRejected):
        book(fresh, 1, group=0, passengers=1)
    with pytest.raises(t8.BookingRejected), serializable(fresh) as session:
        t8.book_reservation(session, booking_args(1, 0), "request_0002", "booking_0001")
    assert seats(fresh, 0) == 398


@needs_database
def test_no_seats_rejects_and_writes_nothing(fresh):
    with fresh.begin() as conn:
        conn.execute(
            sa.text(
                "UPDATE flight_dates SET available_economy = 3 "
                "WHERE flight_number = :f AND date = :d"
            ),
            {"f": t8.TARGET_FLIGHT, "d": t8.group_date(5)},
        )

    book(fresh, 1, group=5)
    with pytest.raises(t8.BookingRejected, match="not enough seats"):
        book(fresh, 2, group=5)

    assert seats(fresh, 5) == 1
    assert rows(fresh, "SELECT reservation_id FROM reservations WHERE reservation_id = 'booking_0002'") == []
    assert len(rows(
        fresh,
        "SELECT * FROM user_payment_methods WHERE payment_method_id = 'certificate_0002'",
    )) == 1
    assert [r["request_id"] for r in rows(fresh, "SELECT request_id FROM booking_audit")] == ["request_0001"]


@needs_database
def test_concurrent_bookings_lose_no_update(fresh):
    """Both take their snapshot before either books; SERIALIZABLE and the
    conditional update must still take exactly 2 seats each."""

    barrier = threading.Barrier(2)
    failures = []

    def run(n: int) -> None:
        ids = t8.fixture_ids(n)
        for attempt in range(5):
            try:
                with serializable(fresh) as session:
                    session.execute(sa.text("SELECT count(*) FROM flight_dates"))  # the snapshot
                    if attempt == 0:
                        barrier.wait(timeout=10)
                    t8.book_reservation(
                        session, booking_args(n, 0), ids["request_id"], ids["new_booking_id"]
                    )
                return
            except sa.exc.DBAPIError as e:
                if getattr(e.orig, "sqlstate", None) not in ("40001", "40P01"):
                    raise
                failures.append(n)
        raise AssertionError(f"request {n} kept failing")

    threads = [threading.Thread(target=run, args=(n,)) for n in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert failures  # the two bookings did overlap
    assert seats(fresh, 0) == 396
    audit = rows(fresh, "SELECT seats_before, seats_after FROM booking_audit ORDER BY seats_before")
    assert audit == [{"seats_before": 398, "seats_after": 396}, {"seats_before": 400, "seats_after": 398}]


@needs_database
def test_enforce_deadline(fresh):
    def statement_timeout_ms(session) -> int:
        return int(session.execute(sa.text(
            "SELECT setting FROM pg_settings WHERE name = 'statement_timeout'"
        )).scalar())

    with serializable(fresh) as session:
        t8.enforce_deadline(session)  # no deadline: nothing set
        assert statement_timeout_ms(session) == 0

    with t8.request_deadline(5.0), serializable(fresh) as session:
        t8.enforce_deadline(session)
        assert 4000 < statement_timeout_ms(session) <= 5000

    with t8.request_deadline(0.0), pytest.raises(t8.DeadlineExceeded), serializable(fresh) as session:
        t8.enforce_deadline(session)


@needs_database
def test_blocked_booking_is_cancelled_at_the_deadline(fresh):
    holder = fresh.connect()
    holder.begin()
    holder.execute(
        sa.text(
            "UPDATE flight_dates SET available_economy = available_economy "
            "WHERE flight_number = :f AND date = :d"
        ),
        {"f": t8.TARGET_FLIGHT, "d": t8.group_date(0)},
    )
    try:
        ids = t8.fixture_ids(1)
        started = time.monotonic()
        with pytest.raises(sa.exc.DBAPIError) as raised:
            with t8.request_deadline(0.5), serializable(fresh) as session:
                pid = session.execute(sa.text("SELECT pg_backend_pid()")).scalar()
                t8.enforce_deadline(session)
                t8.book_reservation(
                    session, booking_args(1, 0), ids["request_id"], ids["new_booking_id"]
                )
        elapsed = time.monotonic() - started

        assert raised.value.orig.sqlstate == "57014"
        assert 0.4 < elapsed < 2.0
        # Asked through the holder: the pool would hand this test the
        # cancelled session's own connection, which then reads as active.
        state = holder.execute(
            sa.text("SELECT state, xact_start FROM pg_stat_activity WHERE pid = :pid"),
            {"pid": pid},
        ).mappings().all()
        assert state == [] or (state[0]["state"] == "idle" and state[0]["xact_start"] is None)
    finally:
        holder.rollback()
        holder.close()

    assert rows(fresh, "SELECT * FROM booking_audit") == []
    assert seats(fresh, 0) == 400


# ============================================================
# Reasoning, workflow and checks
# ============================================================

@pytest.fixture
def no_delay(monkeypatch):
    """Reasoning without its pause, and execution counts from zero."""

    from collections import Counter

    monkeypatch.setattr(t8, "REASONING_SECONDS", 0.0)
    monkeypatch.setattr(t8, "_executions", Counter())


def manifest_request(n: int, policy: str = "private") -> dict:
    return t8.make_manifest(40, policy, seed=0)["requests"][n - 1]


def direct_db(engine, after=None):
    """Each tool call in its own SERIALIZABLE transaction, committed; no DBOS."""

    def db(name, **args):
        with serializable(engine) as session:
            value = t8.TOOLS[name](session, **args)
        if after is not None:
            after(name, value)
        return value

    return db


def run_request(engine, req, reason=t8.reasoning_call, view=t8.full_view, after=None):
    with t8.request_context(req["request_id"]):
        return t8.task8_body(req, direct_db(engine, after), reason, view)


def seen_for(price: int = 174, seats: int = 400, certificate: float = 500.0) -> dict:
    """A confirm_booking input for request 1, with this price, seats and certificate."""

    req = manifest_request(1)
    person = t8.customer(1)
    return {
        "request": req["request_text"],
        "user": {
            "user_id": "customer_0001",
            "name": {"first_name": person["first_name"], "last_name": person["last_name"]},
            "dob": person["dob"],
            "payment_methods": {
                "certificate_0001": {"source": "certificate", "id": "certificate_0001", "amount": certificate},
                "credit_card_0001": {"source": "credit_card", "id": "credit_card_0001", "brand": "visa", "last_four": "1001"},
            },
            "reservations": ["history_0001"],
        },
        "past": {"flights": [{
            "flight_number": t8.TARGET_FLIGHT, "origin": t8.ORIGIN, "destination": t8.DESTINATION,
            "date": t8.PAST_DATE, "price": t8.PAST_PRICE,
        }]},
        "params": {
            "origin": t8.ORIGIN, "destination": t8.DESTINATION,
            "date": req["date"], "flight_number": t8.TARGET_FLIGHT,
        },
        "search": [
            {"flight_number": "HAT139", "available_seats": {"business": 7, "economy": 1, "basic_economy": 7},
             "prices": {"business": 395, "economy": 114, "basic_economy": 65}},
            {"flight_number": t8.TARGET_FLIGHT, "available_seats": {"business": 14, "economy": seats, "basic_economy": 20},
             "prices": {"business": 338, "economy": price, "basic_economy": 83}},
        ],
    }


def test_request_text_parses_back():
    req = manifest_request(37)
    assert t8.requested_date(req["request_text"]) == req["date"]
    assert t8.requested_companion(req["request_text"]) == req["companion"]
    assert t8.requested_budget(req["request_text"]) == t8.BUDGET


def test_rule_books_two_passengers_within_budget():
    seen = seen_for()
    proposal = t8.decide(seen)

    assert proposal["action"] == "book"
    args = proposal["args"]
    assert len(args["passengers"]) == 2
    assert args["payment_methods"] == [{"payment_id": "certificate_0001", "amount": 348}]
    assert args["flights"] == [{"flight_number": t8.TARGET_FLIGHT, "date": seen["params"]["date"]}]
    assert t8.user_declines(seen, proposal) is None


def test_rule_drops_the_companion_over_budget():
    seen = seen_for(price=300)
    proposal = t8.decide(seen)

    assert [p["first_name"] for p in proposal["args"]["passengers"]] == [t8.customer(1)["first_name"]]
    assert proposal["args"]["payment_methods"][0]["amount"] == 300
    assert t8.user_declines(seen, proposal) is None


def test_rule_declines_without_seats_or_certificate():
    assert t8.decide(seen_for(seats=1)) == {
        "action": "none",
        "reason": f"not enough seats on {t8.TARGET_FLIGHT} on {seen_for()['params']['date']}",
    }
    assert t8.decide(seen_for(certificate=300.0))["reason"] == "no single certificate covers $348"


def test_the_customer_declines_tampered_proposals():
    seen = seen_for()
    good = t8.decide(seen)

    def tampered(**changes):
        args = {**good["args"], **changes}
        return t8.user_declines(seen, {"action": "book", "args": args})

    flights = good["args"]["flights"]
    assert tampered(flights=[{**flights[0], "flight_number": "HAT289"}]) == "not the same flight as my earlier trip"
    assert tampered(flights=[{**flights[0], "date": t8.group_date(5)}]) == "not the date I asked for"
    assert tampered(insurance="yes") == "I want no insurance and no bags"
    assert tampered(payment_methods=[{"payment_id": "credit_card_0001", "amount": 348}]) == "I pay with exactly one certificate"
    assert tampered(payment_methods=[{"payment_id": "certificate_0001", "amount": 520}]) == "$520 is over my $500 budget"
    assert tampered(passengers=good["args"]["passengers"][:1]) == "not the passengers I asked for"
    assert tampered(passengers=good["args"]["passengers"] * 2) == "not the passengers I asked for"
    assert tampered(payment_methods=[{"payment_id": "certificate_0001", "amount": 300}]) == (
        "$300 is not the fare for 2 passengers"
    )


def test_facts_view_changes_only_the_search():
    seen = seen_for()
    history = [[key, seen[key]] for key in ("request", "user", "past", "params", "search")]
    projected = t8.facts_view(history)

    assert [entry for entry in projected if entry[0] != "search"] == history[:-1]
    assert dict(projected)["search"] == {
        "flight_number": t8.TARGET_FLIGHT, "price": 174, "seats_for_2": True, "seats_for_1": True,
    }
    assert t8.facts_view(history[:-1]) == history[:-1]  # before the search: what dory sees


def test_sleep_within_deadline():
    started = time.monotonic()
    with t8.request_deadline(0.2), pytest.raises(t8.DeadlineExceeded):
        t8.sleep_within_deadline(5.0)
    assert 0.15 < time.monotonic() - started < 1.0
    t8.sleep_within_deadline(0.01)  # no deadline


# ============================================================
# The model behind the reasoning calls (no database)
# ============================================================

def history_for(seen: dict, *keys: str) -> list[list]:
    return [[key, seen[key]] for key in ("request", "user", *keys)]


def booking_for(seen: dict) -> dict:
    """What book_reservation would return for seen's proposal."""

    args = t8.decide(seen)["args"]
    return {
        "reservation_id": "booking_0001",
        "flights": [{**args["flights"][0], "origin": t8.ORIGIN, "destination": t8.DESTINATION, "price": 174}],
        "passengers": args["passengers"],
        "payment_history": args["payment_methods"],
    }


def canned_db(seen: dict) -> tuple:
    """task8_body's db without a database: the tools answer from seen; the calls are kept."""

    calls = []

    def db(name, **args):
        calls.append(name)
        return {
            "get_user_details": lambda: seen["user"],
            "get_reservation_details": lambda: seen["past"],
            "search_direct_flight": lambda: seen["search"],
            "book_reservation": lambda: booking_for(seen),
        }[name]()

    return db, calls


@pytest.fixture
def fake_llm(monkeypatch):
    """The fake backend: dory.FakeLLMServer behind the openai client, d = 0.05 s."""

    from collections import Counter

    pytest.importorskip("openai")
    pytest.importorskip("dory")
    monkeypatch.setattr(t8, "LLM", t8.LLMSettings(backend="fake", model=t8.FAKE_MODEL))
    monkeypatch.setattr(t8, "REASONING_SECONDS", 0.05)
    monkeypatch.setattr(t8, "_executions", Counter())


@pytest.fixture
def model_server(monkeypatch):
    """
    A model server for the real backend: dory.FakeLLMServer answering what
    answer(request) gives (the scripted answer unless a test sets another),
    reached directly (no proxy), d = 0.
    """

    from collections import Counter

    pytest.importorskip("openai")
    dory = pytest.importorskip("dory")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setattr(t8, "REASONING_SECONDS", 0.0)
    monkeypatch.setattr(t8, "_executions", Counter())
    answers = {"answer": t8.fake_model_answer}
    servers = []

    def use(latency: float = 0.0, **settings):
        """A server with this latency, and the real backend's settings pointing at it."""

        server = dory.FakeLLMServer(
            lambda request: answers["answer"](request), latency_seconds=(latency, latency)
        ).start()
        servers.append(server)
        values = {"backend": "real", "model": "model-a", "base_url": server.base_url, "api_key": "key-a", **settings}
        monkeypatch.setattr(t8, "LLM", t8.LLMSettings(**values))
        return server

    yield types.SimpleNamespace(use=use, answers=answers)
    for server in servers:
        server.stop()


def test_llm_settings_from_the_environment():
    assert t8.llm_settings({}) == t8.LLMSettings()
    assert t8.llm_settings({}).backend == "scripted" and t8.LLM.backend in t8.LLM_BACKENDS
    fake = t8.llm_settings({"TASK8_LLM": "fake"})
    assert (fake.backend, fake.model, fake.base_url, fake.api_key) == ("fake", t8.FAKE_MODEL, None, None)
    real = t8.llm_settings({
        "TASK8_LLM": "real", "TASK8_LLM_MODEL": "model-a", "TASK8_LLM_BASE_URL": "http://model:8000/v1",
        "OPENAI_API_KEY": "key-a", "TASK8_LLM_TEMPERATURE": "none", "TASK8_LLM_JSON_MODE": "0",
        "TASK8_LLM_EXTRA_BODY": '{"max_tokens": 300}', "TASK8_LLM_TIMEOUT": "30", "TASK8_LLM_MAX_RETRIES": "1",
    })
    assert real == t8.LLMSettings(
        backend="real", model="model-a", base_url="http://model:8000/v1", api_key="key-a",
        temperature=None, json_mode=False, extra_body='{"max_tokens": 300}', timeout=30.0, max_retries=1,
    )
    assert t8.llm_settings({"TASK8_LLM": "real", "TASK8_LLM_MODEL": "m", "TASK8_LLM_API_KEY": "own",
                            "OPENAI_API_KEY": "other"}).api_key == "own"
    for bad, message in [
        ({"TASK8_LLM": "gpt"}, "expected one of scripted, fake, real"),
        ({"TASK8_LLM": "real"}, "needs TASK8_LLM_MODEL"),
        ({"TASK8_LLM_EXTRA_BODY": "[1]"}, "must be a JSON object"),
        ({"TASK8_LLM_JSON_MODE": "maybe"}, "expected 1 or 0"),
        ({"TASK8_LLM_TIMEOUT": "0"}, "must be positive"),
    ]:
        with pytest.raises(ValueError, match=message):
            t8.llm_settings(bad)


def test_a_run_records_the_model_without_its_url_or_key():
    real = t8.LLMSettings(backend="real", model="model-a", base_url="http://model:8000/v1", api_key="key-a")
    record = t8.llm_record(real)

    assert record == {
        "backend": "real", "model": "model-a", "temperature": 0.0, "json_mode": True, "extra_body": {},
        "timeout": 120.0, "max_retries": 3, "prompt_sha256": t8.PROMPT_SHA256,
    }
    assert "key-a" not in repr(real) and "model:8000" not in str(record)
    assert t8.llm_record(t8.LLMSettings()) == {"backend": "scripted"}
    # Dory's contract version of the reasoning step follows the model.
    assert t8.reasoning_version(t8.LLMSettings()) == "task8-scripted"
    other = t8.reasoning_version(dataclasses.replace(real, model="model-b"))
    assert t8.reasoning_version(real).startswith("task8-real-") and t8.reasoning_version(real) != other
    assert t8.reasoning_version(dataclasses.replace(real, base_url="http://elsewhere/v1")) == t8.reasoning_version(real)


def test_model_answers_take_the_scripted_shape():
    parse = t8.parse_answer
    params = {"origin": "ORD", "destination": "PHL", "date": "2024-08-04", "flight_number": "HAT271"}

    assert parse("search_params", json.dumps(params)) == params
    assert parse("search_params", "```json\n" + json.dumps({**params, "note": "x"}) + "\n```") == params
    assert parse("search_params", "<think>{maybe}</think>\n" + json.dumps(params)) == params
    assert parse("search_params", "Here it is: " + json.dumps(params) + " Done.") == params
    assert parse("search_params", '{"origin": "ORD"}') == {**dict.fromkeys(params), "origin": "ORD"}
    assert parse("pick_history", "history_0001") == {"unparsed": "history_0001"}
    assert parse("confirm_booking", '{"action": "none", "reason": "full", "x": 1}') == {"action": "none", "reason": "full"}
    assert parse("confirm_booking", '{"action": "book", "args": {"a": 1}, "why": "ok"}') == {"action": "book", "args": {"a": 1}}
    assert parse("final_response", '{"text": "Booked."}') == {"text": "Booked."}
    assert parse("final_response", " Booked, no JSON. ") == {"text": "Booked, no JSON."}


def test_a_decision_not_to_book_may_use_other_words():
    full = t8.decide(seen_for(seats=1))
    good = t8.decide(seen_for())

    assert t8.agrees("confirm_booking", {"action": "none", "reason": "the flight is full"}, full)
    assert not t8.agrees("confirm_booking", good, full)
    assert not t8.agrees("confirm_booking", {"action": "none", "reason": "no"}, good)
    assert t8.agrees("confirm_booking", good, good)
    amount_off = {"action": "book", "args": {**good["args"], "payment_methods": [{"payment_id": "certificate_0001", "amount": 340}]}}
    assert not t8.agrees("confirm_booking", amount_off, good)
    # A number written as a float is the same number.
    as_float = {"action": "book", "args": {**good["args"], "payment_methods": [{"payment_id": "certificate_0001", "amount": 348.0}]}}
    assert t8.agrees("confirm_booking", as_float, good)
    assert not t8.agrees("pick_history", {"reservation_id": None}, {"reservation_id": "history_0001"})


def test_the_fake_model_answers_the_scripted_answers(fake_llm):
    """Every stage, in both views, through the openai client and the fake
    server: the scripted answer, at least d, with the call's usage traced."""

    seen = {**seen_for(), "proposal": t8.decide(seen_for()), "booking": booking_for(seen_for())}
    seen["pick"] = {"reservation_id": "history_0001"}
    histories = {
        "pick_history": history_for(seen),
        "search_params": history_for(seen, "pick", "past"),
        "confirm_booking": history_for(seen, "pick", "past", "params", "search"),
        "final_response": history_for(seen, "pick", "past", "params", "search", "proposal", "booking"),
    }
    with t8.request_context("request_0001"):
        for stage, history in histories.items():
            for view in (t8.full_view, t8.facts_view):
                started = time.monotonic()
                assert t8.reasoning_call(stage, view(history)) == t8.scripted_answer(stage, view(history))
                assert time.monotonic() - started >= 0.05
    events = t8.request_trace("request_0001")

    assert t8.reasoning_executions("request_0001") == {stage: 2 for stage in t8.STAGES}
    assert [e["stage"] for e in events] == [stage for stage in t8.STAGES for _ in range(2)]
    for e in events:
        assert e["seconds"] >= 0.05 and e["model_seconds"] < e["seconds"]
        assert e["prompt_tokens"] > 0 and e["completion_tokens"] > 0 and e["retries"] == 0
        assert e["served_model"] == t8.FAKE_MODEL
        assert "error" not in e
    usage = t8.model_usage(events)
    assert usage["calls"] == 8 and usage["retries"] == usage["errors"] == 0
    request = t8._fake_servers[0].requests[-1]
    assert request.model == t8.FAKE_MODEL
    assert json.loads(request.last("user"))["stage"] == "final_response"


def test_a_request_through_the_fake_model(fake_llm):
    """task8_body on canned tools: booked as with the scripted answers, the same reply."""

    seen = seen_for()
    req = manifest_request(1)
    db, calls = canned_db(seen)
    with t8.request_context(req["request_id"]):
        result = t8.task8_body(req, db, t8.reasoning_call)
    scripted = t8.LLMSettings()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(t8, "LLM", scripted)
        patch.setattr(t8, "REASONING_SECONDS", 0.0)
        with t8.request_context("again"):
            expected = t8.task8_body(req, canned_db(seen)[0], t8.reasoning_call)

    assert calls == list(t8.TOOLS)
    assert result["outcome"] == "booked"
    assert result == expected


def test_the_real_backend_sends_the_prompts_and_settings(model_server):
    server = model_server.use(temperature=0.2, extra_body=json.dumps({"max_tokens": 300}))
    seen = {**seen_for(), "pick": {"reservation_id": "history_0001"}}
    history = history_for(seen, "pick", "past", "params", "search")
    with t8.request_context("request_0001"):
        answer = t8.reasoning_call("confirm_booking", history)
    sent = server.requests[-1]

    assert answer == t8.decide(seen)
    assert sent.model == "model-a"
    assert sent.body["temperature"] == 0.2 and sent.body["max_tokens"] == 300
    assert sent.body["response_format"] == {"type": "json_object"}
    assert [m["role"] for m in sent.messages] == ["system", "user"]
    assert sent.messages[0]["content"] == f"{t8.SYSTEM_PROMPT}\n\n{t8.STAGE_PROMPTS['confirm_booking']}"
    assert json.loads(sent.last("user")) == {"stage": "confirm_booking", "history": history}

    server = model_server.use(temperature=None, json_mode=False)
    with t8.request_context("request_0001"):
        t8.reasoning_call("pick_history", history[:2])
    sent = server.requests[-1]
    assert "temperature" not in sent.body and "response_format" not in sent.body


def test_the_real_backend_retries_rate_limits_and_server_errors(model_server):
    history = [["request", "x"], ["user", {"reservations": ["history_0001"]}]]

    server = model_server.use(max_retries=1)
    server.fail_next(1, 429)
    with t8.request_context("request_0001"):
        assert t8.reasoning_call("pick_history", history) == {"reservation_id": "history_0001"}
    event = t8.request_trace("request_0001")[-1]
    assert event["retries"] == 1 and "error" not in event

    import openai

    server = model_server.use(max_retries=0)
    server.fail_next(1, 503)
    with t8.request_context("request_0002"), pytest.raises(openai.InternalServerError):
        t8.reasoning_call("pick_history", history)
    event = t8.request_trace("request_0002")[-1]
    assert event["error"] == "InternalServerError" and event["retries"] == 0
    assert t8.model_usage([event])["errors"] == 1


def test_a_model_call_stops_at_the_deadline(model_server):
    model_server.use(latency=3.0)
    history = [["request", "x"], ["user", {"reservations": ["history_0001"]}]]
    started = time.monotonic()
    with t8.request_context("request_0001"), t8.request_deadline(0.3):
        with pytest.raises(t8.DeadlineExceeded):
            t8.reasoning_call("pick_history", history)
    assert time.monotonic() - started < 2.0
    assert t8.deadline_detail(t8.DeadlineExceeded("request deadline reached while reasoning"))


def test_a_wrong_model_answer_ends_the_request_before_the_booking(model_server):
    """A model that picks another date for the search: agent_error, nothing booked."""

    def wrong_date(request):
        asked = json.loads(request.last("user"))
        answer = t8.scripted_answer(asked["stage"], asked["history"])
        if asked["stage"] == "search_params":
            answer = {**answer, "date": t8.group_date(9)}
        return json.dumps(answer)

    model_server.use()
    model_server.answers["answer"] = wrong_date
    req = manifest_request(1)
    db, calls = canned_db(seen_for())
    with t8.request_context(req["request_id"]):
        result = t8.task8_body(req, db, t8.reasoning_call)

    assert result["outcome"] == "agent_error"
    assert result["detail"].startswith("search_params answered {")
    assert "book_reservation" not in calls

    # Not JSON at all: agent_error too, naming what it said.
    model_server.answers["answer"] = lambda request: "I would pick the first one."
    with t8.request_context("request_0002"):
        result = t8.task8_body(manifest_request(2), canned_db(seen_for())[0], t8.reasoning_call)
    assert result["outcome"] == "agent_error"
    assert "I would pick the first one." in result["detail"]


@needs_database
def test_request_37_is_booked(fresh, no_delay):
    req = manifest_request(37)
    result = run_request(fresh, req)

    assert result["outcome"] == "booked"
    assert result["booking"]["reservation_id"] == "booking_0037"
    assert result["search_seats"] == 400
    assert "booking_0037 is booked" in result["reply"] and "$348" in result["reply"]
    assert t8.reasoning_executions("request_0037") == {stage: 1 for stage in t8.STAGES}
    assert t8.business_check(t8.TASK8_DATABASE, {"requests": [req]}, [result]) == []
    assert t8.consistency_check(t8.TASK8_DATABASE, [result]) == []


@needs_database
def test_three_call_variant_ends_after_the_booking(fresh, no_delay, monkeypatch):
    """REASONING_CALLS 3: no final_response call; the same booking and the
    same reply, written from the history."""

    from collections import Counter

    four = run_request(fresh, manifest_request(37))
    reset_engine(fresh)
    monkeypatch.setattr(t8, "_executions", Counter())
    monkeypatch.setattr(t8, "REASONING_CALLS", 3)
    three = run_request(fresh, manifest_request(37))

    assert three["outcome"] == "booked" and three["booking"] == four["booking"]
    assert three["reply"] == four["reply"]
    assert t8.reasoning_executions("request_0037") == {
        "pick_history": 1, "search_params": 1, "confirm_booking": 1, "final_response": 0,
    }


@needs_database
def test_post_search_calls_see_exact_seat_counts(fresh, no_delay):
    seen = {}

    def recording(stage, history):
        seen[stage] = history
        return t8.reasoning_call(stage, history)

    run_request(fresh, manifest_request(3), recording)

    for stage in ("confirm_booking", "final_response"):
        search = dict(seen[stage])["search"]
        assert [f["available_seats"]["economy"] for f in search if f["flight_number"] == t8.TARGET_FLIGHT] == [400]
    for stage in ("pick_history", "search_params"):
        assert "search" not in dict(seen[stage])

    seen.clear()
    reset_engine(fresh)
    run_request(fresh, manifest_request(3), recording, view=t8.facts_view)
    assert dict(seen["confirm_booking"])["search"] == {
        "flight_number": t8.TARGET_FLIGHT, "price": 174, "seats_for_2": True, "seats_for_1": True,
    }


def reset_engine(engine) -> None:
    """The business database as the template has it again."""

    engine.dispose()
    t8.reset_business_database()


@needs_database
def test_reasoning_inputs_carry_no_clock(fresh, no_delay):
    import json

    def inputs_of_a_run() -> list[str]:
        seen = []

        def recording(stage, history):
            seen.append(json.dumps([stage, history], sort_keys=True))
            return t8.reasoning_call(stage, history)

        run_request(fresh, manifest_request(5), recording)
        return seen

    first = inputs_of_a_run()
    reset_engine(fresh)
    time.sleep(1.1)
    assert inputs_of_a_run() == first


@needs_database
def test_wrong_reasoning_is_an_agent_error(fresh, no_delay):
    def wrong(stage, history):
        answer = t8.reasoning_call(stage, history)
        if stage == "search_params":
            answer = {**answer, "date": t8.group_date(9)}
        return answer

    req = manifest_request(11)
    result = run_request(fresh, req, wrong)

    assert result["outcome"] == "agent_error"
    assert t8.business_check(t8.TASK8_DATABASE, {"requests": [req]}, [result]) == []
    assert rows(fresh, "SELECT * FROM booking_audit") == []


@needs_database
def test_consistency_check_finds_a_booking_between_search_and_booking(fresh, no_delay):
    """Request 8 books on the same group between request 7's search and its
    booking: both bookings are valid, but request 7 booked from 398 seats
    after deciding on 400."""

    manifest = t8.make_manifest(40, "hotspot:1", seed=0)
    req7, req8 = manifest["requests"][6], manifest["requests"][7]
    assert req7["target_group"] == req8["target_group"] == 0
    others = []

    def after(name, value):
        if name == "search_direct_flight" and not others:
            others.append(run_request(fresh, req8))

    result7 = run_request(fresh, req7, after=after)
    results = [result7, *others]

    assert [r["outcome"] for r in results] == ["booked", "booked"]
    assert t8.business_check(t8.TASK8_DATABASE, {"requests": [req7, req8]}, results) == []
    assert t8.consistency_check(t8.TASK8_DATABASE, results) == [
        {"request_id": "request_0007", "search_seats": 400, "seats_before": 398},
    ]


@needs_database
def test_business_check_finds_problems(fresh, no_delay):
    manifest = t8.make_manifest(40, "hotspot:1", seed=0)
    req9, req10 = manifest["requests"][8], manifest["requests"][9]
    result9 = run_request(fresh, req9)
    claimed = {"request_id": "request_0010", "outcome": "booked", "search_seats": 398}

    with fresh.begin() as conn:
        conn.execute(
            sa.text("UPDATE flight_dates SET available_economy = 390 WHERE flight_number = :f AND date = :d"),
            {"f": t8.TARGET_FLIGHT, "d": req9["date"]},
        )

    problems = t8.business_check(t8.TASK8_DATABASE, {"requests": [req9, req10]}, [result9, claimed])
    assert "request_0010: booked, but no reservation booking_0010" in problems
    assert f"{t8.TARGET_FLIGHT} on {req9['date']}: 390 seats left, expected {t8.TARGET_SEATS} - 2" in problems


@needs_database
def test_a_manifest_with_seats_starts_with_them(fresh, no_delay):
    """prepare_business_database sets the requested dates' seats, and
    business_check counts from them: of two two-passenger requests on 3
    seats one books and the other is declined."""

    manifest = t8.make_manifest(2, "hotspot:1", seed=0, requests_per_worker=1, seats=3)
    first, second = manifest["requests"]
    assert first["date"] == second["date"]
    t8.prepare_business_database(manifest)
    fresh.dispose()

    results = [run_request(fresh, first), run_request(fresh, second)]

    assert [r["outcome"] for r in results] == ["booked", "rejected"]
    assert results[1]["detail"] == f"not enough seats on {t8.TARGET_FLIGHT} on {first['date']}"
    assert results[1]["search_seats"] == 1
    assert t8.business_check(t8.TASK8_DATABASE, manifest, results) == []
    # Counted from TARGET_SEATS, the 1 seat left is wrong.
    unseated = {k: v for k, v in manifest.items() if k != "seats"}
    assert t8.business_check(t8.TASK8_DATABASE, unseated, results) == [
        f"{t8.TARGET_FLIGHT} on {first['date']}: 1 seats left, expected {t8.TARGET_SEATS} - 2"
    ]
    # Other dates keep TARGET_SEATS.
    with fresh.connect() as conn:
        other = conn.scalar(
            sa.text("SELECT available_economy FROM flight_dates WHERE flight_number = :f AND date = :d"),
            {"f": t8.TARGET_FLIGHT, "d": t8.group_date(1)},
        )
    assert other == t8.TARGET_SEATS


# ============================================================
# Traces: what records derive from them
# ============================================================

def tool_event(name, digest="d", error=None, seconds=0.01):
    event = {"kind": "tool", "name": name, "t": 0.0, "start": 0.0, "seconds": seconds}
    if error is None:
        event["digest"] = f"{name}:{digest}"
    else:
        event["error"] = error
    return event


def error_event(at, sqlstate="40001", tool_name=None, database="business"):
    return {"kind": "db_error", "t": 0.0, "sqlstate": sqlstate, "at": at, "tool": tool_name,
            "database": database, "statement": None, "detail": None}


def seats_event(before, after):
    return {"kind": "seats", "t": 0.0, "flight": "HAT271", "date": "2024-08-03", "before": before, "after": after}


ATTEMPT = {"kind": "attempt", "t": 0.0}
SEARCH_AND_BOOK = [tool_event("get_user_details"), tool_event("get_reservation_details"), tool_event("search_direct_flight", "400")]


def test_attempts_tell_a_changed_retry_from_an_unchanged_one():
    events = [
        # 1: fails at COMMIT; attempt 2 sees the same: no observed change.
        ATTEMPT, *SEARCH_AND_BOOK, seats_event(400, 398), tool_event("book_reservation", "b"), error_event("commit"),
        # 2: its booking statement fails (another booking committed): the
        # results both completed agree, so 1's failure saw no change, but
        # attempt 3's search saw 398 seats.
        ATTEMPT, *SEARCH_AND_BOOK, error_event("statement", tool_name="book_reservation"),
        tool_event("book_reservation", error="40001"),
        ATTEMPT, tool_event("get_user_details"), tool_event("get_reservation_details"), tool_event("search_direct_flight", "398"),
        seats_event(398, 396), tool_event("book_reservation", "b"),
    ]
    attempts = t8.attempts_of(events)

    assert attempts == [
        {"error": "40001 at commit", "unchanged": True},
        {"error": "40001 at statement", "unchanged": False},
        {"error": None, "unchanged": None},
    ]
    summary = t8.trace_summary(events, "attempts")
    assert summary["serialization_failures"] == {"total": 2, "unchanged": 1, "changed": 1}
    assert summary["db_errors"] == {"40001 at commit": 1, "40001 at statement": 1}
    assert summary["tool_seconds"]["search_direct_flight"] == 0.03


def test_tool_retries_compare_a_transaction_with_its_rerun():
    events = [
        tool_event("get_user_details"),
        # A booking that fails at COMMIT and books the same on its rerun.
        seats_event(400, 398), tool_event("book_reservation", "b"), error_event("commit"),
        seats_event(400, 398), tool_event("book_reservation", "b"),
        # One whose rerun saw other seats.
        seats_event(398, 396), tool_event("book_reservation", "c"), error_event("commit"),
        seats_event(396, 394), tool_event("book_reservation", "c"),
        # A statement error: the failed execution completed nothing.
        error_event("statement", tool_name="search_direct_flight"), tool_event("search_direct_flight", error="40001"),
        tool_event("search_direct_flight"),
        # Errors elsewhere are counted but not retries of a tool.
        error_event("statement", sqlstate="40001", database="system"),
        {"kind": "pool_wait", "t": 0.0, "database": "business", "seconds": 0.25},
    ]
    summary = t8.trace_summary(events, "tools")

    assert [(r["tool"], r["error"], r["unchanged"]) for r in summary["tool_retries"]] == [
        ("book_reservation", "40001 at commit", True),
        ("book_reservation", "40001 at commit", False),
        ("search_direct_flight", "40001 at statement", None),
    ]
    assert summary["serialization_failures"] == {"total": 3, "unchanged": 1, "changed": 1}
    assert summary["db_errors"] == {
        "40001 at commit": 2, "40001 at statement": 1, "40001 at statement (system)": 1,
    }
    assert summary["pool_waits"] == {"count": 1, "seconds": 0.25}


def test_dory_conflicts_without_a_deviation_are_unchanged():
    from premise_bench.task8_dory import conflicts_unchanged

    order = [
        "attempts", "validates", "conflicts", "validates", "deviations", "repairs",  # changed
        "validates", "conflicts", "validates", "commits",                          # unchanged
    ]
    assert conflicts_unchanged(order) == 1
    assert conflicts_unchanged(["validates", "conflicts", "validates", "conflicts", "validates", "commits"]) == 2


def test_runner_configurations_and_orders():
    from premise_bench import task8_compare as compare

    assert compare.config_key(40, "hotspot:0.9", 1.0) == "w40-h0.9-d1"
    assert compare.config_key(10, "zipf:1.2", 0.5) == "w10-z1.2-d0.5"
    assert compare.config_key(1, "private", 5) == "w1-priv-d5"
    methods = list(compare.METHODS)
    first = compare.method_order(methods, "w10-h1-d1", 0)
    assert sorted(first) == sorted(methods)
    assert first == compare.method_order(methods, "w10-h1-d1", 0)
    assert len({tuple(compare.method_order(methods, "w10-h1-d1", s)) for s in range(10)}) > 1
    assert len(t8.system_database_name("dory-facts", "w40-h0.9-d1-s0-20261101T013256Z-" + "x" * 40)) == 63
