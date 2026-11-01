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
import os
import threading
import time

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
