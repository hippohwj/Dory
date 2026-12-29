"""
hybrid-ol (premise_bench.task8_hybrid_ol, task8_hybrid_ol_method,
task8_hybrid_ol_compare): the hybrid Task 8 with the agents' requests open
loop, and the OLTP transactions beside them open loop too or closed loop.

Without a database:

- the agents' arrivals: at a fixed rate, one every 1 / rate seconds, in
  the order (task_number, worker_id);
- the OLTP streams: they send in turn at a fixed rate, one transaction
  every think / streams seconds, whether the one before it has ended or
  not; stream i runs the transactions b_oltp's thread i runs with the
  same seed;
- a row runs its transactions one at a time in the order they arrived; a
  row that is held up holds up only its own queue;
- the stop: what runs completes, what is queued is recorded as unfinished;
  latency counts from the planned arrival;
- the harness: a request starts at its arrival whatever else runs (more in
  flight than the manifest has workers), its deadline and its latency
  count from the arrival, the records are task 8's with arrival; past the
  in-flight limit requests wait their turn in arrival order;
- the OLTP transactions closed loop: the hybrid's own runner beside the
  requests, and alone;
- whether a run kept up: completion, the backlog's growth, pass, and the
  conflict exposure;
- install() and uninstall(): task8_common.run_workers replaced and put back;
- the runner's stages, options and keys, its lines, and its summary's
  grid and feasible range.

With a database, PostgreSQL (TAU2_POSTGRES_*) or, with TASK8_DATABASE_URL
naming one, SQL Server, in a database of their own (TASK8_DATABASE,
tau2_task8_hybrid_ol_test) whose template they build the first time:

- the open runner on task 8's workload, and task8_b_oltp's checks after it;
- a small matrix through the runner, each method in a process of its own:
  every run valid, every method given the same arrivals (requests and
  OLTP transactions), --resume, summarize;
- the OLTP transactions alone, then a small grid with them closed loop
  and without them, and a point added to it with --resume.

From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m pytest -q tests/test_task8_hybrid_ol.py
"""

from __future__ import annotations

import collections
import csv
import gzip
import json
import os
import random
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

MSSQL = (os.environ.get("TASK8_DATABASE_URL") or "").startswith("mssql")
MEMORY = MSSQL and os.environ.get("TASK8_MSSQL_TABLES") == "memory"
UPDATE_LOCKS = MSSQL and os.environ.get("TASK8_MSSQL_UPDATE_LOCKS") == "1"
os.environ.setdefault(
    "TASK8_DATABASE",
    "tau2_task8_hybrid_ol_test" + ("_occ" if MEMORY else "_ulock" if UPDATE_LOCKS else ""),
)

import pytest

from premise_bench import b_oltp
from premise_bench import task8_b_oltp as tb
from premise_bench import task8_common as t8
from premise_bench import task8_compare as compare
from premise_bench import task8_hybrid_ol as ol
from premise_bench import task8_hybrid_ol_compare as ol_compare
from premise_bench import task8_hybrid_ol_method as ol_method
from premise_bench import task8_oltp_process as oltp_process

TAU_BENCH = Path(__file__).resolve().parents[1]
needs_database = pytest.mark.skipif(
    not (MSSQL or os.environ.get("TAU2_POSTGRES_HOST")),
    reason="needs TAU2_POSTGRES_HOST, or a SQL Server in TASK8_DATABASE_URL",
)


# ============================================================
# The agents' arrivals
# ============================================================

def test_requests_arrive_at_a_fixed_rate():
    manifest = t8.make_manifest(16, "hotspot:0.9", seed=0, requests_per_worker=3)
    order = ol.arrival_order(manifest)
    assert len(order) == 48
    # Every worker's first task, then every worker's second, ...
    assert [(r["task_number"], r["worker_id"]) for r in order] == sorted(
        (r["task_number"], r["worker_id"]) for r in manifest["requests"]
    )
    assert [r["worker_id"] for r in order[:16]] == list(range(16))
    assert len({r["task_number"] for r in order[:16]}) == 1

    # One every 1 / rate seconds, the first at the release.
    times = ol.arrivals(manifest, 0.8)
    assert set(times) == {r["request_id"] for r in manifest["requests"]}
    assert [times[r["request_id"]] for r in order] == [k / 0.8 for k in range(48)]
    assert times[order[1]["request_id"]] == 1.25 and max(times.values()) == 47 / 0.8

    def in_order(policy: str, seed: int, rate: float) -> list[float]:
        m = t8.make_manifest(16, policy, seed=seed, requests_per_worker=3)
        at = ol.arrivals(m, rate)
        return [at[r["request_id"]] for r in ol.arrival_order(m)]

    # The same number in every unit of time: 4 a second in each of the 12 seconds.
    fast = in_order("private", 0, 4.0)
    assert [sum(1 for t in fast if second <= t < second + 1) for second in range(12)] == [4] * 12
    # Neither the policy nor the seed moves the times; half the rate, twice as far apart.
    assert in_order("hotspot:1", 0, 4.0) == in_order("private", 1, 4.0) == fast
    assert in_order("private", 0, 2.0) == [2 * t for t in fast]


def test_the_rate_is_checked():
    assert ol.check_rate("0.8") == 0.8 and ol.check_rate(2) == 2.0
    for bad in (0, -1, "fast", None, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="arrival rate"):
            ol.check_rate(bad)
    assert ol.rate_from_env({ol.RATE_ENV: "2.3"}) == 2.3
    with pytest.raises(ValueError, match=f"{ol.RATE_ENV} is not set"):
        ol.rate_from_env({})


# ============================================================
# The OLTP streams, without a database: an engine whose connections do nothing
# ============================================================

class _Begin:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Connection:
    def begin(self):
        return _Begin()

    def in_transaction(self):
        return False

    def close(self):
        pass


class _Engine:
    def __init__(self) -> None:
        self.made = 0

    def connect(self):
        self.made += 1
        return _Connection()

    def dispose(self):
        pass


class Probe:
    """A workload that runs no SQL: it records what ran on each row, in which order, and how many at once."""

    kinds = ("a", "b")

    def __init__(self, rows=("r0", "r1"), seconds: float = 0.0) -> None:
        self._rows = list(rows)
        self.seconds = seconds
        self.gates: dict[str, threading.Event] = {}  # a row's transactions wait for its gate
        self.ran: dict[str, list[int]] = {row: [] for row in rows}
        self.inside: dict[str, int] = {row: 0 for row in rows}
        self.most: dict[str, int] = {row: 0 for row in rows}
        self.lock = threading.Lock()

    def rows(self):
        return list(self._rows)

    def draw(self, kind, row_rng, params_rng, step_rng):
        row = row_rng.choice(self._rows)
        return row, {"group": self._rows.index(row)}, {"x": params_rng.randrange(10**9)}

    def execute(self, conn, kind, row, params):
        with self.lock:
            self.inside[row] += 1
            self.most[row] = max(self.most[row], self.inside[row])
        try:
            gate = self.gates.get(row)
            if gate is not None:
                gate.wait()
            time.sleep(self.seconds)
            self.ran[row].append(params["x"])
        finally:
            with self.lock:
                self.inside[row] -= 1
        return b_oltp.Outcome("committed", {"ran": True})

    def committed(self, kind, row, outcome):
        pass

    def row_state(self, row):
        return {}


def spec_of(probe: Probe, threads: int, think: float) -> b_oltp.Spec:
    return b_oltp.Spec.from_dict({"threads": threads, "think": think, "mix": {"a": 50, "b": 50}}, probe.kinds)


def open_runner(probe: Probe, threads: int, think: float, seed: int = 0) -> ol.OpenRunner:
    runner = ol.OpenRunner(spec_of(probe, threads, think), probe, _Engine(), seed=seed, report=None)
    runner.prepare()
    return runner


def by_stream(events: list[dict]) -> dict[int, list[dict]]:
    streams: dict[int, list[dict]] = {}
    for e in sorted(events, key=lambda e: (e["thread"], e["sequence"])):
        streams.setdefault(e["thread"], []).append(e)
    return streams


def test_the_streams_send_the_closed_loops_transactions_in_turn_at_a_fixed_rate():
    # The plan: 3 streams, each one transaction every 30 ms, in turn: one arrival every 10 ms.
    assert ol.oltp_interval(16, 15.0) == 0.9375  # the stages' OLTP: 64 a minute
    assert ol.planned_arrivals(3, 0.03, 0.045) == [
        (0.0, 0, 0), (0.01, 1, 0), (0.02, 2, 0), (0.03, 0, 1), (0.04, 1, 1),
    ]
    assert len(ol.planned_arrivals(16, 15.0, 59.99)) == 64 and ol.planned_arrivals(0, 15.0, 60.0) == []

    probe = Probe()
    runner = open_runner(probe, threads=3, think=0.03)
    assert runner.engine.made == 2  # a connection per row, not per stream
    runner.start()
    time.sleep(0.6)
    runner.stop()
    assert len(runner.unfinished) <= 2
    everything = runner.arrived()
    opened = by_stream(everything)

    # All arrivals are the plan's first ones: a fixed number in every unit of time.
    plan = ol.planned_arrivals(3, 0.03, horizon=10.0)[:len(everything)]
    assert [(e["start"], e["thread"], e["sequence"]) for e in everything] == [
        (round(at, 6), stream, sequence) for at, stream, sequence in plan
    ]
    window = runner.cut_at - runner.started_at
    assert len(everything) in (int(window / 0.01), int(window / 0.01) + 1)
    assert [sum(1 for e in everything if tenth / 10 <= e["start"] + 1e-9 < (tenth + 1) / 10) for tenth in range(5)] == [10] * 5
    assert max(e["lag"] for e in everything) < 0.05

    # b_oltp's closed loop with the same seed and settings.
    closed_probe = Probe()
    closed = b_oltp.Runner(spec_of(closed_probe, 3, 0.03), closed_probe, _Engine(), seed=0, report=None)
    closed.prepare()
    closed.start()
    time.sleep(0.9)
    closed.stop()
    closed_streams = by_stream(closed.events)

    assert set(opened) == set(closed_streams) == {0, 1, 2}
    for number in range(3):
        mine, theirs = opened[number], closed_streams[number]
        assert [e["sequence"] for e in mine] == list(range(len(mine)))
        n = min(len(mine), len(theirs))
        assert n >= 10
        # The k-th transaction of the stream is the k-th of the closed loop's thread.
        assert [(e["kind"], e["row"], e["group"], e["params"]) for e in mine[:n]] == [
            (e["kind"], e["row"], e["group"], e["params"]) for e in theirs[:n]
        ]
        # Each stream sends one every 30 ms.
        assert [e["start"] for e in mine] == [round((k * 3 + number) * 0.01, 6) for k in range(len(mine))]

    # Another seed: other transactions, at the same times.
    other = open_runner(Probe(), threads=3, think=0.03, seed=1)
    other.start()
    time.sleep(0.2)
    other.stop()
    first = by_stream(other.arrived())[0][:5]
    assert [e["start"] for e in first] == [e["start"] for e in opened[0][:5]]
    assert [e["params"] for e in first] != [e["params"] for e in opened[0][:5]]


def test_a_ramp_raises_the_arrival_rate_a_level_at_a_time():
    # The plan: a level sends one transaction every 1 / rate seconds from its begin, those before its end.
    assert ol.check_ramp(["20", 40], "0.2") == ([20.0, 40.0], 0.2)
    for rates, seconds in (([], 1), ([2, 0], 1), ([2, "x"], 1), ([2], 0), ([2], None)):
        with pytest.raises(ValueError):
            ol.check_ramp(rates, seconds)
    assert ol.ramp_counts([2.0, 4.0], 1.0) == [2, 4] and ol.ramp_counts([250.0, 6000.0], 10.0) == [2500, 60000]
    assert ol.ramp_counts([3.0], 0.5) == [2] and ol.ramp_counts([0.5], 1.0) == [1]  # at 0 and 1/3 s; at 0 s
    assert list(ol.ramp_arrivals([2.0, 4.0], 1.0)) == [0.0, 0.5, 1.0, 1.25, 1.5, 1.75]

    # A run: 20, 40 and 80 a second, 0.2 s each; row r0 is held, so its transactions wait and the others' do not.
    probe = Probe()
    probe.gates["r0"] = threading.Event()
    runner = ol.OpenRunner(spec_of(probe, 3, 9.0), probe, _Engine(), seed=0, report=None)
    runner.ramp = ol.check_ramp([20, 40, 80], 0.2)
    runner.prepare()
    runner.start()
    time.sleep(0.45)
    probe.gates["r0"].set()
    time.sleep(0.45)  # past the ramp's end: nothing more arrives
    runner.stop()
    everything = runner.arrived()
    plan = [round(at, 6) for at in ol.ramp_arrivals([20.0, 40.0, 80.0], 0.2)]
    assert len(plan) == 4 + 8 + 16 and [e["start"] for e in everything] == plan
    assert not runner.unfinished and max(e["lag"] for e in everything) < 0.05
    # The transactions are the streams' in turn, as without a ramp: the think time plays no part.
    assert [(e["thread"], e["sequence"]) for e in everything] == [(n % 3, n // 3) for n in range(28)]
    fixed = open_runner(Probe(), threads=3, think=0.03)
    fixed.start()
    time.sleep(0.2)
    fixed.stop()
    same = min(len(fixed.arrived()), 28)
    assert same >= 12 and [(e["kind"], e["row"], e["params"]) for e in fixed.arrived()[:same]] == [
        (e["kind"], e["row"], e["params"]) for e in everything[:same]
    ]

    # Level by level: what arrived in a level by its planned arrival, what was done by its end.
    levels = ol.ramp_levels(everything, [20.0, 40.0, 80.0], 0.2)
    assert [(l["second"], l["rate"], l["arrived"]) for l in levels] == [(0.0, 20.0, 4), (0.2, 40.0, 8), (0.4, 80.0, 16)]
    held = [e for e in everything if e["row"] == "r0"]
    hot = collections.Counter(e["row"] for e in everything).most_common(1)[0][0]
    assert sum(l["done"] for l in levels) == 28 - sum(1 for e in everything if e["end"] >= 0.6)
    assert sum(l["failed"] for l in levels) == 0
    assert [l["hot_arrived"] for l in levels] == [
        sum(1 for e in everything if e["row"] == hot and level * 0.2 <= e["start"] < (level + 1) * 0.2)
        for level in range(3)
    ]
    # The held row's transactions that arrived in the first two levels ran in the third, after the gate opened.
    assert all(e["end"] >= 0.4 for e in held) and len(held) >= 5
    free = [e for e in everything if e["row"] != "r0" and e["start"] < 0.4]
    assert all(e["end"] - e["start"] < 0.1 for e in free)
    assert levels[0]["done"] == sum(1 for e in free if e["start"] < 0.2)
    # A queued transaction at the stop is unfinished and done in no level; one that failed is counted apart.
    events = [
        {"row": "h", "start": 0.0, "end": 0.1, "outcome": "committed"},
        {"row": "h", "start": 0.5, "end": 1.2, "outcome": "skipped"},
        {"row": "o", "start": 1.0, "end": 1.1, "outcome": "failed"},
        {"row": "h", "start": 1.25, "end": 2.0, "outcome": "unfinished"},
    ]
    assert ol.ramp_levels(events, [2.0, 4.0], 1.0) == [
        {"second": 0.0, "rate": 2.0, "arrived": 2, "done": 1, "failed": 0, "hot_arrived": 2, "hot_done": 1},
        {"second": 1.0, "rate": 4.0, "arrived": 2, "done": 1, "failed": 1, "hot_arrived": 1, "hot_done": 1},
    ]
    assert ol.ramp_levels([], [2.0], 1.0) == [
        {"second": 0.0, "rate": 2.0, "arrived": 0, "done": 0, "failed": 0, "hot_arrived": 0, "hot_done": 0},
    ]

    # The closed loop has no arrival rate to raise.
    with pytest.raises(ValueError):
        ol.make_oltp(MANIFEST, {"threads": 1, "think": 1.0, "mix": tb.DEFAULT_MIX}, "closed", ([2.0], 1.0))


def test_arrivals_do_not_wait_and_a_row_runs_them_in_order_one_at_a_time():
    # One row, an arrival every 5 ms (200 a second), 20 transactions a second: the queue grows.
    probe = Probe(rows=("r0",), seconds=0.05)
    runner = open_runner(probe, threads=2, think=0.01)
    runner.start()
    time.sleep(0.6)
    runner.stop()
    ran, queued = runner.events, runner.unfinished
    everything = runner.arrived()

    # The arrivals kept coming at their rate while each transaction took 50 ms.
    assert len(everything) >= 60 and 5 <= len(ran) <= 14
    assert len(queued) == len(everything) - len(ran)
    assert probe.most == {"r0": 1}
    # In the order they arrived, and only the first ones.
    assert probe.ran["r0"] == [e["params"]["x"] for e in everything[:len(ran)]]
    assert [e["outcome"] for e in everything] == ["committed"] * len(ran) + ["unfinished"] * len(queued)

    # Latency counts from the planned arrival: the queue is in it.
    for i, e in enumerate(everything[:len(ran)]):
        assert e["end"] - e["start"] >= e["lock_wait"] + 0.049
        assert e["lock_wait"] >= i * 0.05 - e["start"] - 0.01
        assert e["ahead"] <= i + 1 and e["lag"] < 0.05
    assert ran and everything[len(ran) - 1]["lock_wait"] > 0.2

    # What was queued at the stop was not executed, and waited from its arrival to the stop.
    cut = round(runner.cut_at - runner.started_at, 6)
    for e in queued:
        assert e["end"] == pytest.approx(max(cut, e["start"]), abs=1e-6)
        assert e["lock_wait"] == pytest.approx(e["end"] - e["start"], abs=2e-6)
        assert (e["retries"], e["sqlstate"]) == (0, None) and "ran" not in e

    result = runner.summary()
    # b_oltp's fields count the transactions that ran, with the settings as given.
    assert result["spec"] == {"threads": 2, "think": 0.01, "mix": {"a": 50, "b": 50}}
    assert result["transactions"] == result["committed"] == len(ran) and result["failed"] == 0
    assert result["rows"]["r0"]["writes"] == len(ran)
    opened = result["open"]
    assert opened["offered"] == len(everything) and opened["unfinished"] == len(queued)
    assert opened["offered_tpm"] == pytest.approx(len(everything) * 60 / (runner.cut_at - runner.started_at), rel=1e-3)
    # 2 / 0.01 a second were offered.
    assert opened["offered_tpm"] == pytest.approx(12000, rel=0.03)
    assert opened["queue_max"] == max(e["ahead"] for e in everything) >= len(queued) - 1
    latency = [e["end"] - e["start"] for e in everything]
    assert opened["latency_ms"]["mean"] == pytest.approx(1000 * sum(latency) / len(latency), abs=0.01)
    assert opened["latency_ms"]["p95"] == pytest.approx(1000 * b_oltp.quantile(latency, 0.95), abs=0.01)
    assert opened["queue_ms"]["max"] == pytest.approx(1000 * max(e["lock_wait"] for e in everything), abs=0.01)
    assert opened["lag_ms"]["max"] < 50


def test_a_held_row_holds_up_only_its_own_queue():
    probe = Probe(rows=("r0", "r1"))
    probe.gates["r0"] = threading.Event()
    runner = open_runner(probe, threads=2, think=0.005)
    runner.start()
    time.sleep(0.4)
    with runner._lock:
        done_meanwhile = [dict(e) for e in runner.events]
    probe.gates["r0"].set()
    time.sleep(0.3)
    runner.stop()

    # While r0's first transaction was held, r1 ran everything that arrived for it, at once.
    assert {e["row"] for e in done_meanwhile} == {"r1"} and len(done_meanwhile) >= 20
    assert max(e["end"] - e["start"] for e in done_meanwhile) < 0.1
    r0 = [e for e in runner.arrived() if e["row"] == "r0" and e["outcome"] == "committed"]
    held = [e for e in r0 if e["start"] < 0.3]
    assert len(held) >= 10
    # r0's queue grew meanwhile and ran, in order, once the row was free.
    assert [e["ahead"] for e in held][:5] == [0, 1, 2, 3, 4]
    assert all(e["end"] >= 0.39 for e in held) and held[0]["end"] - held[0]["start"] > 0.3
    assert probe.ran["r0"] == [e["params"]["x"] for e in r0]
    assert probe.most == {"r0": 1, "r1": 1}
    # Nothing is left but, at most, an arrival handed to its row at the very moment of the stop.
    assert len(runner.unfinished) <= 2


def test_stop_without_a_start_and_a_bug_in_the_workload():
    runner = open_runner(Probe(), threads=2, think=0.01)
    runner.stop()
    assert runner.events == [] and runner.unfinished == []
    assert runner.summary()["open"] == {
        "offered": 0, "offered_tpm": 0.0, "unfinished": 0, "latency_ms": {"mean": None, "p95": None},
        "queue_ms": {"mean": None, "p95": None, "max": None}, "queue_max": 0, "lag_ms": {"mean": None, "max": None},
    }

    class Broken(Probe):
        def execute(self, conn, kind, row, params):
            raise RuntimeError("a bug")

    runner = open_runner(Broken(rows=("r0",)), threads=1, think=0.01)
    runner.start()
    time.sleep(0.2)
    with pytest.raises(RuntimeError, match=r"b_oltp: 1 thread\(s\) failed: row r0: RuntimeError: a bug"):
        runner.stop()


# ============================================================
# The harness
# ============================================================

MANIFEST = t8.make_manifest(4, "private", seed=0, requests_per_worker=2)
RATE = 40.0
ARRIVALS = ol.arrivals(MANIFEST, RATE)
LAST = max(ARRIVALS.values())


def test_requests_start_at_their_arrivals_whatever_else_runs():
    remaining: dict[str, float] = {}

    def execute(req):
        remaining[req["request_id"]] = t8.time_remaining()
        time.sleep(LAST + 0.2)  # the first is still running when the last arrives
        return t8.ended(req, "booked", "")

    outcome = ol.open_workers(MANIFEST, execute, RATE, deadline=30.0)
    records = outcome["records"]
    assert [r["request_id"] for r in records] == [r["request_id"] for r in MANIFEST["requests"]]
    for r in records:
        assert r["arrival"] == ARRIVALS[r["request_id"]]
        assert 0 <= r["start"] - r["arrival"] < 0.05
        # Latency and the deadline count from the arrival.
        assert r["latency"] == pytest.approx(r["end"] - r["arrival"]) and r["latency"] >= LAST + 0.2
        assert 30.0 - 0.05 < remaining[r["request_id"]] <= 30.0 - (r["start"] - r["arrival"]) + 1e-3
        assert r["outcome"] == "booked" and r["trace"] == []
        assert {"worker_id", "task_number", "target_group", "reasoning", "tool_attempts"} <= set(r)
    # All 8 were in flight at once, though the manifest has 4 workers.
    assert outcome["hybrid_ol"] == {
        "rate": RATE, "requests": 8, "first_arrival": 0.0, "last_arrival": round(LAST, 6), "max_in_flight": 8,
        "in_flight_limit": t8.MAX_WORKERS, "waited": 0,
        "start_lag_seconds": outcome["hybrid_ol"]["start_lag_seconds"], "oltp": None,
    }
    assert outcome["hybrid_ol"]["start_lag_seconds"]["max"] < 0.05
    assert outcome["batch_seconds"] == max(r["end"] for r in records) >= 2 * LAST + 0.2
    assert "b_oltp" not in outcome and t8.RECORD_SEARCH_PRICE is False


def test_a_late_start_is_inside_the_latency_and_the_deadline(monkeypatch):
    # A thread that sleeps until its arrival wakes 0.2 s late; the first request arrives at the release.
    late = types.SimpleNamespace(monotonic=time.monotonic, sleep=lambda seconds: time.sleep(seconds + 0.2))
    monkeypatch.setattr(ol, "time", late)
    remaining: dict[str, float] = {}

    def execute(req):
        remaining[req["request_id"]] = t8.time_remaining()
        return t8.ended(req, "booked", "")

    outcome = ol.open_workers(MANIFEST, execute, RATE, deadline=5.0)
    slept = [r for r in outcome["records"] if r["arrival"] > 0]
    (first,) = [r for r in outcome["records"] if r["arrival"] == 0]
    assert len(slept) == 7 and first["start"] < 0.05
    for r in slept:
        assert r["start"] - r["arrival"] >= 0.2 and r["latency"] >= 0.2
        assert remaining[r["request_id"]] <= 5.0 - 0.2
    assert outcome["hybrid_ol"]["start_lag_seconds"]["max"] >= 0.2


def test_a_request_that_times_out_or_fails_ends_as_task_8s_do():
    first, second = MANIFEST["requests"][0]["request_id"], MANIFEST["requests"][1]["request_id"]

    def execute(req):
        if req["request_id"] == first:
            raise t8.DeadlineExceeded("request deadline passed 0.001 s ago")
        if req["request_id"] == second:
            raise ValueError("no such thing")
        return t8.ended(req, "booked", "")

    records = {r["request_id"]: r for r in ol.open_workers(MANIFEST, execute, RATE, deadline=5.0)["records"]}
    assert (records[first]["outcome"], records[first]["detail"]) == ("timed_out", "request deadline passed 0.001 s ago")
    assert (records[second]["outcome"], records[second]["detail"]) == ("failed", "ValueError: no such thing")
    assert sum(r["outcome"] == "booked" for r in records.values()) == 6


def test_past_the_in_flight_limit_requests_wait_their_turn_in_arrival_order():
    remaining: dict[str, float] = {}

    def execute(req):
        remaining[req["request_id"]] = t8.time_remaining()
        time.sleep(0.3)
        return t8.ended(req, "booked", "")

    # 8 requests 25 ms apart, 0.3 s each, 3 at a time: the fourth waits for the first to end.
    outcome = ol.open_workers(MANIFEST, execute, RATE, deadline=0.7, in_flight=3)
    block = outcome["hybrid_ol"]
    assert (block["max_in_flight"], block["in_flight_limit"], block["requests"]) == (3, 3, 8)
    records = sorted(outcome["records"], key=lambda r: r["arrival"])
    assert [r["request_id"] for r in records] == [r["request_id"] for r in ol.arrival_order(MANIFEST)]
    starts = [r["start"] for r in records]
    assert starts == sorted(starts)  # in arrival order
    for r in records[:3]:
        assert r["start"] - r["arrival"] < 0.05
    for number, r in enumerate(records[3:], start=3):
        # A turn comes when an earlier request ends: after number // 3 requests of 0.3 s.
        assert r["start"] >= (number // 3) * 0.3
        assert r["latency"] == pytest.approx(r["end"] - r["arrival"]) and r["latency"] >= 0.3 + (r["start"] - r["arrival"])
        # The wait is inside the deadline; a request whose turn comes after it has no time left.
        assert remaining[r["request_id"]] == pytest.approx(max(0.7 - (r["start"] - r["arrival"]), 0.0), abs=0.05)
    assert remaining[records[-1]["request_id"]] <= 0.4
    assert block["waited"] == 5 and block["start_lag_seconds"]["max"] >= 0.3


def test_a_run_may_have_more_requests_than_the_pools_serve():
    many = t8.make_manifest(17, "private", seed=0, requests_per_worker=3)
    lock, inside, most = threading.Lock(), [0], [0]

    def execute(req):
        with lock:
            inside[0] += 1
            most[0] = max(most[0], inside[0])
        time.sleep(0.2)
        with lock:
            inside[0] -= 1
        return t8.ended(req, "booked", "")

    # 51 requests, all arrived within 51 ms: 48 run, 3 wait.
    outcome = ol.open_workers(many, execute, 1000.0, deadline=30.0)
    block = outcome["hybrid_ol"]
    assert len(outcome["records"]) == block["requests"] == 51
    assert most[0] == block["max_in_flight"] == block["in_flight_limit"] == t8.MAX_WORKERS == 48
    assert block["waited"] == 3
    with pytest.raises(ValueError, match="at most 0 in flight"):
        ol.open_workers(MANIFEST, execute, RATE, in_flight=0)


def test_install_replaces_run_workers_in_this_process_and_uninstall_puts_it_back():
    original = t8.run_workers
    assert original is not ol.run_workers
    with pytest.raises(RuntimeError, match="not installed"):
        ol.run_workers(MANIFEST, lambda req: t8.ended(req, "booked", ""))
    with pytest.raises(ValueError, match="is not set"):
        ol.install(environ={})
    assert t8.run_workers is original

    with pytest.raises(ValueError, match="OLTP loop 'half'"):
        ol.install(environ={ol.RATE_ENV: "80", ol.OLTP_ENV: "half"})
    assert t8.run_workers is original

    ol.install(environ={ol.RATE_ENV: "80"})
    try:
        assert t8.run_workers is ol.run_workers and ol._installed["oltp"] == "open"
        with pytest.raises(RuntimeError, match="already installed at rate 80"):
            ol.install(1.0)
        # What run_on_dbos calls: task 8's signature, the installed rate.
        outcome = t8.run_workers(MANIFEST, lambda req: t8.ended(req, "booked", ""), 5.0, None, b_oltp=None)
        assert outcome["hybrid_ol"]["rate"] == 80.0 and len(outcome["records"]) == 8
    finally:
        ol.uninstall()
    assert t8.run_workers is original

    with ol.installed(160.0):
        assert t8.run_workers(MANIFEST, lambda req: t8.ended(req, "booked", ""))["hybrid_ol"]["rate"] == 160.0
    assert t8.run_workers is original

    # The OLTP loop is installed with the rate: closed here, open unless said.
    ol.install(environ={ol.RATE_ENV: "80", ol.OLTP_ENV: "closed"})
    try:
        assert ol._installed["oltp"] == "closed"
    finally:
        ol.uninstall()
    assert ol._installed["oltp"] == "open" and t8.run_workers is original
    assert ol.loop_from_env({}) == "open" and ol.check_loop("closed") == "closed"
    with pytest.raises(ValueError, match="one of open, closed"):
        ol.check_loop("poisson")


# ============================================================
# The OLTP transactions closed loop, and alone
# ============================================================

class Task8Probe(Probe):
    """The probe with task 8's kinds and a group per row, so task8_b_oltp's summary reads its runner."""

    kinds = tb.KINDS

    def row_state(self, row):
        return {"group": self._rows.index(row), "held": 0}


def fake_oltp(monkeypatch, probe: Probe) -> list:
    """task8_hybrid_ol.make_oltp without a database: the loop's runner on the probe; the runners made."""

    made = []

    def make(manifest, spec, loop):
        checked = b_oltp.Spec.from_dict(spec, probe.kinds)
        runner = (ol.OpenRunner if loop == "open" else b_oltp.Runner)(
            checked, probe, _Engine(), seed=manifest["seed"], report=None
        )
        runner.prepare()
        made.append(runner)
        return runner

    monkeypatch.setattr(ol, "make_oltp", make)
    return made


def test_the_loop_picks_the_oltp_runner(monkeypatch):
    calls = []
    hybrids = types.SimpleNamespace(engine=_Engine())
    monkeypatch.setattr(tb, "prepare", lambda manifest, spec: calls.append(("closed", spec)) or hybrids)
    monkeypatch.setattr(ol, "prepare_oltp", lambda manifest, spec: calls.append(("open", spec)) or "the open one")
    spec = {"threads": 2, "think": 5.0, "mix": tb.DEFAULT_MIX}
    assert ol.make_oltp(MANIFEST, spec, "closed") is hybrids  # task8_b_oltp.prepare, unchanged
    assert hybrids.engine in ol._oltp_engines  # its transactions are not timed as the requests'
    assert ol.make_oltp(MANIFEST, spec, "open") == "the open one"
    assert calls == [("closed", spec), ("open", spec)]
    with pytest.raises(ValueError, match="OLTP loop"):
        ol.make_oltp(MANIFEST, spec, "both")


def test_closed_loop_oltp_beside_the_requests_is_the_hybrids_runner(monkeypatch):
    probe = Task8Probe(seconds=0.02)
    made = fake_oltp(monkeypatch, probe)
    spec = {"threads": 3, "think": 0.02, "mix": tb.DEFAULT_MIX}

    def execute(req):
        time.sleep(0.4)
        return t8.ended(req, "booked", "")

    outcome = ol.open_workers(MANIFEST, execute, RATE, deadline=30.0, b_oltp=spec, oltp_loop="closed")
    (runner,) = made
    assert type(runner) is b_oltp.Runner and runner.engine.made == 3  # a connection per thread
    assert outcome["hybrid_ol"]["oltp"] == "closed" and t8.RECORD_SEARCH_PRICE is False
    oltp = outcome["b_oltp"]
    events = oltp["events"]
    assert oltp["spec"] == spec and "open" not in oltp
    assert oltp["transactions"] == len(events) >= 10 and oltp["failed"] == 0
    # It ran from the release to the last request's end.
    assert oltp["seconds"] == pytest.approx(outcome["batch_seconds"], abs=0.2)
    closed = oltp["closed"]
    assert 20 <= closed["latency_ms"]["mean"] <= closed["latency_ms"]["p95"] < 400
    assert closed["lock_wait_ms"]["mean"] <= closed["lock_wait_ms"]["p95"] <= closed["lock_wait_ms"]["max"]
    # A thread runs one transaction at a time: its next starts only after the one before it ended.
    for stream in by_stream(events).values():
        assert [e["sequence"] for e in stream] == list(range(len(stream)))
        for before, after in zip(stream, stream[1:]):
            assert after["start"] >= before["end"]
    assert all(e["outcome"] == "committed" for e in events)

    # The same call open loop: the open runner, every arrival's event.
    outcome = ol.open_workers(MANIFEST, execute, RATE, deadline=30.0, b_oltp=spec, oltp_loop="open")
    assert type(made[1]) is ol.OpenRunner and outcome["hybrid_ol"]["oltp"] == "open"
    assert "closed" not in outcome["b_oltp"] and outcome["b_oltp"]["open"]["offered"] == len(outcome["b_oltp"]["events"])
    with pytest.raises(ValueError, match="OLTP loop"):
        ol.open_workers(MANIFEST, execute, RATE, b_oltp=spec, oltp_loop="none")


def test_the_oltp_transactions_alone(monkeypatch):
    probe = Task8Probe(rows=("2024-05-20", "2024-05-21"), seconds=0.005)
    made = fake_oltp(monkeypatch, probe)
    reset, checked = [], []
    monkeypatch.setattr(t8, "prepare_business_database", lambda manifest: reset.append(manifest["sha256"]))
    monkeypatch.setattr(tb, "check", lambda database, manifest, result: checked.append(result["transactions"]) or [])
    spec = {"threads": 2, "think": 0.01, "mix": tb.DEFAULT_MIX}
    ran = ol.oltp_alone(MANIFEST, spec, 0.5, "closed", reasoning_seconds=5.0)
    assert reset == [MANIFEST["sha256"]] and set(ran) == {"b_oltp", "events", "b_oltp_check"}
    assert type(made[0]) is b_oltp.Runner and made[0].stopped_at is not None
    summary = ran["b_oltp"]
    assert summary["seconds"] == pytest.approx(0.5, abs=0.2) and "events" not in summary
    assert summary["transactions"] == len(ran["events"]) == checked[0] >= 10
    assert summary["closed"]["latency_ms"]["mean"] >= 5 and ran["b_oltp_check"] == []
    # lambda d at the d given: the row's writes a second times 5.
    hottest = summary["hottest"]
    assert hottest["lambda_d"] == pytest.approx(hottest["lambda"] * 5.0, rel=1e-3)

    # Relaxed durability is set on the database after its reset, before the transactions connect.
    order = []
    monkeypatch.setattr(t8, "prepare_business_database", lambda manifest: order.append("reset"))
    monkeypatch.setattr(ol, "relax_durability", lambda: order.append("relaxed") or "off")
    monkeypatch.setattr(ol, "make_oltp", lambda *a: order.append("connected") or made[0])
    monkeypatch.setattr(made[0], "start", lambda: None)
    relaxed = ol.oltp_alone(MANIFEST, spec, 0.0, "closed", reasoning_seconds=5.0, durability="relaxed")
    assert order == ["reset", "relaxed", "connected"] and relaxed["durability"] == "off"
    with pytest.raises(ValueError):
        ol.oltp_alone(MANIFEST, spec, 0.0, "closed", durability="none")
    assert order == ["reset", "relaxed", "connected"]  # refused before the database is touched

    # The exposure: a request's row's writes a second times the time a request takes.
    manifest = {"requests": [{"date": "2024-05-20"}, {"date": "2024-05-20"}, {"date": "2024-05-21"}, {"date": "2024-05-22"}]}
    rows = {"2024-05-20": {"lambda": 0.1}, "2024-05-21": {"lambda": 0.02}}
    assert ol.exposure(rows, manifest, 20.0) == {"request_seconds": 20.0, "mean": 1.1, "max": 2.0}
    assert ol.exposure(rows, manifest, None) is None and ol.exposure(rows, {"requests": []}, 20.0) is None


# ============================================================
# The OLTP transactions sent by a process of their own
# ============================================================

# The child's module in these tests: the family's, on a probe in place of a database.
PROBE_CHILD = """
import os
import test_task8_hybrid_ol as tests
from premise_bench import b_oltp, task8_hybrid_ol as ol, task8_oltp_process

class Breaks(tests.Task8Probe):
    def execute(self, *args):
        raise ValueError("a bug in the workload")

def make(manifest, spec, loop):
    if os.environ.get("PROBE") == "refuses":
        raise RuntimeError("no such table")
    probe = (Breaks if os.environ.get("PROBE") == "breaks" else tests.Task8Probe)(seconds=0.002)
    print("made in", os.getpid())  # what the child prints is not an answer
    runner = ol.OpenRunner(b_oltp.Spec.from_dict(spec, probe.kinds), probe, tests._Engine(), seed=manifest["seed"])
    runner.prepare()
    return runner

ol.make_oltp = make
task8_oltp_process.main()
"""


@pytest.fixture
def probe_child(monkeypatch, tmp_path):
    (tmp_path / "oltp_probe_child.py").write_text(PROBE_CHILD)
    paths = [str(tmp_path), str(TAU_BENCH / "tests"), *sys.path]
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(p for p in paths if p))
    monkeypatch.setattr(oltp_process, "MODULE", "oltp_probe_child")


def test_a_process_of_their_own_sends_the_same_oltp_transactions(monkeypatch, probe_child):
    spec = {"threads": 3, "think": 0.03, "mix": tb.DEFAULT_MIX}

    def execute(req):
        time.sleep(0.6)
        return t8.ended(req, "booked", "")

    def plan(outcome):
        return [(e["start"], e["thread"], e["kind"], e["row"], e["params"]) for e in outcome["b_oltp"]["events"]]

    apart = ol.open_workers(MANIFEST, execute, RATE, deadline=30.0, b_oltp=spec, oltp_seconds=0.405, oltp_process=True)
    fake_oltp(monkeypatch, Task8Probe(seconds=0.002))
    here = ol.open_workers(MANIFEST, execute, RATE, deadline=30.0, b_oltp=spec, oltp_seconds=0.405)
    assert apart["hybrid_ol"]["oltp_process"] is True and "oltp_process" not in here["hybrid_ol"]
    assert {r["outcome"] for r in apart["records"]} == {"booked"} and len(apart["records"]) == 8
    # The same transactions at the same times after the release, and the same fields in the summary.
    assert len(plan(apart)) == 41 and plan(apart) == plan(here)
    assert set(apart["b_oltp"]) == set(here["b_oltp"]) and set(apart["b_oltp"]["open"]) == set(here["b_oltp"]["open"])
    opened = apart["b_oltp"]["open"]
    assert opened["offered"] == 41 and opened["unfinished"] == 0
    # Counted from the release of the requests' process: an end is after its arrival, and by a few ms.
    late = [e["end"] - e["start"] for e in apart["b_oltp"]["events"]]
    assert min(late) >= 0.002 and sorted(late)[len(late) // 2] < 0.05
    # Longer than the requests: the arrivals go on for the time given.
    early = ol.open_workers(MANIFEST, lambda req: t8.ended(req, "booked", ""), RATE, deadline=30.0, b_oltp=spec,
                            oltp_seconds=0.605, oltp_process=True)
    assert early["batch_seconds"] < 0.605 and early["b_oltp"]["open"]["offered"] == 61
    # Without OLTP transactions there is nothing to send, and no process.
    assert "oltp_process" not in ol.open_workers(MANIFEST, execute, RATE, oltp_process=True)["hybrid_ol"]
    with pytest.raises(ValueError, match="open loop"):
        ol.open_workers(MANIFEST, execute, RATE, b_oltp=spec, oltp_loop="closed", oltp_process=True)


def test_an_error_in_the_oltp_transactions_process_fails_the_run(monkeypatch, probe_child):
    spec = {"threads": 1, "think": 0.05, "mix": tb.DEFAULT_MIX}
    ended = lambda req: t8.ended(req, "booked", "")  # noqa: E731
    monkeypatch.setenv("PROBE", "refuses")  # it cannot be made: the run does not begin
    with pytest.raises(RuntimeError, match="prepare(.|\n)*no such table"):
        ol.open_workers(MANIFEST, ended, RATE, b_oltp=spec, oltp_process=True)
    monkeypatch.setenv("PROBE", "breaks")  # a bug, not a database error: as in one process, at the stop
    with pytest.raises(RuntimeError, match="stop(.|\n)*a bug in the workload"):
        ol.open_workers(MANIFEST, ended, RATE, b_oltp=spec, oltp_seconds=0.2, oltp_process=True)
    monkeypatch.setenv("PROBE", "")
    runner = oltp_process.ProcessRunner(MANIFEST, spec, "open")
    runner.stop()  # a run that never started
    assert runner.outcome()["transactions"] == 0 and runner._child.returncode == 0
    runner = oltp_process.ProcessRunner(MANIFEST, spec, "open")
    runner._child.kill()
    with pytest.raises(RuntimeError, match="process ended"):
        runner.stop()
    with pytest.raises(RuntimeError, match="no outcome"):
        runner.outcome()
    with pytest.raises(ValueError, match="open loop"):
        oltp_process.ProcessRunner(MANIFEST, spec, "closed")


def test_the_oltp_transactions_process_is_installed_from_the_environment():
    assert ol.oltp_process_from_env({}) is False and ol.oltp_process_from_env({ol.OLTP_PROCESS_ENV: "1"}) is True
    with pytest.raises(ValueError, match=ol.OLTP_PROCESS_ENV):
        ol.oltp_process_from_env({ol.OLTP_PROCESS_ENV: "yes"})
    ol.install(environ={ol.RATE_ENV: "80", ol.OLTP_PROCESS_ENV: "1"})
    try:
        assert ol._installed["oltp_process"] is True
    finally:
        ol.uninstall()
    assert ol._installed["oltp_process"] is False


# ============================================================
# The OLTP transactions as natively compiled procedures
# ============================================================

def test_procedures_are_for_sql_servers_memory_optimized_tables(monkeypatch):
    seats_and_times = {"seat_hold": 50, "price_change": 0, "ops_retime": 50}
    monkeypatch.setattr(t8, "MSSQL", False)
    monkeypatch.setattr(t8, "MSSQL_MEMORY", False)
    with pytest.raises(ValueError, match="memory-optimized"):
        ol.check_procedures(seats_and_times)
    monkeypatch.setattr(t8, "MSSQL", True)
    with pytest.raises(ValueError, match="memory-optimized"):
        ol.check_procedures(seats_and_times)
    monkeypatch.setattr(t8, "MSSQL_MEMORY", True)
    ol.check_procedures(seats_and_times)
    with pytest.raises(ValueError, match="no procedure for price_change"):
        ol.check_procedures(tb.DEFAULT_MIX)
    assert [ol.procedures_from_env(env) for env in ({}, {ol.PROCEDURES_ENV: ""}, {ol.PROCEDURES_ENV: "0"})] == [False] * 3
    assert ol.procedures_from_env({ol.PROCEDURES_ENV: "1"}) is True
    with pytest.raises(ValueError, match=ol.PROCEDURES_ENV):
        ol.procedures_from_env({ol.PROCEDURES_ENV: "yes"})
    with pytest.raises(ValueError, match="open loop"):
        ol.make_oltp(MANIFEST, {"threads": 1, "think": 1.0, "mix": seats_and_times}, "closed", procedures=True)


class DriverError(Exception):
    pass


class ProcedureCursor:
    """A driver's cursor that answers each call with the next value (None: a call that returns no row)."""

    def __init__(self, answers: list):
        self.answers = list(answers)
        self.calls: list[tuple] = []
        self.description = None
        self.row = None

    def execute(self, sql, args):
        self.calls.append((sql, args))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        returns = sql != ol.CALLS["retime"]  # hold and release return the seats left (OUTPUT), retime nothing
        self.description = [("available_economy",)] if returns else None
        self.row = (answer,) if returns and answer is not None else None

    def fetchone(self):
        return self.row


def procedure_connection(cursor: ProcedureCursor):
    made = []

    def new_cursor():
        made.append(cursor)
        return cursor

    conn = types.SimpleNamespace(
        info={},
        connection=types.SimpleNamespace(dbapi_connection=types.SimpleNamespace(cursor=new_cursor)),
        dialect=types.SimpleNamespace(loaded_dbapi=types.SimpleNamespace(Error=DriverError)),
    )
    return conn, made


def test_the_procedures_do_what_task8_b_oltps_transactions_do():
    import sqlalchemy as sa

    workload = ol.ProcedureWorkload(MANIFEST)
    workload.schedule = ("19:00:00", "21:30:00")
    date = workload.rows()[0]
    cursor = ProcedureCursor([8, None, 10, None, DriverError("[42000] ... (41302)")])
    conn, made = procedure_connection(cursor)

    hold = workload.execute(conn, "seat_hold", date, {"direction": "release"})  # a row holding none can only hold
    assert (hold.outcome, hold.fields, hold.effect) == ("committed", {"direction": "hold", "seats_after": 8}, tb.HOLD_STEP)
    workload.committed("seat_hold", date, hold)
    skipped = workload.execute(conn, "seat_hold", date, {"direction": "hold"})  # too few seats left
    assert (skipped.outcome, skipped.fields) == ("skipped", {"direction": "hold"})
    release = workload.execute(conn, "seat_hold", date, {"direction": "release"})
    assert (release.fields, release.effect) == ({"direction": "release", "seats_after": 10}, -tb.HOLD_STEP)
    retime = workload.execute(conn, "ops_retime", date, {"delay_minutes": 30})
    times = (f"{date}T19:30:00", f"{date}T22:00:00")
    assert (retime.outcome, retime.fields, retime.effect) == ("committed", dict(zip(("departure", "arrival"), times)), times)
    assert cursor.calls == [
        (ol.CALLS["hold"], (t8.TARGET_FLIGHT, date, tb.HOLD_STEP)),
        (ol.CALLS["hold"], (t8.TARGET_FLIGHT, date, tb.HOLD_STEP)),
        (ol.CALLS["release"], (t8.TARGET_FLIGHT, date, tb.HOLD_STEP)),
        (ol.CALLS["retime"], (t8.TARGET_FLIGHT, date, *times)),
    ]
    assert len(made) == 1  # one cursor, kept for every call
    # The driver's error as SQLAlchemy raises it, so b_oltp reads its code.
    with pytest.raises(sa.exc.DBAPIError) as raised:
        workload.execute(conn, "ops_retime", date, {"delay_minutes": 0})
    assert isinstance(raised.value.orig, DriverError)
    with pytest.raises(ValueError, match="no procedure"):
        workload.execute(conn, "price_change", date, {"direction": "up"})


def test_a_procedures_call_is_a_transaction_retried_as_b_oltp_retries_it():
    import sqlalchemy as sa

    def failing(*codes):
        left = list(codes)

        def work(conn):
            if left:
                raise sa.exc.DBAPIError("CALL", (), DriverError(left.pop(0)))
            return b_oltp.Outcome("committed")
        return work

    code_of = lambda error: error.orig.args[0]  # noqa: E731
    slept: list[float] = []
    outcome, retries, codes = ol.procedure_transaction(None, failing("40001", "40P01"), sleep=slept.append, code_of=code_of)
    assert (outcome.outcome, retries, codes) == ("committed", 2, ["40001", "40P01"])
    assert slept == [b_oltp.BACKOFF_SECONDS, 2 * b_oltp.BACKOFF_SECONDS]
    assert ol.procedure_transaction(None, failing("23000"), sleep=slept.append, code_of=code_of) == (None, 0, ["23000"])
    too_many = failing(*["40001"] * (b_oltp.MAX_RETRIES + 1))
    assert ol.procedure_transaction(None, too_many, sleep=slept.append, code_of=code_of) == (
        None, b_oltp.MAX_RETRIES, ["40001"] * (b_oltp.MAX_RETRIES + 1)
    )


# ============================================================
# Whether a run kept up
# ============================================================

def arrived(count: int, rate: float, seconds, outcome=lambda number: "booked") -> list[dict]:
    """Records of `count` requests at `rate`, the k-th taking seconds(k)."""

    return [
        {"arrival": number / rate, "end": number / rate + seconds(number), "outcome": outcome(number)}
        for number in range(count)
    ]


def test_the_backlog_and_its_growth():
    records = arrived(4, 1.0, lambda number: 2.5)  # arrive at 0, 1, 2, 3; end at 2.5, 3.5, 4.5, 5.5
    assert [ol.backlog(records, at) for at in (0, 1, 2, 2.5, 3, 4, 6)] == [1, 2, 3, 2, 3, 2, 0]
    assert ol.backlog_samples(records, 1.0, 3.0, 1.0) == [(1.0, 2), (2.0, 3), (3.0, 3)]
    assert ol.slope([(0, 1.0), (5, 2.0), (10, 3.0)]) == pytest.approx(0.2)
    assert ol.slope([(0, 4.0), (5, 4.0), (10, 4.0)]) == 0.0
    assert ol.slope([(0, 1.0), (5, 2.0)]) is None and ol.slope([(1, 1.0), (1, 2.0), (1, 3.0)]) is None


def test_a_run_that_keeps_up_passes():
    # 160 requests, 0.4 a second, 20 s each: 8 in flight all the time.
    steady = ol.feasibility(arrived(160, 0.4, lambda number: 20.0), 0.4, 40.0)
    assert steady == {
        "warmup": 40.0, "start": 0.0, "window": [40.0, 397.5], "arrived": 144, "completed": 144, "completion": 1.0,
        "backlog": {"samples": 72, "first": 8, "last": 8, "max": 8, "mean": 8.0, "slope": 0.0},
        "limits": {"completion": 0.99, "backlog_growth": 0.05, "backlog_slope": 0.02},
        "pass": True, "why": [],
    }
    # One of the 144 judged requests timed out: 99.3% completed still passes; two do not.
    one = ol.feasibility(
        arrived(160, 0.4, lambda number: 20.0, lambda number: "timed_out" if number == 100 else "booked"), 0.4, 40.0
    )
    assert (one["completed"], one["completion"], one["pass"]) == (143, 0.9931, True)
    two = ol.feasibility(
        arrived(160, 0.4, lambda number: 20.0, lambda number: "failed" if number in (100, 101) else "rejected"),
        0.4, 40.0,
    )
    assert (two["completion"], two["pass"], two["why"]) == (0.9861, False, ["completed 98.6% of 144, under 99%"])
    # What ends badly during the warm-up is not judged.
    early = ol.feasibility(
        arrived(160, 0.4, lambda number: 20.0, lambda number: "timed_out" if number < 16 else "booked"), 0.4, 40.0
    )
    assert early["pass"] is True and early["arrived"] == 144


def test_a_run_whose_backlog_grows_fails():
    # Every request takes 0.5 s longer than the one before it: all complete, but the backlog keeps growing.
    falling_behind = ol.feasibility(arrived(160, 0.4, lambda number: 20.0 + 0.5 * number), 0.4, 40.0)
    assert falling_behind["completion"] == 1.0 and falling_behind["pass"] is False
    backlog = falling_behind["backlog"]
    assert backlog["last"] > backlog["first"] and backlog["slope"] > 0.02
    assert falling_behind["why"] == [f"backlog grew {backlog['slope']:.4f} requests/s, over 0.0200"]
    # A backlog that grows by two requests over the 144 judged ones is within the limit: 1.4% of the rate.
    slower = ol.feasibility(arrived(160, 0.4, lambda number: 20.0 + (5.0 if number >= 80 else 0.0)), 0.4, 40.0)
    assert slower["backlog"]["first"] == 8 and slower["backlog"]["last"] == 10
    assert 0.004 < slower["backlog"]["slope"] < 0.02 and slower["pass"] is True
    assert ol.feasibility(arrived(160, 0.4, lambda number: 20.0 + (5.0 if number >= 80 else 0.0)), 0.4, 40.0,
                          growth=0.01)["pass"] is False
    # Other limits: a backlog that may grow by 20% of the rate, 90% completion.
    assert ol.feasibility(arrived(160, 0.4, lambda number: 20.0 + 0.5 * number), 0.4, 40.0, growth=0.2)["pass"] is True
    lossy = arrived(160, 0.4, lambda number: 20.0, lambda number: "timed_out" if number % 20 == 0 else "booked")
    assert ol.feasibility(lossy, 0.4, 40.0)["pass"] is False
    assert ol.feasibility(lossy, 0.4, 40.0, completion=0.9)["pass"] is True
    # A backlog that shrinks passes.
    assert ol.feasibility(arrived(160, 0.4, lambda number: 60.0 - 0.3 * number), 0.4, 40.0)["pass"] is True


def test_a_run_too_short_to_judge_is_not_judged():
    short = ol.feasibility(arrived(8, 5.0, lambda number: 1.0), 5.0, 40.0)  # all arrive during the warm-up
    assert (short["arrived"], short["completion"], short["pass"]) == (0, None, None)
    assert short["backlog"] == {"samples": 0, "first": None, "last": None, "max": None, "mean": None, "slope": None}
    few = ol.feasibility(arrived(8, 5.0, lambda number: 1.0), 5.0, 0.0)  # 1.4 s of arrivals: one sample
    assert (few["arrived"], few["completion"], few["backlog"]["slope"], few["pass"]) == (8, 1.0, None, None)


def test_the_launcher_takes_the_method_out_of_the_arguments():
    assert ol_method.split_method(["--method", "dory-facts", "--manifest", "m.json", "--variant", "dory-facts"]) == (
        "dory-facts", ["--manifest", "m.json", "--variant", "dory-facts"]
    )
    assert ol_method.split_method(["--out", "o.json", "--method=plain"]) == ("plain", ["--out", "o.json"])
    for bad in (["--manifest", "m.json"], ["--method", "saga"], ["--method"]):
        with pytest.raises(SystemExit, match="--method: one of plain, long-ssi, dory, dory-facts"):
            ol_method.split_method(bad)
    # The modules are the ones task8_compare runs the methods with.
    assert {m: ol_method.MODULES[m] for m in compare.METHODS} == {m: compare.METHODS[m][0] for m in compare.METHODS}
    assert {m: v[1][2:] for m, v in ol_compare.METHODS.items()} == {m: compare.METHODS[m][1] for m in compare.METHODS}


# ============================================================
# The runner's stages, options and keys
# ============================================================

def chosen(*options: str) -> dict:
    return ol_compare.matrix(ol_compare.resolved(ol_compare.make_parser().parse_args(["run", *options])))


def chosen_alone(*options: str) -> dict:
    args = ol_compare.make_parser().parse_args(["oltp", *options, "--output", "unused"])
    return ol_compare.matrix(ol_compare.resolved(args), alone=True)


LIMITS = {"warmup": 40.0, "completion": 0.99, "backlog_growth": 0.05}


def test_stages_and_options():
    skew = chosen("--stage", "hybrid-ol-skew")
    assert skew == {
        "stage": None,
        "methods": ["plain", "long-ssi", "dory", "dory-facts"],
        "workers": [16],
        "policies": ["hotspot:0", "hotspot:0.25", "hotspot:0.5", "hotspot:0.75", "hotspot:0.9", "hotspot:1"],
        "reasoning_seconds": [5.0],
        "seeds": [0],
        "requests_per_worker": 3,
        "arrival_rates": [0.8],
        "arrival_start": 0.0,
        "oltp": {"loop": "open", "streams": [16], "think": 15.0, "mix": tb.DEFAULT_MIX},
        "feasibility": LIMITS,
    }
    # The stage's settings are the closed-loop hybrid's, but for the arrivals.
    closed = compare.STAGES["b_oltp-skew"]
    assert (skew["workers"], skew["reasoning_seconds"], skew["seeds"], skew["requests_per_worker"]) == (
        closed["workers"], closed["reasoning_seconds"], closed["seeds"], closed["requests_per_worker"]
    )
    assert skew["policies"][:5] == closed["policies"][:5]
    resolved = ol_compare.resolved(ol_compare.make_parser().parse_args(["run", "--stage", "hybrid-ol-skew"]))
    assert resolved.deadline == closed["deadline"] == 300.0

    smoke = chosen("--stage", "hybrid-ol-smoke")
    assert (smoke["workers"], smoke["policies"], smoke["arrival_rates"], smoke["oltp"]["streams"]) == (
        [8], ["private"], [0.4], [8]
    )

    # The command line's over the stage's: the rate is a setting like any other.
    swept = chosen("--stage", "hybrid-ol-skew", "--arrival-rate", "0.4,0.8,1.6", "--policies", "hotspot:1",
                   "--oltp-streams", "32", "--oltp-think", "7.5", "--methods", "plain,dory-facts")
    assert swept["arrival_rates"] == [0.4, 0.8, 1.6] and swept["policies"] == ["hotspot:1"]
    assert swept["oltp"] == {"loop": "open", "streams": [32], "think": 7.5, "mix": tb.DEFAULT_MIX}
    assert swept["methods"] == ["plain", "dory-facts"]

    # Without a stage: the streams default to the workers, the think time to 15 s.
    free = chosen("--workers", "4,8", "--policies", "private", "--arrival-rate", "2")
    assert free["oltp"] == {"loop": "open", "streams": None, "think": 15.0, "mix": tb.DEFAULT_MIX}
    assert [ol_compare.streams_of(free["oltp"], w) for w in free["workers"]] == [[4], [8]]
    assert ol_compare.oltp_spec(free["oltp"], 8) == {"threads": 8, "think": 15.0, "mix": tb.DEFAULT_MIX}
    assert ol_compare.oltp_spec(free["oltp"], 0) is None  # 0 streams: a run without OLTP
    assert free["requests_per_worker"] == 3
    real = ol_compare.resolved(ol_compare.make_parser().parse_args(
        ["run", "--workers", "16", "--policies", "private", "--arrival-rate", "2.3"]
    ))
    assert real.deadline == t8.DEADLINE_SECONDS

    for options, words in [
        (["--workers", "4", "--policies", "private"], "give --stage or --arrival-rate"),
        (["--stage", "hybrid-ol-smoke", "--arrival-rate", "0"], "--arrival-rate: arrival rate '0'"),
        (["--stage", "hybrid-ol-smoke", "--arrival-rate", "fast"], "--arrival-rate: arrival rate 'fast'"),
        (["--workers", "17", "--requests-per-worker", "10", "--policies", "private", "--arrival-rate", "1"],
         "the fixtures hold 160"),
        (["--stage", "hybrid-ol-smoke", "--oltp-streams", "4,-1"], "--oltp-streams"),
        (["--stage", "hybrid-ol-smoke", "--oltp-streams", "4,4"], "a count twice"),
        (["--stage", "hybrid-ol-smoke", "--oltp-streams", "many"], "comma-separated whole numbers"),
        (["--stage", "hybrid-ol-smoke", "--oltp-think", "0"], "--oltp-think 0"),
        (["--stage", "hybrid-ol-smoke", "--warmup", "-1"], "--warmup -1"),
        (["--stage", "hybrid-ol-smoke", "--pass-completion", "0"], "--pass-completion 0"),
        (["--stage", "hybrid-ol-smoke", "--pass-backlog-growth", "-0.1"], "--pass-backlog-growth -0.1"),
        (["--stage", "hybrid-ol-smoke", "--methods", "saga"], "unknown method saga"),
    ]:
        with pytest.raises(SystemExit, match=words):
            chosen(*options)
    # A run has up to the fixtures' 160 requests, more than the 48 that are in flight at once.
    assert chosen("--workers", "17", "--policies", "private", "--arrival-rate", "1")["workers"] == [17]
    assert chosen("--workers", "16", "--requests-per-worker", "10", "--policies", "private",
                  "--arrival-rate", "1")["requests_per_worker"] == 10


def test_the_capacity_stages_and_grids():
    # The methods are the ones without Dory; the command line still chooses (SQL Server runs only the long one).
    assert chosen("--stage", "hybrid-ol-grid", "--methods", "long-ssi")["methods"] == ["long-ssi"]
    grid = chosen("--stage", "hybrid-ol-grid")
    assert grid == {
        "stage": None,
        "methods": ["plain", "long-ssi"],
        "workers": [16],
        "policies": ["hotspot:0"],
        "reasoning_seconds": [5.0],
        "seeds": [0],
        "requests_per_worker": 10,
        "arrival_rates": [0.1, 0.2, 0.3, 0.4, 0.5],
        "arrival_start": 0.0,
        "oltp": {"loop": "closed", "streams": [4, 8, 12, 16, 24, 36, 48], "think": 5.0, "mix": tb.DEFAULT_MIX},
        "feasibility": LIMITS,
    }
    resolved = ol_compare.resolved(ol_compare.make_parser().parse_args(["run", "--stage", "hybrid-ol-grid"]))
    assert resolved.deadline == 300.0 and not resolved.alone
    # 160 requests at the largest rate arrive over 318 s; the warm-up leaves 278 s to judge.
    manifest = t8.make_manifest(16, "hotspot:0", 0, 10)
    assert max(ol.arrivals(manifest, 0.5).values()) == 318.0

    pilot = chosen("--stage", "hybrid-ol-pilot")
    assert (pilot["arrival_rates"], pilot["oltp"]["streams"]) == ([0.1, 0.2, 0.4], [4, 12, 36])
    # The pilot's points are among the grid's, so the grid keeps the pilot's runs with --resume.
    assert set(pilot["arrival_rates"]) < set(grid["arrival_rates"])
    assert set(pilot["oltp"]["streams"]) < set(grid["oltp"]["streams"])
    agents = chosen("--stage", "hybrid-ol-cal-agents")
    assert (agents["arrival_rates"], agents["oltp"]["streams"]) == ([0.1, 0.2, 0.3, 0.4, 0.5], [0])
    assert {k: v for k, v in pilot.items() if k not in ("arrival_rates", "oltp")} == {
        k: v for k, v in grid.items() if k not in ("arrival_rates", "oltp")
    }

    # Any other grid from the command line: more rates, more thread counts, the run without OLTP among them.
    more = chosen("--stage", "hybrid-ol-grid", "--arrival-rate", "0.35,0.45", "--oltp-streams", "0,20,28",
                  "--warmup", "60", "--pass-backlog-growth", "0.01", "--methods", "dory-facts")
    assert (more["arrival_rates"], more["oltp"]["streams"], more["methods"]) == ([0.35, 0.45], [0, 20, 28], ["dory-facts"])
    assert more["feasibility"] == {"warmup": 60.0, "completion": 0.99, "backlog_growth": 0.01}
    opened = chosen("--stage", "hybrid-ol-grid", "--oltp-loop", "open")
    assert opened["oltp"]["loop"] == "open"

    # The OLTP transactions alone: the oltp command, which needs no rate and runs no count of 0.
    alone = chosen_alone("--stage", "hybrid-ol-cal-oltp")
    assert alone["arrival_rates"] == [] and alone["workers"] == [16] and alone["requests_per_worker"] == 10
    assert alone["oltp"] == {
        "loop": "closed", "streams": [1, 2, 4, 8, 12, 16, 24, 36, 48], "think": 5.0, "mix": tb.DEFAULT_MIX,
    }
    assert chosen_alone("--stage", "hybrid-ol-grid")["oltp"]["streams"] == grid["oltp"]["streams"]
    assert chosen_alone("--stage", "hybrid-ol-grid", "--oltp-streams", "0,6")["oltp"]["streams"] == [6]
    with pytest.raises(SystemExit, match="--oltp-streams"):
        chosen_alone("--stage", "hybrid-ol-cal-agents")
    args = ol_compare.make_parser().parse_args(["run", "--stage", "hybrid-ol-cal-oltp"])
    with pytest.raises(SystemExit, match="stage hybrid-ol-cal-oltp runs the OLTP transactions alone: use the oltp command"):
        ol_compare.run(args)


def test_keys_carry_the_rate_the_streams_and_the_think_time():
    assert ol_compare.config_key(16, "hotspot:0.9", 5.0, 0.8, 16, 15.0, "scripted") == "w16-h0.9-d5-a0.8-t16-k15"
    assert ol_compare.config_key(16, "hotspot:1", 0.0, 2.3, 16, 15.0, "real") == "w16-h1-d0-a2.3-t16-k15-real"
    assert ol_compare.config_key(8, "private", 5.0, 0.4, 8, 7.5, "fake") == "w8-priv-d5-a0.4-t8-k7.5-fake"
    # c: the OLTP transactions closed loop; -t0: none.
    assert ol_compare.config_key(16, "hotspot:0", 5.0, 0.4, 12, 5.0, "scripted", "closed") == "w16-h0-d5-a0.4-c12-k5"
    assert ol_compare.config_key(16, "hotspot:0", 5.0, 0.125, 0, None, "scripted", "closed") == "w16-h0-d5-a0.125-t0"
    assert ol_compare.config_key(16, "hotspot:0", 5.0, 0.4, 0, None, "real") == "w16-h0-d5-a0.4-t0-real"
    assert ol_compare.alone_key(16, "hotspot:0", 5.0, 12, 5.0, "closed") == "w16-h0-d5-oltp-c12-k5"
    assert ol_compare.alone_key(16, "hotspot:0", 5.0, 12, 5.0, "open") == "w16-h0-d5-oltp-t12-k5"
    # The closed loop's keys are task8_compare's own, and not touched.
    assert compare.config_key(16, "hotspot:0.9", 5.0, b_oltp_ratio=1.0, b_oltp_think=15.0) == "w16-h0.9-d5-r1-k15"
    assert ol_compare.METHODS is not compare.METHODS
    with ol_compare.launcher_methods():
        assert compare.METHODS is ol_compare.METHODS
    assert compare.METHODS is not ol_compare.METHODS
    assert all(module == "premise_bench.task8_hybrid_ol_method" for module, _ in ol_compare.METHODS.values())


# ============================================================
# The runner's lines and summary, from made-up results
# ============================================================

BIG = t8.make_manifest(16, "hotspot:0", seed=0, requests_per_worker=10)  # the capacity stages' 160 requests
BIG_SPEC = {"threads": 12, "think": 5.0, "mix": tb.DEFAULT_MIX}


def made_oltp(spec: dict, tpm: float, loop: str, writes: float = 0.05, phases: dict | None = None) -> dict:
    """
    A run's b_oltp summary: tpm done a minute, every requested row written `writes` times a second; phases:
    what it did before the requests entered and beside them.
    """

    dates = sorted({r["date"] for r in BIG["requests"]})
    summary = {
        "spec": spec, "seed": 0, "seconds": 400.0, "transactions": round(tpm * 400 / 60), "outcomes": {},
        "committed": round(tpm * 400 / 60), "skipped": 0, "failed": 0, "skipped_share": 0.0, "tpm": tpm,
        "tpm_by_kind": {}, "mix_measured": {}, "latency_ms": {"p50": 3.0, "p90": 5.0, "p99": 9.0, "max": 12.0},
        "lock_wait_ms": {"mean": 0.1, "p90": 0.2, "max": 1.0}, "retries": 0, "retried_transactions": 0,
        "sqlstates": {},
        "hottest": {"date": dates[0], "group": 0, "lambda": writes, "lambda_d": 5 * writes, "lambda_d_changing": 3 * writes},
        "rows": {date: {"lambda": writes, "writes": 20, "held": 0} for date in dates},
    }
    if loop == "closed":
        summary["closed"] = {"latency_ms": {"mean": 4.0, "p95": 8.0}, "lock_wait_ms": {"mean": 0.1, "p95": 0.2, "max": 1.0}}
    else:
        summary["open"] = {
            "offered": 400, "offered_tpm": 60.0, "unfinished": 0, "latency_ms": {"mean": 4.0, "p95": 8.0},
            "queue_ms": {"mean": 0.1, "p95": 0.2, "max": 1.0}, "queue_max": 1, "lag_ms": {"mean": 0.1, "max": 0.5},
        }
    if phases is not None:
        summary["phases"] = phases
    return summary


def made_result(
    rate: float, seconds=lambda number: 20.0, outcome=lambda number: "booked", oltp=None, loop=None, start: float = 0.0,
    ramp: dict | None = None, oltp_seconds: float | None = None,
) -> dict:
    """
    What a method's process writes for a run of BIG: the k-th request to arrive takes seconds(k), the first
    arrives `start` seconds after the release; with a ramp (rates, seconds) the requests arrive on it.
    """

    times = ol.arrivals(BIG, rate, start, (ramp["rates"], ramp["seconds"]) if ramp else None)
    number = {r["request_id"]: k for k, r in enumerate(ol.arrival_order(BIG))}
    records = []
    for req in BIG["requests"]:
        k, arrival = number[req["request_id"]], times[req["request_id"]]
        records.append({
            **t8.ended(req, outcome(k), ""),
            "worker_id": req["worker_id"], "task_number": req["task_number"], "target_group": req["target_group"],
            "arrival": arrival, "start": arrival, "end": arrival + seconds(k), "latency": seconds(k),
            "reasoning": {"search": 1}, "tool_attempts": {"search": 1}, "tool_seconds": {},
            "pool_waits": {"count": 0, "seconds": 0.0}, "trace": [],
        })
    result = {
        "records": records, "batch_seconds": max(r["end"] for r in records), "pools": {},
        "manifest_sha256": BIG["sha256"], "business_check": [], "consistency_check": [],
        "system_database": {"missing": [], "unexpected": [], "found": len(records), "expected": len(records)},
        "workflows": {r["request_id"]: "SUCCESS" for r in records},
        "hybrid_ol": {
            "rate": rate, "requests": len(records), "first_arrival": start,
            "last_arrival": round(max(times.values()), 6), "max_in_flight": 8, "in_flight_limit": 48, "waited": 0, "start_lag_seconds": {"mean": 0.0, "max": 0.0},
            "oltp": loop if oltp else None,
            **({"ramp": ramp} if ramp else {}),
            **({} if oltp_seconds is None else {"oltp_seconds": oltp_seconds}),
        },
    }
    if oltp:
        result.update({"b_oltp": oltp, "b_oltp_check": []})
    return result


def made_line(
    method: str, rate: float, streams: int, result: dict, loop: str = "closed", limits=None, start: float = 0.0,
    ramp: dict | None = None, durability: str = "full", oltp_seconds: float | None = None,
) -> dict:
    spec = {**BIG_SPEC, "threads": streams} if streams else None
    key = ol_compare.config_key(
        16, "hotspot:0", 5.0, rate, streams, 5.0 if streams else None, "scripted", loop, start, ramp
    )
    ran = {"exit_code": 0, "process_seconds": 1.0, "result": result}
    return ol_compare.run_line(
        method, f"{key}-s0-{method}", 16, "hotspot:0", 5.0, 0, BIG, ran, None, key, rate, spec, loop, limits or LIMITS,
        start, ramp, durability, oltp_seconds,
    )


def test_a_run_line_says_whether_the_run_kept_up():
    oltp = made_oltp(BIG_SPEC, 138.0, "closed")
    line = made_line("dory", 0.4, 12, made_result(0.4, oltp=oltp, loop="closed"))
    assert line["valid"] and line["problems"] == [] and line["config"] == "w16-h0-d5-a0.4-c12-k5"
    assert line["hybrid_ol"] == {
        "rate": 0.4, "first_arrival": 0.0, "streams": 12, "think": 5.0, "oltp_loop": "closed", "warmup": 40.0,
        "requests": 160, "last_arrival": 397.5, "max_in_flight": 8, "in_flight_limit": 48, "waited": 0,
        "start_lag_seconds": {"mean": 0.0, "max": 0.0},
    }
    assert line["b_oltp"] == {"ratio": 0.75, **BIG_SPEC} and line["b_oltp_summary"]["tpm"] == 138.0
    assert line["oltp_closed"] == oltp["closed"] and "oltp_open" not in line
    assert line["feasibility"]["pass"] is True and line["feasibility"]["completion"] == 1.0
    # Every row is written 0.05 times a second, a request takes 4 x 5 s: its row changes once while it runs.
    assert line["exposure"] == {"request_seconds": 20.0, "mean": 1.0, "max": 1.0}
    assert list(line)[-2:] == ["valid", "problems"]
    assert ol_compare.done_key(line) == ("dory", 16, "hotspot:0", 5.0, 0, 0.4, 12, 5.0, "closed", 0.0)
    report = ol_compare.run_report(line)
    assert "in flight at most 8, completed 100.0%, backlog +0.0000/s: pass; OLTP latency mean 4.0 ms" in report

    # A run that did not keep up is a result, not a broken run: valid, and FAIL.
    behind = made_line("long-ssi", 0.4, 12, made_result(
        0.4, outcome=lambda k: "timed_out" if k % 2 else "booked", oltp=oltp, loop="closed"
    ))
    assert behind["valid"] and behind["feasibility"]["pass"] is False and behind["feasibility"]["completion"] == 0.5
    assert "completed 50.0%, backlog +0.0000/s: FAIL" in ol_compare.run_report(behind)

    # The loop that ran must be the one asked for.
    both = made_line("dory", 0.4, 12, made_result(0.4, oltp={**oltp, "open": {}}, loop="closed"))
    assert both["problems"] == ["the run's OLTP transactions did not run closed loop"]
    asked_open = made_line("dory", 0.4, 12, made_result(0.4, oltp=oltp, loop="closed"), loop="open")
    assert asked_open["problems"] == ["the run's OLTP transactions did not arrive open loop"]
    assert asked_open["config"] == "w16-h0-d5-a0.4-t12-k5" and asked_open["oltp_open"] is None
    opened = made_line("dory", 0.4, 12, made_result(0.4, oltp=made_oltp(BIG_SPEC, 138.0, "open"), loop="open"), loop="open")
    assert opened["valid"] and opened["oltp_open"]["offered"] == 400 and "oltp_closed" not in opened
    assert "OLTP offered 60 tpm, unfinished 0, latency mean 4.0 ms" in ol_compare.run_report(opened)
    # A line written before the loop was recorded ran open loop.
    old = {**opened, "hybrid_ol": {k: v for k, v in opened["hybrid_ol"].items() if k != "oltp_loop"}}
    assert ol_compare.done_key(old) == ol_compare.done_key(opened) == ("dory", 16, "hotspot:0", 5.0, 0, 0.4, 12, 5.0, "open", 0.0)


def test_a_run_without_oltp():
    alone = made_line("dory", 0.2, 0, made_result(0.2))
    assert alone["valid"] and alone["config"] == "w16-h0-d5-a0.2-t0"
    assert (alone["hybrid_ol"]["streams"], alone["hybrid_ol"]["think"], alone["hybrid_ol"]["oltp_loop"]) == (0, None, None)
    assert not {"b_oltp", "b_oltp_summary", "oltp_closed", "oltp_open", "exposure"} & set(alone)
    assert alone["feasibility"]["pass"] is True
    assert ol_compare.done_key(alone) == ("dory", 16, "hotspot:0", 5.0, 0, 0.2, 0, None, None, 0.0)
    # Timed-out requests do not make it invalid either; failed ones do, and so does OLTP that was not asked for.
    behind = made_line("long-ssi", 0.2, 0, made_result(0.2, outcome=lambda k: "timed_out" if k > 100 else "booked"))
    assert behind["valid"] and behind["problems"] == [] and behind["feasibility"]["pass"] is False
    assert behind["outcomes"] == {"booked": 101, "timed_out": 59}
    broken = made_line("long-ssi", 0.2, 0, made_result(0.2, outcome=lambda k: "failed" if k == 3 else "booked"))
    assert broken["problems"] == ["1 failed"]
    unasked = made_line("dory", 0.2, 0, made_result(0.2, oltp=made_oltp(BIG_SPEC, 138.0, "closed"), loop="closed"))
    assert unasked["problems"] == ["the run had b_oltp, which was not asked for"]
    # No output: the line of a run that broke.
    failed = ol_compare.run_line("dory", "run", 16, "hotspot:0", 5.0, 0, BIG,
                                 {"exit_code": 1, "process_seconds": 1.0, "result": None}, None, "key", 0.2, None)
    assert failed["problems"] == ["no output"] and "feasibility" not in failed
    assert failed["hybrid_ol"] == {
        "rate": 0.2, "first_arrival": 0.0, "streams": 0, "think": None, "oltp_loop": None, "warmup": 40.0,
    }


def grid_lines() -> tuple[list[dict], list[dict], list[dict]]:
    """
    A grid of 2 rates x (no OLTP, 4 and 12 threads) for two methods. dory-facts keeps up everywhere.
    long-ssi keeps up without OLTP, and with 4 threads at 0.2 /s only: at 0.4 /s its backlog grows, and with
    12 threads half its requests time out. Alone, 4 threads do 48 a minute and 12 do 144.
    """

    tpm = {("dory-facts", 4): 46.0, ("dory-facts", 12): 138.0, ("long-ssi", 4): 44.0, ("long-ssi", 12): 120.0}
    lines, requests = [], []
    for method in ("long-ssi", "dory-facts"):
        for rate in (0.2, 0.4):
            for streams in (0, 4, 12):
                behaviour: dict = {}
                if method == "long-ssi" and streams == 12:
                    behaviour = {"outcome": lambda k: "timed_out" if k % 2 else "booked"}
                elif method == "long-ssi" and streams == 4 and rate == 0.4:
                    behaviour = {"seconds": lambda k: 20.0 + 0.5 * k}
                oltp = made_oltp({**BIG_SPEC, "threads": streams}, tpm[(method, streams)], "closed") if streams else None
                result = made_result(rate, oltp=oltp, loop="closed", **behaviour)
                line = made_line(method, rate, streams, result)
                assert line["valid"], line["problems"]
                lines.append(line)
                requests += ol_compare.request_lines(line, result)
    alone = []
    for streams, done in ((4, 48.0), (12, 144.0)):
        spec = {**BIG_SPEC, "threads": streams}
        ran = {"b_oltp": made_oltp(spec, done, "closed", writes=streams / 240), "b_oltp_check": []}
        key = ol_compare.alone_key(16, "hotspot:0", 5.0, streams, 5.0, "closed")
        alone.append(ol_compare.alone_line(f"{key}-s0", key, 16, "hotspot:0", 5.0, 0, BIG, spec, "closed", 60.0, ran))
    return lines, requests, alone


def test_the_oltp_alone_lines():
    _, _, alone = grid_lines()
    four, twelve = alone
    assert four["valid"] and four["config"] == "w16-h0-d5-oltp-c4-k5" and four["manifest_sha256"] == BIG["sha256"]
    assert (four["streams"], four["think"], four["oltp_loop"], four["seconds_asked"]) == (4, 5.0, "closed", 60.0)
    assert four["b_oltp_summary"]["tpm"] == 48.0 and four["oltp_closed"]["latency_ms"] == {"mean": 4.0, "p95": 8.0}
    # 12 threads write a row 0.05 times a second: a request's row changes once in its 20 s.
    assert twelve["rows"]["writes_per_second"] == {"mean": 0.05, "max": 0.05}
    assert twelve["exposure"] == {"request_seconds": 20.0, "mean": 1.0, "max": 1.0}
    assert four["exposure"]["mean"] == pytest.approx(1 / 3, abs=1e-3)
    assert ol_compare.alone_done_key(four) == (16, 10, "hotspot:0", 0, "closed", 4, 5.0, 60.0)
    spec = {**BIG_SPEC, "threads": 4}
    wrong = ol_compare.alone_line("run", "key", 16, "hotspot:0", 5.0, 0, BIG, spec, "closed", 60.0, {
        "b_oltp": {**made_oltp(spec, 48.0, "closed"), "failed": 2}, "b_oltp_check": ["a row holds 22 seats"],
    })
    assert wrong["problems"] == ["1 b_oltp problems", "2 failed transactions"] and not wrong["valid"]
    table = "\n".join(ol_compare.alone_table(alone))
    assert "| policy | loop | threads | think | seconds |" in table
    assert "| hotspot:0 | closed | 12 | 5.0 | 400.0 | 144.0 | 4.0 | 8.0 | 0.1 | 0 | 0 | 61 | 0.05 | 1.0 | 1.0 | yes |" in table
    assert "offered tpm" not in table  # only the open loop offers at a rate of its own

    # A run with a ramp: the line has the ramp with its levels, the table a part of its own.
    ramp = {"rates": [2.0, 4.0], "seconds": 1.0}
    events = [
        {"row": "h", "start": 0.0, "end": 0.1, "outcome": "committed"},
        {"row": "h", "start": 0.5, "end": 1.2, "outcome": "committed"},
        {"row": "o", "start": 1.0, "end": 1.1, "outcome": "committed"},
        {"row": "h", "start": 1.25, "end": 2.0, "outcome": "unfinished"},
    ]
    rising = ol_compare.alone_line("run", "w16-h0-d5-oltp-r2-4x1", 16, "hotspot:0", 5.0, 0, BIG, spec, "open", 2.0, {
        "b_oltp": made_oltp(spec, 90.0, "open"), "b_oltp_check": [], "events": events,
    }, ramp)
    assert rising["valid"] and rising["ramp"] == {**ramp, "levels": ol.ramp_levels(events, [2.0, 4.0], 1.0)}
    assert ol_compare.alone_done_key(rising) == (16, 10, "hotspot:0", 0, "open", 4, 5.0, 2.0, (2.0, 4.0, 1.0))
    assert "durability" not in rising
    fast = ol_compare.alone_line("fast", "w16-h0-d5-oltp-r2-4x1", 16, "hotspot:0", 5.0, 0, BIG, spec, "open", 2.0, {
        "b_oltp": made_oltp(spec, 90.0, "open"), "b_oltp_check": [], "events": events, "durability": "off",
    }, ramp)
    assert fast["durability"] == {"asked": "relaxed", "database": "off"}
    assert ol_compare.alone_done_key(fast) == (*ol_compare.alone_done_key(rising), "relaxed")
    assert ol_compare.ramp_tables([fast])[0] == (
        "w16-h0-d5-oltp-r2-4x1 (fast), a level 1 s, commits without the log's flush (off):"
    )
    assert "ramp" not in four and ol_compare.ramp_tables(alone) == []
    part = ol_compare.ramp_tables([four, rising])
    assert part[0] == "w16-h0-d5-oltp-r2-4x1 (run), a level 1 s:"
    assert "| from s | rate /s | arrived /s | done /s | failed | hot row arrived /s | hot row done /s |" in part
    assert "| 0.0 | 2.0 | 2.0 | 1.0 | 0 | 2.0 | 1.0 |" in part and "| 1.0 | 4.0 | 2.0 | 2.0 | 0 | 1.0 | 1.0 |" in part


def test_the_summary_has_each_methods_grid_and_feasible_range(tmp_path):
    lines, requests, alone = grid_lines()
    summary = ol_compare.write_summary(lines, requests, tmp_path, alone)
    assert summary == (tmp_path / "summary.md").read_text()
    for words in (
        "| completed | backlog /s | pass |",
        "| method | policy | rate /s | loop | threads | think | done tpm | alone tpm | of alone | latency avg ms |",
        "Feasible range: 160 requests, hotspot:0, d 5, OLTP closed loop, think 5 s",
        # Where the methods part: the methods that pass at each point.
        "| passing: rate /s | no OLTP | 4 threads | 12 threads |",
        "| 0.2 | all | all | dory-facts |",
        "| 0.4 | all | dory-facts | dory-facts |",
        "| long-ssi: rate /s | no OLTP | 4 threads | 12 threads |",
        "| 0.2 | pass | pass, 44 tpm | FAIL, 50% completed, backlog +0/s |",
        "| dory-facts: rate /s | no OLTP | 4 threads | 12 threads |",
        "| 0.4 | pass | pass, 46 tpm | pass, 138 tpm |",
        # At each rate: the most OLTP done a minute among the passing points.
        "| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |",
        "| long-ssi | 0.2 | 2 / 3 | 44 | 4 |",
        "| long-ssi | 0.4 | 1 / 3 | only without OLTP |  |",
        "| dory-facts | 0.2 | 3 / 3 | 138 | 12 |",
        "| dory-facts | 0.4 | 3 / 3 | 138 | 12 |",
        # At each thread count: the largest passing rate, and the largest with the OLTP throughput kept.
        "| method | OLTP threads | passing / points | largest passing rate /s | with OLTP at 95% of alone |",
        "| long-ssi | no OLTP | 2 / 2 | 0.4 |  |",
        "| long-ssi | 4 | 1 / 2 | 0.2 | no feasible point |",  # 44 of 48 a minute is under 95%
        "| long-ssi | 12 | 0 / 2 | no feasible point | no feasible point |",
        "| dory-facts | 4 | 2 / 2 | 0.4 | 0.4 |",
        "| dory-facts | 12 | 2 / 2 | 0.4 | 0.4 |",
        "OLTP alone",
        "The requests are open loop, sent at a fixed rate.",
        "OLTP, closed loop: threads that each think",
        "no feasible point: no tested point passed, which is not a throughput of 0.",
    ):
        assert words in summary, words
    assert "offered tpm" not in summary.split("OLTP alone")[0] and "OLTP, open loop" not in summary
    grown = [l for l in summary.splitlines() if l.startswith("| 0.4 | pass | FAIL, 100% completed, backlog +0.")]
    assert len(grown) == 1  # long-ssi with 4 threads at 0.4 /s

    with open(tmp_path / "sweep.csv") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 12
    at = {(r["method"], r["arrival_rate"], r["oltp_streams"]): r for r in rows}
    point = at[("long-ssi", "0.2", "4")]
    assert (point["pass"], point["completion"], point["backlog_slope"]) == ("pass", "1.0", "0.0")
    assert (point["b_oltp_tpm"], point["oltp_alone_tpm"], point["oltp_share"]) == ("44.0", "48.0", "0.917")
    assert (point["oltp_loop"], point["exposure_mean"], point["warmup"], point["judged_requests"]) == ("closed", "1.0", "40.0", "152")
    assert at[("long-ssi", "0.2", "12")]["pass"] == "FAIL" and at[("long-ssi", "0.2", "12")]["timed_out"] == "80"
    assert at[("dory-facts", "0.4", "0")]["oltp_loop"] == "" and at[("dory-facts", "0.4", "0")]["pass"] == "pass"

    # Without the OLTP-alone runs: no share of them.
    plain = ol_compare.write_summary(lines, requests, tmp_path)
    assert "of alone" not in plain and "OLTP alone" not in plain
    assert "| method | OLTP threads | passing / points | largest passing rate /s |\n" in plain
    assert "| long-ssi | 4 | 1 / 2 | 0.2 |\n" in plain

    # Judged again with other limits: half the requests completing is enough, so 12 threads pass too.
    lenient = ol_compare.write_summary(lines, requests, tmp_path, None, {"warmup": None, "completion": 0.4, "backlog_growth": None})
    assert "| 0.2 | pass | pass, 44 tpm | pass, 120 tpm |" in lenient and "| 0.2 | all | all | all |" in lenient
    assert "| long-ssi | 0.2 | 3 / 3 | 120 | 12 |" in lenient and "| long-ssi | 12 | 2 / 2 | 0.4 |" in lenient
    # ... and a backlog that may grow by half the rate lets the 0.4 /s point with 4 threads pass.
    loose = ol_compare.write_summary(lines, requests, tmp_path, None, {"warmup": 100.0, "completion": None, "backlog_growth": 0.5})
    assert "| long-ssi | 0.4 | 2 / 3 | 44 | 4 |" in loose
    # Only OLTP-alone lines: their table.
    only = ol_compare.write_summary([], [], tmp_path, alone)
    assert only.startswith("| policy | loop | threads |") and "OLTP alone: the OLTP transactions" in only
    assert ol_compare.write_summary([], [], tmp_path) == "no runs"


def test_a_point_that_was_not_judged_is_not_a_point_of_the_range(tmp_path):
    # Judged with a warm-up longer than the run: no request is left to judge.
    never = {**LIMITS, "warmup": 1000.0}
    lines, requests = [], []
    for method, rate, limits in (("long-ssi", 0.2, LIMITS), ("long-ssi", 0.4, never), ("dory", 0.2, never), ("dory", 0.4, never)):
        result = made_result(rate)
        line = made_line(method, rate, 0, result, limits=limits)
        assert line["valid"] and line["feasibility"]["pass"] is (True if limits is LIMITS else None)
        lines.append(line)
        requests += ol_compare.request_lines(line, result)
    summary = ol_compare.write_summary(lines, requests, tmp_path)
    for words in (
        "Feasible range: 160 requests, hotspot:0, d 5, no OLTP",
        "| passing: rate /s | no OLTP |\n|---|---|\n| 0.2 | long-ssi |\n| 0.4 | not judged |",
        "| long-ssi: rate /s | no OLTP |\n|---|---|\n| 0.2 | pass |\n| 0.4 | not judged |",
        "| long-ssi | 0.2 | 1 / 1 | only without OLTP |  |",
        "| long-ssi | 0.4 | 0 / 0 | not judged |  |",
        "| long-ssi | no OLTP | 1 / 1 | 0.2 |",
        "| dory | no OLTP | 0 / 0 | not judged |",
    ):
        assert words in summary, words
    assert "no feasible point |" not in summary


# ============================================================
# The requests on a ramp
# ============================================================

RAMP = ([10.0, 20.0, 40.0], 0.2)  # 2, 4 and 8 requests a level
CLIMB = t8.make_manifest(7, "hotspot:0.8", seed=0, requests_per_worker=2)  # 14 requests


def test_the_requests_rate_rises_a_level_at_a_time():
    average = ol.ramp_rate(*RAMP)
    assert average == pytest.approx(14 / 0.6)
    times = ol.arrivals(CLIMB, average, 0.0, RAMP)
    order = [r["request_id"] for r in ol.arrival_order(CLIMB)]
    # One every 1 / rate seconds from a level's begin: 0.1 s apart, then 0.05 s, then 0.025 s.
    assert [round(times[i], 6) for i in order] == [
        0.0, 0.1, 0.2, 0.25, 0.3, 0.35, 0.4, 0.425, 0.45, 0.475, 0.5, 0.525, 0.55, 0.575,
    ]
    assert min(ol.arrivals(CLIMB, average, 5.0, RAMP).values()) == 5.0
    # The ramp sends as many requests as the manifest has.
    with pytest.raises(ValueError, match="the ramp sends 14 requests, the manifest has 8"):
        ol.arrivals(MANIFEST, 1.0, 0.0, RAMP)
    assert ol.ramp_from_env({}) is None
    assert ol.ramp_from_env({ol.RAMP_ENV: json.dumps({"rates": [10, 20, 40], "seconds": 0.2})}) == RAMP
    for wrong in ("x", "{}", json.dumps({"rates": [0], "seconds": 1}), json.dumps({"rates": [1], "seconds": "s"})):
        with pytest.raises(ValueError, match=ol.RAMP_ENV):
            ol.ramp_from_env({ol.RAMP_ENV: wrong})

    outcome = ol.open_workers(CLIMB, lambda req: t8.ended(req, "booked", ""), average, deadline=30.0, ramp=RAMP)
    assert outcome["hybrid_ol"]["ramp"] == {"rates": [10.0, 20.0, 40.0], "seconds": 0.2}
    assert outcome["hybrid_ol"]["rate"] == average and outcome["hybrid_ol"]["last_arrival"] == 0.575
    assert sorted(r["arrival"] for r in outcome["records"]) == sorted(times.values())
    levels = ol.request_levels(outcome["records"], *RAMP)
    assert [(l["second"], l["rate"], l["arrived"]) for l in levels] == [(0.0, 10.0, 2), (0.2, 20.0, 4), (0.4, 40.0, 8)]
    assert sum(l["completed"] for l in levels) == sum(l["booked"] for l in levels) == 14
    # hotspot:0.8: most requests want one date.
    assert sum(l["hot_arrived"] for l in levels) == collections.Counter(
        r["target_group"] for r in CLIMB["requests"]
    ).most_common(1)[0][1] >= 9


def test_a_request_ramps_levels():
    records = [
        {"target_group": 0, "arrival": 0.0, "end": 0.5, "outcome": "booked"},
        {"target_group": 0, "arrival": 0.5, "end": 1.5, "outcome": "rejected"},
        {"target_group": 3, "arrival": 1.0, "end": 1.2, "outcome": "booked"},
        {"target_group": 0, "arrival": 1.25, "end": 2.5, "outcome": "timed_out"},  # ends after the ramp
        {"target_group": 0, "arrival": 1.5, "end": 1.9, "outcome": "failed"},
        {"target_group": 3, "arrival": 1.75, "end": 1.8, "outcome": "timed_out"},
    ]
    levels = [
        {"second": 0.0, "rate": 2.0, "arrived": 2, "completed": 1, "booked": 1, "timed_out": 0, "failed": 0,
         "in_progress": 1, "hot_arrived": 2, "hot_completed": 1},
        # A request counts where it ended: the second, which arrived in the first level, completed in this one.
        {"second": 1.0, "rate": 4.0, "arrived": 4, "completed": 2, "booked": 1, "timed_out": 1, "failed": 1,
         "in_progress": 1, "hot_arrived": 2, "hot_completed": 1},
    ]
    assert ol.request_levels(records, [2.0, 4.0], 1.0) == levels
    # The ramp begins with the first arrival.
    later = [{**r, "arrival": r["arrival"] + 5.0, "end": r["end"] + 5.0} for r in records]
    assert ol.request_levels(later, [2.0, 4.0], 1.0, 5.0) == [
        {**level, "second": level["second"] + 5.0} for level in levels
    ]
    assert ol.request_levels([], [2.0], 1.0) == [
        {"second": 0.0, "rate": 2.0, "arrived": 0, "completed": 0, "booked": 0, "timed_out": 0, "failed": 0,
         "in_progress": 0, "hot_arrived": 0, "hot_completed": 0},
    ]


def test_relaxed_durability_is_set_after_the_databases_reset(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(t8, "prepare_business_database", lambda manifest: calls.append("reset"))
    monkeypatch.setattr(ol, "relax_durability", lambda: calls.append("relax") or "off")
    original = t8.prepare_business_database
    ramp = {"rates": [20, 60], "seconds": 0.1}  # 2 and 6 requests: MANIFEST's 8
    ol.install(environ={ol.RATE_ENV: "80", ol.DURABILITY_ENV: "relaxed", ol.RAMP_ENV: json.dumps(ramp)})
    try:
        # What run_on_dbos calls: task 8's reset, then the setting, before the run connects.
        assert t8.prepare_business_database is ol.prepare_business_database
        t8.prepare_business_database(MANIFEST)
        assert calls == ["reset", "relax"]
        outcome = t8.run_workers(MANIFEST, lambda req: t8.ended(req, "booked", ""), 5.0, None, b_oltp=None)
        assert outcome["hybrid_ol"]["durability"] == "off"
        assert outcome["hybrid_ol"]["ramp"] == {"rates": [20.0, 60.0], "seconds": 0.1}
    finally:
        ol.uninstall()
    assert t8.prepare_business_database is original and ol._installed["ramp"] is None
    # Full durability, the default: task 8's reset stays, and the run says nothing of it.
    with ol.installed(160.0):
        assert t8.prepare_business_database is original
        outcome = t8.run_workers(MANIFEST, lambda req: t8.ended(req, "booked", ""))
        assert not {"durability", "ramp"} & set(outcome["hybrid_ol"])
    with pytest.raises(ValueError, match="one of full, relaxed"):
        ol.install(environ={ol.RATE_ENV: "80", ol.DURABILITY_ENV: "none"})
    assert t8.run_workers is not ol.run_workers


def test_the_requests_ramp_stage_and_options():
    rate = chosen("--stage", "hybrid-ol-agents-rate")
    assert (rate["policies"], rate["workers"], rate["requests_per_worker"]) == (["hotspot:0.8"], [16], 9)
    assert (rate["methods"], rate["oltp"]["streams"], rate["reasoning_seconds"]) == (["plain", "long-ssi"], [0], [5.0])
    # 3 to 24 requests a minute in steps of 3, 80 s a level: 4, 8, ..., 32 requests, the manifest's 144.
    ramp = rate["arrival_ramp"]
    assert ramp == {"rates": [0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4], "seconds": 80.0}
    assert ol.ramp_counts(ramp["rates"], ramp["seconds"]) == [4, 8, 12, 16, 20, 24, 28, 32]
    # Where a run has one rate it has the ramp's average.
    assert rate["arrival_rates"] == [0.225] and rate["durability"] == "relaxed"
    assert ol_compare.config_key(16, "hotspot:0.8", 5.0, 0.225, 0, None, "scripted", "closed", 0.0, ramp) == (
        "w16-h0.8-d5-ar0.05-0.4x80-t0"
    )
    short = chosen("--stage", "hybrid-ol-agents-rate", "--arrival-ramp", "1,2", "--ramp-seconds", "4",
                   "--durability", "full")
    assert short["arrival_ramp"] == {"rates": [1.0, 2.0], "seconds": 4.0} and short["arrival_rates"] == [1.5]
    assert "durability" not in short
    # The command line's fixed rate takes the stage's ramp's place, and a ramp a stage's rates'.
    fixed = chosen("--stage", "hybrid-ol-agents-rate", "--arrival-rate", "0.2")
    assert "arrival_ramp" not in fixed and fixed["arrival_rates"] == [0.2]
    other = chosen("--stage", "hybrid-ol-cal-agents", "--arrival-ramp", "1,2")
    assert other["arrival_ramp"] == {"rates": [1.0, 2.0], "seconds": 10.0} and "durability" not in other
    assert chosen("--stage", "hybrid-ol-cal-agents", "--durability", "relaxed")["durability"] == "relaxed"
    assert not {"arrival_ramp", "durability"} & set(chosen("--stage", "hybrid-ol-cal-agents"))
    for wrong in (["--arrival-ramp", "1,0"], ["--arrival-ramp", "x"], ["--ramp-seconds", "0"],
                  ["--arrival-ramp", "1,2", "--arrival-rate", "1"]):
        with pytest.raises(SystemExit):
            chosen("--stage", "hybrid-ol-agents-rate", *wrong)
    with pytest.raises(SystemExit):
        ol_compare.make_parser().parse_args(["run", "--durability", "none"])
    hot = collections.Counter(r["date"] for r in t8.make_manifest(16, "hotspot:0.8", 0, 9)["requests"])
    assert hot.most_common(1)[0][1] / 144 == pytest.approx(0.8, abs=0.05)


def test_a_run_line_of_requests_on_a_ramp(tmp_path):
    ramp = {"rates": [0.5, 1.5], "seconds": 80.0}  # 40 and 120 requests: BIG's 160
    assert ol.ramp_rate(ramp["rates"], ramp["seconds"]) == 1.0
    # The requests past the first hundred time out after 30 s.
    result = made_result(
        1.0, ramp=ramp, outcome=lambda k: "timed_out" if k >= 100 else "booked",
        seconds=lambda k: 30.0 if k >= 100 else 20.0,
    )
    line = made_line("long-ssi", 1.0, 0, result, ramp=ramp)
    assert line["valid"] and line["problems"] == [] and line["config"] == "w16-h0-d5-ar0.5-1.5x80-t0"
    block = line["hybrid_ol"]
    assert (block["rate"], block["ramp"], block["requests"]) == (1.0, ramp, 160) and "durability" not in block
    # On a ramp no one rate is to keep up with: the run is not judged, and has its levels instead.
    assert line["feasibility"] is None
    assert line["ramp"] == {**ramp, "levels": ol.request_levels(result["records"], [0.5, 1.5], 80.0)}
    first, second = line["ramp"]["levels"]
    # A request takes 20 s: of the first level's 40, the 30 that arrived in its first 60 s ended in it.
    assert (first["arrived"], first["completed"], first["timed_out"], first["in_progress"]) == (40, 30, 0, 10)
    # Of the 60 that time out, the 15 that arrived by 130 s ended before the ramp's end; the others are
    # still in progress there, and in no level's counts.
    assert (second["arrived"], second["completed"], second["timed_out"], second["in_progress"]) == (120, 70, 15, 45)
    assert ol_compare.done_key(line) == (
        "long-ssi", 16, "hotspot:0", 5.0, 0, 1.0, 0, None, None, 0.0, (0.5, 1.5, 80.0)
    )
    assert json.loads(json.dumps(line)) == line

    # The ramp that ran must be the one asked for.
    fixed = made_line("long-ssi", 1.0, 0, made_result(1.0), ramp=ramp)
    assert fixed["problems"] == ["the run's requests did not arrive on the ramp asked for"]
    unasked = made_line("long-ssi", 1.0, 0, result)
    assert unasked["problems"] == ["the run's requests did not arrive on the ramp asked for"]
    # Relaxed durability: what was asked for and what the run's database reported.
    relaxed = {**result, "hybrid_ol": {**result["hybrid_ol"], "durability": "off"}}
    fast = made_line("long-ssi", 1.0, 0, relaxed, ramp=ramp, durability="relaxed")
    assert fast["valid"] and fast["hybrid_ol"]["durability"] == {"asked": "relaxed", "database": "off"}
    assert ol_compare.done_key(fast) == (*ol_compare.done_key(line), "relaxed")
    slow = made_line("long-ssi", 1.0, 0, result, ramp=ramp, durability="relaxed")
    assert slow["problems"] == ["the run's database did not get relaxed durability"]
    assert slow["hybrid_ol"]["durability"] == {"asked": "relaxed", "database": None}
    # No output: the line of a run that broke still says what was asked for.
    broken = ol_compare.run_line(
        "long-ssi", "run", 16, "hotspot:0", 5.0, 0, BIG, {"exit_code": 1, "process_seconds": 1.0, "result": None},
        None, "key", 1.0, None, ramp=ramp, durability="relaxed",
    )
    assert broken["problems"] == ["no output"] and "ramp" not in broken
    assert broken["hybrid_ol"]["ramp"] == ramp and ol_compare.done_key(broken) == ol_compare.done_key(fast)

    # The summary: the run with the ramp's average as its rate, not judged, no grid, and its levels.
    other = made_line("plain", 1.0, 0, made_result(1.0, ramp=ramp), ramp=ramp)
    requests = ol_compare.request_lines(line, result) + ol_compare.request_lines(other, made_result(1.0, ramp=ramp))
    summary = ol_compare.write_summary([other, line], requests, tmp_path)
    assert summary == (tmp_path / "summary.md").read_text()
    for words in (
        f"plain w16-h0-d5-ar0.5-1.5x80-t0 ({other['run_id']}), a level 80 s:",
        f"long-ssi w16-h0-d5-ar0.5-1.5x80-t0 ({line['run_id']}), a level 80 s:",
        "| from s | rate /min | arrived | completed | completed /min | booked | timed out | failed | in progress "
        "| hot date arrived | hot date completed |",
        "| 0.0 | 30.0 | 40 | 30 | 22.5 | 30 | 0 | 0 | 10 |",
        "| 80.0 | 90.0 | 120 | 70 | 52.5 | 70 | 15 | 0 | 45 |",
        "A ramp: the requests' arrival rate rises a level at a time within one run",
    ):
        assert words in summary, words
    assert "Feasible range" not in summary and "| pass |" in summary
    with open(tmp_path / "sweep.csv") as file:
        rows = list(csv.DictReader(file))
    assert [(r["method"], r["arrival_rate"], r["arrival_ramp"], r["pass"]) for r in rows] == [
        ("plain", "1.0", "0.5-1.5 x 80 s", ""), ("long-ssi", "1.0", "0.5-1.5 x 80 s", ""),
    ]


# ============================================================
# The requests enter after the release: the OLTP transactions over time
# ============================================================

# ============================================================
# The hybrid at fixed rates: the OLTP transactions arrive for a given time
# ============================================================

def test_the_oltp_transactions_arrive_for_a_given_time_only(monkeypatch):
    assert ol.check_oltp_seconds(None) is None and ol.check_oltp_seconds("") is None
    assert ol.check_oltp_seconds("720") == 720.0
    for wrong in (0, -1, "x", float("inf")):
        with pytest.raises(ValueError):
            ol.check_oltp_seconds(wrong)

    # One transaction every 0.01 s for 0.205 s; row r0 is held until well after that.
    probe = Probe()
    probe.gates["r0"] = threading.Event()
    runner = open_runner(probe, threads=3, think=0.03)
    runner.until = 0.205
    runner.start()
    time.sleep(0.5)
    probe.gates["r0"].set()
    time.sleep(0.2)
    runner.stop()
    everything = runner.arrived()
    plan = [round(at, 6) for at, _, _ in ol.planned_arrivals(3, 0.03, 0.205)]
    assert len(plan) == 21 and [e["start"] for e in everything] == plan
    # What arrived ran, the held row's after its gate opened; nothing was left.
    assert not runner.unfinished and all(e["outcome"] == "committed" for e in everything)
    held = [e for e in everything if e["row"] == "r0"]
    assert held and all(e["end"] >= 0.5 for e in held)
    # The offered rate is over the time the transactions arrived in, not over the run.
    opened = runner.summary()["open"]
    assert opened["offered"] == 21 and opened["offered_tpm"] == pytest.approx(21 * 60 / 0.205, rel=0.01)

    # Beside requests: the arrivals end at the time given though the requests go on.
    fake_oltp(monkeypatch, Task8Probe())
    spec = {"threads": 3, "think": 0.03, "mix": tb.DEFAULT_MIX}

    def execute(req):
        time.sleep(0.6)
        return t8.ended(req, "booked", "")

    outcome = ol.open_workers(MANIFEST, execute, RATE, deadline=30.0, b_oltp=spec, oltp_seconds=0.205)
    assert outcome["hybrid_ol"]["oltp_seconds"] == 0.205 and outcome["batch_seconds"] > 0.6
    assert [e["start"] for e in outcome["b_oltp"]["events"]] == plan
    # And they arrive for all of that time though the last request ends before it.
    assert LAST < 0.205
    early = ol.open_workers(MANIFEST, lambda req: t8.ended(req, "booked", ""), RATE, deadline=30.0, b_oltp=spec,
                            oltp_seconds=0.405)
    assert early["batch_seconds"] < 0.405
    assert [e["start"] for e in early["b_oltp"]["events"]] == [
        round(at, 6) for at, _, _ in ol.planned_arrivals(3, 0.03, 0.405)
    ]
    assert "oltp_seconds" not in ol.open_workers(MANIFEST, execute, RATE, deadline=30.0, b_oltp=spec)["hybrid_ol"]
    for without in ({"b_oltp": None}, {"b_oltp": spec, "oltp_loop": "closed"}):
        with pytest.raises(ValueError, match="oltp_seconds"):
            ol.open_workers(MANIFEST, execute, RATE, oltp_seconds=1.0, **without)
    # Installed from the environment, as the rate is.
    ol.install(environ={ol.RATE_ENV: "80", ol.OLTP_SECONDS_ENV: "720.0"})
    try:
        assert ol._installed["oltp_seconds"] == 720.0
    finally:
        ol.uninstall()
    assert ol._installed["oltp_seconds"] is None


def test_the_cross_stage_and_its_options():
    cross = chosen("--stage", "hybrid-ol-cross")
    assert (cross["policies"], cross["workers"], cross["requests_per_worker"]) == (["hotspot:0.8"], [4], 5)
    assert cross["methods"] == ["plain", "long-ssi"] and cross["reasoning_seconds"] == [5.0]
    # 20 requests at 4 a minute arrive over 5 minutes, beside 500, 700 and 900 transactions a second for as long.
    assert cross["arrival_rates"] == [4 / 60]
    assert max(ol.arrivals(t8.make_manifest(4, "hotspot:0.8", 0, 5), 4 / 60).values()) == pytest.approx(285.0)
    assert cross["oltp"] == {"loop": "open", "streams": [50, 70, 90], "think": 0.1, "mix": tb.DEFAULT_MIX}
    assert [round(1 / ol.oltp_interval(streams, 0.1)) for streams in cross["oltp"]["streams"]] == [500, 700, 900]
    of_cross = ol_compare.resolved(ol_compare.make_parser().parse_args(["run", "--stage", "hybrid-ol-cross"]))
    assert of_cross.deadline == 100.0  # not the other stages' 300 s
    # No warm-up: the 5 minutes of arrivals are the measured time.
    assert (cross["oltp_seconds"], cross["durability"], cross["feasibility"]["warmup"]) == (300.0, "relaxed", 0.0)
    assert cross["measure"] == 300.0
    assert ol_compare.config_key(4, "hotspot:0.8", 5.0, 4 / 60, 70, 0.1, "scripted", "open") == (
        "w4-h0.8-d5-a0.0666667-t70-k0.1"
    )
    # The cross's other two points: 10 and 30 requests at 2 and 6 a minute, also over 5 minutes.
    for workers, a_minute in ((2, 2), (6, 6)):
        point = chosen("--stage", "hybrid-ol-cross", "--workers", str(workers), "--arrival-rate", repr(a_minute / 60),
                       "--oltp-streams", "70")
        assert (point["workers"], point["arrival_rates"], point["oltp"]["streams"]) == ([workers], [a_minute / 60], [70])
        manifest = t8.make_manifest(workers, "hotspot:0.8", 0, 5)
        assert len(manifest["requests"]) == 5 * a_minute
        assert 270.0 <= max(ol.arrivals(manifest, a_minute / 60).values()) < 300.0
        hot = collections.Counter(r["date"] for r in manifest["requests"]).most_common(1)[0][1]
        assert hot / len(manifest["requests"]) == pytest.approx(0.8, abs=0.11)  # 9 of 10, 25 of 30
    # The option, and where it has no meaning.
    assert chosen("--stage", "hybrid-ol-cross", "--oltp-seconds", "60")["oltp_seconds"] == 60.0
    assert "oltp_seconds" not in chosen("--stage", "hybrid-ol-skew")
    assert "oltp_seconds" not in chosen_alone("--stage", "hybrid-ol-cross")
    assert chosen("--stage", "hybrid-ol-cross", "--measure", "30")["measure"] == 30.0
    assert "measure" not in chosen("--stage", "hybrid-ol-skew") and "measure" not in chosen_alone("--stage", "hybrid-ol-cross")
    for wrong in (["--oltp-seconds", "0"], ["--oltp-loop", "closed"], ["--measure", "0"]):
        with pytest.raises(SystemExit):
            chosen("--stage", "hybrid-ol-cross", *wrong)
    # The OLTP mix: a kind that is not named gets 0, so this one runs no price change.
    no_price = chosen("--stage", "hybrid-ol-cross", "--oltp-mix", "seat_hold:50,ops_retime:50")
    assert no_price["oltp"]["mix"] == {"seat_hold": 50, "price_change": 0, "ops_retime": 50}
    assert list(no_price["oltp"]["mix"]) == list(tb.KINDS)
    assert ol_compare.oltp_spec(no_price["oltp"], 70) == {
        "threads": 70, "think": 0.1, "mix": {"seat_hold": 50, "price_change": 0, "ops_retime": 50},
    }
    b_oltp.Spec.from_dict(ol_compare.oltp_spec(no_price["oltp"], 70), tb.KINDS)  # as b_oltp checks it
    assert chosen("--stage", "hybrid-ol-cross", "--oltp-mix", "seat_hold:48,price_change:5,ops_retime:47")[
        "oltp"]["mix"] == {"seat_hold": 48, "price_change": 5, "ops_retime": 47}
    assert chosen_alone("--stage", "hybrid-ol-cross", "--oltp-mix", "seat_hold:100")["oltp"]["mix"] == {
        "seat_hold": 100, "price_change": 0, "ops_retime": 0,
    }
    for wrong in ("seat_hold:50", "seat_hold:50,ops_retime:60", "seat_hold:50,seat_hold:50", "hold:100",
                  "seat_hold:-1,ops_retime:101", "seat_hold:nan,ops_retime:50", "seat_hold:inf", "seat_hold", "",
                  "seat_hold:50,price_change:0.01,ops_retime:50"):
        with pytest.raises(SystemExit):
            chosen("--stage", "hybrid-ol-cross", "--oltp-mix", wrong)
    # A kind rarer than one in a hundred: decimals, which the open loop checks itself (b_oltp wants whole numbers).
    rare = {"seat_hold": 49.995, "price_change": 0.01, "ops_retime": 49.995}
    fine = chosen("--stage", "hybrid-ol-cross", "--oltp-mix", "seat_hold:49.995,price_change:0.01,ops_retime:49.995")
    assert fine["oltp"]["mix"] == rare
    spec = json.loads(json.dumps(ol_compare.oltp_spec(fine["oltp"], 70)))  # as the method's --b-oltp carries it
    checked = ol.checked_spec(spec)
    assert (checked.threads, checked.think, checked.mix) == (70, 0.1, rare) and checked.to_dict() == spec
    with pytest.raises(ValueError):
        b_oltp.Spec.from_dict(spec, tb.KINDS)
    whole = ol.checked_spec({"threads": 70, "think": 0.1, "mix": dict(tb.DEFAULT_MIX)})
    assert whole == b_oltp.Spec.from_dict({"threads": 70, "think": 0.1, "mix": dict(tb.DEFAULT_MIX)}, tb.KINDS)
    for mix in ({"seat_hold": 50.5, "ops_retime": 50}, {"seat_hold": 100.5, "ops_retime": -0.5},
                {"seat_hold": 99.5, "hold": 0.5}, {"seat_hold": float("nan"), "ops_retime": 50},
                {"seat_hold": 50, "ops_retime": 60}, {"seat_hold": True, "ops_retime": 99}):
        with pytest.raises(ValueError):
            ol.checked_spec({"threads": 70, "think": 0.1, "mix": mix})
    with pytest.raises(ValueError):
        ol.checked_spec({"threads": -1, "think": 0.1, "mix": rare})  # threads and think as b_oltp checks them
    # The draw takes the weights as they are: about one price change in ten thousand.
    kinds = random.Random(0).choices(tb.KINDS, weights=[checked.mix[kind] for kind in tb.KINDS], k=200_000)
    assert 5 <= kinds.count("price_change") <= 40 and abs(kinds.count("seat_hold") - 100_000) < 2_000


def test_a_run_in_its_measured_time():
    def request(arrival, seconds, outcome):
        return {"arrival": arrival, "end": arrival + seconds, "outcome": outcome}

    def sent(start, seconds, outcome="committed"):
        return {"start": start, "end": start + seconds, "outcome": outcome}

    # Measured from 10 to 30 s. Requests: one before it that ends in it, three in it (booked, rejected at 31 s,
    # timed out at 45 s), one after it.
    records = [
        request(5.0, 10.0, "booked"), request(12.0, 6.0, "booked"), request(20.0, 11.0, "rejected"),
        request(25.0, 20.0, "timed_out"), request(31.0, 2.0, "booked"),
    ]
    # OLTP: one before it done in it, four in it (two done in it, one of them a hold that found no seats, one
    # done after it, one failed in it), one left unfinished, which had waited 8 s.
    events = [
        sent(9.5, 1.0), sent(10.0, 0.5), sent(15.0, 0.25, "skipped"), sent(29.5, 1.0), sent(20.0, 0.5, "failed"),
        sent(28.0, 8.0, "unfinished"),
    ]
    transactions = [[9.0, 5.0, "commit"], [11.0, 30.0, "commit"], [12.0, 10.0, "rollback"], [30.0, 7.0, "commit"]]
    window = ol.measured(records, events, 10.0, 30.0, transactions)
    assert (window["begin"], window["end"]) == (10.0, 30.0)
    requests = window["requests"]
    assert requests["arrived"] == 3 and requests["ended"] == {"booked": 2} and requests["completed"] == 2
    assert requests["completed_per_minute"] == 6.0 and requests["booked_per_minute"] == 6.0
    assert requests["completion"] == pytest.approx(2 / 3, abs=1e-4)
    assert requests["timed_out_share"] == pytest.approx(1 / 3, abs=1e-4)
    assert requests["latency_s"]["mean"] == pytest.approx((6 + 11 + 20) / 3, abs=1e-3)
    assert requests["latency_s"]["max"] == 20.0 and requests["completed_latency_s"]["max"] == 11.0
    assert requests["backlog"] == {"begin": 1, "end": 2, "growth_per_second": 0.05}
    oltp = window["oltp"]
    assert (oltp["arrived"], oltp["arrived_per_second"]) == (5, 0.25)
    assert (oltp["done"], oltp["done_per_second"], oltp["committed"]) == (3, 0.15, 2)
    assert (oltp["failed"], oltp["unfinished"]) == (1, 1)
    assert oltp["latency_ms"]["max"] == 8000.0 and oltp["latency_ms"]["mean"] == pytest.approx(2050.0)
    # Of the three done in it, the one that arrived before it too: 1 s, 0.5 s and 0.25 s.
    assert oltp["done_latency_ms"]["max"] == 1000.0
    assert oltp["done_latency_ms"]["mean"] == pytest.approx(1750.0 / 3, abs=1e-3)
    # Of the five that arrived in it, until 30 s at the most: the one of 29.5 s 0.5 s, the unfinished one 2 s.
    assert oltp["capped_latency_ms"]["max"] == 2000.0 and oltp["capped_latency_ms"]["mean"] == pytest.approx(750.0)
    assert oltp["backlog"] == {"begin": 2, "end": 2, "growth_per_second": 0.0}  # the one of 29.5 s, the unfinished
    assert window["transactions"] == {
        "count": 2, "committed": 1, "rolled_back": 1,
        "open_ms": {"mean": 20.0, "p95": 29.0, "p99": 29.8, "max": 30.0},
        "committed_open_ms": {"mean": 30.0, "p95": 30.0, "p99": 30.0, "max": 30.0},
        "rolled_back_open_ms": {"mean": 10.0, "p95": 10.0, "p99": 10.0, "max": 10.0},
    }
    # Without OLTP transactions and without a log: the requests only; nothing arrived: no shares.
    alone = ol.measured(records, None, 10.0, 30.0)
    assert list(alone) == ["begin", "end", "requests"] and alone["requests"] == requests
    empty = ol.measured(records, [], 100.0, 130.0, [])
    assert empty["requests"]["completion"] is None and empty["requests"]["latency_s"]["mean"] is None
    assert empty["oltp"]["done_per_second"] == 0.0 and empty["transactions"]["open_ms"]["mean"] is None
    assert empty["oltp"]["done_latency_ms"]["mean"] is None
    with pytest.raises(ValueError, match="measured time"):
        ol.measured(records, None, 30.0, 30.0)


def test_the_requests_database_transactions_are_timed(tmp_path, monkeypatch):
    import sqlalchemy as sa

    business, other = str(tmp_path / "business.db"), str(tmp_path / "other.db")
    monkeypatch.setattr(t8, "TASK8_DATABASE", business)
    monkeypatch.setattr(ol, "_transactions", [])
    ol.watch_transactions()
    ol.watch_transactions()  # once: a second call adds no second listener
    requests, elsewhere = sa.create_engine(f"sqlite:///{business}"), sa.create_engine(f"sqlite:///{other}")
    oltp = sa.create_engine(f"sqlite:///{business}")
    ol.not_the_requests(oltp)
    began = time.monotonic()
    try:
        with requests.connect() as conn:
            with conn.begin():  # committed, open about 50 ms; a savepoint in it is no transaction of its own
                conn.exec_driver_sql("create table t (x integer)")
                with conn.begin_nested():
                    conn.exec_driver_sql("insert into t values (1)")
                time.sleep(0.05)
            conn.exec_driver_sql("select * from t")  # begun by the statement, rolled back by the close
        for engine in (elsewhere, oltp):  # another database's, and the OLTP runner's: not the requests'
            with engine.begin() as conn:
                conn.exec_driver_sql("select 1")
        log = ol.transaction_log(began, 60.0)
        assert [entry[2] for entry in log] == ["commit", "rollback"]
        assert 50.0 <= log[0][1] < 500.0 and log[1][1] < 50.0 and 0.0 <= log[0][0] <= log[1][0] < 1.0
        # Only what began from the release on, up to the time given.
        assert ol.transaction_log(began + 30.0, 60.0) == [] and ol.transaction_log(began - 30.0, 10.0) == []
    finally:
        for engine in (requests, elsewhere, oltp):
            engine.dispose()

    # A run's outcome has the log (here of a run that touched no database).
    outcome = ol.open_workers(MANIFEST, lambda req: t8.ended(req, "booked", ""), RATE, deadline=30.0)
    assert outcome["transactions"] == []


def test_a_run_line_of_oltp_transactions_that_arrive_for_a_given_time():
    oltp = made_oltp(BIG_SPEC, 138.0, "open")
    line = made_line("dory", 0.4, 12, made_result(0.4, oltp=oltp, loop="open", oltp_seconds=720.0), loop="open",
                     oltp_seconds=720.0)
    assert line["valid"] and line["problems"] == [] and line["hybrid_ol"]["oltp_seconds"] == 720.0
    assert ol_compare.done_key(line) == (
        "dory", 16, "hotspot:0", 5.0, 0, 0.4, 12, 5.0, "open", 0.0, ("oltp_seconds", 720.0),
    )
    # A run whose transactions went on arriving is not the run asked for, and the other way round.
    went_on = made_line("dory", 0.4, 12, made_result(0.4, oltp=oltp, loop="open"), loop="open", oltp_seconds=720.0)
    assert not went_on["valid"]
    assert went_on["problems"] == ["the run's OLTP transactions did not arrive for the time asked for"]
    ended = made_line("dory", 0.4, 12, made_result(0.4, oltp=oltp, loop="open", oltp_seconds=720.0), loop="open")
    assert not ended["valid"] and "oltp_seconds" not in ended["hybrid_ol"]
    # A line without the setting keeps the identity it had.
    plain = made_line("dory", 0.4, 12, made_result(0.4, oltp=oltp, loop="open"), loop="open")
    assert plain["valid"] and ol_compare.done_key(plain) == ("dory", 16, "hotspot:0", 5.0, 0, 0.4, 12, 5.0, "open", 0.0)
    assert "measured" not in plain


def test_a_run_line_with_a_measured_time(tmp_path):
    # 160 requests at 0.4 a second, 20 s each; measured for 200 s after 40 s of warm-up.
    result = {**made_result(0.4), "transactions": [[50.0, 12.0, "commit"], [60.0, 4.0, "rollback"], [300.0, 9.0, "commit"]]}
    assert ol_compare.measured_of(tmp_path, "dory", "x", result, False, 40.0, None) is None
    assert ol_compare.measured_of(tmp_path, "dory", "x", None, False, 40.0, 200.0) is None
    window = ol_compare.measured_of(tmp_path, "dory", "x", result, False, 40.0, 200.0)
    assert (window["begin"], window["end"]) == (40.0, 240.0) and "oltp" not in window
    assert window["requests"]["arrived"] == 80 and window["requests"]["completed_per_minute"] == 24.0
    assert window["requests"]["latency_s"]["mean"] == 20.0 and window["requests"]["completion"] == 1.0
    assert window["transactions"]["count"] == 2 and window["transactions"]["open_ms"]["mean"] == 8.0
    # With OLTP transactions: their events are read from the file beside the run's output.
    (tmp_path / "runs").mkdir()
    with gzip.open(tmp_path / "runs" / "dory-x.b_oltp_events.jsonl.gz", "wt") as file:
        for number in range(600):  # 2 a second for 300 s, each done in 10 ms
            file.write(json.dumps({"start": number / 2, "end": number / 2 + 0.01, "outcome": "committed"}) + "\n")
    beside = ol_compare.measured_of(tmp_path, "dory", "x", result, True, 40.0, 200.0)
    assert beside["oltp"]["done_per_second"] == 2.0 and beside["oltp"]["latency_ms"]["p99"] == 10.0
    # The line has it before its verdict, and the report says the point.
    ran = {"exit_code": 0, "process_seconds": 1.0, "result": result}
    key = ol_compare.config_key(16, "hotspot:0", 5.0, 0.4, 0, None, "scripted", "open")
    line = ol_compare.run_line(
        "dory", f"{key}-s0-dory", 16, "hotspot:0", 5.0, 0, BIG, ran, None, key, 0.4, None, "open", LIMITS,
        measured=window,
    )
    assert line["valid"] and line["measured"] == window and list(line)[-3:] == ["measured", "valid", "problems"]
    assert "measured 40-240 s: 24 requests a minute completed (24 booked), a database transaction open 8.0 ms" in (
        ol_compare.run_report(line)
    )


def test_remeasure_writes_the_measured_time_of_earlier_runs_again(tmp_path, capsys):
    result = {**made_result(0.4), "transactions": [[50.0, 12.0, "commit"]]}
    key = ol_compare.config_key(16, "hotspot:0", 5.0, 0.4, 12, 5.0, "scripted", "open")
    ran = {"exit_code": 0, "process_seconds": 1.0, "result": {**result, "b_oltp": made_oltp(BIG_SPEC, 138.0, "open")}}
    run = tmp_path / "set"
    (run / "runs").mkdir(parents=True)
    events = [{"start": number / 2, "end": number / 2 + 0.01, "outcome": "committed"} for number in range(600)]
    events.append({"start": 230.0, "end": 250.0, "outcome": "committed"})  # arrived in it, done after it
    lines = []
    for method in ("dory", "plain", "long-ssi"):
        line = ol_compare.run_line(
            method, f"{key}-s0-{method}", 16, "hotspot:0", 5.0, 0, BIG, ran, None, key, 0.4, BIG_SPEC, "open",
            LIMITS, measured=ol.measured(result["records"], events, 40.0, 240.0, result["transactions"]),
        )
        lines.append(line)
    # As lines written before the field: dory's has its files, plain's has none, long-ssi's has no measured time.
    for line in lines[:2]:
        del line["measured"]["oltp"]["done_latency_ms"]
    del lines[2]["measured"]
    for line in (lines[0], lines[2]):
        with gzip.open(run / "runs" / f"{line['method']}-{line['run_id']}.json.gz", "wt") as packed:
            json.dump(result, packed)
        with gzip.open(ol_compare.events_path(run, line), "wt") as packed:
            packed.write("".join(json.dumps(event) + "\n" for event in events))
    (run / "runs.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
    before = [json.loads(text) for text in (run / "runs.jsonl").read_text().splitlines()]

    ol_compare.remeasure(ol_compare.make_parser().parse_args(["remeasure", str(run)]))
    assert capsys.readouterr().out == f"{run}: 1 of 3 runs measured again\n"
    after = [json.loads(text) for text in (run / "runs.jsonl").read_text().splitlines()]
    assert after[1:] == before[1:] and list(after[0]) == list(before[0])
    # 2 a second done in 10 ms each; the one done after the measured time is no part of the done ones' latency.
    assert after[0]["measured"]["oltp"]["done_latency_ms"] == {"mean": 10.0, "p95": 10.0, "p99": 10.0, "max": 10.0}
    assert after[0]["measured"]["oltp"]["latency_ms"]["max"] == 20000.0
    assert after[0]["measured"]["oltp"]["capped_latency_ms"]["max"] == 10000.0
    assert {k: v for k, v in after[0].items() if k != "measured"} == {
        k: v for k, v in before[0].items() if k != "measured"
    }
    before[0]["measured"]["oltp"].pop("done_latency_ms", None)
    after[0]["measured"]["oltp"].pop("done_latency_ms")
    assert after[0]["measured"] == before[0]["measured"]
    assert sorted(p.name for p in run.iterdir()) == ["runs", "runs.jsonl"]
    with pytest.raises(SystemExit, match="holds no runs.jsonl"):
        ol_compare.remeasure(ol_compare.make_parser().parse_args(["remeasure", str(tmp_path / "nothing")]))


def test_the_first_arrival_is_a_setting():
    manifest = t8.make_manifest(16, "hotspot:0", seed=0, requests_per_worker=3)
    order = ol.arrival_order(manifest)
    at_release, late = ol.arrivals(manifest, 0.8), ol.arrivals(manifest, 0.8, 60.0)
    # The same arrivals, 60 s later.
    assert [late[r["request_id"]] for r in order] == [60.0 + k / 0.8 for k in range(48)]
    assert all(late[name] == 60.0 + at_release[name] for name in late)
    assert ol.check_start("2.5") == 2.5 and ol.check_start(0) == 0.0
    assert ol.start_from_env({}) == 0.0 and ol.start_from_env({ol.START_ENV: "60"}) == 60.0
    for wrong in (-1, "soon", float("inf"), None):
        with pytest.raises(ValueError, match="seconds after the release, 0 or more"):
            ol.check_start(wrong)

    # Installed with the rate and the loop, from the environment or given.
    original = t8.run_workers
    ol.install(environ={ol.RATE_ENV: "80", ol.START_ENV: "0.3"})
    try:
        assert ol._installed["start"] == 0.3
        outcome = t8.run_workers(MANIFEST, lambda req: t8.ended(req, "booked", ""), 5.0, None, b_oltp=None)
        assert outcome["hybrid_ol"]["first_arrival"] == 0.3
        assert min(r["arrival"] for r in outcome["records"]) == 0.3
    finally:
        ol.uninstall()
    assert ol._installed["start"] == 0.0 and t8.run_workers is original
    with pytest.raises(ValueError, match="seconds after the release"):
        ol.install(environ={ol.RATE_ENV: "80", ol.START_ENV: "-1"})
    assert t8.run_workers is original
    with ol.installed(160.0, "closed", 0.1):
        assert (ol._installed["oltp"], ol._installed["start"]) == ("closed", 0.1)


def test_the_oltp_transactions_run_alone_until_the_requests_enter(monkeypatch):
    probe = Task8Probe(seconds=0.005)
    fake_oltp(monkeypatch, probe)
    spec = {"threads": 3, "think": 0.02, "mix": tb.DEFAULT_MIX}
    start = 0.6
    remaining: dict[str, float] = {}

    def execute(req):
        remaining[req["request_id"]] = t8.time_remaining()
        time.sleep(0.3)
        return t8.ended(req, "booked", "")

    outcome = ol.open_workers(MANIFEST, execute, RATE, deadline=30.0, b_oltp=spec, oltp_loop="closed", start=start)
    block = outcome["hybrid_ol"]
    assert (block["first_arrival"], block["last_arrival"]) == (start, round(start + LAST, 6))
    for r in outcome["records"]:
        # The arrivals of a run from the release, `start` later; latency and the deadline from the arrival.
        assert r["arrival"] == start + ARRIVALS[r["request_id"]]
        assert 0 <= r["start"] - r["arrival"] < 0.05
        assert r["latency"] == pytest.approx(r["end"] - r["arrival"])
        assert 30.0 - 0.05 < remaining[r["request_id"]] <= 30.0 + 1e-3
    # The OLTP transactions began at the release: some ended before the first request arrived.
    events = outcome["b_oltp"]["events"]
    before = [e for e in events if e["end"] < start]
    beside = [e for e in events if start <= e["end"] < start + LAST]
    assert len(before) >= 10 and min(e["start"] for e in events) < 0.2
    phases = outcome["b_oltp"]["phases"]
    assert phases["alone"] == {
        "seconds": start, "done": len(before), "tpm": round(len(before) * 60.0 / start, 3),
    }
    assert phases["requests"]["seconds"] == pytest.approx(LAST) and phases["requests"]["done"] == len(beside)
    assert phases["share"] == round(phases["requests"]["tpm"] / phases["alone"]["tpm"], 4)

    # From the release there is no time alone.
    outcome = ol.open_workers(MANIFEST, execute, RATE, deadline=30.0, b_oltp=spec, oltp_loop="closed")
    assert outcome["hybrid_ol"]["first_arrival"] == 0.0
    assert outcome["b_oltp"]["phases"]["alone"] is None and outcome["b_oltp"]["phases"]["share"] is None


def test_the_oltp_transactions_before_the_requests_and_beside_them():
    def event(end: float, outcome: str = "committed") -> dict:
        return {"end": end, "outcome": outcome}

    # 2 a second for the first 10 s, then 1 a second; one failed, one skipped, one still queued at the stop.
    events = [event(0.25 + 0.5 * k) for k in range(20)] + [event(10.5 + k) for k in range(20)]
    events += [event(12.0, "failed"), event(14.0, "skipped"), event(29.9, "unfinished")]
    assert ol.oltp_phases(events, 10.0, 30.0) == {
        "alone": {"seconds": 10.0, "done": 20, "tpm": 120.0},
        "requests": {"seconds": 20.0, "done": 21, "tpm": 63.0},  # the skipped one is done, as in b_oltp's tpm
        "share": 0.525,
    }
    assert ol.oltp_phases(events, 0.0, 30.0) == {
        "alone": None, "requests": {"seconds": 30.0, "done": 41, "tpm": 82.0}, "share": None,
    }
    assert ol.oltp_phases(events, 10.0, 10.0)["requests"] is None  # one arrival
    assert ol.oltp_phases([], 10.0, 30.0)["share"] is None  # nothing done alone: no share

    records = [
        {"arrival": 10.5, "end": 22.0, "outcome": "booked"},
        {"arrival": 12.0, "end": 31.0, "outcome": "timed_out"},
        {"arrival": 14.0, "end": 18.0, "outcome": "rejected"},
        {"arrival": 15.0, "end": 26.0, "outcome": "failed"},
    ]
    # Whole steps only: the run ended at 31 s, so three steps of 10 s.
    assert ol.timeline(events, records, 10.0, 31.0) == [
        {"second": 0.0, "oltp_done": 20, "oltp_failed": 0, "arrived": 0, "ended": 0, "completed": 0, "backlog": 0},
        {"second": 10.0, "oltp_done": 11, "oltp_failed": 1, "arrived": 4, "ended": 1, "completed": 1, "backlog": 3},
        {"second": 20.0, "oltp_done": 10, "oltp_failed": 0, "arrived": 0, "ended": 2, "completed": 1, "backlog": 1},
    ]
    fine = ol.timeline(events, records, 2.5, 30.0)
    assert [row["second"] for row in fine] == [2.5 * k for k in range(12)]
    assert sum(row["oltp_done"] for row in fine) == 41 and [row["oltp_done"] for row in fine[:4]] == [5] * 4
    assert ol.timeline(events, records, 10.0, 9.0) == []
    with pytest.raises(ValueError, match="a step of 0"):
        ol.timeline(events, records, 0, 30.0)


def test_the_warm_up_counts_from_the_first_arrival():
    # 160 requests, 0.5 a second, 20 s each, the first 60 s after the release.
    def records(start: float) -> list[dict]:
        return [{**r, "arrival": start + r["arrival"], "end": start + r["end"]} for r in arrived(160, 0.5, lambda k: 20.0)]

    steady = ol.feasibility(records(0.0), 0.5, 40.0)
    late = ol.feasibility(records(60.0), 0.5, 40.0, start=60.0)
    assert (steady["start"], steady["window"], steady["arrived"], steady["pass"]) == (0.0, [40.0, 318.0], 140, True)
    assert late == {**steady, "start": 60.0, "window": [100.0, 378.0]}
    # Without it the warm-up would end before the first request arrived, and the empty minute would be judged.
    unshifted = ol.feasibility(records(60.0), 0.5, 40.0)
    assert unshifted["arrived"] == 160 and unshifted["backlog"]["first"] == 0


def enter_lines() -> tuple[list[dict], list[dict]]:
    """
    Two methods at 0.4 requests/s with 12 OLTP threads, the requests from 60 s on: beside long-ssi the OLTP
    transactions do a fifth of what they did alone, beside dory-facts as much.
    """

    lines, requests = [], []
    for method, beside in (("long-ssi", 28.0), ("dory-facts", 139.0)):
        phases = {
            "alone": {"seconds": 60.0, "done": 140, "tpm": 140.0},
            "requests": {"seconds": 397.5, "done": round(beside * 397.5 / 60), "tpm": beside},
            "share": round(beside / 140.0, 4),
        }
        oltp = made_oltp(BIG_SPEC, beside, "closed", phases=phases)
        result = made_result(0.4, oltp=oltp, loop="closed", start=60.0)
        line = made_line(method, 0.4, 12, result, start=60.0)
        assert line["valid"], line["problems"]
        lines.append(line)
        requests += ol_compare.request_lines(line, result)
    return lines, requests


def test_a_run_line_of_requests_that_enter_after_the_release():
    assert ol_compare.config_key(16, "hotspot:0", 5.0, 0.5, 4, 0.25, "scripted", "closed", 60.0) == "w16-h0-d5-a0.5-e60-c4-k0.25"
    assert ol_compare.config_key(16, "hotspot:0", 5.0, 0.5, 4, 0.25, "scripted", "closed") == "w16-h0-d5-a0.5-c4-k0.25"
    assert ol_compare.config_key(16, "hotspot:0", 5.0, 0.5, 0, None, "scripted", "closed", 7.5) == "w16-h0-d5-a0.5-e7.5-t0"
    assert chosen("--stage", "hybrid-ol-grid", "--arrival-start", "60")["arrival_start"] == 60.0
    with pytest.raises(SystemExit, match="--arrival-start: the first arrival -5.0"):
        chosen("--stage", "hybrid-ol-grid", "--arrival-start", "-5")

    # The stage: the capacity stages' 160 requests at 0.5 a second from 60 s on, beside OLTP transactions
    # that are open loop too: 4 streams that each send one every 0.25 s (16 a second).
    stage = chosen("--stage", "hybrid-ol-timeline")
    grid = chosen("--stage", "hybrid-ol-grid")
    assert (stage["arrival_rates"], stage["arrival_start"]) == ([0.5], 60.0)
    assert stage["oltp"] == {"loop": "open", "streams": [4], "think": 0.25, "mix": tb.DEFAULT_MIX}
    assert ol.oltp_interval(4, 0.25) == 0.0625 and grid["oltp"]["loop"] == "closed"
    assert {k: v for k, v in stage.items() if k not in ("arrival_rates", "arrival_start", "oltp")} == {
        k: v for k, v in grid.items() if k not in ("arrival_rates", "arrival_start", "oltp")
    }
    assert stage["methods"] == ["plain", "long-ssi"]
    # Its OLTP transactions alone (the oltp command) run as long as its requests arrive: 60 s + 318 s.
    parser = ol_compare.make_parser()

    def alone_seconds(*options: str) -> float:
        return ol_compare.resolved(parser.parse_args(["oltp", *options, "--output", "unused"])).seconds

    assert alone_seconds("--stage", "hybrid-ol-timeline") == 380.0
    assert alone_seconds("--stage", "hybrid-ol-timeline", "--seconds", "20") == 20.0
    assert alone_seconds("--stage", "hybrid-ol-cal-oltp") == alone_seconds() == ol_compare.ALONE_SECONDS == 300.0
    assert chosen_alone("--stage", "hybrid-ol-timeline")["oltp"]["streams"] == [4]
    # The OLTP transactions' own capacity: alone, open loop, one run whose arrival rate rises a level every 10 s;
    # at hotspot:0.8 four of five transactions want one row.
    rate = chosen_alone("--stage", "hybrid-ol-oltp-rate")
    assert (rate["policies"], rate["workers"], rate["requests_per_worker"]) == (["hotspot:0.8"], [16], 10)
    assert (rate["oltp"]["loop"], rate["oltp"]["streams"]) == ("open", [16])
    assert rate["oltp_ramp"] == {"rates": [150.0 * level for level in range(1, 25)], "seconds": 10.0}
    assert ol_compare.alone_key(16, "hotspot:0.8", 5.0, 16, 5.0, "open", rate["oltp_ramp"]) == (
        "w16-h0.8-d5-oltp-r150-3600x10"
    )
    assert ol_compare.alone_key(16, "hotspot:0.8", 5.0, 800, 1.0, "open") == "w16-h0.8-d5-oltp-t800-k1"
    assert "oltp_ramp" not in chosen_alone("--stage", "hybrid-ol-timeline")
    # Its commits do not wait for the log's flush; every other stage's do.
    assert rate["oltp_durability"] == "relaxed"
    assert "oltp_durability" not in chosen_alone("--stage", "hybrid-ol-timeline")
    assert "oltp_durability" not in chosen_alone("--stage", "hybrid-ol-oltp-rate", "--oltp-durability", "full")
    assert chosen_alone("--stage", "hybrid-ol-cal-oltp", "--oltp-durability", "relaxed")["oltp_durability"] == "relaxed"
    with pytest.raises(SystemExit):
        ol_compare.make_parser().parse_args(["oltp", "--oltp-durability", "none", "--output", "unused"])
    with pytest.raises(ValueError):
        ol.check_durability("off")
    short = chosen_alone("--stage", "hybrid-ol-oltp-rate", "--oltp-ramp", "2,4", "--ramp-seconds", "1")["oltp_ramp"]
    assert short == {"rates": [2.0, 4.0], "seconds": 1.0}
    for wrong in (["--oltp-ramp", "2,0"], ["--oltp-ramp", "2,x"], ["--ramp-seconds", "0"], ["--oltp-loop", "closed"]):
        with pytest.raises(SystemExit):
            chosen_alone("--stage", "hybrid-ol-oltp-rate", *wrong)
    hot = collections.Counter(r["date"] for r in t8.make_manifest(16, "hotspot:0.8", 0, 10)["requests"])
    assert hot.most_common(1)[0][1] == 129 and len(hot) == 25
    assert max(ol.arrivals(BIG, 0.5, 60.0).values()) == 378.0

    lines, _ = enter_lines()
    long_ssi, facts = lines
    assert long_ssi["config"] == "w16-h0-d5-a0.4-e60-c12-k5"
    block = long_ssi["hybrid_ol"]
    assert (block["first_arrival"], block["last_arrival"]) == (60.0, 457.5)
    assert long_ssi["oltp_phases"]["share"] == 0.2 and facts["oltp_phases"]["share"] == 0.9929
    assert list(long_ssi).index("oltp_phases") == list(long_ssi).index("oltp_closed") + 1
    # Judged from the first arrival on: 40 s of warm-up after it.
    assert long_ssi["feasibility"]["start"] == 60.0 and long_ssi["feasibility"]["window"] == [100.0, 457.5]
    assert long_ssi["feasibility"]["arrived"] == 144 and long_ssi["feasibility"]["pass"] is True
    assert ol_compare.start_of(long_ssi) == 60.0
    assert ol_compare.done_key(long_ssi) == ("long-ssi", 16, "hotspot:0", 5.0, 0, 0.4, 12, 5.0, "closed", 60.0)
    # A line written before the first arrival was a setting arrived from the release.
    old = {**long_ssi, "hybrid_ol": {k: v for k, v in block.items() if k != "first_arrival"}}
    assert ol_compare.start_of(old) == 0.0 and ol_compare.done_key(old)[-1] == 0.0

    # The run must have entered when asked: here the requests arrived from the release.
    oltp = made_oltp(BIG_SPEC, 138.0, "closed")
    wrong = made_line("dory", 0.4, 12, made_result(0.4, oltp=oltp, loop="closed"), start=60.0)
    assert wrong["problems"] == ["the run's first arrival (0 s) is not the one asked for (60 s)"]
    # A run from the release has no time alone to compare with.
    plain = made_line("dory", 0.4, 12, made_result(0.4, oltp=oltp, loop="closed"))
    assert plain["oltp_phases"] is None and plain["hybrid_ol"]["first_arrival"] == 0.0


def test_the_summary_of_requests_that_enter_after_the_release(tmp_path):
    lines, requests = enter_lines()
    summary = ol_compare.write_summary(lines, requests, tmp_path)
    for words in (
        "| requests from s | tpm before | tpm with requests | of before |",
        "| long-ssi | hotspot:0 | 0.4 | closed | 12 | 5.0 | 28.0 | 60.0 | 140.0 | 28.0 | 0.2 |",
        "| dory-facts | hotspot:0 | 0.4 | closed | 12 | 5.0 | 139.0 | 60.0 | 140.0 | 139.0 | 0.993 |",
        "requests from s: the first request arrives this many seconds after the release",
        "requests that arrived 40 s after the first or later",
    ):
        assert words in summary, words
    # Such a run is no point of a grid.
    assert "Feasible range" not in summary
    with open(tmp_path / "sweep.csv") as file:
        rows = list(csv.DictReader(file))
    assert [(r["method"], r["first_arrival"], r["oltp_before_tpm"], r["oltp_of_before"]) for r in rows] == [
        ("long-ssi", "60.0", "140.0", "0.2"), ("dory-facts", "60.0", "140.0", "0.993"),
    ]

    # Beside a grid's runs: rows of their own, and the grids hold only the runs from the release.
    grid, grid_requests, _ = grid_lines()
    both = ol_compare.write_summary(grid + lines, grid_requests + requests, tmp_path)
    assert "Feasible range: 160 requests, hotspot:0, d 5, OLTP closed loop, think 5 s" in both
    only = ol_compare.write_summary(grid, grid_requests, tmp_path)
    assert "requests from s" not in only

    def grids(text: str) -> str:
        return text[text.index("Feasible range: 160 requests"):text.index("The requests are open loop")]

    assert grids(both) == grids(only)


def test_the_timeline_file(tmp_path):
    lines, requests = enter_lines()
    run = tmp_path / "run"
    (run / "runs").mkdir(parents=True)
    (run / "runs.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
    (run / "requests.jsonl").write_text("".join(json.dumps(r) + "\n" for r in requests))
    # 2 a second while they are alone; beside the requests long-ssi's do one every 2 s, dory-facts' as before.
    for line, gap in zip(lines, (2.0, 0.5)):
        events = [{"end": 0.25 + 0.5 * k, "outcome": "committed"} for k in range(120)]
        events += [{"end": 60.25 + gap * k, "outcome": "committed"} for k in range(int(410 / gap))]
        with gzip.open(ol_compare.events_path(run, line), "wt") as packed:
            packed.write("".join(json.dumps(e) + "\n" for e in events))
    assert ol_compare.events_path(run, lines[0]).name == f"long-ssi-{lines[0]['run_id']}.b_oltp_events.jsonl.gz"

    rows = ol_compare.timeline_rows(run)
    # 160 requests of 20 s from 60 s on, one every 2.5 s: the last ends at 477.5 s, so 95 whole steps of 5 s.
    assert len(rows) == 2 * 95 and set(rows[0]) == set(ol_compare.TIMELINE_FIELDS)
    first = rows[0]
    assert (first["config"], first["method"], first["run_id"]) == (lines[0]["config"], "long-ssi", lines[0]["run_id"])
    assert (first["policy"], first["reasoning_seconds"], first["arrival_rate"], first["first_arrival"],
            first["last_arrival"]) == ("hotspot:0", 5.0, 0.4, 60.0, 457.5)
    assert (first["oltp_loop"], first["oltp_streams"], first["oltp_think"], first["step"]) == ("closed", 12, 5.0, 5.0)
    by_method = {m: [r for r in rows if r["method"] == m] for m in ("long-ssi", "dory-facts")}
    for method, beside in (("long-ssi", 2.5), ("dory-facts", 10)):
        mine = by_method[method]
        assert [r["second"] for r in mine] == [5.0 * k for k in range(95)]
        assert [r["oltp_done"] for r in mine[:12]] == [10] * 12
        assert sum(r["oltp_done"] for r in mine[12:92]) == beside * 80
        assert [r["arrived"] for r in mine[:13]] == [0] * 12 + [2] and sum(r["arrived"] for r in mine) == 160
        # The backlog at a step's end; the two requests that end at 475 s or later end after the last step.
        assert mine[11]["backlog"] == 0 and mine[20]["backlog"] == 8 and sum(r["completed"] for r in mine) == 158
    assert ol_compare.write_timeline([run], tmp_path) == 190
    with open(tmp_path / ol_compare.TIMELINE_FILE) as file:
        written = list(csv.DictReader(file))
    assert len(written) == 190 and list(written[0]) == ol_compare.TIMELINE_FIELDS
    assert (written[12]["second"], written[12]["oltp_done"], written[12]["arrived"]) == ("60.0", "3", "2")

    # The OLTP transactions alone (the oltp command's line and events): rows of their own, with no requests.
    key = ol_compare.alone_key(16, "hotspot:0", 5.0, 12, 5.0, "closed")
    ran = {"b_oltp": {**made_oltp(BIG_SPEC, 120.0, "closed"), "seconds": 101.0}, "b_oltp_check": []}
    alone = ol_compare.alone_line(f"{key}-s0", key, 16, "hotspot:0", 5.0, 0, BIG, BIG_SPEC, "closed", 100.0, ran)
    (run / ol_compare.ALONE_FILE).write_text(json.dumps(alone) + "\n")
    with gzip.open(run / "runs" / f"oltp-{alone['run_id']}.b_oltp_events.jsonl.gz", "wt") as packed:
        packed.write("".join(json.dumps({"end": 0.25 + 0.5 * k, "outcome": "committed"}) + "\n" for k in range(202)))
    with_alone = ol_compare.timeline_rows(run)
    of_alone = [r for r in with_alone if r["method"] == ol_compare.ALONE_METHOD]
    # It ran 101 s: 20 whole steps, 10 transactions in each.
    assert len(with_alone) == 190 + 20 and with_alone[:20] == of_alone
    assert [(r["second"], r["oltp_done"], r["arrived"], r["backlog"]) for r in of_alone] == [
        (5.0 * k, 10, 0, 0) for k in range(20)
    ]
    assert (of_alone[0]["config"], of_alone[0]["run_id"], of_alone[0]["seed"]) == (key, alone["run_id"], 0)
    assert (of_alone[0]["oltp_streams"], of_alone[0]["oltp_think"], of_alone[0]["first_arrival"]) == (12, 5.0, None)
    assert set(of_alone[0]) == set(ol_compare.TIMELINE_FIELDS)
    (run / ol_compare.ALONE_FILE).unlink()

    # A run without OLTP, or without its events file, has no rows; with no rows no file is written.
    ol_compare.events_path(run, lines[1]).unlink()
    assert {r["method"] for r in ol_compare.timeline_rows(run)} == {"long-ssi"}
    empty = tmp_path / "empty"
    empty.mkdir()
    assert ol_compare.write_timeline([empty], empty) == 0 and not (empty / ol_compare.TIMELINE_FILE).exists()


# ============================================================
# With a database
# ============================================================

@pytest.fixture(scope="module")
def database():
    if not (MSSQL or os.environ.get("TAU2_POSTGRES_HOST")):
        pytest.skip("needs TAU2_POSTGRES_HOST, or a SQL Server in TASK8_DATABASE_URL")
    if not MSSQL:
        try:
            t8.odbc_config()
        except RuntimeError as e:
            pytest.skip(str(e))
    t8.build_template()
    return t8.TASK8_DATABASE


@needs_database
def test_the_open_runner_runs_task8s_transactions_and_the_checks_pass(database):
    t8.reset_business_database()
    manifest = t8.make_manifest(4, "hotspot:0.9", seed=0, requests_per_worker=2)
    settings = {"threads": 4, "think": 0.02, "mix": tb.DEFAULT_MIX}
    runner = ol.prepare_oltp(manifest, settings)
    rows = len(runner.workload.rows())
    assert len(runner._connections) == rows  # a connection per row
    runner.start()
    time.sleep(1.5)
    runner.stop()
    result = tb.summary(runner, 0.5)
    events = runner.arrived()
    runner.engine.dispose()

    assert result["spec"] == settings
    assert result["transactions"] >= 30 and result["failed"] == 0
    assert set(result["outcomes"]) == set(tb.KINDS)
    opened = result["open"]
    assert opened["offered"] == len(events) == result["transactions"] + opened["unfinished"]
    # 4 streams with a transaction every 20 ms each: 200 a second were offered.
    assert opened["offered_tpm"] == pytest.approx(12000, rel=0.03)
    assert result["hottest"]["group"] == 0 and result["hottest"]["lambda_d"] > 0
    # The streams' transactions are the closed loop's threads' (the same sequences).
    workload = tb.Task8Workload(manifest)
    for number, stream in by_stream(events).items():
        rng = ol.stream_sequences(0, number)
        for e in stream[:20]:
            kind = rng["kind"].choices(tb.KINDS, weights=[tb.DEFAULT_MIX[k] for k in tb.KINDS])[0]
            row, fields, params = workload.draw(kind, rng["row"], rng["params"], rng["step"])
            assert (e["kind"], e["row"], e["group"], e["params"]) == (kind, row, fields["group"], params)

    # task8_b_oltp's checks read the run as they read a closed-loop one.
    nobody = [{"request_id": r["request_id"], "outcome": "rejected"} for r in manifest["requests"]]
    held = tb.held(result)
    assert t8.business_check(t8.TASK8_DATABASE, manifest, nobody, held=held) == []
    assert tb.check(t8.TASK8_DATABASE, manifest, result) == []


@needs_database
def test_a_process_of_their_own_runs_task8s_transactions_and_the_checks_pass(database):
    t8.reset_business_database()
    manifest = t8.make_manifest(4, "hotspot:0.9", seed=0, requests_per_worker=2)
    settings = {"threads": 4, "think": 0.02, "mix": {"seat_hold": 50, "price_change": 0, "ops_retime": 50}}
    runner = oltp_process.ProcessRunner(manifest, settings, "open", procedures=MEMORY)
    runner.until = 1.5
    runner.start(at=time.monotonic())
    runner.wait_arrivals()
    runner.stop()
    result = runner.outcome()
    assert result["open"]["offered"] == len(result["events"]) == 300 and result["failed"] == 0
    assert result["transactions"] + result["open"]["unfinished"] == 300
    nobody = [{"request_id": r["request_id"], "outcome": "rejected"} for r in manifest["requests"]]
    assert t8.business_check(t8.TASK8_DATABASE, manifest, nobody, held=tb.held(result)) == []
    assert tb.check(t8.TASK8_DATABASE, manifest, result) == []


@pytest.mark.skipif(not MEMORY, reason="natively compiled procedures: SQL Server's memory-optimized tables only")
def test_the_oltp_transactions_as_natively_compiled_procedures(database):
    manifest = t8.make_manifest(4, "hotspot:0.9", seed=0, requests_per_worker=2)
    settings = {"threads": 4, "think": 0.02, "mix": {"seat_hold": 50, "price_change": 0, "ops_retime": 50}}
    ran = ol.oltp_alone(manifest, settings, 1.5, "open", reasoning_seconds=0.5, procedures=True)
    result = ran["b_oltp"]
    assert ran["procedures"] is True
    assert result["transactions"] >= 30 and result["failed"] == 0
    assert {"seat_hold", "ops_retime"} <= set(result["outcomes"])
    assert not (result["outcomes"].get("price_change") or {}).get("committed")
    # task8_b_oltp's check reads the seats held and the times set by the procedures as by its statements.
    assert ran["b_oltp_check"] == []


# A small matrix: 2 x 2 requests, each on a date of its own, one arriving every 0.2 s; 2 streams with a
# transaction every 0.5 s each, so one OLTP transaction every 0.25 s on one of the four dates. (On one date
# the long transaction, which takes 0.8 s here, would never get through on PostgreSQL: the row changes four
# times a second, at a fixed rate.)
POLICY = "private"
MATRIX = ["--workers", "2", "--requests-per-worker", "2", "--policies", POLICY, "--reasoning-seconds", "0.2",
          "--seeds", "0", "--deadline", "120", "--arrival-rate", "5", "--oltp-streams", "2", "--oltp-think", "0.5",
          "--warmup", "0"]
KEY = "w2-priv-d0.2-a5-t2-k0.5"
# plain has not been run on SQL Server (task8_mssql). On its memory-optimized tables only the long
# transaction runs with the OLTP transactions beside it: a Dory request whose booking is rejected after a
# price change fails there (no savepoints, so UNSUPPORTED), under the closed loop as under this one.
MATRIX_METHODS = (
    ["long-ssi"] if MEMORY else ["long-ssi", "dory", "dory-facts"] if MSSQL
    else ["plain", "long-ssi", "dory", "dory-facts"]
)


def runner_command(output, *options: str, timeout: float = 1800):
    return subprocess.run(
        [sys.executable, "-m", "premise_bench.task8_hybrid_ol_compare", *options, "--output", str(output)],
        cwd=TAU_BENCH,
        env={**os.environ, "TASK8_DATABASE": t8.TASK8_DATABASE},
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def jsonl(path) -> list[dict]:
    return [json.loads(t) for t in path.read_text().splitlines()]


@pytest.fixture(scope="module")
def matrix_run(database, tmp_path_factory):
    pytest.importorskip("dbos._dory_adapter", reason="needs dory-dbos")
    out = tmp_path_factory.mktemp("hybrid_ol") / "matrix"
    done = runner_command(out, "run", *MATRIX, "--methods", ",".join(MATRIX_METHODS))
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    return out


@needs_database
def test_every_method_runs_open_loop_with_the_same_arrivals(matrix_run):
    out = matrix_run
    runs = jsonl(out / "runs.jsonl")
    assert sorted(r["method"] for r in runs) == sorted(MATRIX_METHODS)
    manifest = json.loads((out / "manifests" / f"{KEY}-s0.json").read_text())
    assert manifest == t8.make_manifest(2, POLICY, 0, 2)  # task 8's own manifest
    times = ol.arrivals(manifest, 5.0)
    spec = {"threads": 2, "think": 0.5, "mix": tb.DEFAULT_MIX}
    requests = jsonl(out / "requests.jsonl")
    plans = {}
    for run in runs:
        assert run["valid"] and run["problems"] == [], run["problems"]
        assert run["config"] == KEY and run["run_id"].startswith(KEY)
        block = run["hybrid_ol"]
        assert (block["rate"], block["streams"], block["think"], block["requests"]) == (5.0, 2, 0.5, 4)
        assert (block["oltp_loop"], block["warmup"], block["in_flight_limit"]) == ("open", 0.0, t8.MAX_WORKERS)
        # Four requests in 0.6 s: all are counted, but the run is too short to say whether it kept up.
        judged = run["feasibility"]
        assert (judged["arrived"], judged["backlog"]["slope"], judged["pass"]) == (4, None, None)
        assert run["exposure"]["request_seconds"] == pytest.approx(0.8)
        assert block["last_arrival"] == round(max(times.values()), 6) == 0.6  # at 0, 0.2, 0.4 and 0.6 s
        assert 1 <= block["max_in_flight"] <= 4 and block["start_lag_seconds"]["max"] < 1.0
        assert run["b_oltp"] == {"ratio": 1.0, **spec} and run["b_oltp_check"] == []
        opened = run["oltp_open"]
        assert opened["offered"] == run["b_oltp_summary"]["transactions"] + opened["unfinished"] >= 1

        mine = [r for r in requests if r["method"] == run["method"] and r["run_id"] == run["run_id"]]
        assert len(mine) == 4
        for r in mine:
            assert r["arrival"] == times[r["request_id"]] and r["arrival_rate"] == 5.0
            assert 0 <= r["start"] - r["arrival"] < 1.0
            assert r["latency"] == pytest.approx(r["end"] - r["arrival"])
            assert r["outcome"] in ("booked", "rejected", "timed_out")
        assert sum(r["outcome"] == "booked" for r in mine) >= 1

        # Every OLTP arrival's event is in the run's events file.
        with gzip.open(out / "runs" / f"{run['method']}-{run['run_id']}.b_oltp_events.jsonl.gz", "rt") as file:
            events = [json.loads(text) for text in file]
        assert len(events) == opened["offered"]
        assert sum(e["outcome"] == "unfinished" for e in events) == opened["unfinished"]
        plans[run["method"]] = [(e["thread"], e["sequence"], e["start"], e["kind"], e["row"], e["params"])
                                for e in events]
        result = compare.load_result(out, run)
        assert result["b_oltp"]["spec"] == spec and "events" not in result["b_oltp"]
        assert result["hybrid_ol"]["rate"] == 5.0

    # The same OLTP transactions arrive at the same times under every method; a longer run has more of them.
    shortest = min(len(plan) for plan in plans.values())
    assert shortest >= 4
    first = plans[MATRIX_METHODS[0]][:shortest]
    assert [event[:3] for event in first] == [
        (stream, sequence, round(at, 6)) for at, stream, sequence in ol.planned_arrivals(2, 0.5, 600.0)[:shortest]
    ]
    for method in MATRIX_METHODS[1:]:
        assert plans[method][:shortest] == first, method

    summary = (out / "summary.md").read_text()
    for words in ("| method | requests | policy |", "| offered tpm | done tpm | unfinished |",
                  "The requests are open loop, sent at a fixed rate.", "OLTP, open loop: streams that send in turn",
                  "Feasible range: 4 requests, private, d 0.2, OLTP open loop, think 0.5 s"):
        assert words in summary, words
    assert "OLTP, closed loop" not in summary
    assert (out / "sweep.csv").read_text().count("\n") == len(MATRIX_METHODS) + 1
    config = json.loads((out / "config.json").read_text())
    assert config["arrival_rates"] == [5.0]
    assert config["oltp"] == {"loop": "open", "streams": [2], "think": 0.5, "mix": tb.DEFAULT_MIX}
    assert config["feasibility"] == {"warmup": 0.0, "completion": 0.99, "backlog_growth": 0.05}
    assert config["deadline_seconds"] == 120.0 and list(config["orders"]) == [f"{KEY}-s0"]


@needs_database
def test_a_run_that_was_not_open_loop_as_asked_is_not_valid(matrix_run):
    out = matrix_run
    run = jsonl(out / "runs.jsonl")[0]
    manifest = json.loads((out / "manifests" / f"{KEY}-s0.json").read_text())
    spec = {"threads": 2, "think": 0.5, "mix": tb.DEFAULT_MIX}

    def line(result, rate=5.0, asked=spec):
        ran = {"exit_code": 0, "process_seconds": 1.0, "result": result}
        return ol_compare.run_line(run["method"], run["run_id"], 2, POLICY, 0.2, 0, manifest, ran, None,
                                   KEY, rate, asked, "open", {**LIMITS, "warmup": 0.0})

    result = compare.load_result(out, run)
    again = line(result)
    assert again["valid"] and list(again) == list(run)
    for name in ("hybrid_ol", "oltp_open", "feasibility", "exposure", "b_oltp_summary"):
        assert again[name] == run[name], name

    assert "the run's arrival rate (5) is not the one asked for (2)" in line(result, rate=2.0)["problems"]
    other = line(result, asked={**spec, "think": 15.0})
    assert not other["valid"] and any("b_oltp" in p for p in other["problems"])
    closed = {k: v for k, v in result.items() if k != "hybrid_ol"}
    assert "the run's requests did not arrive open loop" in line(closed)["problems"]
    no_open = {**result, "b_oltp": {k: v for k, v in result["b_oltp"].items() if k != "open"}}
    assert "the run's OLTP transactions did not arrive open loop" in line(no_open)["problems"]
    failed = ol_compare.run_line(run["method"], run["run_id"], 2, POLICY, 0.2, 0, manifest,
                                 {"exit_code": 1, "process_seconds": 1.0, "result": None}, None, KEY, 5.0, spec)
    assert not failed["valid"] and failed["hybrid_ol"] == {
        "rate": 5.0, "first_arrival": 0.0, "streams": 2, "think": 0.5, "oltp_loop": "open", "warmup": 40.0,
    }
    # The same run asked for closed loop: it ran open loop.
    asked_closed = ol_compare.run_line(run["method"], run["run_id"], 2, POLICY, 0.2, 0, manifest,
                                       {"exit_code": 0, "process_seconds": 1.0, "result": result}, None,
                                       KEY, 5.0, spec, "closed")
    assert "the run's OLTP transactions did not run closed loop" in asked_closed["problems"]
    # As task8_compare leaves b_oltp_summary out of a run without output.
    assert "oltp_open" not in failed and "b_oltp_summary" not in failed and failed["problems"] == ["no output"]


@needs_database
def test_resume_runs_nothing_again_and_summarize_rebuilds_the_summary(matrix_run, tmp_path):
    out = matrix_run
    before = (out / "runs.jsonl").read_text()
    summary = (out / "summary.md").read_text()
    again = runner_command(out, "run", *MATRIX, "--methods", ",".join(MATRIX_METHODS), "--resume")
    assert again.returncode == 0, again.stdout[-3000:] + again.stderr[-3000:]
    assert (out / "runs.jsonl").read_text() == before
    assert (out / "summary.md").read_text() == summary

    # Other OLTP settings do not go into the same directory; without --resume nothing is overwritten.
    other = [("0.25" if option == "0.5" else option) for option in MATRIX]
    refused = runner_command(out, "run", *other, "--methods", ",".join(MATRIX_METHODS), "--resume")
    assert refused.returncode != 0 and "was run with oltp" in refused.stderr, refused.stderr[-2000:]
    refused = runner_command(out, "run", *MATRIX, "--methods", ",".join(MATRIX_METHODS))
    assert refused.returncode != 0 and "holds runs" in refused.stderr
    assert (out / "runs.jsonl").read_text() == before

    done = runner_command(tmp_path / "summary", "summarize", str(out))
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    assert (tmp_path / "summary" / "summary.md").read_text() == summary
    assert (tmp_path / "summary" / "sweep.csv").read_text() == (out / "sweep.csv").read_text()
    # Without requests.jsonl the same lines are rebuilt from runs.jsonl and runs/.
    requests = (out / "requests.jsonl").read_text()
    (out / "requests.jsonl").unlink()
    try:
        done = runner_command(tmp_path / "rebuilt", "summarize", str(out))
        assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
        assert (tmp_path / "rebuilt" / "summary.md").read_text() == summary
    finally:
        (out / "requests.jsonl").write_text(requests)


# A small grid with the OLTP transactions closed loop: MATRIX's requests without OLTP and with 2 threads
# that think 0.5 s on average, after the same 2 threads alone.
GRID = ["--workers", "2", "--requests-per-worker", "2", "--policies", POLICY, "--reasoning-seconds", "0.2",
        "--seeds", "0", "--oltp-loop", "closed", "--oltp-think", "0.5"]
GRID_RUN = [*GRID, "--deadline", "120", "--arrival-rate", "5", "--warmup", "0"]
CLOSED_KEY = "w2-priv-d0.2-a5-c2-k0.5"
NONE_KEY = "w2-priv-d0.2-a5-t0"


@pytest.fixture(scope="module")
def grid_run(database, tmp_path_factory):
    pytest.importorskip("dbos._dory_adapter", reason="needs dory-dbos")
    out = tmp_path_factory.mktemp("hybrid_ol_closed") / "grid"
    alone = runner_command(out, "oltp", *GRID, "--oltp-streams", "0,2", "--seconds", "3")
    assert alone.returncode == 0, alone.stdout[-3000:] + alone.stderr[-3000:]
    done = runner_command(out, "run", *GRID_RUN, "--oltp-streams", "0,2", "--methods", ",".join(MATRIX_METHODS))
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    return out


@needs_database
def test_the_oltp_transactions_alone_then_a_grid_with_them_closed_loop(grid_run):
    out = grid_run
    spec = {"threads": 2, "think": 0.5, "mix": tb.DEFAULT_MIX}
    manifest = t8.make_manifest(2, POLICY, 0, 2)

    # Alone: one line (0 threads is no run), the transactions' events and the full summary beside it.
    (alone,) = jsonl(out / "oltp_alone.jsonl")
    assert alone["valid"] and alone["problems"] == [] and alone["config"] == "w2-priv-d0.2-oltp-c2-k0.5"
    assert (alone["streams"], alone["think"], alone["oltp_loop"], alone["seconds_asked"]) == (2, 0.5, "closed", 3.0)
    assert alone["manifest_sha256"] == manifest["sha256"] and alone["rows"]["count"] == 4
    assert alone["b_oltp_summary"]["transactions"] >= 3 and alone["b_oltp_summary"]["failed"] == 0
    assert alone["b_oltp_summary"]["seconds"] == pytest.approx(3.0, abs=1.0)
    assert alone["oltp_closed"]["latency_ms"]["mean"] > 0 and alone["b_oltp_check"] == []
    assert alone["exposure"]["request_seconds"] == pytest.approx(0.8) and alone["exposure"]["max"] > 0
    with gzip.open(out / "runs" / f"oltp-{alone['run_id']}.b_oltp_events.jsonl.gz", "rt") as file:
        assert len([json.loads(text) for text in file]) == alone["b_oltp_summary"]["transactions"]
    assert (out / "runs" / f"oltp-{alone['run_id']}.json.gz").exists()
    assert "OLTP alone: the OLTP transactions" in (out / "oltp_alone.md").read_text()

    runs = jsonl(out / "runs.jsonl")
    assert sorted((r["method"], r["config"]) for r in runs) == sorted(
        (method, key) for method in MATRIX_METHODS for key in (NONE_KEY, CLOSED_KEY)
    )
    requests = jsonl(out / "requests.jsonl")
    for run in runs:
        assert run["valid"] and run["problems"] == [], run["problems"]
        block = run["hybrid_ol"]
        assert (block["rate"], block["requests"], block["warmup"]) == (5.0, 4, 0.0)
        assert run["feasibility"]["arrived"] == 4 and run["manifest_sha256"] == manifest["sha256"]
        mine = [r for r in requests if r["method"] == run["method"] and r["run_id"] == run["run_id"]]
        assert len(mine) == 4 and sum(r["outcome"] == "booked" for r in mine) >= 1
        result = compare.load_result(out, run)
        events_path = out / "runs" / f"{run['method']}-{run['run_id']}.b_oltp_events.jsonl.gz"
        if run["config"] == NONE_KEY:
            # Without OLTP: the requests alone.
            assert (block["streams"], block["think"], block["oltp_loop"]) == (0, None, None)
            assert not {"b_oltp", "b_oltp_summary", "oltp_closed", "oltp_open", "exposure"} & set(run)
            assert "b_oltp" not in result and result["hybrid_ol"]["oltp"] is None and not events_path.exists()
            continue
        assert (block["streams"], block["think"], block["oltp_loop"]) == (2, 0.5, "closed")
        assert run["b_oltp"] == {"ratio": 1.0, **spec} and run["b_oltp_check"] == []
        assert run["oltp_closed"]["latency_ms"]["mean"] > 0 and "oltp_open" not in run
        assert run["exposure"]["request_seconds"] == pytest.approx(0.8)
        # The hybrid's own runner ran: its summary has no open-loop block, and a thread's transactions
        # follow one another.
        assert result["hybrid_ol"]["oltp"] == "closed" and result["b_oltp"]["spec"] == spec
        assert "closed" in result["b_oltp"] and "open" not in result["b_oltp"]
        with gzip.open(events_path, "rt") as file:
            events = [json.loads(text) for text in file]
        assert len(events) == run["b_oltp_summary"]["transactions"] >= 1
        assert {e["outcome"] for e in events} <= {"committed", "skipped"}
        for stream in by_stream(events).values():
            for before, after in zip(stream, stream[1:]):
                assert after["start"] >= before["end"]

    summary = (out / "summary.md").read_text()
    for words in ("OLTP, closed loop: threads that each think", "| alone tpm | of alone |",
                  "Feasible range: 4 requests, private, d 0.2, OLTP closed loop, think 0.5 s",
                  f"| {MATRIX_METHODS[0]}: rate /s | no OLTP | 2 threads |", "OLTP alone"):
        assert words in summary, words
    assert "OLTP, open loop" not in summary and "offered tpm" not in summary
    assert (out / "sweep.csv").read_text().count("\n") == 2 * len(MATRIX_METHODS) + 1
    config = json.loads((out / "config.json").read_text())
    assert config["oltp"] == {"loop": "closed", "streams": [0, 2], "think": 0.5, "mix": tb.DEFAULT_MIX}
    assert config["oltp_alone"]["oltp"]["streams"] == [2] and config["oltp_alone"]["seconds"] == 3.0
    assert sorted(config["orders"]) == sorted([f"{NONE_KEY}-s0", f"{CLOSED_KEY}-s0"])


@needs_database
def test_resume_adds_points_to_a_grid(grid_run, tmp_path):
    out = grid_run
    before = (out / "runs.jsonl").read_text()
    alone = (out / "oltp_alone.jsonl").read_text()
    # One more thread count: only its runs are made.
    more = runner_command(out, "run", *GRID_RUN, "--oltp-streams", "0,1,2", "--methods", ",".join(MATRIX_METHODS),
                          "--resume")
    assert more.returncode == 0, more.stdout[-3000:] + more.stderr[-3000:]
    after = (out / "runs.jsonl").read_text()
    assert after.startswith(before)
    added = [json.loads(text) for text in after[len(before):].splitlines()]
    assert sorted(r["method"] for r in added) == sorted(MATRIX_METHODS)
    assert all(r["valid"] and r["config"] == "w2-priv-d0.2-a5-c1-k0.5" for r in added), [r["problems"] for r in added]
    summary = (out / "summary.md").read_text()
    assert f"| {MATRIX_METHODS[0]}: rate /s | no OLTP | 1 thread | 2 threads |" in summary
    assert (out / "sweep.csv").read_text().count("\n") == 3 * len(MATRIX_METHODS) + 1

    # The other loop does not go into the same directory; the OLTP-alone runs are kept the same way.
    refused = runner_command(out, "run", *[("open" if option == "closed" else option) for option in GRID_RUN],
                             "--oltp-streams", "2", "--methods", ",".join(MATRIX_METHODS), "--resume")
    assert refused.returncode != 0 and "was run with oltp" in refused.stderr, refused.stderr[-2000:]
    refused = runner_command(out, "oltp", *GRID, "--oltp-streams", "2", "--seconds", "3")
    assert refused.returncode != 0 and "holds OLTP-alone runs" in refused.stderr
    again = runner_command(out, "oltp", *GRID, "--oltp-streams", "2", "--seconds", "3", "--resume")
    assert again.returncode == 0, again.stdout[-3000:] + again.stderr[-3000:]
    assert (out / "oltp_alone.jsonl").read_text() == alone
    assert (out / "runs.jsonl").read_text() == after

    # summarize reads the OLTP-alone lines too, and judges again with other limits when asked.
    done = runner_command(tmp_path / "summary", "summarize", str(out))
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    assert (tmp_path / "summary" / "summary.md").read_text() == summary
    done = runner_command(tmp_path / "judged", "summarize", str(out), "--pass-completion", "0.5", "--warmup", "0")
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    assert "Feasible range" in (tmp_path / "judged" / "summary.md").read_text()
    wrong = runner_command(tmp_path / "wrong", "summarize", str(out), "--pass-completion", "2")
    assert wrong.returncode != 0 and "--pass-completion 2" in wrong.stderr


# The grid's requests, entering 6 s after the release beside 2 threads that think 0.05 s.
ENTER_KEY = "w2-priv-d0.2-a5-e6-c2-k0.05"


@needs_database
def test_requests_enter_after_the_oltp_transactions_ran_alone(database, tmp_path):
    pytest.importorskip("dbos._dory_adapter", reason="needs dory-dbos")
    out = tmp_path / "enter"
    methods = MATRIX_METHODS[-2:]  # two methods are enough to see the same arrivals under each
    done = runner_command(
        out, "run", "--workers", "2", "--requests-per-worker", "2", "--policies", POLICY, "--reasoning-seconds", "0.2",
        "--seeds", "0", "--oltp-loop", "closed", "--oltp-think", "0.05", "--oltp-streams", "2", "--deadline", "120",
        "--arrival-rate", "5", "--arrival-start", "6", "--warmup", "0", "--methods", ",".join(methods),
    )
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    manifest = t8.make_manifest(2, POLICY, 0, 2)
    times = ol.arrivals(manifest, 5.0, 6.0)
    assert sorted(times.values()) == [6.0, 6.2, 6.4, 6.6]

    runs = jsonl(out / "runs.jsonl")
    requests = jsonl(out / "requests.jsonl")
    assert sorted(r["method"] for r in runs) == sorted(methods)
    for run in runs:
        assert run["valid"] and run["problems"] == [] and run["config"] == ENTER_KEY, run["problems"]
        block = run["hybrid_ol"]
        assert (block["first_arrival"], block["last_arrival"], block["oltp_loop"]) == (6.0, 6.6, "closed")
        result = compare.load_result(out, run)
        assert result["hybrid_ol"]["first_arrival"] == 6.0
        mine = [r for r in requests if r["method"] == run["method"] and r["run_id"] == run["run_id"]]
        # Every method's requests arrive at the same times, 6 s after the OLTP transactions began.
        assert {r["request_id"]: r["arrival"] for r in mine} == times
        assert all(0 <= r["start"] - r["arrival"] < 1.0 for r in mine)
        assert run["feasibility"]["start"] == 6.0 and run["feasibility"]["arrived"] == 4
        # The OLTP transactions ran alone for those 6 s, and went on beside the requests.
        with gzip.open(ol_compare.events_path(out, run), "rt") as file:
            events = [json.loads(text) for text in file]
        alone = [e for e in events if e["outcome"] != "failed" and e["end"] < 6.0]
        phases = run["oltp_phases"]
        assert phases["alone"]["seconds"] == 6.0 and phases["alone"]["done"] == len(alone) >= 20
        assert phases["requests"]["seconds"] == pytest.approx(0.6) and phases == result["b_oltp"]["phases"]
        assert max(e["end"] for e in events) > 6.6

    summary = (out / "summary.md").read_text()
    assert "| requests from s | tpm before | tpm with requests | of before |" in summary
    assert "Feasible range" not in summary
    with open(out / ol_compare.TIMELINE_FILE) as file:
        rows = list(csv.DictReader(file))
    assert {r["method"] for r in rows} == set(methods) and {r["config"] for r in rows} == {ENTER_KEY}
    for run in runs:
        # The run lasts past 7 s: at least the step from 0 to 5 s, in which no request had arrived.
        mine = [r for r in rows if r["run_id"] == run["run_id"]]
        assert mine and [float(r["second"]) for r in mine] == [5.0 * k for k in range(len(mine))]
        assert {(r["first_arrival"], r["step"], r["oltp_streams"]) for r in mine} == {("6.0", "5.0", "2")}
        assert (mine[0]["arrived"], mine[0]["backlog"]) == ("0", "0") and int(mine[0]["oltp_done"]) >= 20

    # A run from the release in the same directory: another configuration, kept beside it.
    more = runner_command(
        out, "run", "--workers", "2", "--requests-per-worker", "2", "--policies", POLICY, "--reasoning-seconds", "0.2",
        "--seeds", "0", "--oltp-loop", "closed", "--oltp-think", "0.05", "--oltp-streams", "2", "--deadline", "120",
        "--arrival-rate", "5", "--warmup", "0", "--methods", methods[0], "--resume",
    )
    assert more.returncode == 0, more.stdout[-3000:] + more.stderr[-3000:]
    after = jsonl(out / "runs.jsonl")
    assert [r["config"] for r in after] == [ENTER_KEY] * len(methods) + ["w2-priv-d0.2-a5-c2-k0.05"]
    assert after[-1]["oltp_phases"]["alone"] is None and after[-1]["hybrid_ol"]["first_arrival"] == 0.0


# The stage over time in small: the OLTP transactions open loop too (2 streams that each send one every
# 0.05 s: 40 a second), first alone and then with the requests entering 6 s after the release.
OPEN = ["--workers", "2", "--requests-per-worker", "2", "--policies", POLICY, "--reasoning-seconds", "0.2",
        "--seeds", "0", "--oltp-loop", "open", "--oltp-think", "0.05", "--oltp-streams", "2"]
ENTER_OPEN_KEY = "w2-priv-d0.2-a5-e6-t2-k0.05"


@needs_database
def test_requests_enter_beside_open_loop_oltp_transactions(database, tmp_path):
    pytest.importorskip("dbos._dory_adapter", reason="needs dory-dbos")
    out = tmp_path / "enter-open"
    alone = runner_command(out, "oltp", *OPEN, "--seconds", "8")
    assert alone.returncode == 0, alone.stdout[-3000:] + alone.stderr[-3000:]
    done = runner_command(
        out, "run", *OPEN, "--deadline", "120", "--arrival-rate", "5", "--arrival-start", "6", "--warmup", "0",
        "--methods", "long-ssi",
    )
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]

    (line,) = jsonl(out / "oltp_alone.jsonl")
    assert line["valid"] and line["config"] == "w2-priv-d0.2-oltp-t2-k0.05" and line["oltp_loop"] == "open"
    (run,) = jsonl(out / "runs.jsonl")
    assert run["valid"] and run["problems"] == [] and run["config"] == ENTER_OPEN_KEY, run["problems"]
    block = run["hybrid_ol"]
    assert (block["first_arrival"], block["last_arrival"], block["oltp_loop"]) == (6.0, 6.6, "open")
    # The transactions arrive at the same times in both runs, one every 0.025 s from the release, whatever
    # the requests do; those of the first 6 s ran with no request beside them.
    with gzip.open(ol_compare.events_path(out, run), "rt") as file:
        events = [json.loads(text) for text in file]
    with gzip.open(out / "runs" / f"oltp-{line['run_id']}.b_oltp_events.jsonl.gz", "rt") as file:
        events_alone = [json.loads(text) for text in file]
    starts = sorted(e["start"] for e in events)
    assert starts[:240] == sorted(e["start"] for e in events_alone)[:240] == [round(k * 0.025, 6) for k in range(240)]
    phases = run["oltp_phases"]
    assert phases["alone"]["seconds"] == 6.0 and 200 <= phases["alone"]["done"] <= 240
    assert run["oltp_open"]["offered"] == len(events) > 240

    # timeline.csv: the run and the run alone, step by step; before the requests enter they did the same.
    with open(out / ol_compare.TIMELINE_FILE) as file:
        rows = list(csv.DictReader(file))
    assert {r["method"] for r in rows} == {"long-ssi", ol_compare.ALONE_METHOD}
    assert {(r["oltp_loop"], r["oltp_streams"], r["oltp_think"]) for r in rows} == {("open", "2", "0.05")}
    first = {r["method"]: int(r["oltp_done"]) for r in rows if float(r["second"]) == 0.0}
    assert 180 <= first["long-ssi"] <= 200 and 180 <= first[ol_compare.ALONE_METHOD] <= 200
    summary = (out / "summary.md").read_text()
    assert "| requests from s | tpm before | tpm with requests | of before |" in summary


@needs_database
def test_requests_on_a_ramp_with_relaxed_durability(database, tmp_path):
    pytest.importorskip("dbos._dory_adapter", reason="needs dory-dbos")
    out = tmp_path / "climb"
    # 4, 8 and 12 requests in levels of 4 s, each on a date of its own; a request takes 0.8 s.
    done = runner_command(
        out, "run", "--workers", "8", "--requests-per-worker", "3", "--policies", POLICY, "--reasoning-seconds", "0.2",
        "--seeds", "0", "--deadline", "120", "--oltp-streams", "0", "--arrival-ramp", "1,2,3", "--ramp-seconds", "4",
        "--durability", "relaxed", "--methods", "long-ssi",
    )
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    (run,) = jsonl(out / "runs.jsonl")
    assert run["valid"] and run["problems"] == [] and run["config"] == "w8-priv-d0.2-ar1-3x4-t0", run["problems"]
    block = run["hybrid_ol"]
    assert (block["rate"], block["ramp"], block["requests"]) == (2.0, {"rates": [1.0, 2.0, 3.0], "seconds": 4.0}, 24)
    assert block["durability"] == {"asked": "relaxed", "database": "FORCED" if MSSQL else "off"}
    assert run["outcomes"] == {"booked": 24} and run["feasibility"] is None
    levels = run["ramp"]["levels"]
    assert [(l["second"], l["rate"], l["arrived"]) for l in levels] == [(0.0, 1.0, 4), (4.0, 2.0, 8), (8.0, 3.0, 12)]
    # Every request is booked: in a level of the ramp, or after it (SQL Server's first requests take seconds,
    # and under its update locks the requests wait for one another).
    assert sum(l["completed"] for l in levels) + levels[-1]["in_progress"] == 24
    assert all(l["completed"] == l["booked"] and (l["timed_out"], l["failed"]) == (0, 0) for l in levels)
    if not MSSQL:
        assert sum(l["completed"] for l in levels) >= 20 and levels[0]["completed"] >= 3
    requests = jsonl(out / "requests.jsonl")
    assert sorted(round(r["arrival"], 6) for r in requests) == [
        round(level * 4.0 + number / rate, 6)
        for level, rate in enumerate((1.0, 2.0, 3.0)) for number in range(int(rate * 4))
    ]
    summary = (out / "summary.md").read_text()
    assert "| from s | rate /min | arrived | completed | completed /min |" in summary
    assert "Feasible range" not in summary
    # The next run's reset takes the setting away: a database from the template has the server's.
    import sqlalchemy as sa

    t8.reset_business_database()
    engine = sa.create_engine(t8.database_url(t8.TASK8_DATABASE))
    try:
        with engine.connect() as conn:
            if MSSQL:
                query = "SELECT delayed_durability_desc FROM sys.databases WHERE name = DB_NAME()"
            else:
                query = "SHOW synchronous_commit"
            assert str(conn.exec_driver_sql(query).scalar_one()) == ("DISABLED" if MSSQL else "on")
    finally:
        engine.dispose()
