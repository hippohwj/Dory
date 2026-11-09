"""
Task 8's b_oltp (premise_bench.b_oltp, premise_bench.task8_b_oltp): the
three transactions' SQL, seat_hold's limits and price_change's ladder;
the framework (the same transactions per thread under the same seed, the
stop, one b_oltp transaction per row at a time, retries after 40001); and
the checks with b_oltp.

The settings and pure functions need nothing; the rest needs the server
connect_db() uses (TAU2_POSTGRES_*) and uses its own database,
TASK8_DATABASE (tau2_task8_test). From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m pytest -q tests/test_task8_b_oltp.py
"""

from __future__ import annotations

import os
import random
import threading
import time
import types

os.environ.setdefault("TASK8_DATABASE", "tau2_task8_test")

import pytest
import sqlalchemy as sa

from premise_bench import b_oltp
from premise_bench import task8_b_oltp as tb
from premise_bench import task8_common as t8

needs_database = pytest.mark.skipif(
    not os.environ.get("TAU2_POSTGRES_HOST"),
    reason="needs TAU2_POSTGRES_HOST",
)


# ============================================================
# Settings and pure functions
# ============================================================

def test_spec_checks_its_settings():
    spec = b_oltp.Spec.from_dict({"threads": 4, "think": 1.7, "mix": tb.DEFAULT_MIX}, tb.KINDS)
    assert spec.to_dict() == {"threads": 4, "think": 1.7, "mix": tb.DEFAULT_MIX}
    # Kinds left out weigh 0.
    assert b_oltp.Spec.from_dict({"threads": 1, "think": 1, "mix": {"price_change": 100}}, tb.KINDS).mix == {
        "seat_hold": 0, "price_change": 100, "ops_retime": 0,
    }
    assert b_oltp.Spec.from_dict({"threads": 0}, tb.KINDS).threads == 0
    for bad, words in [
        ({"threads": -1, "think": 1, "mix": tb.DEFAULT_MIX}, "threads -1"),
        ({"threads": 2, "mix": tb.DEFAULT_MIX}, "think None"),
        ({"threads": 2, "think": 0, "mix": tb.DEFAULT_MIX}, "think 0"),
        ({"threads": 2, "think": 1, "mix": {"seat_hold": 50, "price_change": 40}}, "add up to 90"),
        ({"threads": 2, "think": 1, "mix": {"seat_cancel": 100}}, "unknown kinds"),
        ({"threads": 2, "think": 1, "mix": {"seat_hold": 100.0}}, "whole number"),
        ({"threads": 2, "think": 1, "mix": tb.DEFAULT_MIX, "tpm": 60}, "unknown b_oltp settings"),
    ]:
        with pytest.raises(ValueError, match=words):
            b_oltp.Spec.from_dict(bad, tb.KINDS)


def test_price_ladder_and_times():
    assert tb.price_ladder(t8.TARGET_PRICE) == [157, 174, 191, 209, 235]
    # The top step for two passengers stays within the budget and the certificate.
    assert 2 * tb.price_ladder(t8.TARGET_PRICE)[-1] == 470 <= t8.BUDGET <= t8.CERTIFICATE_AMOUNT
    assert tb.shifted("2024-06-01", "19:00:00", 15) == "2024-06-01T19:15:00"
    assert tb.shifted("2024-06-01", "23:30:00", 45) == "2024-06-02T00:15:00"
    assert tb.shifted("2024-06-01", "01:10:00+1", 0) == "2024-06-02T01:10:00"


class _Begin:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _db_error(code: str) -> sa.exc.DBAPIError:
    return sa.exc.DBAPIError("UPDATE ...", {}, types.SimpleNamespace(sqlstate=code))


def test_transaction_retries_serialization_failures_only():
    conn = types.SimpleNamespace(begin=_Begin, in_transaction=lambda: False)
    slept = []
    errors = iter([_db_error("40001"), _db_error("40P01")])

    def work(c):
        error = next(errors, None)
        if error is not None:
            raise error
        return b_oltp.Outcome("committed")

    outcome, retries, codes = b_oltp.transaction(conn, work, sleep=slept.append)
    assert (outcome.outcome, retries, codes) == ("committed", 2, ["40001", "40P01"])
    assert slept == [0.05, 0.1]

    # Three retries at most, then failed.
    def always(c):
        raise _db_error("40001")

    outcome, retries, codes = b_oltp.transaction(conn, always, sleep=slept.append)
    assert (outcome, retries, codes) == (None, 3, ["40001"] * 4)

    # Another error fails at once.
    def other(c):
        raise _db_error("23505")

    assert b_oltp.transaction(conn, other, sleep=slept.append) == (None, 0, ["23505"])


# ============================================================
# The three transactions
# ============================================================

@pytest.fixture(scope="module")
def database():
    if not os.environ.get("TAU2_POSTGRES_HOST"):
        pytest.skip("needs TAU2_POSTGRES_HOST")
    try:
        t8.odbc_config()
    except RuntimeError as e:
        pytest.skip(str(e))
    t8.build_template()
    return t8.TASK8_DATABASE


@pytest.fixture
def fresh(database):
    t8.reset_business_database()
    engine = tb.engine(4)
    yield engine
    engine.dispose()


MANIFEST = t8.make_manifest(2, "private", seed=0, requests_per_worker=2)
DATE = MANIFEST["requests"][0]["date"]


def target(engine, date: str = DATE) -> dict:
    with engine.connect() as conn:
        return dict(conn.execute(
            sa.text("SELECT * FROM flight_dates WHERE flight_number = :f AND date = :d"),
            {"f": t8.TARGET_FLIGHT, "d": date},
        ).mappings().one())


def workload(engine) -> tb.Task8Workload:
    w = tb.Task8Workload(MANIFEST)
    with engine.connect() as conn:
        w.prepare(conn)
    return w


def run(engine, w: tb.Task8Workload, kind: str, date: str = DATE, **params) -> b_oltp.Outcome:
    with engine.connect() as conn:
        outcome, retries, codes = b_oltp.transaction(conn, lambda c: w.execute(c, kind, date, params))
    assert outcome is not None and retries == 0, codes
    if outcome.outcome == "committed":
        w.committed(kind, date, outcome)
    return outcome


@needs_database
def test_seat_hold_holds_and_releases_two_seats_within_its_limits(fresh):
    w = workload(fresh)
    before = target(fresh)

    assert run(fresh, w, "seat_hold", direction="hold").fields == {"direction": "hold", "seats_after": 398}
    assert target(fresh)["available_economy"] == 398 and w.held[DATE] == 2
    assert run(fresh, w, "seat_hold", direction="release").fields["direction"] == "release"
    assert target(fresh)["available_economy"] == 400 and w.held[DATE] == 0

    # At 0 a drawn release holds; at the limit a drawn hold releases.
    assert run(fresh, w, "seat_hold", direction="release").fields["direction"] == "hold"
    for _ in range(tb.HOLD_LIMIT // tb.HOLD_STEP - 1):
        run(fresh, w, "seat_hold", direction="hold")
    assert w.held[DATE] == tb.HOLD_LIMIT and target(fresh)["available_economy"] == 400 - tb.HOLD_LIMIT
    assert run(fresh, w, "seat_hold", direction="hold").fields["direction"] == "release"
    assert w.held[DATE] == tb.HOLD_LIMIT - 2

    # Nothing but available_economy changed.
    after = target(fresh)
    assert {k for k in before if before[k] != after[k]} == {"available_economy"}
    assert (w.holds[DATE], w.releases[DATE]) == (11, 2)
    assert w.held[DATE] == tb.HOLD_STEP * (11 - 2)


@needs_database
def test_seat_hold_without_two_seats_is_skipped(fresh):
    w = workload(fresh)
    with fresh.begin() as conn:
        conn.execute(
            sa.text("UPDATE flight_dates SET available_economy = 1 WHERE flight_number = :f AND date = :d"),
            {"f": t8.TARGET_FLIGHT, "d": DATE},
        )
    outcome = run(fresh, w, "seat_hold", direction="hold")
    assert (outcome.outcome, outcome.fields) == ("skipped", {"direction": "hold"})
    assert target(fresh)["available_economy"] == 1 and w.held[DATE] == 0


@needs_database
def test_price_change_moves_one_step_and_bounces(fresh):
    w = workload(fresh)
    assert w.ladders[DATE] == [157, 174, 191, 209, 235]

    assert run(fresh, w, "price_change", direction="up").fields == {"price_from": 174, "price_to": 191}
    run(fresh, w, "price_change", direction="up")
    run(fresh, w, "price_change", direction="up")
    assert target(fresh)["price_economy"] == 235
    assert run(fresh, w, "price_change", direction="up").fields == {"price_from": 235, "price_to": 209}
    for _ in range(3):
        run(fresh, w, "price_change", direction="down")
    assert target(fresh)["price_economy"] == 157
    assert run(fresh, w, "price_change", direction="down").fields == {"price_from": 157, "price_to": 174}

    # A price off the ladder is an error, not a transaction.
    with fresh.begin() as conn:
        conn.execute(
            sa.text("UPDATE flight_dates SET price_economy = 180 WHERE flight_number = :f AND date = :d"),
            {"f": t8.TARGET_FLIGHT, "d": DATE},
        )
    with fresh.connect() as conn, pytest.raises(RuntimeError, match="price 180 is not on its ladder"):
        b_oltp.transaction(conn, lambda c: w.execute(c, "price_change", DATE, {"direction": "up"}))


@needs_database
def test_ops_retime_sets_only_the_estimated_times(fresh):
    w = workload(fresh)
    before = target(fresh)
    assert w.schedule == ("19:00:00", "21:00:00")

    outcome = run(fresh, w, "ops_retime", delay_minutes=35)
    after = target(fresh)
    assert outcome.fields == {"departure": f"{DATE}T19:35:00", "arrival": f"{DATE}T21:35:00"}
    assert (after["estimated_departure_time_est"], after["estimated_arrival_time_est"]) == (
        f"{DATE}T19:35:00", f"{DATE}T21:35:00",
    )
    assert {k for k in before if before[k] != after[k]} == {
        "estimated_departure_time_est", "estimated_arrival_time_est",
    }
    assert after["status"] == "available" and w.retimed[DATE] == [f"{DATE}T19:35:00", f"{DATE}T21:35:00"]


def test_draws_follow_the_design():
    w = tb.Task8Workload(MANIFEST)
    rng = random.Random(0)
    dates = {r["date"] for r in MANIFEST["requests"]}
    delays = set()
    for _ in range(400):
        row, fields, params = w.draw("ops_retime", rng, rng)
        assert row in dates and fields == {"group": w.groups[row]}
        delays.add(params["delay_minutes"])
    assert delays == set(range(0, 121, 5))
    assert {w.draw("seat_hold", rng, rng)[2]["direction"] for _ in range(50)} == {"hold", "release"}
    assert {w.draw("price_change", rng, rng)[2]["direction"] for _ in range(50)} == {"up", "down"}


# ============================================================
# The framework
# ============================================================

class Probe:
    """A workload of SELECT 1 on a few rows, recording what ran, how long it takes and how many share a row."""

    kinds = ("a", "b")

    def __init__(self, rows=("r0", "r1"), seconds: float = 0.0) -> None:
        self._rows = list(rows)
        self.seconds = seconds
        self.inside: dict[str, int] = {row: 0 for row in rows}
        self.most: dict[str, int] = {row: 0 for row in rows}
        self.lock = threading.Lock()

    def rows(self):
        return list(self._rows)

    def draw(self, kind, row_rng, params_rng):
        return row_rng.choice(self._rows), {}, {"x": params_rng.randrange(1000)}

    def execute(self, conn, kind, row, params):
        with self.lock:
            self.inside[row] += 1
            self.most[row] = max(self.most[row], self.inside[row])
        try:
            conn.execute(sa.text("SELECT 1"))
            time.sleep(self.seconds)
        finally:
            with self.lock:
                self.inside[row] -= 1
        return b_oltp.Outcome("committed", {"ran": True})

    def committed(self, kind, row, outcome):
        pass

    def row_state(self, row):
        return {}


def run_probe(engine, probe: Probe, threads: int, think: float, seconds: float, seed: int = 0) -> b_oltp.Runner:
    spec = b_oltp.Spec.from_dict({"threads": threads, "think": think, "mix": {"a": 50, "b": 50}}, probe.kinds)
    runner = b_oltp.Runner(spec, probe, engine, seed=seed, report=None)
    runner.prepare()
    runner.start()
    time.sleep(seconds)
    runner.stop()
    return runner


def sequences(runner: b_oltp.Runner) -> dict[int, list[tuple]]:
    by_thread: dict[int, list[tuple]] = {}
    for e in sorted(runner.events, key=lambda e: (e["thread"], e["sequence"])):
        by_thread.setdefault(e["thread"], []).append((e["kind"], e["row"], e["params"]["x"]))
    return by_thread


@needs_database
def test_the_same_seed_draws_the_same_transactions_per_thread(database):
    engine = tb.engine(3)
    try:
        first = sequences(run_probe(engine, Probe(), threads=3, think=0.005, seconds=0.5))
        again = sequences(run_probe(engine, Probe(), threads=3, think=0.005, seconds=0.5))
        other = sequences(run_probe(engine, Probe(), threads=3, think=0.005, seconds=0.5, seed=1))
    finally:
        engine.dispose()
    assert set(first) == set(again) == {0, 1, 2}
    for thread in first:
        n = min(len(first[thread]), len(again[thread]))
        assert n >= 5
        assert first[thread][:n] == again[thread][:n]
    # Threads differ from each other, and another seed differs.
    assert first[0][:5] != first[1][:5]
    assert first[0][:5] != other[0][:5]


@needs_database
def test_stop_lets_running_transactions_finish_and_starts_none(database):
    engine = tb.engine(4)
    probe = Probe(rows=("r0", "r1", "r2", "r3"), seconds=0.3)
    spec = b_oltp.Spec.from_dict({"threads": 4, "think": 0.01, "mix": {"a": 50, "b": 50}}, probe.kinds)
    runner = b_oltp.Runner(spec, probe, engine, seed=0, report=None)
    try:
        runner.prepare()
        runner.start()
        time.sleep(0.5)
        stopping = time.monotonic() - runner.started_at
        runner.stop()
    finally:
        engine.dispose()
    assert runner.events
    assert all(e["outcome"] == "committed" for e in runner.events)
    # Nothing started after the stop; what was running then ended after it.
    assert all(e["start"] + e["lock_wait"] <= stopping + 0.01 for e in runner.events)
    assert any(e["end"] > stopping for e in runner.events)


@needs_database
def test_one_b_oltp_transaction_per_row_at_a_time(database):
    engine = tb.engine(6)
    probe = Probe(rows=("only",), seconds=0.02)
    try:
        runner = run_probe(engine, probe, threads=6, think=0.001, seconds=0.6)
    finally:
        engine.dispose()
    assert len(runner.events) >= 10
    assert probe.most == {"only": 1}
    assert sum(e["lock_wait"] for e in runner.events) > 0
    summary = runner.summary()
    assert summary["transactions"] == len(runner.events) == summary["committed"]
    assert summary["rows"]["only"]["writes"] == len(runner.events)


@needs_database
def test_a_serialization_failure_is_retried(fresh):
    """price_change waits for another SERIALIZABLE transaction's row lock;
    that one commits, so price_change gets 40001 and runs again."""

    w = workload(fresh)
    other = fresh.connect()
    other.begin()
    other.execute(
        sa.text("UPDATE flight_dates SET available_economy = available_economy - 2 WHERE flight_number = :f AND date = :d"),
        {"f": t8.TARGET_FLIGHT, "d": DATE},
    )
    done = {}

    def change():
        with fresh.connect() as conn:
            done["result"] = b_oltp.transaction(
                conn, lambda c: w.execute(c, "price_change", DATE, {"direction": "up"})
            )

    thread = threading.Thread(target=change)
    thread.start()
    time.sleep(0.5)
    assert thread.is_alive()  # waiting for the row
    other.commit()
    other.close()
    thread.join(10)

    outcome, retries, codes = done["result"]
    assert (outcome.outcome, retries, codes) == ("committed", 1, ["40001"])
    assert target(fresh)["price_economy"] == 191 and target(fresh)["available_economy"] == 398


# ============================================================
# The checks with b_oltp
# ============================================================

@needs_database
def test_checks_pass_after_b_oltp_runs_and_find_tampering(fresh):
    manifest = t8.make_manifest(4, "hotspot:0.9", seed=0, requests_per_worker=2)
    runner = tb.prepare(manifest, {"threads": 4, "think": 0.01, "mix": tb.DEFAULT_MIX})
    runner.start()
    time.sleep(1.5)
    runner.stop()
    result = tb.summary(runner, 0.5)
    runner.engine.dispose()

    assert result["transactions"] >= 50 and result["failed"] == 0
    assert set(result["outcomes"]) == set(tb.KINDS)
    assert result["hottest"]["group"] == 0 and result["hottest"]["lambda_d"] > 0
    nobody = [{"request_id": r["request_id"], "outcome": "rejected"} for r in manifest["requests"]]
    held = tb.held(result)
    assert sum(held.values()) > 0
    assert t8.business_check(t8.TASK8_DATABASE, manifest, nobody, held=held) == []
    assert tb.check(t8.TASK8_DATABASE, manifest, result) == []
    # Without the held seats the seat equation fails.
    assert any("seats left" in p for p in t8.business_check(t8.TASK8_DATABASE, manifest, nobody))

    date = result["hottest"]["date"]
    with fresh.begin() as conn:
        conn.execute(
            sa.text("UPDATE flight_dates SET price_economy = 180, status = 'delayed' WHERE flight_number = :f AND date = :d"),
            {"f": t8.TARGET_FLIGHT, "d": date},
        )
    problems = tb.check(t8.TASK8_DATABASE, manifest, result)
    assert f"{t8.TARGET_FLIGHT} on {date}: price 180 is not on its ladder [157, 174, 191, 209, 235]" in problems
    assert f"{t8.TARGET_FLIGHT} on {date}: status 'delayed', the template has 'available'" in problems
    result["rows"][date]["held"] += 2
    assert any("committed" in p and date in p for p in tb.check(t8.TASK8_DATABASE, manifest, result))
