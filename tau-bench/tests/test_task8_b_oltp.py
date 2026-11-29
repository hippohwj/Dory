"""
Task 8's b_oltp (premise_bench.b_oltp, premise_bench.task8_b_oltp): the
three transactions' SQL, seat_hold's limits, price_change's ladder and its
fine grid (the same draws as the ladder's, and as the committed runs');
the framework (the same transactions per thread under the same seed, the
stop, one b_oltp transaction per row at a time, retries after 40001); the
checks with b_oltp; task8_compare's b_oltp stages, options and keys;
without b_oltp, the output's fields as before and the committed summaries
reproduced; a small task8_compare run with b_oltp, and --resume; and each
kind's effect on each method (design 5.5), injected after the search.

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


def workload(engine, price: str = "ladder") -> tb.Task8Workload:
    w = tb.Task8Workload(MANIFEST, price)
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
def test_fine_price_change_moves_within_the_range(fresh):
    w = workload(fresh, "fine")
    assert run(fresh, w, "price_change", direction="up", step=5).fields == {"price_from": 174, "price_to": 179}
    assert run(fresh, w, "price_change", direction="down", step=2).fields == {"price_from": 179, "price_to": 177}

    def set_price(price: int) -> None:
        with fresh.begin() as conn:
            conn.execute(
                sa.text("UPDATE flight_dates SET price_economy = :p WHERE flight_number = :f AND date = :d"),
                {"p": price, "f": t8.TARGET_FLIGHT, "d": DATE},
            )

    set_price(233)
    assert run(fresh, w, "price_change", direction="up", step=5).fields == {"price_from": 233, "price_to": 228}
    set_price(240)  # outside the range: an error, not a transaction
    with fresh.connect() as conn, pytest.raises(RuntimeError, match=r"price 240 is not in its range \[157, 235\]"):
        b_oltp.transaction(conn, lambda c: w.execute(c, "price_change", DATE, {"direction": "up", "step": 1}))


@needs_database
def test_a_fine_run_is_marked_and_checked(fresh):
    manifest = t8.make_manifest(4, "hotspot:0.9", seed=0, requests_per_worker=2)
    mix = {"seat_hold": 0, "price_change": 100, "ops_retime": 0}
    runner = tb.prepare(manifest, {"threads": 4, "think": 0.01, "mix": mix, "price": "fine"})
    runner.start()
    time.sleep(1.0)
    runner.stop()
    result = tb.summary(runner, 0.5)
    runner.engine.dispose()

    assert result["spec"] == {"threads": 4, "think": 0.01, "mix": mix, "price": "fine"}
    moves = [e for e in runner.events if e["outcome"] == "committed"]
    assert len(moves) >= 20
    assert all(1 <= abs(e["price_to"] - e["price_from"]) <= 5 for e in moves)
    assert all(157 <= e["price_to"] <= 235 for e in moves)
    assert tb.check(t8.TASK8_DATABASE, manifest, result) == []

    date = result["hottest"]["date"]
    for price, ok in ((180, True), (240, False)):  # off the ladder is fine; out of the range is not
        with fresh.begin() as conn:
            conn.execute(
                sa.text("UPDATE flight_dates SET price_economy = :p WHERE flight_number = :f AND date = :d"),
                {"p": price, "f": t8.TARGET_FLIGHT, "d": date},
            )
        problems = tb.check(t8.TASK8_DATABASE, manifest, result)
        if ok:
            assert problems == []
        else:
            assert problems == [f"{t8.TARGET_FLIGHT} on {date}: price 240 is not in its range [157, 235]"]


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


def test_fine_price_moves_one_to_five_dollars_and_turns_back_at_the_ends():
    assert tb.fine_price(174, True, 5, 157, 235) == 179
    assert tb.fine_price(174, False, 1, 157, 235) == 173
    assert tb.fine_price(233, True, 5, 157, 235) == 228  # 238 is past 235: down instead
    assert tb.fine_price(159, False, 5, 157, 235) == 164  # 154 is below 157: up instead
    assert tb.fine_price(234, True, 1, 157, 235) == 235
    assert tb.fine_price(235, True, 1, 157, 235) == 234
    with pytest.raises(ValueError, match="price 'coarse': one of ladder, fine"):
        tb.Task8Workload(MANIFEST, "coarse")
    with pytest.raises(ValueError, match="price 'coarse'"):
        tb.prepare(MANIFEST, {"threads": 0, "price": "coarse"})


def thread_draws(w: tb.Task8Workload, seed: int, thread: int, n: int) -> list[tuple]:
    """A b_oltp thread's first n draws, made as the framework makes them."""

    rng = {name: random.Random(f"b_oltp:{seed}:{thread}:{name}") for name in b_oltp.STREAMS}
    weights = [tb.DEFAULT_MIX[k] for k in tb.KINDS]
    draws = []
    for _ in range(n):
        think = rng["think"].expovariate(1.0 / 15.0)
        kind = rng["kind"].choices(tb.KINDS, weights=weights)[0]
        row, fields, params = w.draw(kind, rng["row"], rng["params"], rng["step"])
        draws.append((think, kind, row, fields, params))
    return draws


def test_the_fine_grid_draws_what_the_ladder_draws():
    """Its steps come from a sequence of their own: the kinds, rows,
    directions and think times are the ladder's, so the runs pair."""

    steps = set()
    for thread in range(4):
        ladder = thread_draws(tb.Task8Workload(MANIFEST), 0, thread, 300)
        fine = thread_draws(tb.Task8Workload(MANIFEST, "fine"), 0, thread, 300)
        for a, b in zip(ladder, fine):
            assert a[:4] == b[:4]
            assert "step" not in a[4]
            if b[1] == "price_change":
                assert {k: v for k, v in b[4].items() if k != "step"} == a[4]
                steps.add(b[4]["step"])
            else:
                assert b[4] == a[4]
    assert steps == {1, 2, 3, 4, 5}


K15_PRIVATE = __import__("pathlib").Path(__file__).resolve().parents[1] / "results" / "task8-b_oltp-k15-private"
COMMITTED_EVENTS = sorted((K15_PRIVATE / "runs").glob("*.b_oltp_events.jsonl.gz"))


@pytest.mark.parametrize("events", COMMITTED_EVENTS, ids=[p.name.split(".")[0] for p in COMMITTED_EVENTS])
def test_ladder_runs_draw_what_the_committed_runs_drew(events):
    """With the fifth sequence added, every transaction of a committed
    ladder run is drawn again as it was: kind, row and parameters."""

    import gzip
    import json

    config = events.name.split(".")[0]
    for method in ("dory-facts", "long-ssi", "plain", "dory"):
        if config.startswith(method + "-"):
            config = config[len(method) + 1:]
            break
    manifest = json.loads((events.parents[1] / "manifests" / f"{config.rsplit('-', 1)[0]}.json").read_text())
    by_thread: dict[int, list[dict]] = {}
    with gzip.open(events, "rt") as file:
        for line in file:
            e = json.loads(line)
            by_thread.setdefault(e["thread"], []).append(e)
    assert by_thread
    w = tb.Task8Workload(manifest)
    for thread, recorded in by_thread.items():
        recorded.sort(key=lambda e: e["sequence"])
        drawn = thread_draws(w, manifest["seed"], thread, len(recorded))
        assert [(e["kind"], e["row"], e["params"]) for e in recorded] == [d[1:3] + (d[4],) for d in drawn]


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

    def draw(self, kind, row_rng, params_rng, step_rng):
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


# ============================================================
# The runner's matrix and keys
# ============================================================

def matrix_args(**overrides):
    import argparse

    args = {"stage": None, "workers": "16", "policies": "private", "reasoning_seconds": "5", "seeds": "0",
            "methods": "plain,long-ssi,dory,dory-facts", "requests_per_worker": None}
    return argparse.Namespace(**{**args, **overrides})


def test_the_b_oltp_stages_and_options():
    from premise_bench import task8_compare as compare

    private = compare.matrix(matrix_args(stage="b_oltp-private", workers=None, policies=None, reasoning_seconds=None, seeds=None))
    assert private["workers"] == [1, 4, 8, 16] and private["policies"] == ["private"]
    assert private["reasoning_seconds"] == [5.0] and private["seeds"] == [0]
    assert private["requests_per_worker"] == 3
    assert private["b_oltp"] == {"ratios": [0.0, 1.0], "think": 15.0, "mix": tb.DEFAULT_MIX}
    skew = compare.matrix(matrix_args(stage="b_oltp-skew", workers=None, policies=None, reasoning_seconds=None, seeds=None))
    assert skew["workers"] == [16] and skew["b_oltp"]["think"] == 15.0
    assert skew["policies"] == ["hotspot:0", "hotspot:0.25", "hotspot:0.5", "hotspot:0.75", "hotspot:0.9"]
    hotspot = compare.STAGES["b_oltp-hotspot"]
    assert hotspot["workers"] == [1, 4, 8, 16] and hotspot["policies"] == ["hotspot:0.9"]
    assert compare.STAGES["b_oltp-smoke"]["workers"] == [8] and compare.STAGES["b_oltp-smoke"]["b_oltp_ratios"] == [1.0]
    for name in ("b_oltp-smoke", "b_oltp-private", "b_oltp-hotspot", "b_oltp-skew"):
        assert compare.deadline_of(matrix_args(stage=name, deadline=None)) == 300.0
    assert compare.deadline_of(matrix_args(stage="b_oltp-skew", deadline=60.0)) == 60.0
    # An explicit request count wins over the stage's.
    assert compare.matrix(matrix_args(stage="b_oltp-skew", requests_per_worker=2))["requests_per_worker"] == 2

    # The existing stages are as they were: no request count, deadline or b_oltp of their own.
    pilot = compare.matrix(matrix_args(stage="pilot", workers=None, policies=None, reasoning_seconds=None, seeds=None))
    assert set(pilot) == {"stage", "methods", "workers", "policies", "reasoning_seconds", "seeds", "requests_per_worker"}
    assert pilot["requests_per_worker"] == 4 and pilot["workers"] == [10]
    assert compare.deadline_of(matrix_args(stage="pilot", deadline=None)) == t8.DEADLINE_SECONDS
    assert "b_oltp" not in compare.matrix(matrix_args())

    given = compare.matrix(matrix_args(b_oltp_ratio="0,1", b_oltp_think=72.0))
    assert given["b_oltp"] == {"ratios": [0.0, 1.0], "think": 72.0, "mix": tb.DEFAULT_MIX}
    # Only ratio 0: the matrix without b_oltp.
    assert "b_oltp" not in compare.matrix(matrix_args(b_oltp_ratio="0", b_oltp_think=72.0))
    for bad, words in [
        (matrix_args(b_oltp_think=72.0), "--b-oltp-think needs --b-oltp-ratio"),
        (matrix_args(b_oltp_ratio="1"), "positive mean think time"),
        (matrix_args(b_oltp_ratio="1", b_oltp_think=0.0), "positive mean think time"),
        (matrix_args(b_oltp_ratio="-1", b_oltp_think=1.0), "b_oltp ratio -1: 0 or more"),
        (matrix_args(b_oltp_ratio="0.5", b_oltp_think=1.0, workers="3"), "0.5 x 3 workers is not a whole number"),
        (matrix_args(b_oltp_ratio="one", b_oltp_think=1.0), "comma-separated numbers"),
    ]:
        with pytest.raises(SystemExit, match=words):
            compare.matrix(bad)

    assert compare.config_key(16, "private", 5.0, b_oltp_ratio=1.0, b_oltp_think=1.7) == "w16-priv-d5-r1-k1.7"
    assert compare.config_key(16, "hotspot:0.9", 5.0, b_oltp_ratio=0.0, b_oltp_think=72.0) == "w16-h0.9-d5"
    assert compare.config_key(16, "hotspot:0.9", 5.0, 3, "fake", b_oltp_ratio=1.0, b_oltp_think=72.0) == (
        "w16-h0.9-d5-c3-r1-k72-fake"
    )
    assert compare.b_oltp_spec(given["b_oltp"], 1.0, 16) == {"threads": 16, "think": 72.0, "mix": tb.DEFAULT_MIX}
    assert compare.b_oltp_spec(given["b_oltp"], 0.0, 16) is None


# ============================================================
# Without b_oltp nothing changes
# ============================================================

TAU_BENCH = __import__("pathlib").Path(__file__).resolve().parents[1]

# Result sets whose summaries the current runners reproduce byte for byte
# (task8-primary's was written by an earlier summary).
SUMMARIZED = sorted(
    p.parent for p in (TAU_BENCH / "results").glob("task8-*/runs.jsonl") if p.parent.name != "task8-primary"
)


@pytest.mark.parametrize("directory", SUMMARIZED, ids=[p.name for p in SUMMARIZED])
def test_summarize_reproduces_the_committed_summaries(directory, tmp_path):
    from premise_bench import task8_compare as compare

    runs = [__import__("json").loads(t) for t in (directory / "runs.jsonl").read_text().splitlines()]
    if "history" in runs[0]:
        # A set of the history family (experiment 2(c)): its runner wrote the summary, by K.
        from premise_bench import task8_history_compare as history_compare

        history_compare.write_summary(
            runs, compare.read_requests([directory]), history_compare.read_calls([directory]), tmp_path
        )
    else:
        compare.write_summary(runs, compare.read_requests([directory]), tmp_path)
    assert (tmp_path / "summary.md").read_text() == (directory / "summary.md").read_text()
    assert (tmp_path / "sweep.csv").read_text() == (directory / "sweep.csv").read_text()


def test_summarize_keeps_two_methods_with_one_run_id_apart(tmp_path):
    """Directories whose runs went at the same time can hold one run ID under
    two methods: a run ID is the configuration and the second the run began.
    Summarized together, each method's row is its own. The test gives the
    1-worker runs of two of task8-mssql-2pl-ulock-d5's three directories one
    run ID, in copies, and expects the set's summary as it is."""

    import csv
    import json
    from collections import Counter

    from premise_bench import task8_compare as compare

    results = TAU_BENCH / "results"
    directories = [results / f"task8-mssql-2pl-ulock-d5-{method}" for method in ("dory", "dory-facts", "long-ssi")]
    copies = []
    shared = None
    for directory in directories[:2]:
        runs = [json.loads(t) for t in (directory / "runs.jsonl").read_text().splitlines()]
        requests = [json.loads(t) for t in (directory / "requests.jsonl").read_text().splitlines()]
        (own,) = [r["run_id"] for r in runs if r["workers"] == 1]
        shared = shared or own
        for line in runs + requests:
            if line["run_id"] == own:
                line["run_id"] = shared
        copy = tmp_path / directory.name
        copy.mkdir()
        (copy / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in runs))
        (copy / "requests.jsonl").write_text("".join(json.dumps(r) + "\n" for r in requests))
        copies.append(copy)
    copies.append(directories[2])
    runs = [json.loads(t) for d in copies for t in (d / "runs.jsonl").read_text().splitlines()]
    assert max(Counter(r["run_id"] for r in runs).values()) == 2
    output = tmp_path / "together"
    output.mkdir()
    compare.write_summary(runs, compare.read_requests(copies), output)
    together = {
        (r["method"], r["workers"], r["policy"]): r for r in csv.DictReader((output / "sweep.csv").open())
    }
    for directory in directories:
        for row in csv.DictReader((directory / "sweep.csv").open()):
            assert {k: together[row["method"], row["workers"], row["policy"]][k] for k in row} == row
    for name in ("summary.md", "sweep.csv"):
        assert (output / name).read_text() == (results / "task8-mssql-2pl-ulock-d5" / name).read_text()


# The fields task8_compare wrote before b_oltp (2 workers, private, d 0.05,
# every method, the scripted model), per file and per method.
BEFORE_B_OLTP = {
    "config": {"deadline_seconds", "methods", "orders", "policies", "pool_size", "reasoning_seconds",
               "requests_per_worker", "seeds", "server", "stage", "versions", "workers"},
    "runs": {"batch_seconds", "business_check", "complete", "config", "exit_code", "inconsistent", "launch",
             "manifest_sha256", "method", "outcomes", "policy", "pool_wait_seconds", "pools", "problems",
             "process_seconds", "reasoning_seconds", "requests_per_worker", "run_id", "seed", "system_database",
             "valid", "workers"},
    "model_calls": {"config", "method", "request_id", "run_id", "seconds", "seed", "stage", "start"},
}
_REQUEST = {"booking", "business_correct", "config", "db_errors", "detail", "end", "latency", "method", "outcome",
            "policy", "pool_waits", "reasoning", "reasoning_seconds", "reply", "request_id", "run_id",
            "search_seats", "seed", "start", "target_group", "task_number", "tool_attempts", "tool_seconds",
            "worker_id", "workers", "workflow_status"}
BEFORE_B_OLTP_REQUESTS = {
    "plain": _REQUEST | {"serialization_failures", "tool_retries"},
    "long-ssi": _REQUEST | {"attempts", "serialization_failures"},
    "dory": _REQUEST | {"dory"},
    "dory-facts": _REQUEST | {"dory"},
}
_RESULT = {"batch_seconds", "business_check", "consistency_check", "dbos_retry", "deadline_seconds",
           "manifest_sha256", "method", "pools", "reasoning_seconds", "records", "run_id", "server",
           "system_database", "versions", "workflows"}
BEFORE_B_OLTP_RESULTS = {"plain": _RESULT, "long-ssi": _RESULT, "dory": _RESULT | {"launch"},
                         "dory-facts": _RESULT | {"launch"}}
BEFORE_B_OLTP_CSV = [
    "method", "workers", "policy", "reasoning_seconds", "runs", "valid_runs", "requests", "booked", "rejected",
    "agent_error", "failed", "timed_out", "batch_s", "batch_s_min", "batch_s_max", "correct_per_s",
    "latency_median_s", "latency_p95_s", "latency_mean_s", "reasoning_per_request",
    "db_step_executions_per_request", "inconsistent", "consistent_share", "serialization_failures",
    "unchanged_failures", "pool_waits", "booking_seconds_mean", "attempt_retries_per_request",
    "dory_validates_per_request", "dory_conflicts_per_request", "dory_conflicts_unchanged_per_request",
    "dory_deviations_per_request", "dory_repairs_per_request", "dory_reasoning_reused_per_request",
    "dory_max_step_executions",
]


def compare_run(output, *options: str, timeout: float = 1200):
    import subprocess
    import sys

    return subprocess.run(
        [sys.executable, "-m", "premise_bench.task8_compare", "run", *options, "--output", str(output)],
        cwd=TAU_BENCH,
        env={**os.environ, "TASK8_DATABASE": t8.TASK8_DATABASE},
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def jsonl(path) -> list[dict]:
    import json

    return [json.loads(t) for t in path.read_text().splitlines()]


@pytest.fixture(scope="module")
def without_b_oltp(database, tmp_path_factory):
    pytest.importorskip("dbos._dory_adapter", reason="needs dory-dbos")
    out = tmp_path_factory.mktemp("b_oltp") / "without"
    done = compare_run(out, "--workers", "2", "--requests-per-worker", "1", "--policies", "private",
                       "--reasoning-seconds", "0.05", "--seeds", "0")
    assert done.returncode == 0, done.stdout + done.stderr
    return out


@needs_database
def test_without_b_oltp_the_output_has_the_fields_it_had(without_b_oltp):
    import csv
    import gzip
    import json

    out = without_b_oltp
    assert set(json.loads((out / "config.json").read_text())) == BEFORE_B_OLTP["config"]
    runs = jsonl(out / "runs.jsonl")
    assert len(runs) == 4 and all(r["valid"] for r in runs), [r["problems"] for r in runs]
    assert all(set(r) == BEFORE_B_OLTP["runs"] for r in runs)
    for method in BEFORE_B_OLTP_REQUESTS:
        lines = [r for r in jsonl(out / "requests.jsonl") if r["method"] == method]
        assert lines and all(set(r) == BEFORE_B_OLTP_REQUESTS[method] for r in lines), method
    assert all(set(c) == BEFORE_B_OLTP["model_calls"] for c in jsonl(out / "model_calls.jsonl"))
    for r in runs:
        result = json.loads(gzip.decompress((out / "runs" / f"{r['method']}-{r['run_id']}.json.gz").read_bytes()))
        assert set(result) == BEFORE_B_OLTP_RESULTS[r["method"]], r["method"]
        assert all("search_price" not in record for record in result["records"])
    assert not list((out / "runs").glob("*.b_oltp_events.jsonl.gz"))
    assert [r["config"] for r in runs] == ["w2-priv-d0.05"] * 4
    with open(out / "sweep.csv") as file:
        assert next(csv.reader(file)) == BEFORE_B_OLTP_CSV
    assert (out / "summary.md").read_text().startswith(
        "| method | C | policy | d | valid / runs | batch s | correct / s |"
    )
    assert "b_oltp" not in (out / "summary.md").read_text()


# ============================================================
# A run with b_oltp, through the runner
# ============================================================

@pytest.fixture(scope="module")
def with_b_oltp(database, tmp_path_factory):
    pytest.importorskip("dbos._dory_adapter", reason="needs dory-dbos")
    out = tmp_path_factory.mktemp("b_oltp") / "with"
    done = compare_run(out, "--workers", "2", "--requests-per-worker", "2", "--policies", "hotspot:1",
                       "--reasoning-seconds", "0.2", "--seeds", "0", "--deadline", "300",
                       "--b-oltp-ratio", "0,1", "--b-oltp-think", "1")
    assert done.returncode == 0, done.stdout + done.stderr
    return out


@needs_database
def test_b_oltp_runs_are_valid_marked_and_checked(with_b_oltp):
    import gzip
    import json

    out = with_b_oltp
    config = json.loads((out / "config.json").read_text())
    assert config["b_oltp"] == {"ratios": [0.0, 1.0], "think": 1.0, "mix": tb.DEFAULT_MIX}
    assert config["deadline_seconds"] == 300.0
    assert set(config["orders"]) == {"w2-h1-d0.2-s0", "w2-h1-d0.2-r1-k1-s0"}
    runs = jsonl(out / "runs.jsonl")
    assert len(runs) == 8
    for r in runs:
        assert r["valid"], (r["method"], r["config"], r["problems"])
    with_threads = [r for r in runs if "b_oltp" in r]
    baseline = [r for r in runs if "b_oltp" not in r]
    assert {r["config"] for r in with_threads} == {"w2-h1-d0.2-r1-k1"}
    assert {r["config"] for r in baseline} == {"w2-h1-d0.2"} and len(baseline) == 4
    assert all(set(r) == BEFORE_B_OLTP["runs"] for r in baseline)

    for r in with_threads:
        assert r["b_oltp"] == {"ratio": 1.0, "threads": 2, "think": 1.0, "mix": tb.DEFAULT_MIX}
        assert r["b_oltp_check"] == [] and r["b_oltp_summary"]["transactions"] > 0
        assert r["b_oltp_summary"]["hottest"]["group"] == 0
        name = f"{r['method']}-{r['run_id']}"
        result = json.loads(gzip.decompress((out / "runs" / f"{name}.json.gz").read_bytes()))
        assert result["b_oltp"]["spec"] == {"threads": 2, "think": 1.0, "mix": tb.DEFAULT_MIX}
        assert result["b_oltp_check"] == [] and "events" not in result["b_oltp"]
        assert all("search_price" in record for record in result["records"])
        with gzip.open(out / "runs" / f"{name}.b_oltp_events.jsonl.gz", "rt") as file:
            events = [json.loads(t) for t in file]
        assert len(events) == result["b_oltp"]["transactions"]
        assert {e["thread"] for e in events} <= {0, 1}
        if r["method"] != "plain":
            assert r["inconsistent"] == 0, r["method"]

    requests = jsonl(out / "requests.jsonl")
    assert all(("search_price" in q) == ("b_oltp" in q) for q in requests)
    summary = (out / "summary.md").read_text()
    assert ("| method | C | policy | d | r | think | valid / runs | requests | booked | not booked "
            "| booked share | timed out |") in summary
    assert "| plain | 2 | hotspot:1 | 0.2 | 0.0 |  |" in summary
    assert "| plain | 2 | hotspot:1 | 0.2 | 1.0 | 1.0 |" in summary
    assert "| method | C | policy | d | r | think | timed out | stale fare | b_oltp tpm |" in summary


@needs_database
def test_resume_keeps_b_oltp_runs_apart_and_refuses_other_settings(with_b_oltp):
    out = with_b_oltp
    before = (out / "runs.jsonl").read_text()
    again = compare_run(out, "--workers", "2", "--requests-per-worker", "2", "--policies", "hotspot:1",
                        "--reasoning-seconds", "0.2", "--seeds", "0", "--deadline", "300",
                        "--b-oltp-ratio", "0,1", "--b-oltp-think", "1", "--resume")
    assert again.returncode == 0, again.stdout + again.stderr
    assert (out / "runs.jsonl").read_text() == before  # nothing ran again

    for options, words in [
        (["--b-oltp-ratio", "0,1", "--b-oltp-think", "2"], "think 1 s"),
        ([], "not no b_oltp"),
    ]:
        refused = compare_run(out, "--workers", "2", "--requests-per-worker", "2", "--policies", "hotspot:1",
                              "--reasoning-seconds", "0.2", "--seeds", "0", *options, "--resume")
        assert refused.returncode != 0 and words in refused.stderr, refused.stderr
    assert (out / "runs.jsonl").read_text() == before


# ============================================================
# Each kind's effect on each method (design 5.5), deterministically:
# one b_oltp transaction committed right after the request's search
# ============================================================

PROBE = r'''
import importlib, json, sys, uuid
from premise_bench import b_oltp, task8_b_oltp as tb, task8_common as t8

method, kind, params = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
module, variant = {
    "plain": ("premise_bench.task8_isos", None),
    "long-ssi": ("premise_bench.task8_dbos_cc", None),
    "dory": ("premise_bench.task8_dory", "dory"),
    "dory-facts": ("premise_bench.task8_dory", "dory-facts"),
}[method]
t8.reset_business_database()
run_module = importlib.import_module(module)
manifest = t8.make_manifest(1, "hotspot:1", seed=0, requests_per_worker=1)
date = manifest["requests"][0]["date"]
workload = tb.Task8Workload(manifest)
engine = tb.engine(1)
with engine.connect() as conn:
    workload.prepare(conn)
engine.dispose()  # the run resets the database first
done = []

def after_search(request_id):
    if done:
        return
    with engine.connect() as conn:
        outcome, retries, codes = b_oltp.transaction(conn, lambda c: workload.execute(c, kind, date, params))
    workload.committed(kind, date, outcome)
    done.append(outcome.outcome)

t8.INJECTIONS["after_search"] = after_search
t8.RECORD_SEARCH_PRICE = True
run_id = "probe-" + uuid.uuid4().hex[:8]
result = run_module.run(manifest, run_id, variant=variant) if variant else run_module.run(manifest, run_id)
result["injected"] = done
result["business_check"] = t8.business_check(t8.TASK8_DATABASE, manifest, result["records"], held=dict(workload.held))
result["consistency_check"] = t8.consistency_check(t8.TASK8_DATABASE, result["records"])
print("RESULT " + json.dumps(result, default=str))
'''

KIND_PARAMS = {
    "seat_hold": {"direction": "hold"},
    "price_change": {"direction": "up"},
    "ops_retime": {"delay_minutes": 30},
}


def probe(method: str, kind: str) -> dict:
    import json
    import subprocess
    import sys

    done = subprocess.run(
        [sys.executable, "-c", PROBE, method, kind, json.dumps(KIND_PARAMS[kind])],
        cwd=TAU_BENCH,
        env={**os.environ, "TASK8_DATABASE": t8.TASK8_DATABASE, "TASK8_REASONING_SECONDS": "0.05"},
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    line = next(t for t in done.stdout.splitlines() if t.startswith("RESULT "))
    return json.loads(line[len("RESULT "):])


@needs_database
@pytest.mark.parametrize("kind", list(KIND_PARAMS))
@pytest.mark.parametrize("method", ["plain", "long-ssi", "dory", "dory-facts"])
def test_each_kind_affects_each_method_as_designed(database, method, kind):
    """5.5's table: plain sees stale seats (seat_hold) or pays a stale fare
    (price_change); long-ssi reruns its attempt for all three, ops_retime a
    false conflict; dory repairs after seat_hold and price_change; dory-facts
    reuses its calls after seat_hold, whose facts stay, and repairs after
    price_change; ops_retime changes nothing dory's search returns."""

    pytest.importorskip("dbos._dory_adapter", reason="needs dory-dbos")
    result = probe(method, kind)
    assert result["injected"] == ["committed"]
    record = result["records"][0]
    request_id = record["request_id"]
    assert result["business_check"] == []
    redone = {
        "confirm_booking": record["reasoning"]["confirm_booking"],
        "final_response": record["reasoning"]["final_response"],
    }
    once = {"confirm_booking": 1, "final_response": 1}
    twice = {"confirm_booking": 2, "final_response": 2}

    if method == "plain":
        assert record["serialization_failures"]["total"] == 0
        if kind == "price_change":
            assert record["outcome"] == "rejected" and record["detail"].startswith("payment amount does not add up")
            assert result["consistency_check"] == []
        else:
            assert record["outcome"] == "booked"
            stale = [{"request_id": request_id, "search_seats": 400, "seats_before": 398,
                      "search_price": 174, "booking_price": 174}]
            assert result["consistency_check"] == (stale if kind == "seat_hold" else [])
        return

    assert record["outcome"] == "booked" and result["consistency_check"] == []
    assert record["search_price"] == (191 if kind == "price_change" else 174)
    assert record["search_seats"] == (398 if kind == "seat_hold" else 400)
    if method == "long-ssi":
        assert record["tool_attempts"]["attempt"] == 2
        assert record["serialization_failures"]["total"] == 1
        return
    dory = record["dory"]
    if kind == "ops_retime":
        assert (dory["validates"], dory["repairs"], dory["deviations"]) == (1, 0, 0)
        assert redone == once
    elif method == "dory" or kind == "price_change":
        assert dory["repairs"] >= 1 and redone == twice
    else:  # dory-facts after seat_hold: the facts (price, seats for 2 and for 1) did not change
        assert dory["repairs"] >= 1 and redone == once and dory["reasoning_reused"] == 2
