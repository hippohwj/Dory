"""
hybrid-ol: the hybrid Task 8 (task 8's agents with b_oltp's OLTP
transactions beside them, on the same database) with the agents' requests
open loop: they are sent at a fixed rate, a fixed number per unit of
time, so when one arrives is set by the settings alone, never by when the
ones before it ended. The OLTP transactions beside them are either closed
loop, as in the hybrid (b_oltp's own runner, unchanged: threads that think,
run a transaction and think again), or open loop too, sent at a fixed
rate (OpenRunner).

Everything of it is in new files; the hybrid as it was (b_oltp.py,
task8_b_oltp.py, task8_common.run_workers, task8_compare and its b_oltp
stages) is not changed and runs as before. install() points
task8_common.run_workers at this module's in the running process only, as
task8_history and task8_correctness do; task8_hybrid_ol_method installs
and then runs a method's unchanged module, and task8_hybrid_ol_compare is
the runner.

The agents' requests

- The manifest is task 8's (task8_common.make_manifest), so a point has
  the requests, dates and groups the closed loop has; worker_id and
  task_number only name a request. A run has up to as many requests as
  the fixtures hold (160).
- The requests arrive in the order (task_number, worker_id), the order in
  which the closed loop roughly starts them, at a fixed rate: `rate`
  requests a second, one every 1 / rate seconds, the first at the release
  (arrivals()), or `start` seconds after it: the OLTP transactions, which
  begin at the release, then run alone until the requests enter, and the
  run shows what the requests do to them over time (timeline()).
- Or the rate rises in levels within one run (a ramp: a level lasts a
  number of seconds and sends one request every 1 / rate seconds from its
  begin, and the ramp sends as many requests as the manifest has), to see
  where the requests a method completes stop following the rate.
  request_levels() has such a run level by level.
- A request starts at its arrival whatever else is running, as long as
  fewer than task8_common.MAX_WORKERS (48, which the pools are sized for)
  are in flight; past that it waits its turn, in arrival order, and the
  wait is inside its latency and its deadline.
- A request's deadline counts from its arrival, and so does its latency
  (end - arrival). Its record is task 8's with `arrival` added; `start`
  is when it really started.

Whether a run kept up (feasibility): of the requests that arrived after
the warm-up, the share that completed (booked or rejected, not timed out
or failed) and how fast the backlog (arrived - ended) grew while requests
arrived. A run passes when the share is at least 99% and the backlog grows
by at most 5% of the arrival rate. The warm-up counts from the first
arrival.

The OLTP transactions, closed loop: task8_b_oltp.prepare's runner as the
hybrid uses it, released with the requests and stopped when the last one
ends. Its summary gets `closed`: the average and P95 latency.

The OLTP transactions, open loop (OpenRunner)

- The settings are b_oltp's: threads, think and mix. A thread is now an
  arrival stream that sends one transaction every think seconds, and the
  streams send in turn, so the transactions arrive at a fixed rate: one
  every think / threads seconds, the first at the release (16 streams
  and 15 s: 64 a minute). Stream i's k-th transaction is drawn (kind,
  row, parameters) from the random sequences b_oltp's thread i uses: with
  one seed it is the transaction the closed loop's thread i runs k-th,
  and it arrives at the same time under every method.
- One thread, the dispatcher, hands each transaction to its row at its
  arrival. A row has a queue, a thread and a connection of its own: its
  transactions run one at a time in the order they arrived, so, as in
  b_oltp, two OLTP transactions never conflict with each other, and one
  never waits for a thread or a connection. A row whose transaction waits
  for an agent's lock holds up only its own queue.
- A transaction is b_oltp's (b_oltp.transaction: 40001 and 40P01 retried
  three times) on task8_b_oltp's workload.
- Stop (when the last request ends): no more arrivals, a running
  transaction completes, and what is still queued is not executed but
  recorded as `unfinished`.
- With `oltp_seconds` (TASK8_HYBRID_OL_OLTP_SECONDS) the transactions
  arrive for that long, no longer and no shorter: the ones that arrived
  still run, in their rows' order, until the stop, so a run's requests
  that are still under way after the measured time end with no new
  transaction beside them, and the stop waits for the last arrival when
  the last request ends before it.
- Latency is end - planned arrival: the wait in the row's queue, lock
  waits and retries included; an unfinished transaction counts with the
  time it had waited at the stop. A late dispatcher cannot shorten it,
  and each event records how late it was (lag).

Records. An open-loop OLTP event has b_oltp's fields: thread (the stream),
sequence, kind, row, start (the planned arrival), end, lock_wait (arrival
to the transaction's begin), outcome (also `unfinished`), retries,
sqlstate, params and the workload's own; and lag and ahead (the row's
transactions in the system when it arrived). The run's b_oltp summary
keeps b_oltp's fields, over the transactions that ran, so task8_b_oltp's
check and task8_compare's lines read it as they read the closed loop's,
and adds `open`: offered and offered_tpm (the arrivals), unfinished,
latency_ms (mean and p95 over every arrival), queue_ms, queue_max and
lag_ms. The run adds `hybrid_ol`: the rate, the requests, the first and
the last arrival, the most requests in flight and their limit, how many
waited for a turn, how late the requests started, the OLTP loop, and,
with OLTP transactions, how many were done a minute before the first
arrival and from it to the last (oltp_phases()).

OLTP alone (oltp_alone): the OLTP transactions of a manifest for a given
time with no request beside them, to learn what a number of threads
writes per minute and per row before a hybrid run.

The measured time (measured): a run at fixed rates is read in a window,
from the end of the warm-up for a given time: the requests that completed
in it a minute and the OLTP transactions done in it a second (the pair a
point of a throughput plane has), what became of the requests that
arrived in it, both backlogs at its begin and end, and how long the
requests' own database transactions were open (watch_transactions: every
transaction on the business database but the OLTP runner's, from
SQLAlchemy's begin to its commit or rollback).

Relaxed durability (relax_durability): the run's business database with
commits that do not wait for the log's flush, so the disk's flush rate is
not what a run measures. The OLTP transactions alone set it after the
reset; a method's run sets it there too (install() then also points
task8_common.prepare_business_database at this module's).

Natively compiled procedures (procedures; TASK8_HYBRID_OL_PROCEDURES=1 in a
method's process): on SQL Server's memory-optimized tables the open loop's
OLTP transactions may run as natively compiled procedures, the interface
SQL Server has for short transactions on such tables (create_procedures
makes them in the business database after its reset, which takes them away
again). A transaction is then one call of its procedure on a cursor its
row's connection keeps, in autocommit: one round trip, the procedure's
atomic block the transaction, SERIALIZABLE as the tables' views make every
other statement. It does what task8_b_oltp's transaction of its kind does
(seat_hold and ops_retime; price_change has no procedure), with the same
outcome and the same state kept, and a conflict is retried as b_oltp
retries it (procedure_transaction). The run's hybrid_ol, and the OLTP
transactions alone's result, say so ("oltp_procedures": true).
"""

from __future__ import annotations

import collections
import contextlib
import dataclasses
import json
import math
import os
import queue
import random
import threading
import time
import weakref
from typing import Any, Callable, Hashable, Iterator

import sqlalchemy as sa

from premise_bench import b_oltp
from premise_bench import task8_b_oltp
from premise_bench import task8_common as common


RATE_ENV = "TASK8_HYBRID_OL_RATE"
OLTP_ENV = "TASK8_HYBRID_OL_OLTP"
START_ENV = "TASK8_HYBRID_OL_START"
RAMP_ENV = "TASK8_HYBRID_OL_RAMP"  # the requests' ramp, JSON: {"rates": [requests a second, ...], "seconds": S}
DURABILITY_ENV = "TASK8_HYBRID_OL_DURABILITY"  # relaxed: the run database's commits do not wait for the flush
OLTP_SECONDS_ENV = "TASK8_HYBRID_OL_OLTP_SECONDS"  # the open loop's transactions arrive for this long only
PROCEDURES_ENV = "TASK8_HYBRID_OL_PROCEDURES"  # 1: the open loop's transactions as natively compiled procedures
OLTP_PROCESS_ENV = "TASK8_HYBRID_OL_OLTP_PROCESS"  # 1: a process of its own sends the open loop's transactions
OLTP_LOOPS = ("open", "closed")
# How a commit of the OLTP-alone runs' database ends: "full" waits for the log's flush, as every other run
# does; "relaxed" does not (relax_durability), which takes the disk's flush rate out of what a run measures.
DURABILITIES = ("full", "relaxed")

# A request completed when it ended with task 8's own answer; a timed-out or failed one did not.
COMPLETED = ("booked", "rejected")
PASS_COMPLETION = 0.99  # the share of the requests after the warm-up that must complete
# The most the backlog may grow, as a share of the arrival rate. With some 140 judged requests one
# request more or less in the backlog is 0.7%, and runs that kept up measured up to 2%; a run that
# fell behind measured about 10%.
PASS_BACKLOG_GROWTH = 0.05
BACKLOG_STEP = 5.0  # seconds between two backlog samples
WAITED_SECONDS = 0.1  # a request that started this much after its arrival waited for a turn


# ============================================================
# The agents' arrivals
# ============================================================

def check_rate(rate: Any) -> float:
    """The agents' arrival rate, requests a second; ValueError says what is wrong."""

    try:
        value = float(rate)
    except (TypeError, ValueError):
        raise ValueError(f"arrival rate {rate!r}: a positive number of requests a second") from None
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"arrival rate {rate!r}: a positive number of requests a second")
    return value


def rate_from_env(environ: Any = os.environ) -> float:
    given = environ.get(RATE_ENV)
    if given is None:
        raise ValueError(f"{RATE_ENV} is not set: the agents' arrival rate, requests a second")
    return check_rate(given)


def check_loop(loop: Any) -> str:
    """The OLTP transactions' loop: open (a fixed rate) or closed (b_oltp's threads)."""

    if loop not in OLTP_LOOPS:
        raise ValueError(f"OLTP loop {loop!r}: one of {', '.join(OLTP_LOOPS)}")
    return loop


def loop_from_env(environ: Any = os.environ) -> str:
    """TASK8_HYBRID_OL_OLTP, or open: the loop the family began with."""

    return check_loop(environ.get(OLTP_ENV, "open"))


def check_start(start: Any) -> float:
    """The first arrival, seconds after the release: 0 or more."""

    try:
        value = float(start)
    except (TypeError, ValueError):
        raise ValueError(f"the first arrival {start!r}: seconds after the release, 0 or more")
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"the first arrival {start!r}: seconds after the release, 0 or more")
    return value


def check_oltp_seconds(seconds: Any) -> float | None:
    """How long the open loop's OLTP transactions arrive, s after the release; None: until the last request ends."""

    if seconds is None or seconds == "":
        return None
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        raise ValueError(f"the OLTP transactions' arrival time {seconds!r} is not a number")
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"the OLTP transactions' arrival time must be positive, got {seconds!r}")
    return value


def start_from_env(environ: Any = os.environ) -> float:
    """The first arrival from TASK8_HYBRID_OL_START; at the release without it."""

    return check_start(environ.get(START_ENV) or 0.0)


def arrival_order(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """The requests in the order they arrive: every worker's first task, then the second, ..."""

    return sorted(manifest["requests"], key=lambda r: (r["task_number"], r["worker_id"]))


def arrivals(
    manifest: dict[str, Any], rate: float, start: float = 0.0, ramp: tuple[list[float], float] | None = None
) -> dict[str, float]:
    """
    Each request's arrival, seconds after the release: a fixed `rate`
    requests a second, one every 1 / rate seconds, the first `start`
    seconds after the release (so every manifest of that size has the
    same arrival times). With a `ramp` (the levels' rates and a level's
    seconds) the rate rises a level at a time from `start` on
    (ramp_arrivals), and the ramp must send as many requests as the
    manifest has; `rate` is then only the run's average (ramp_rate).
    """

    rate, start = check_rate(rate), check_start(start)
    requests = arrival_order(manifest)
    if ramp is None:
        return {req["request_id"]: start + number / rate for number, req in enumerate(requests)}
    times = list(ramp_arrivals(*check_ramp(*ramp)))
    if len(times) != len(requests):
        raise ValueError(f"the ramp sends {len(times)} requests, the manifest has {len(requests)}")
    return {req["request_id"]: start + at for req, at in zip(requests, times)}


def ramp_from_env(environ: Any = os.environ) -> tuple[list[float], float] | None:
    """The requests' ramp from TASK8_HYBRID_OL_RAMP (JSON with rates and seconds); None without it."""

    given = environ.get(RAMP_ENV)
    if not given:
        return None
    try:
        spec = json.loads(given)
        return check_ramp(spec["rates"], spec["seconds"])
    except (ValueError, KeyError, TypeError):
        raise ValueError(f"{RAMP_ENV} {given!r}: JSON with rates (requests a second) and seconds") from None


# ============================================================
# Whether a run kept up
# ============================================================

def backlog(records: list[dict[str, Any]], at: float) -> int:
    """The requests that had arrived at `at` (seconds after the release) and had not ended."""

    return sum(1 for r in records if r["arrival"] <= at) - sum(1 for r in records if r["end"] <= at)


def backlog_samples(records: list[dict[str, Any]], start: float, stop: float, step: float) -> list[tuple[float, int]]:
    """The backlog every `step` seconds from start to stop."""

    samples, number = [], 0
    while (at := start + number * step) <= stop + 1e-9:
        samples.append((round(at, 6), backlog(records, at)))
        number += 1
    return samples


def slope(points: list[tuple[float, float]]) -> float | None:
    """The least-squares slope of y over x; None with fewer than three points."""

    if len(points) < 3:
        return None
    mean_x = sum(x for x, _ in points) / len(points)
    mean_y = sum(y for _, y in points) / len(points)
    spread = sum((x - mean_x) ** 2 for x, _ in points)
    if spread == 0:
        return None
    return sum((x - mean_x) * (y - mean_y) for x, y in points) / spread


def feasibility(
    records: list[dict[str, Any]],
    rate: float,
    warmup: float,
    completion: float = PASS_COMPLETION,
    growth: float = PASS_BACKLOG_GROWTH,
    step: float = BACKLOG_STEP,
    start: float = 0.0,
) -> dict[str, Any]:
    """
    Whether a run kept up with its requests. Of the requests that arrived
    `warmup` seconds after the first arrival (`start` seconds after the
    release) or later: how many completed (COMPLETED), and the slope of
    the backlog, sampled every `step` seconds from the warm-up's end to
    the last arrival (later the backlog only drains). pass: the completed
    share is at least `completion` and the slope at most `growth` x rate
    requests a second; None when no request arrived after the warm-up or
    the samples are fewer than three (the run is too short to judge), with
    `why` saying what failed.
    """

    begin = start + warmup
    arrived = [r for r in records if r["arrival"] >= begin]
    completed = [r for r in arrived if r["outcome"] in COMPLETED]
    last = max((r["arrival"] for r in records), default=0.0)
    samples = backlog_samples(records, begin, last, step) if arrived else []
    grown = slope([(at, float(count)) for at, count in samples])
    limit = growth * rate
    share = len(completed) / len(arrived) if arrived else None
    why = []
    if share is not None and share < completion:
        why.append(f"completed {share:.1%} of {len(arrived)}, under {completion:.0%}")
    if grown is not None and grown > limit:
        why.append(f"backlog grew {grown:.4f} requests/s, over {limit:.4f}")
    counts = [count for _, count in samples]
    return {
        "warmup": warmup,
        "start": start,
        "window": [round(begin, 6), round(last, 6)],
        "arrived": len(arrived),
        "completed": len(completed),
        "completion": None if share is None else round(share, 4),
        "backlog": {
            "samples": len(samples),
            "first": counts[0] if counts else None,
            "last": counts[-1] if counts else None,
            "max": max(counts, default=None),
            "mean": round(sum(counts) / len(counts), 3) if counts else None,
            "slope": None if grown is None else round(grown, 6),
        },
        "limits": {"completion": completion, "backlog_growth": growth, "backlog_slope": round(limit, 6)},
        "pass": None if share is None or grown is None else not why,
        "why": why,
    }


def exposure(rows: dict[str, Any], manifest: dict[str, Any], request_seconds: float | None) -> dict[str, Any] | None:
    """
    How often a request's row is written by the OLTP transactions while the
    request runs: the row's committed writes a second (rows: b_oltp's
    summary rows, by date) times request_seconds, the time a request takes
    without conflicts. mean is over the manifest's requests, max the
    hottest row's. None without a request time.
    """

    if not request_seconds or request_seconds <= 0:
        return None
    rates = [float((rows.get(req["date"]) or {}).get("lambda") or 0.0) for req in manifest["requests"]]
    if not rates:
        return None
    return {
        "request_seconds": request_seconds,
        "mean": round(sum(rates) / len(rates) * request_seconds, 4),
        "max": round(max(rates) * request_seconds, 4),
    }


# ============================================================
# A run over time
# ============================================================

# An OLTP transaction is done when it ran to its own end, committed or skipped (b_oltp's tpm counts these).
NOT_DONE = ("failed", "unfinished")


def oltp_phases(events: list[dict[str, Any]], first: float, last: float) -> dict[str, Any]:
    """
    The OLTP transactions done before the requests enter and while they
    arrive, by their end: `alone` from the release to the first arrival
    (None when the requests arrive from the release) and `requests` from
    the first arrival to the last (None with one arrival), each with its
    seconds, the transactions done in it and per minute; `share` is the
    second's per minute as a share of the first's.
    """

    def phase(since: float, until: float) -> dict[str, Any] | None:
        seconds = until - since
        if seconds <= 0:
            return None
        done = sum(1 for e in events if e["outcome"] not in NOT_DONE and since <= e["end"] < until)
        return {"seconds": round(seconds, 6), "done": done, "tpm": round(done * 60.0 / seconds, 3)}

    alone, beside = phase(0.0, first), phase(first, last)
    share = round(beside["tpm"] / alone["tpm"], 4) if alone and beside and alone["tpm"] > 0 else None
    return {"alone": alone, "requests": beside, "share": share}


def timeline(
    events: list[dict[str, Any]], records: list[dict[str, Any]], step: float, until: float
) -> list[dict[str, Any]]:
    """
    A run in steps of `step` seconds from the release to `until` (whole
    steps only, so the last one is not a short one): per step, `second`
    (its begin), the OLTP transactions done in it and those that failed
    (by their end), the requests that arrived, ended and completed in it,
    and the backlog at its end (arrived by then and not ended).
    """

    if step <= 0:
        raise ValueError(f"a step of {step!r} seconds: more than 0")
    steps = int(math.floor(until / step + 1e-9))
    rows = [
        {"second": round(number * step, 6), "oltp_done": 0, "oltp_failed": 0, "arrived": 0, "ended": 0,
         "completed": 0, "backlog": 0}
        for number in range(steps)
    ]

    def count(at: float, name: str) -> None:
        number = int(at // step)
        if 0 <= number < steps:
            rows[number][name] += 1

    for event in events:
        if event["outcome"] == "failed":
            count(event["end"], "oltp_failed")
        elif event["outcome"] not in NOT_DONE:
            count(event["end"], "oltp_done")
    for record in records:
        count(record["arrival"], "arrived")
        count(record["end"], "ended")
        if record["outcome"] in COMPLETED:
            count(record["end"], "completed")
    waiting = 0
    for row in rows:
        waiting += row["arrived"] - row["ended"]
        row["backlog"] = waiting
    return rows


def _spread(values: list[float], scale: float = 1.0, digits: int = 3) -> dict[str, float | None]:
    """The mean, P95, P99 and largest of the values, times scale."""

    def of(value: float | None) -> float | None:
        return None if value is None else round(value * scale, digits)

    return {
        "mean": of(sum(values) / len(values) if values else None),
        "p95": of(b_oltp.quantile(values, 0.95)),
        "p99": of(b_oltp.quantile(values, 0.99)),
        "max": of(max(values, default=None)),
    }


def measured(
    records: list[dict[str, Any]],
    events: list[dict[str, Any]] | None,
    begin: float,
    end: float,
    transactions: list[list[Any]] | None = None,
) -> dict[str, Any]:
    """
    A run in its measured time, from `begin` to `end` seconds after the
    release (begin included, end not).

    requests: how many arrived in it; how many ended in it, by outcome;
    those completed in it (booked or rejected) and those booked, a minute;
    of the ones that arrived in it, whenever they ended, the shares that
    completed and that timed out, their latency from the arrival to the
    end (s: mean, P95, P99, max; a request that timed out counts the time
    until it gave up) and the completed ones' alone; the backlog (arrived
    and not ended) at the begin and at the end and its growth a second.

    oltp (with events, a run's OLTP events): the transactions that arrived
    in it, a second too; those done in it (ran to their end: committed, or
    a hold that found no seats), a second too, and how many of them
    committed; those that failed in it; of the ones that arrived in it,
    the latency (ms, from the planned arrival; one left unfinished counts
    the time it had waited) and how many were left unfinished; of the ones
    done in it, whenever they arrived, the latency (done_latency_ms: from
    the planned arrival to the end); of the ones that arrived in it, the
    latency until the measured time's end at the most (capped_latency_ms),
    which holds the ones still queued then, as done_latency_ms does not, and
    does not grow with what the run does afterwards, as latency_ms does; the
    backlog at the begin and at the end and its growth a second. Runs are
    compared by what was done in the measured time, the done ones' latency
    too: every run has both loads for all of it, while what a run does after
    it depends on how long its last requests take (a run whose requests time
    out goes on and runs more of its queue than one whose requests ended at
    once, which leaves it unfinished). Where fewer are done than arrive the
    backlog grows for as long as the run lasts, and no latency is a steady
    one: the done ones' is then short where few are done, the capped one
    shows the queue.

    transactions (with the run's transaction log, [begin, ms, how it
    ended] each): the requests' database transactions that began in it:
    how many, how many committed and rolled back, and how long they were
    open (ms: mean, P95, P99, max), those of the two ends apart too.
    """

    if not end > begin >= 0:
        raise ValueError(f"the measured time from {begin!r} to {end!r} s: the end after the begin")
    seconds = end - begin

    def inside(at: float) -> bool:
        return begin <= at < end

    arrived = [r for r in records if inside(r["arrival"])]
    ended = collections.Counter(r["outcome"] for r in records if inside(r["end"]))
    completed = sum(ended[outcome] for outcome in COMPLETED)
    waiting = (backlog(records, begin), backlog(records, end))
    result: dict[str, Any] = {
        "begin": begin,
        "end": end,
        "requests": {
            "arrived": len(arrived),
            "ended": dict(sorted(ended.items())),
            "completed": completed,
            "completed_per_minute": round(completed * 60 / seconds, 4),
            "booked_per_minute": round(ended["booked"] * 60 / seconds, 4),
            "completion": round(sum(1 for r in arrived if r["outcome"] in COMPLETED) / len(arrived), 4)
            if arrived else None,
            "timed_out_share": round(sum(1 for r in arrived if r["outcome"] == "timed_out") / len(arrived), 4)
            if arrived else None,
            "latency_s": _spread([r["end"] - r["arrival"] for r in arrived]),
            "completed_latency_s": _spread([r["end"] - r["arrival"] for r in arrived if r["outcome"] in COMPLETED]),
            "backlog": {
                "begin": waiting[0], "end": waiting[1], "growth_per_second": round((waiting[1] - waiting[0]) / seconds, 6),
            },
        },
    }
    if events is not None:
        sent = [e for e in events if inside(e["start"])]
        done = [e for e in events if e["outcome"] not in NOT_DONE and inside(e["end"])]

        def queued(at: float) -> int:  # an unfinished transaction never ended
            return sum(1 for e in events if e["start"] <= at) - sum(
                1 for e in events if e["outcome"] != "unfinished" and e["end"] <= at
            )

        queue = (queued(begin), queued(end))
        result["oltp"] = {
            "arrived": len(sent),
            "arrived_per_second": round(len(sent) / seconds, 3),
            "done": len(done),
            "done_per_second": round(len(done) / seconds, 3),
            "committed": sum(1 for e in done if e["outcome"] == "committed"),
            "failed": sum(1 for e in events if e["outcome"] == "failed" and inside(e["end"])),
            "unfinished": sum(1 for e in sent if e["outcome"] == "unfinished"),
            "latency_ms": _spread([e["end"] - e["start"] for e in sent], 1000.0),
            "done_latency_ms": _spread([e["end"] - e["start"] for e in done], 1000.0),
            "capped_latency_ms": _spread([min(e["end"], end) - e["start"] for e in sent], 1000.0),
            "backlog": {
                "begin": queue[0], "end": queue[1], "growth_per_second": round((queue[1] - queue[0]) / seconds, 3),
            },
        }
    if transactions is not None:
        began = [entry for entry in transactions if inside(entry[0])]
        result["transactions"] = {
            "count": len(began),
            "committed": sum(1 for entry in began if entry[2] == "commit"),
            "rolled_back": sum(1 for entry in began if entry[2] == "rollback"),
            "open_ms": _spread([entry[1] for entry in began]),
            "committed_open_ms": _spread([entry[1] for entry in began if entry[2] == "commit"]),
            "rolled_back_open_ms": _spread([entry[1] for entry in began if entry[2] == "rollback"]),
        }
    return result


# ============================================================
# The requests' database transactions
# ============================================================

_transactions: list[tuple[float, float, str]] = []  # when it began (monotonic), the seconds it was open, how it ended
_transactions_lock = threading.Lock()
_watching = [False]
# The OLTP runners' engines, whose transactions are not the requests', and whether an engine's are watched.
_oltp_engines: "weakref.WeakSet[sa.Engine]" = weakref.WeakSet()
_business: "weakref.WeakKeyDictionary[sa.Engine, bool]" = weakref.WeakKeyDictionary()


def not_the_requests(engine: sa.Engine) -> None:
    """An OLTP runner's engine: its transactions are not timed (watch_transactions)."""

    _oltp_engines.add(engine)
    _business[engine] = False


def watch_transactions() -> None:
    """
    In this process, once: time every transaction on the business database
    that is not an OLTP runner's, from SQLAlchemy's begin to its commit or
    rollback (a savepoint is no transaction of its own). They are the
    transactions the method's requests run in: a tool call's (plain), the
    one long transaction of an attempt (long-ssi), Dory's own. The
    datasource's migrations and the checks after the run are among them,
    before the release and after the last request; transaction_log leaves
    those out.
    """

    if _watching[0]:
        return
    from sqlalchemy import event

    def watched(conn: sa.Connection) -> bool:
        engine = conn.engine
        known = _business.get(engine)
        if known is None:
            name = engine.url.database
            if common.MSSQL:
                from premise_bench import task8_mssql

                name = task8_mssql.database_of(conn.connection.dbapi_connection)
            known = _business[engine] = engine not in _oltp_engines and name == common.TASK8_DATABASE
        return known

    def begun(conn: sa.Connection) -> None:
        if watched(conn):
            conn.info["hybrid_ol_begun"] = time.monotonic()

    def ended(how: str) -> Callable[[sa.Connection], None]:
        def end(conn: sa.Connection) -> None:
            began = conn.info.pop("hybrid_ol_begun", None)
            if began is not None:
                with _transactions_lock:
                    _transactions.append((began, time.monotonic() - began, how))

        return end

    event.listen(sa.engine.Engine, "begin", begun)
    event.listen(sa.engine.Engine, "commit", ended("commit"))
    event.listen(sa.engine.Engine, "rollback", ended("rollback"))
    _watching[0] = True


def transaction_log(released: float, until: float) -> list[list[Any]]:
    """
    The watched transactions that began from the release to `until` seconds
    after it, by their begin: [seconds after the release, the ms it was
    open, commit or rollback].
    """

    with _transactions_lock:
        kept = [entry for entry in _transactions if 0 <= entry[0] - released <= until]
    return [[round(began - released, 3), round(seconds * 1000, 3), how] for began, seconds, how in sorted(kept)]


# ============================================================
# The OLTP transactions
# ============================================================

def stream_sequences(seed: int, stream: int) -> dict[str, random.Random]:
    """A stream's random sequences: the ones b_oltp.Runner gives its thread of that number."""

    return {name: random.Random(f"b_oltp:{seed}:{stream}:{name}") for name in b_oltp.STREAMS}


def oltp_interval(streams: int, think: float) -> float:
    """Seconds between two OLTP arrivals: the streams send in turn, each one transaction every think seconds."""

    return think / streams


def oltp_arrival(number: int, streams: int, think: float) -> tuple[float, int, int]:
    """The number-th OLTP arrival of a run (from 0): (seconds after the release, stream, the stream's sequence)."""

    return number * oltp_interval(streams, think), number % streams, number // streams


def planned_arrivals(streams: int, think: float, horizon: float) -> list[tuple[float, int, int]]:
    """Every OLTP arrival up to horizon, in time order: (seconds after the release, stream, sequence)."""

    planned = []
    while streams and (arrival := oltp_arrival(len(planned), streams, think))[0] <= horizon:
        planned.append(arrival)
    return planned


# A ramp: the open loop's arrival rate rises in levels within one run. A level lasts `seconds` and sends one
# transaction every 1 / rate seconds from its begin; what is still queued goes on into the next level.

def check_ramp(rates: Any, seconds: Any) -> tuple[list[float], float]:
    """A ramp's levels (transactions a second, each more than 0) and the seconds a level lasts."""

    try:
        levels, each = [float(rate) for rate in rates], float(seconds)
    except (TypeError, ValueError):
        raise ValueError(f"a ramp of {rates!r} with levels of {seconds!r} s: numbers")
    if not levels or any(not rate > 0 for rate in levels) or not each > 0:
        raise ValueError(f"a ramp of {rates!r} with levels of {seconds!r} s: rates and seconds above 0")
    return levels, each


def ramp_counts(rates: list[float], seconds: float) -> list[int]:
    """How many transactions each level sends: one every 1 / rate seconds, those before the level's end."""

    return [max(int(math.ceil(rate * seconds - 1e-9)), 1) for rate in rates]


def ramp_arrivals(rates: list[float], seconds: float) -> Iterator[float]:
    """A ramp's arrivals in time order, seconds after the release; the last level's end is the ramp's."""

    for level, (rate, count) in enumerate(zip(rates, ramp_counts(rates, seconds))):
        for number in range(count):
            yield level * seconds + number / rate


def ramp_rate(rates: list[float], seconds: float) -> float:
    """A ramp's average rate: what it sends over the time its levels take."""

    return sum(ramp_counts(rates, seconds)) / (len(rates) * seconds)


def request_levels(
    records: list[dict[str, Any]], rates: list[float], seconds: float, start: float = 0.0
) -> list[dict[str, Any]]:
    """
    A run whose requests arrived on a ramp, level by level, from the
    requests' records: `second` (the level's begin, after the release),
    `rate` (asked for), the requests that arrived in it (by their planned
    arrival), and by their end, so one that waited or was retried counts
    where it ended, those that completed in it (booked or rejected),
    booked, timed_out and failed (every other outcome); in_progress, the
    requests that had arrived and not ended at the level's end; and
    hot_arrived and hot_completed: the first two on the date most requests
    want. A request that ends after the last level's end is in no level's
    counts but in_progress.
    """

    wanted = collections.Counter(r["target_group"] for r in records)
    hot = wanted.most_common(1)[0][0] if wanted else None
    levels = [
        {"second": round(start + number * seconds, 6), "rate": rate, "arrived": 0, "completed": 0, "booked": 0,
         "timed_out": 0, "failed": 0, "in_progress": 0, "hot_arrived": 0, "hot_completed": 0}
        for number, rate in enumerate(rates)
    ]

    def count(at: float, name: str, group: Any = None) -> None:
        number = int((at - start) // seconds)
        if 0 <= number < len(levels):
            levels[number][name] += 1
            if group is not None and group == hot:
                levels[number][f"hot_{name}"] += 1

    for record in records:
        count(record["arrival"], "arrived", record["target_group"])
        outcome = record["outcome"]
        if outcome in COMPLETED:
            count(record["end"], "completed", record["target_group"])
            if outcome == "booked":
                count(record["end"], "booked")
        else:
            count(record["end"], "timed_out" if outcome == "timed_out" else "failed")
    for number, level in enumerate(levels):
        end = start + (number + 1) * seconds
        level["in_progress"] = sum(1 for r in records if r["arrival"] < end <= r["end"])
    return levels


def ramp_levels(events: list[dict[str, Any]], rates: list[float], seconds: float) -> list[dict[str, Any]]:
    """
    A ramp's run level by level, from its transactions' events: `second`
    (the level's begin), `rate` (asked for), the transactions that arrived
    in it (by their planned arrival), those done and those that failed in
    it (by their end, so one that waited is counted where it ran), and
    hot_arrived and hot_done: the same on the row with the most arrivals.
    """

    arrivals = collections.Counter(e["row"] for e in events)
    hot = arrivals.most_common(1)[0][0] if arrivals else None
    levels = [
        {"second": round(number * seconds, 6), "rate": rate, "arrived": 0, "done": 0, "failed": 0,
         "hot_arrived": 0, "hot_done": 0}
        for number, rate in enumerate(rates)
    ]

    def count(at: float, name: str, row: Hashable) -> None:
        number = int(at // seconds)
        if 0 <= number < len(levels):
            levels[number][name] += 1
            if row == hot and name != "failed":
                levels[number][f"hot_{name}"] += 1

    for event in events:
        count(event["start"], "arrived", event["row"])
        if event["outcome"] == "failed":
            count(event["end"], "failed", event["row"])
        elif event["outcome"] not in NOT_DONE:
            count(event["end"], "done", event["row"])
    return levels


def _ms(seconds: float | None) -> float | None:
    return None if seconds is None else round(seconds * 1000, 3)


class OpenRunner(b_oltp.Runner):
    """
    b_oltp's runner, open loop: its threads' loops are replaced by a
    dispatcher that sends the streams' transactions at a fixed rate
    (oltp_arrival) and by a thread per row that runs the row's
    transactions in the order they arrived. prepare(), start(), stop() and
    summary() are used as b_oltp.Runner's are. With a `ramp` (levels,
    seconds a level; set before prepare()) the arrivals are the ramp's
    (ramp_arrivals) and end with it; the streams then only give the
    transactions' random sequences, in turn, and the think time is not
    used. With `until` (seconds after the release; set before start())
    nothing arrives from then on: what arrived still runs until stop().
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.ramp: tuple[list[float], float] | None = None
        self.until: float | None = None
        self.unfinished: list[dict[str, Any]] = []
        self.offered = 0
        self.cut_at: float | None = None  # when stop() was asked for
        self._rows: list[Hashable] = list(self.workload.rows())
        self._inboxes: dict[Hashable, queue.SimpleQueue] = {row: queue.SimpleQueue() for row in self._rows}
        self._inside: dict[Hashable, int] = {row: 0 for row in self._rows}  # queued or running, per row
        self._queue_max = 0
        self._dispatcher: threading.Thread | None = None
        # How a row's thread runs a transaction (procedure_transaction for natively compiled procedures).
        self.transaction: Callable[..., tuple[b_oltp.Outcome | None, int, list[str | None]]] = b_oltp.transaction

    # The run

    def prepare(self) -> None:
        """Connect every row's thread and start it and the dispatcher, waiting for start()."""

        for row in self._rows:
            self._connections.append(self.engine.connect())
        for row, conn in zip(self._rows, self._connections):
            thread = threading.Thread(target=self._row, args=(row, conn), name=f"b_oltp-row-{row}", daemon=True)
            self._threads.append(thread)
            thread.start()
        self._dispatcher = threading.Thread(target=self._dispatch, name="b_oltp-dispatch", daemon=True)
        self._dispatcher.start()

    def wait_arrivals(self) -> None:
        """Wait for the last arrival of a started run whose arrivals end by themselves (`until`, a ramp)."""

        if self._dispatcher is not None and (self.until is not None or self.ramp is not None):
            self._dispatcher.join()

    def stop(self) -> None:
        """No more arrivals; running transactions complete, queued ones are recorded as unfinished."""

        if self.cut_at is None:
            self.cut_at = self._clock()
        self._stop.set()
        self._go.set()  # a run that never started
        if self._dispatcher is not None:
            self._dispatcher.join()  # before the rows are told to end: nothing arrives after that
        for inbox in self._inboxes.values():
            inbox.put(None)
        super().stop()

    def _dispatch(self) -> None:
        streams, think, kinds = self.spec.threads, self.spec.think, self.workload.kinds
        rng = [stream_sequences(self.seed, n) for n in range(streams)]
        number = 0
        ramp = iter(ramp_arrivals(*self.ramp)) if self.ramp is not None else None
        self._go.wait()
        try:
            while streams and not self._stop.is_set():
                at, n, sequence = oltp_arrival(number, streams, think)
                if ramp is not None:
                    at = next(ramp, None)
                    if at is None:  # the ramp has ended: nothing more arrives
                        break
                if self.until is not None and at >= self.until:  # the arrivals' time is over
                    break
                if self._stop.wait(max(0.0, self.started_at + at - self._clock())):
                    break
                number += 1
                kind = rng[n]["kind"].choices(kinds, weights=self._weights)[0]
                row, fields, params = self.workload.draw(kind, rng[n]["row"], rng[n]["params"], rng[n]["step"])
                with self._lock:
                    item = {
                        "thread": n, "sequence": sequence, "kind": kind, "row": row,
                        "fields": fields, "params": params, "at": at,
                        "lag": max(0.0, self._clock() - self.started_at - at),
                        "ahead": self._inside[row],
                    }
                    self.offered += 1
                    self._waiting += 1
                    self._queue_max = max(self._queue_max, self._inside[row])
                    self._inside[row] += 1
                self._inboxes[row].put(item)
        except Exception as e:  # a bug, not a database error: the run fails at stop()
            with self._lock:
                self._errors.append(f"dispatcher: {type(e).__name__}: {e}")

    def _row(self, row: Hashable, conn: sa.Connection) -> None:
        inbox = self._inboxes[row]
        self._go.wait()
        try:
            while True:
                item = inbox.get()
                if item is None:
                    break
                arrived = self.started_at + item["at"]
                if self._stop.is_set():
                    with self._lock:
                        self._waiting -= 1
                        self._inside[row] -= 1
                        self.unfinished.append(self._event(item, arrived, self.cut_at, self.cut_at, "unfinished"))
                    continue
                with self._lock:
                    self._waiting -= 1
                    self._running += 1
                began = self._clock()
                outcome, retries, codes = self.transaction(
                    conn, lambda c: self.workload.execute(c, item["kind"], row, item["params"]),
                    code_of=self._code_of,
                )
                if outcome is not None and outcome.outcome == "committed":
                    self.workload.committed(item["kind"], row, outcome)
                ended = self._clock()
                with self._lock:
                    self._running -= 1
                    self._inside[row] -= 1
                    self.events.append(self._event(
                        item, arrived, began, ended, "failed" if outcome is None else outcome.outcome,
                        retries, codes, {} if outcome is None else outcome.fields,
                    ))
        except Exception as e:  # a bug, not a database error: the run fails at stop()
            with self._lock:
                self._errors.append(f"row {row}: {type(e).__name__}: {e}")

    def _event(
        self,
        item: dict[str, Any],
        arrived: float,
        began: float,
        ended: float,
        outcome: str,
        retries: int = 0,
        codes: list[str | None] | None = None,
        fields: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """A transaction's event, with b_oltp's fields in b_oltp's order, then lag and ahead."""

        codes = codes or []
        return {
            "thread": item["thread"],
            "sequence": item["sequence"],
            "kind": item["kind"],
            "row": item["row"],
            **item["fields"],
            "start": round(item["at"], 6),
            "end": round(self._since(max(ended, arrived)), 6),
            "lock_wait": round(max(began - arrived, 0.0), 6),
            "outcome": outcome,
            "retries": retries,
            "sqlstate": codes[-1] if codes else None,
            **({"sqlstates": codes} if len(codes) > 1 else {}),
            "params": item["params"],
            **(fields or {}),
            "lag": round(item["lag"], 6),
            "ahead": item["ahead"],
        }

    # The summary

    def arrived(self) -> list[dict[str, Any]]:
        """Every arrival's event, by arrival: the transactions that ran and the unfinished ones."""

        return sorted([*self.events, *self.unfinished], key=lambda e: (e["start"], e["thread"]))

    def summary(self) -> dict[str, Any]:
        """b_oltp's summary over the transactions that ran, and `open`: the arrivals, the queues and the lag."""

        result = super().summary()
        everything = self.arrived()
        window = (self.cut_at if self.cut_at is not None else self._clock()) - (self.started_at or 0.0)
        if self.until is not None:  # the rate is over the time the transactions arrived in
            window = min(window, self.until)
        latency = [e["end"] - e["start"] for e in everything]
        waits = [e["lock_wait"] for e in everything]
        lags = [e["lag"] for e in everything]

        def mean(values: list[float]) -> float | None:
            return sum(values) / len(values) if values else None

        result["open"] = {
            "offered": len(everything),
            "offered_tpm": round(len(everything) * 60.0 / window, 3) if window > 0 else 0.0,
            "unfinished": len(self.unfinished),
            "latency_ms": {"mean": _ms(mean(latency)), "p95": _ms(b_oltp.quantile(latency, 0.95))},
            "queue_ms": {
                "mean": _ms(mean(waits)),
                "p95": _ms(b_oltp.quantile(waits, 0.95)),
                "max": _ms(max(waits, default=None)),
            },
            "queue_max": self._queue_max,
            "lag_ms": {"mean": _ms(mean(lags)), "max": _ms(max(lags, default=None))},
        }
        return result


def checked_spec(spec: dict[str, Any]) -> b_oltp.Spec:
    """
    The open loop's b_oltp.Spec, checked. A mix of whole numbers goes by
    b_oltp's own check. Here the weights may also be decimals, for a kind
    that is rarer than one transaction in a hundred (price_change 0.01):
    numbers of 0 or more that add up to 100. ValueError names what is
    wrong.
    """

    kinds = task8_b_oltp.KINDS
    mix = dict(spec.get("mix") or {})
    if all(isinstance(weight, int) for weight in mix.values()):
        return b_oltp.Spec.from_dict(spec, kinds)
    wrong = set(mix) - set(kinds)
    if wrong:
        raise ValueError(f"mix names unknown kinds {sorted(wrong)}; the kinds are {list(kinds)}")
    for kind, weight in mix.items():
        if not isinstance(weight, (int, float)) or isinstance(weight, bool) or not math.isfinite(weight) or weight < 0:
            raise ValueError(f"mix {kind}: {weight!r}, a number, 0 or more")
    if not math.isclose(sum(mix.values()), 100, abs_tol=1e-9):
        raise ValueError(f"mix {mix}: the weights add up to {sum(mix.values()):g}, not 100")
    # threads and think as b_oltp checks them, with a mix it takes
    whole = b_oltp.Spec.from_dict({**spec, "mix": dict(task8_b_oltp.DEFAULT_MIX)}, kinds)
    return dataclasses.replace(whole, mix={kind: mix.get(kind, 0) for kind in kinds})


# ============================================================
# The OLTP transactions as natively compiled procedures
# ============================================================

PROCEDURE_KINDS = ("seat_hold", "ops_retime")  # the kinds that have a procedure
_ATOMIC = (
    "WITH NATIVE_COMPILATION, SCHEMABINDING AS BEGIN ATOMIC WITH "
    "(TRANSACTION ISOLATION LEVEL = SERIALIZABLE, LANGUAGE = N'us_english')"
)
# task8_b_oltp's statements on the seat table itself ({m}: its suffix; a procedure cannot read a view), the
# parameters of the table's own types (the keys NVARCHAR(255) and NVARCHAR(32)), so that a lookup is a seek.
_PROCEDURES = (
    "CREATE OR ALTER PROCEDURE dbo.b_oltp_hold @flight NVARCHAR(255), @date NVARCHAR(32), @step INT {atomic} "
    "UPDATE dbo.flight_dates{m} SET available_economy = available_economy - @step "
    "OUTPUT inserted.available_economy "
    "WHERE flight_number = @flight AND date = @date AND available_economy >= @step END",
    "CREATE OR ALTER PROCEDURE dbo.b_oltp_release @flight NVARCHAR(255), @date NVARCHAR(32), @step INT {atomic} "
    "UPDATE dbo.flight_dates{m} SET available_economy = available_economy + @step "
    "OUTPUT inserted.available_economy "
    "WHERE flight_number = @flight AND date = @date END",
    "CREATE OR ALTER PROCEDURE dbo.b_oltp_retime @flight NVARCHAR(255), @date NVARCHAR(32), "
    "@departure NVARCHAR(64), @arrival NVARCHAR(64) {atomic} "
    "UPDATE dbo.flight_dates{m} SET estimated_departure_time_est = @departure, "
    "estimated_arrival_time_est = @arrival "
    "WHERE flight_number = @flight AND date = @date END",
)
CALLS = {  # the ODBC call escape: the driver sends a call of the procedure, not a batch to compile
    "hold": "{CALL dbo.b_oltp_hold (?, ?, ?)}",
    "release": "{CALL dbo.b_oltp_release (?, ?, ?)}",
    "retime": "{CALL dbo.b_oltp_retime (?, ?, ?, ?)}",
}
_CURSOR = "b_oltp_procedures_cursor"  # where a connection keeps its cursor (Connection.info)


def procedures_from_env(environ: Any = os.environ) -> bool:
    """TASK8_HYBRID_OL_PROCEDURES: 1 for the procedures; unset, empty or 0 without them."""

    value = environ.get(PROCEDURES_ENV) or "0"
    if value not in ("0", "1"):
        raise ValueError(f"{PROCEDURES_ENV}={value!r}: 1, or 0 or unset")
    return value == "1"


def oltp_process_from_env(environ: Any = os.environ) -> bool:
    """TASK8_HYBRID_OL_OLTP_PROCESS: 1 for a process of the OLTP transactions' own; unset, empty or 0 without it."""

    value = environ.get(OLTP_PROCESS_ENV) or "0"
    if value not in ("0", "1"):
        raise ValueError(f"{OLTP_PROCESS_ENV}={value!r}: 1, or 0 or unset")
    return value == "1"


def check_procedures(mix: dict[str, Any]) -> None:
    """Procedures are for SQL Server's memory-optimized tables, and for a mix of the kinds that have one."""

    if not (common.MSSQL and common.MSSQL_MEMORY):
        raise ValueError("natively compiled procedures are SQL Server's, for its memory-optimized tables only")
    others = [kind for kind, weight in mix.items() if weight and kind not in PROCEDURE_KINDS]
    if others:
        raise ValueError(f"no procedure for {', '.join(others)}: the mix may weigh only {', '.join(PROCEDURE_KINDS)}")


def create_procedures() -> None:
    """The procedures in the business database, compiled now (some seconds each), before the run connects."""

    from premise_bench import task8_mssql

    engine = sa.create_engine(common.database_url(common.TASK8_DATABASE), isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            for statement in _PROCEDURES:
                conn.exec_driver_sql(statement.format(atomic=_ATOMIC, m=task8_mssql.MEMORY_SUFFIX))
    finally:
        engine.dispose()


def call(conn: sa.Connection, name: str, args: tuple[Any, ...]) -> Any:
    """
    One call of a procedure (CALLS[name]) on the cursor conn keeps for
    them, so that a call is one round trip; the first value of the row it
    returns, None without one. The driver's error is raised as SQLAlchemy
    raises it, so b_oltp's code_of reads it.
    """

    cursor = conn.info.get(_CURSOR)
    if cursor is None:
        cursor = conn.info[_CURSOR] = conn.connection.dbapi_connection.cursor()
    try:
        cursor.execute(CALLS[name], args)
        row = cursor.fetchone() if cursor.description else None
    except conn.dialect.loaded_dbapi.Error as e:
        raise sa.exc.DBAPIError(CALLS[name], args, e) from e
    return None if row is None else row[0]


def procedure_transaction(
    conn: sa.Connection,
    work: Callable[[sa.Connection], b_oltp.Outcome],
    retries: int = b_oltp.MAX_RETRIES,
    backoff: float = b_oltp.BACKOFF_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    code_of: Callable[[BaseException], str | None] = b_oltp.sqlstate,
) -> tuple[b_oltp.Outcome | None, int, list[str | None]]:
    """
    b_oltp.transaction on a connection in autocommit, where work(conn) is
    one call of a procedure and so a transaction of its own (its atomic
    block): nothing to begin or commit, retried after 40001 or 40P01 as
    b_oltp.transaction retries it.
    """

    codes: list[str | None] = []
    made = 0
    while True:
        try:
            return work(conn), made, codes
        except sa.exc.DBAPIError as e:
            code = code_of(e)
            codes.append(code)
            if code in b_oltp.RETRYABLE and made < retries:
                made += 1
                sleep(backoff)
                backoff *= 2
                continue
            return None, made, codes


class ProcedureWorkload(task8_b_oltp.Task8Workload):
    """
    task8_b_oltp's workload with each transaction one call of a natively
    compiled procedure (call): seat_hold and ops_retime do what
    task8_b_oltp's do, with the same outcomes, and the state kept is the
    same (task8_b_oltp.Task8Workload.committed).
    """

    def execute(self, conn: sa.Connection, kind: str, row: str, params: dict[str, Any]) -> b_oltp.Outcome:
        if kind == "seat_hold":
            return self._seat_hold(conn, row, params)
        if kind == "ops_retime":
            return self._ops_retime(conn, row, params)
        raise ValueError(f"{kind}: no procedure (only {', '.join(PROCEDURE_KINDS)})")

    def _seat_hold(self, conn: sa.Connection, date: str, params: dict[str, Any]) -> b_oltp.Outcome:
        held = self.held[date]
        direction = params["direction"]
        if held <= 0:
            direction = "hold"
        elif held >= task8_b_oltp.HOLD_LIMIT:
            direction = "release"
        step = task8_b_oltp.HOLD_STEP
        if direction == "hold":
            left = call(conn, "hold", (common.TARGET_FLIGHT, date, step))
            if left is None:
                return b_oltp.Outcome("skipped", {"direction": "hold"})
            return b_oltp.Outcome("committed", {"direction": "hold", "seats_after": left}, effect=step)
        left = call(conn, "release", (common.TARGET_FLIGHT, date, step))
        if left is None:
            raise RuntimeError(f"{common.TARGET_FLIGHT} on {date}: no row to release seats on")
        return b_oltp.Outcome("committed", {"direction": "release", "seats_after": left}, effect=-step)

    def _ops_retime(self, conn: sa.Connection, date: str, params: dict[str, Any]) -> b_oltp.Outcome:
        assert self.schedule is not None, "prepare() loads the schedule"
        departure = task8_b_oltp.shifted(date, self.schedule[0], params["delay_minutes"])
        arrival = task8_b_oltp.shifted(date, self.schedule[1], params["delay_minutes"])
        call(conn, "retime", (common.TARGET_FLIGHT, date, departure, arrival))
        return b_oltp.Outcome("committed", {"departure": departure, "arrival": arrival}, effect=(departure, arrival))


def prepare_oltp(
    manifest: dict[str, Any],
    spec: dict[str, Any],
    ramp: tuple[list[float], float] | None = None,
    procedures: bool = False,
) -> OpenRunner:
    """
    The run's OLTP runner on task 8's workload, its rows connected and
    waiting for start() (before the release): task8_b_oltp.prepare with
    the open-loop runner and a connection per row. spec is b_oltp's
    threads, think and mix (the price ladder only; the mix's weights may
    be decimals, checked_spec); ramp, the arrival rate's levels and the
    seconds a level lasts, in place of the fixed rate. procedures: the
    transactions as natively compiled procedures (made here,
    create_procedures), on connections in autocommit.
    """

    checked = checked_spec(spec)
    if procedures:
        check_procedures(checked.mix)
        create_procedures()
    workload = (ProcedureWorkload if procedures else task8_b_oltp.Task8Workload)(manifest)
    made = sa.create_engine(
        common.database_url(common.TASK8_DATABASE),
        pool_size=max(len(workload.rows()), 1),
        max_overflow=0,
        isolation_level="AUTOCOMMIT" if procedures else task8_b_oltp.ISOLATION,
    )
    not_the_requests(made)
    with made.connect() as conn:
        workload.prepare(conn)
    runner = OpenRunner(checked, workload, made, seed=manifest["seed"], code_of=task8_b_oltp.CODE_OF)
    if procedures:
        runner.transaction = procedure_transaction
    runner.ramp = None if ramp is None else check_ramp(*ramp)
    runner.prepare()
    return runner


# ============================================================
# The OLTP runner of a run
# ============================================================

def make_oltp(
    manifest: dict[str, Any],
    spec: dict[str, Any],
    loop: str,
    ramp: tuple[list[float], float] | None = None,
    procedures: bool = False,
) -> b_oltp.Runner:
    """
    The run's OLTP runner, connected and waiting for start(): open loop
    (prepare_oltp; with a ramp its arrivals; with procedures its
    transactions natively compiled procedures) or the hybrid's own.
    """

    if procedures and check_loop(loop) != "open":
        raise ValueError("natively compiled procedures are the open loop's: the closed loop runs the hybrid's own")
    extra = {"procedures": True} if procedures else {}
    if ramp is not None:
        if check_loop(loop) != "open":
            raise ValueError("a ramp sets the open loop's arrival rate: the closed loop has none")
        return prepare_oltp(manifest, spec, ramp, **extra)
    if check_loop(loop) == "open":
        return prepare_oltp(manifest, spec, **extra)
    runner = task8_b_oltp.prepare(manifest, spec)
    not_the_requests(runner.engine)
    return runner


def oltp_outcome(runner: b_oltp.Runner, loop: str, reasoning_seconds: float | None = None) -> dict[str, Any]:
    """
    A stopped runner's summary (task8_b_oltp.summary, at the process's d
    unless reasoning_seconds is given) with its events. The open loop's
    events are every arrival's; the closed loop's summary gets `closed`:
    the average and P95 latency and lock wait of its transactions, which
    b_oltp's summary does not hold.
    """

    summary = task8_b_oltp.summary(
        runner, common.REASONING_SECONDS if reasoning_seconds is None else reasoning_seconds
    )
    if loop == "open":
        return {**summary, "events": runner.arrived()}
    events = list(runner.events)
    latency = [e["end"] - e["start"] for e in events]
    waits = [e["lock_wait"] for e in events]

    def mean(values: list[float]) -> float | None:
        return sum(values) / len(values) if values else None

    summary["closed"] = {
        "latency_ms": {"mean": _ms(mean(latency)), "p95": _ms(b_oltp.quantile(latency, 0.95))},
        "lock_wait_ms": {
            "mean": _ms(mean(waits)),
            "p95": _ms(b_oltp.quantile(waits, 0.95)),
            "max": _ms(max(waits, default=None)),
        },
    }
    return {**summary, "events": events}


def check_durability(durability: Any) -> str:
    if durability not in DURABILITIES:
        raise ValueError(f"durability {durability!r}: one of {', '.join(DURABILITIES)}")
    return durability


def relax_durability() -> str:
    """
    The business database with commits that do not wait for the log's
    flush, set on the database itself after its reset, so the next reset
    takes it away and no other database of the server changes: PostgreSQL
    synchronous_commit = off, SQL Server DELAYED_DURABILITY = FORCED. A
    commit is then as fast as the server's processors make it, whatever the
    disk; a crash may lose the last commits, which a run that is reset
    before it starts does not mind. Returns the setting as the database
    reports it to a new session.
    """

    def connected() -> sa.Engine:
        return sa.create_engine(common.database_url(common.TASK8_DATABASE), isolation_level="AUTOCOMMIT")

    engine = connected()
    try:
        with engine.connect() as conn:
            if common.MSSQL:
                conn.exec_driver_sql("ALTER DATABASE CURRENT SET DELAYED_DURABILITY = FORCED")
            else:
                name = conn.exec_driver_sql("SELECT current_database()").scalar_one()
                conn.exec_driver_sql(f'ALTER DATABASE "{name}" SET synchronous_commit = off')
    finally:
        engine.dispose()
    engine = connected()  # a new session: PostgreSQL gives a database's settings at connect
    try:
        with engine.connect() as conn:
            if common.MSSQL:
                query = "SELECT delayed_durability_desc FROM sys.databases WHERE name = DB_NAME()"
            else:
                query = "SHOW synchronous_commit"
            return str(conn.exec_driver_sql(query).scalar_one())
    finally:
        engine.dispose()


def oltp_alone(
    manifest: dict[str, Any],
    spec: dict[str, Any],
    seconds: float,
    loop: str = "closed",
    reasoning_seconds: float | None = None,
    sleep: Callable[[float], None] = time.sleep,
    ramp: tuple[list[float], float] | None = None,
    durability: str = "full",
    procedures: bool = False,
) -> dict[str, Any]:
    """
    The manifest's OLTP transactions for `seconds` with no request beside
    them, on the business database as a run starts with it (reset from the
    template): the summary as a run's b_oltp (its lambda d at
    reasoning_seconds), its events, and task8_b_oltp's check of the
    database afterwards (b_oltp_check). ramp: the open loop's arrival
    rate in levels (make_oltp). durability "relaxed": the database's
    commits do not wait for the log's flush (relax_durability), and the
    result adds `durability`, the setting the database reported.
    procedures: the transactions as natively compiled procedures, and the
    result says "procedures": true.
    """

    relaxed = check_durability(durability) == "relaxed"
    common.prepare_business_database(manifest)
    reported = relax_durability() if relaxed else None
    extra = {"procedures": True} if procedures else {}
    runner = (
        make_oltp(manifest, spec, loop, **extra) if ramp is None else make_oltp(manifest, spec, loop, ramp, **extra)
    )
    try:
        runner.start()
        sleep(seconds)
    finally:
        try:
            runner.stop()
        finally:
            runner.engine.dispose()
    outcome = oltp_outcome(runner, loop, reasoning_seconds)
    events = outcome.pop("events")
    return {
        "b_oltp": outcome,
        "events": events,
        "b_oltp_check": task8_b_oltp.check(common.TASK8_DATABASE, manifest, outcome),
        **({"durability": reported} if relaxed else {}),
        **extra,
    }


# ============================================================
# The harness
# ============================================================

# One client process of several (task8_eval_method): (i, n, told) takes every n-th request from the i-th on, in the
# order they arrive, at its own time in the one plan, and told() gives the release all of them count from (monotonic,
# which the machine's processes share).
_client: dict[str, Any] = {"part": None}


def open_workers(
    manifest: dict[str, Any],
    execute: Callable[[dict[str, Any]], dict[str, Any]],
    rate: float,
    deadline: float = common.DEADLINE_SECONDS,
    retry_units: str | None = None,
    b_oltp: dict[str, Any] | None = None,
    oltp_loop: str = "open",
    in_flight: int | None = None,
    start: float = 0.0,
    ramp: tuple[list[float], float] | None = None,
    oltp_seconds: float | None = None,
    procedures: bool = False,
    oltp_process: bool = False,
) -> dict[str, Any]:
    """
    task8_common.run_workers, open loop: the requests arrive at a fixed
    rate, the first `start` seconds after the release (arrivals(manifest,
    rate, start)), or on a `ramp` whose rate rises a level at a time
    (arrivals' ramp; `rate` is then the run's average and the outcome's
    hybrid_ol adds `ramp`), and each runs from its arrival, under a
    deadline that counts from the arrival. At most in_flight requests run
    at once (task8_common.MAX_WORKERS by default, which the pools are sized
    for): the threads, released together, take the requests in arrival
    order, and one that finds none free waits for the next to end, inside
    its latency and its deadline. execute(req) runs one logical request
    and returns task8_body's result. The outcome's `transactions` is the
    log of the requests' database transactions (transaction_log).

    The records are run_workers', with arrival (planned, seconds after the
    release) and latency from the arrival. Besides run_workers' fields the
    outcome holds hybrid_ol: the rate, the requests, the first and the last
    arrival, the most requests in flight and their limit, how many waited
    for a turn, how late the requests started, and the OLTP loop. b_oltp
    (threads, think, mix) runs the OLTP transactions beside them, open
    loop (prepare_oltp) or closed (oltp_loop; task8_b_oltp.prepare, the
    hybrid's): they begin at the release, so with a `start` they run alone
    until the requests enter, and stop when the last request ends; the
    outcome then holds b_oltp's summary (oltp_outcome) with `phases`
    (oltp_phases: done before the first arrival, and from it to the last)
    and its events. oltp_seconds: the open loop's transactions arrive for
    that long (OpenRunner.until), no longer and, when the last request ends
    before that, no shorter; hybrid_ol records it. procedures: the open
    loop's transactions are natively compiled procedures (prepare_oltp),
    and hybrid_ol says "oltp_procedures": true. oltp_process: a process of
    its own sends the open loop's transactions (task8_oltp_process), the
    requests stay in this one, and hybrid_ol says "oltp_process": true.
    """

    from concurrent.futures import ThreadPoolExecutor

    requests = arrival_order(manifest)
    limit = common.MAX_WORKERS if in_flight is None else in_flight
    if not requests or limit < 1:
        raise ValueError(f"{len(requests)} requests, at most {limit} in flight")
    times = arrivals(manifest, rate, start, ramp)
    told = None
    if _client["part"] is not None:
        if b_oltp is not None:
            raise ValueError("a client of several runs the requests alone, without OLTP transactions")
        number, clients, told = _client["part"]
        requests = requests[number::clients]
    threads = min(len(requests), limit)
    check_loop(oltp_loop)
    oltp_seconds = check_oltp_seconds(oltp_seconds)
    if oltp_seconds is not None and (b_oltp is None or oltp_loop != "open"):
        raise ValueError("oltp_seconds ends the open loop's arrivals: the run has no open-loop OLTP transactions")
    procedures = bool(procedures and b_oltp is not None)
    oltp_process = bool(oltp_process and b_oltp is not None)
    if oltp_process and (oltp_loop != "open" or ramp is not None):
        raise ValueError("a process of their own is for the open loop's OLTP transactions at a fixed rate")

    common.install_instrumentation()
    common.reset_pool_stats()
    watch_transactions()
    if common.LLM.backend != "scripted":
        common.llm_client()  # made (fake: its server started) before the release, not in a first call
    oltp = None
    if b_oltp is not None:
        extra = {"procedures": True} if procedures else {}
        if oltp_process:
            from premise_bench.task8_oltp_process import ProcessRunner

            oltp = ProcessRunner(manifest, b_oltp, oltp_loop, **extra)
        else:
            oltp = make_oltp(manifest, b_oltp, oltp_loop, **extra)
        if oltp_seconds is not None:
            oltp.until = oltp_seconds
        common.RECORD_SEARCH_PRICE = True
    released: list[float] = []

    def release() -> None:
        released.append(time.monotonic() if told is None else told())
        common._release[0] = released[0]
        if oltp is not None:
            oltp.start(at=released[0])

    barrier = threading.Barrier(threads, action=release)
    records: list[dict[str, Any]] = []
    lock = threading.Lock()  # waiting, records, flight
    waiting = collections.deque(requests)  # in arrival order
    flight = {"now": 0, "most": 0}

    def one(req: dict[str, Any]) -> None:
        arrival = times[req["request_id"]]
        due = released[0] + arrival
        wait = due - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        with common._executions_lock:
            common._trace.pop(req["request_id"], None)
        with lock:
            flight["now"] += 1
            flight["most"] = max(flight["most"], flight["now"])
        started = time.monotonic()
        try:
            with common.request_deadline(max(deadline - (started - due), 0.0)), \
                    common.request_context(req["request_id"]):
                try:
                    result = execute(req)
                except Exception as e:
                    why = common.deadline_detail(e)
                    if why is not None:
                        result = common.ended(req, "timed_out", why)
                    else:
                        reason = f"{type(e).__name__}: {e}"
                        if common.sqlstate(e):
                            reason = f"{common.sqlstate(e)} {reason}"
                        result = common.ended(req, "failed", reason)
        finally:
            with lock:
                flight["now"] -= 1
        finished = time.monotonic()
        record = {
            **result,
            "worker_id": req["worker_id"],
            "task_number": req["task_number"],
            "target_group": req["target_group"],
            "arrival": arrival,
            "start": started - released[0],
            "end": finished - released[0],
            "latency": finished - due,
            "reasoning": common.reasoning_executions(req["request_id"]),
            "tool_attempts": common.tool_attempts(req["request_id"]),
        }
        events = common.request_trace(req["request_id"])
        record.update(common.trace_summary(events, retry_units))
        if common.LLM.backend != "scripted":
            record["model_usage"] = common.model_usage(events)
        record["trace"] = events
        with lock:
            records.append(record)

    def thread() -> None:
        # A free thread takes the next request to arrive and sleeps until its arrival; with
        # every thread busy the next request stays here until one ends, and so starts late.
        barrier.wait()
        while True:
            with lock:
                if not waiting:
                    return
                req = waiting.popleft()
            one(req)

    try:
        with ThreadPoolExecutor(max_workers=threads) as pool:
            for future in [pool.submit(thread) for _ in range(threads)]:
                future.result()
        if oltp is not None and oltp_seconds is not None and released:
            oltp.wait_arrivals()  # for oltp_seconds, also when the last request ends before that
    finally:
        if oltp is not None:
            common.RECORD_SEARCH_PRICE = False
            try:
                oltp.stop()
            finally:
                oltp.engine.dispose()

    order = {req["request_id"]: i for i, req in enumerate(manifest["requests"])}
    records.sort(key=lambda r: order[r["request_id"]])
    late = [r["start"] - r["arrival"] for r in records]
    outcome: dict[str, Any] = {
        "records": records,
        "batch_seconds": max((r["end"] for r in records), default=0.0),
        "pools": common.pool_stats(),
        "hybrid_ol": {
            "rate": check_rate(rate),
            "requests": len(requests),
            "first_arrival": round(min(times.values()), 6),
            "last_arrival": round(max(times.values()), 6),
            "max_in_flight": flight["most"],
            "in_flight_limit": limit,
            "waited": sum(1 for seconds in late if seconds > WAITED_SECONDS),
            "start_lag_seconds": {
                "mean": round(sum(late) / len(late), 6),
                "max": round(max(late), 6),
            },
            "oltp": oltp_loop if oltp is not None else None,
            **({} if ramp is None else {"ramp": {"rates": list(ramp[0]), "seconds": ramp[1]}}),
            **({} if oltp_seconds is None else {"oltp_seconds": oltp_seconds}),
            **({"oltp_procedures": True} if procedures else {}),
            **({"oltp_process": True} if oltp_process else {}),
        },
    }
    # The requests' database transactions, from the release to the last request's end.
    outcome["transactions"] = transaction_log(released[0], outcome["batch_seconds"]) if released else []
    if oltp is not None:
        summary = oltp.outcome() if oltp_process else oltp_outcome(oltp, oltp_loop)
        events = summary.pop("events")
        summary["phases"] = oltp_phases(events, min(times.values()), max(times.values()))
        outcome["b_oltp"] = {**summary, "events": events}
    return outcome


def run_workers(
    manifest: dict[str, Any],
    execute: Callable[[dict[str, Any]], dict[str, Any]],
    deadline: float = common.DEADLINE_SECONDS,
    retry_units: str | None = None,
    b_oltp: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    task8_common.run_workers while the family is installed: open_workers at
    the installed rate, first arrival, ramp and OLTP loop (and procedures).
    With relaxed durability the outcome's hybrid_ol adds `durability`, the
    setting the run's database reported after its reset.
    """

    if _installed["rate"] is None:
        raise RuntimeError("task8_hybrid_ol is not installed")
    outcome = open_workers(
        manifest, execute, _installed["rate"], deadline, retry_units, b_oltp=b_oltp, oltp_loop=_installed["oltp"],
        start=_installed["start"], ramp=_installed["ramp"], oltp_seconds=_installed["oltp_seconds"],
        **({"procedures": True} if _installed["procedures"] else {}),
        **({"oltp_process": True} if _installed["oltp_process"] else {}),
    )
    if _installed["durability"] == "relaxed":
        outcome["hybrid_ol"]["durability"] = _installed["reported"]
    return outcome


def prepare_business_database(manifest: dict[str, Any]) -> None:
    """
    task8_common.prepare_business_database while the family is installed
    with relaxed durability: task 8's, then relax_durability on the
    database it reset, before the run connects to it.
    """

    _installed["saved"]["prepare_business_database"](manifest)
    _installed["reported"] = relax_durability()


# ============================================================
# Install
# ============================================================

_installed: dict[str, Any] = {
    "rate": None, "oltp": "open", "start": 0.0, "ramp": None, "durability": "full", "reported": None, "saved": {},
    "oltp_seconds": None, "procedures": False, "oltp_process": False,
}

def install(
    rate: float | None = None,
    oltp: str | None = None,
    start: float | None = None,
    environ: Any = os.environ,
    ramp: tuple[list[float], float] | None = None,
    durability: str | None = None,
    oltp_seconds: float | None = None,
    procedures: bool | None = None,
) -> None:
    """
    Point task8_common.run_workers at the family's, at `rate` requests a
    second (TASK8_HYBRID_OL_RATE by default), with the OLTP transactions
    open or closed loop (`oltp`; TASK8_HYBRID_OL_OLTP by default, else
    open) and the first request `start` seconds after the release
    (TASK8_HYBRID_OL_START by default, else 0), in this process only;
    uninstall() puts task 8's back. `ramp` (TASK8_HYBRID_OL_RAMP by
    default, else none): the requests arrive on it, and `rate` is the run's
    average. `durability` relaxed (TASK8_HYBRID_OL_DURABILITY by default,
    else full): task8_common.prepare_business_database is pointed at the
    family's too, which sets it on the database after the reset.
    `oltp_seconds` (TASK8_HYBRID_OL_OLTP_SECONDS by default, else none):
    the open loop's OLTP transactions arrive for that long only.
    `procedures` (TASK8_HYBRID_OL_PROCEDURES by default, else off): the open
    loop's OLTP transactions as natively compiled procedures.
    TASK8_HYBRID_OL_OLTP_PROCESS=1: a process of its own sends the open
    loop's OLTP transactions (task8_oltp_process).
    """

    if _installed["rate"] is not None:
        raise RuntimeError(f"already installed at rate {_installed['rate']:g}")
    rate = rate_from_env(environ) if rate is None else check_rate(rate)
    oltp = loop_from_env(environ) if oltp is None else check_loop(oltp)
    start = start_from_env(environ) if start is None else check_start(start)
    ramp = ramp_from_env(environ) if ramp is None else check_ramp(*ramp)
    durability = check_durability(durability or environ.get(DURABILITY_ENV) or "full")
    oltp_seconds = check_oltp_seconds(environ.get(OLTP_SECONDS_ENV) if oltp_seconds is None else oltp_seconds)
    procedures = procedures_from_env(environ) if procedures is None else bool(procedures)
    oltp_process = oltp_process_from_env(environ)
    _installed["saved"] = {"run_workers": common.run_workers}
    common.run_workers = run_workers
    if durability == "relaxed":
        _installed["saved"]["prepare_business_database"] = common.prepare_business_database
        common.prepare_business_database = prepare_business_database
    _installed["rate"] = rate
    _installed["oltp"] = oltp
    _installed["start"] = start
    _installed["ramp"] = ramp
    _installed["durability"] = durability
    _installed["reported"] = None
    _installed["oltp_seconds"] = oltp_seconds
    _installed["procedures"] = procedures
    _installed["oltp_process"] = oltp_process


def uninstall() -> None:
    for name, value in _installed["saved"].items():
        setattr(common, name, value)
    _installed["saved"] = {}
    _installed["rate"] = None
    _installed["oltp"] = "open"
    _installed["start"] = 0.0
    _installed["ramp"] = None
    _installed["durability"] = "full"
    _installed["reported"] = None
    _installed["oltp_seconds"] = None
    _installed["procedures"] = False
    _installed["oltp_process"] = False


@contextlib.contextmanager
def installed(
    rate: float, oltp: str = "open", start: float = 0.0, ramp: tuple[list[float], float] | None = None,
    durability: str = "full", oltp_seconds: float | None = None, procedures: bool = False,
) -> Iterator[None]:
    install(rate, oltp, start, ramp=ramp, durability=durability, oltp_seconds=oltp_seconds, procedures=procedures)
    try:
        yield
    finally:
        uninstall()
