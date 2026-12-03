"""
hybrid-ol (premise_bench.task8_hybrid_ol, task8_hybrid_ol_method,
task8_hybrid_ol_compare): the hybrid Task 8 with both loads open loop.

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
  count from the arrival, the records are task 8's with arrival;
- install() and uninstall(): task8_common.run_workers replaced and put back;
- the runner's stages, options and keys.

With a database, PostgreSQL (TAU2_POSTGRES_*) or, with TASK8_DATABASE_URL
naming one, SQL Server, in a database of their own (TASK8_DATABASE,
tau2_task8_hybrid_ol_test) whose template they build the first time:

- the open runner on task 8's workload, and task8_b_oltp's checks after it;
- a small matrix through the runner, each method in a process of its own:
  every run valid, every method given the same arrivals (requests and
  OLTP transactions), --resume, summarize.

From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m pytest -q tests/test_task8_hybrid_ol.py
"""

from __future__ import annotations

import gzip
import json
import os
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
        "rate": RATE, "requests": 8, "last_arrival": round(LAST, 6), "max_in_flight": 8,
        "start_lag_seconds": outcome["hybrid_ol"]["start_lag_seconds"],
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


def test_a_run_has_at_most_as_many_requests_as_the_pools_serve():
    many = t8.make_manifest(17, "private", seed=0, requests_per_worker=3)
    with pytest.raises(ValueError, match="51 requests: an open-loop run has at most 48"):
        ol.open_workers(many, lambda req: t8.ended(req, "booked", ""), RATE)


def test_install_replaces_run_workers_in_this_process_and_uninstall_puts_it_back():
    original = t8.run_workers
    assert original is not ol.run_workers
    with pytest.raises(RuntimeError, match="not installed"):
        ol.run_workers(MANIFEST, lambda req: t8.ended(req, "booked", ""))
    with pytest.raises(ValueError, match="is not set"):
        ol.install(environ={})
    assert t8.run_workers is original

    ol.install(environ={ol.RATE_ENV: "80"})
    try:
        assert t8.run_workers is ol.run_workers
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
        "oltp": {"streams": 16, "think": 15.0, "mix": tb.DEFAULT_MIX},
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
        [8], ["private"], [0.4], 8
    )

    # The command line's over the stage's: the rate is a setting like any other.
    swept = chosen("--stage", "hybrid-ol-skew", "--arrival-rate", "0.4,0.8,1.6", "--policies", "hotspot:1",
                   "--oltp-streams", "32", "--oltp-think", "7.5", "--methods", "plain,dory-facts")
    assert swept["arrival_rates"] == [0.4, 0.8, 1.6] and swept["policies"] == ["hotspot:1"]
    assert swept["oltp"] == {"streams": 32, "think": 7.5, "mix": tb.DEFAULT_MIX}
    assert swept["methods"] == ["plain", "dory-facts"]

    # Without a stage: the streams default to the workers, the think time to 15 s.
    free = chosen("--workers", "4,8", "--policies", "private", "--arrival-rate", "2")
    assert free["oltp"] == {"streams": None, "think": 15.0, "mix": tb.DEFAULT_MIX}
    assert [ol_compare.streams_of(free["oltp"], w) for w in free["workers"]] == [4, 8]
    assert ol_compare.oltp_spec(free["oltp"], 8) == {"threads": 8, "think": 15.0, "mix": tb.DEFAULT_MIX}
    assert free["requests_per_worker"] == 3
    real = ol_compare.resolved(ol_compare.make_parser().parse_args(
        ["run", "--workers", "16", "--policies", "private", "--arrival-rate", "2.3"]
    ))
    assert real.deadline == t8.DEADLINE_SECONDS

    for options, words in [
        (["--workers", "4", "--policies", "private"], "give --stage or --arrival-rate"),
        (["--stage", "hybrid-ol-smoke", "--arrival-rate", "0"], "--arrival-rate: arrival rate '0'"),
        (["--stage", "hybrid-ol-smoke", "--arrival-rate", "fast"], "--arrival-rate: arrival rate 'fast'"),
        (["--workers", "17", "--policies", "private", "--arrival-rate", "1"], "at most 48 requests"),
        (["--workers", "24", "--requests-per-worker", "2", "--policies", "private", "--arrival-rate", "1",
          "--oltp-streams", "0"], "--oltp-streams 0"),
        (["--stage", "hybrid-ol-smoke", "--oltp-think", "0"], "--oltp-think 0"),
        (["--stage", "hybrid-ol-smoke", "--methods", "saga"], "unknown method saga"),
    ]:
        with pytest.raises(SystemExit, match=words):
            chosen(*options)
    # 24 x 2 is 48 requests: allowed.
    assert chosen("--workers", "24", "--requests-per-worker", "2", "--policies", "private",
                  "--arrival-rate", "1")["workers"] == [24]


def test_keys_carry_the_rate_the_streams_and_the_think_time():
    assert ol_compare.config_key(16, "hotspot:0.9", 5.0, 0.8, 16, 15.0, "scripted") == "w16-h0.9-d5-a0.8-t16-k15"
    assert ol_compare.config_key(16, "hotspot:1", 0.0, 2.3, 16, 15.0, "real") == "w16-h1-d0-a2.3-t16-k15-real"
    assert ol_compare.config_key(8, "private", 5.0, 0.4, 8, 7.5, "fake") == "w8-priv-d5-a0.4-t8-k7.5-fake"
    # The closed loop's keys are task8_compare's own, and not touched.
    assert compare.config_key(16, "hotspot:0.9", 5.0, b_oltp_ratio=1.0, b_oltp_think=15.0) == "w16-h0.9-d5-r1-k15"
    assert ol_compare.METHODS is not compare.METHODS
    with ol_compare.launcher_methods():
        assert compare.METHODS is ol_compare.METHODS
    assert compare.METHODS is not ol_compare.METHODS
    assert all(module == "premise_bench.task8_hybrid_ol_method" for module, _ in ol_compare.METHODS.values())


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


# A small matrix: 2 x 2 requests, each on a date of its own, one arriving every 0.2 s; 2 streams with a
# transaction every 0.5 s each, so one OLTP transaction every 0.25 s on one of the four dates. (On one date
# the long transaction, which takes 0.8 s here, would never get through on PostgreSQL: the row changes four
# times a second, at a fixed rate.)
POLICY = "private"
MATRIX = ["--workers", "2", "--requests-per-worker", "2", "--policies", POLICY, "--reasoning-seconds", "0.2",
          "--seeds", "0", "--deadline", "120", "--arrival-rate", "5", "--oltp-streams", "2", "--oltp-think", "0.5"]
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
    for words in ("| method | requests | policy |", "| offered tpm | done tpm | unfinished |", "Both loads are open loop, sent at a fixed rate."):
        assert words in summary, words
    assert (out / "sweep.csv").read_text().count("\n") == len(MATRIX_METHODS) + 1
    config = json.loads((out / "config.json").read_text())
    assert config["arrival_rates"] == [5.0] and config["oltp"] == {"streams": 2, "think": 0.5, "mix": tb.DEFAULT_MIX}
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
                                   KEY, rate, asked)

    result = compare.load_result(out, run)
    again = line(result)
    assert again["valid"] and again["hybrid_ol"] == run["hybrid_ol"] and again["oltp_open"] == run["oltp_open"]
    assert list(again) == list(run)

    assert "the run's arrival rate (5) is not the one asked for (2)" in line(result, rate=2.0)["problems"]
    other = line(result, asked={**spec, "think": 15.0})
    assert not other["valid"] and any("b_oltp" in p for p in other["problems"])
    closed = {k: v for k, v in result.items() if k != "hybrid_ol"}
    assert "the run's requests did not arrive open loop" in line(closed)["problems"]
    no_open = {**result, "b_oltp": {k: v for k, v in result["b_oltp"].items() if k != "open"}}
    assert "the run's OLTP transactions did not arrive open loop" in line(no_open)["problems"]
    failed = ol_compare.run_line(run["method"], run["run_id"], 2, POLICY, 0.2, 0, manifest,
                                 {"exit_code": 1, "process_seconds": 1.0, "result": None}, None, KEY, 5.0, spec)
    assert not failed["valid"] and failed["hybrid_ol"] == {"rate": 5.0, "streams": 2, "think": 0.5}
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
