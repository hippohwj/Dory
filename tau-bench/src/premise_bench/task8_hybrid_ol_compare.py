"""
hybrid-ol's runner: the methods on the hybrid Task 8 with the agents'
requests open loop, sent at a fixed rate, and the OLTP transactions beside
them closed loop (the hybrid's threads) or open loop too
(task8_hybrid_ol), built on task8_compare's functions. For each seed and
configuration one manifest (task8_common.make_manifest, task 8's own)
serves every method; each method runs in a process of its own through
task8_hybrid_ol_method (which installs the family, the arrival rate from
TASK8_HYBRID_OL_RATE and the OLTP loop from TASK8_HYBRID_OL_OLTP, and
runs the method's unchanged module), in the order task8_compare would run
it. No task 8 file changes, and task8_compare's b_oltp stages (both loads
closed loop) run as before.

A configuration is (workers, policy, d, rate, OLTP threads); the rates and
the thread counts are lists, so one invocation runs a grid of points, and
--resume adds points to a directory:

    --workers, --requests-per-worker   the manifest: workers x requests per worker
                                       requests (at most 160, the fixtures); no
                                       worker runs them, and at most 48 are in
                                       flight (the pools), the rest wait their turn
    --arrival-rate R[,R...]            the requests arrive at a fixed rate, R a
                                       second: one every 1 / R seconds
    --arrival-ramp R[,R...], --ramp-seconds S
                                       in place of --arrival-rate: one run in
                                       which the requests' rate rises through
                                       these levels, S seconds each, one request
                                       every 1 / R seconds from a level's begin;
                                       the ramp sends as many requests as the
                                       manifest has
    --durability relaxed               the run database's commits do not wait
                                       for the log's flush (default full)
    --arrival-start S                  the first request arrives S seconds after
                                       the release (default 0); the OLTP
                                       transactions begin at the release, so they
                                       run alone for S seconds
    --oltp-loop closed|open            closed: T threads that think (S s on
                                       average), run a transaction and think
                                       again, as in the hybrid. open (the
                                       default without a stage): T streams that
                                       send in turn, each one transaction every
                                       S s, T / S a second whatever has ended
    --oltp-streams T[,T...]            the OLTP threads or streams (default: as
                                       many as --workers); 0: a run without OLTP
    --oltp-think S                     the think time (default 15), with b_oltp's
                                       default mix
    --oltp-mix KIND:W[,KIND:W...]      the mix in place of b_oltp's default: the
                                       weights of its kinds (seat_hold,
                                       price_change, ops_retime), numbers that
                                       add up to 100; a kind not named gets 0.
                                       The open loop takes decimals too, for a
                                       kind rarer than one in a hundred:
                                       seat_hold:49.995,price_change:0.01,ops_retime:49.995
    --oltp-seconds S                   the open loop's OLTP transactions arrive
                                       for S seconds after the release only (the
                                       ones that arrived still run); default:
                                       until the last request ends
    --oltp-procedures                  the open loop's OLTP transactions as
                                       natively compiled procedures, one call
                                       each (SQL Server's memory-optimized
                                       tables; seat_hold and ops_retime only;
                                       the oltp command takes it too)
    --measure S                        the run line adds `measured`: the run in
                                       the S seconds after the warm-up (default:
                                       the stage's, else nothing)
    --warmup S                         requests that arrive in the first S seconds
                                       after the first arrival (default 40) are
                                       not judged
    --pass-completion X, --pass-backlog-growth Y
                                       a run passes (keeps up) when at least X
                                       (default 0.99) of the judged requests
                                       complete and the backlog grows by at most
                                       Y (default 0.05) of the arrival rate
    --policies, --reasoning-seconds, --seeds, --methods, --deadline, --llm,
    --llm-model, --llm-base-url, --resume     as task8_compare's

The stages. The two the family began with carry the hybrid's settings (3
requests per worker, d 5 s, a 300 s deadline counted from a request's
arrival, think 15 s, seed 0), all four methods and both loads open loop:

    hybrid-ol-smoke   8 x 3 requests, private, 0.4 requests/s, 8 streams
    hybrid-ol-skew    16 x 3 requests, 0.8 requests/s, 16 streams,
                      hotspot:0, 0.25, 0.5, 0.75, 0.9 and 1

The capacity stages ask how much OLTP load a method bears while it keeps
up with a given request rate: 16 x 10 = 160 requests, hotspot:0, d 5 s
(a request takes 20 s without conflicts), a 300 s deadline, OLTP closed
loop with think 5 s (T threads offer about 12 T transactions a minute),
seed 0. Their methods are the ones without Dory, plain and long-ssi (on
SQL Server --methods long-ssi: plain has not been run there):

    hybrid-ol-cal-oltp     OLTP alone (the `oltp` command), 300 s each at
                           1, 2, 4, 8, 12, 16, 24, 36 and 48 threads
    hybrid-ol-cal-agents   the requests alone (0 threads) at 0.1, 0.2,
                           0.3, 0.4 and 0.5 requests/s
    hybrid-ol-pilot        3 x 3: 0.1, 0.2 and 0.4 requests/s with 4, 12
                           and 36 threads
    hybrid-ol-grid         5 x 7: 0.1 to 0.5 requests/s with 4, 8, 12,
                           16, 24, 36 and 48 threads; the pilot's points
                           are among them, so --resume keeps its runs

The stage over time shows what the requests do to the OLTP transactions
beside them, in the form of a throughput-collapse figure
(plots/task8/plot_task8_hybrid_ol_timeline.py): the capacity stages'
160 requests at 0.5 a second, entering 60 s after the release, beside
OLTP transactions that are open loop too, 4 streams that each send one
every 0.25 s (16 a second):

    hybrid-ol-timeline     `oltp`: the OLTP transactions alone for 380 s
                           (as long as the requests take to arrive);
                           `run`: the methods, the requests from 60 s on

The stage of the OLTP transactions' own capacity has no request at all:
the transactions alone, open loop, in one run in which the arrival rate
rises a level at a time (a ramp: --oltp-ramp, --ramp-seconds), to see
where the throughput they complete stops following the rate and whether
it falls (plots/task8/plot_task8_hybrid_ol_oltp_rate.py draws it). The
capacity stages' manifest at hotspot:0.8, so 80% of the transactions
want one row. What is still queued at a level's end goes on into the
next, and oltp_alone.md has the run level by level. Its commits do not
wait for the log's flush (--oltp-durability relaxed: set on the run's
database after its reset, PostgreSQL synchronous_commit off, SQL Server
delayed durability), so the disk's flush rate is not what the run
measures; how many processors the database may use is the machine's to
set (the result set's run script limits its container to one):

    hybrid-ol-oltp-rate    `oltp`: 24 levels of 10 s, 150 to 3600
                           transactions a second in steps of 150

The stage of the requests' own capacity is that stage's counterpart: the
requests alone, no OLTP transaction beside them, in one run in which
their arrival rate rises a level at a time (--arrival-ramp), at
hotspot:0.8 and with the same relaxed durability (--durability relaxed),
to see where the requests a method completes stop following the rate
(plots/task8/plot_task8_hybrid_ol_agents_rate.py draws it). A request
takes 20 s without conflicts and the fixtures hold 160 requests, so the
levels are long and the rates low; summary.md has each run level by
level:

    hybrid-ol-agents-rate  `run`: 16 x 9 = 144 requests, 8 levels of
                           80 s, 0.05 to 0.4 requests a second in steps
                           of 0.05 (3 to 24 a minute)

The stage of the hybrid at fixed rates has both loads open loop in the
two rate stages' setting (hotspot:0.8, relaxed durability), at the points
of a cross of five: the requests at 4 a minute beside 500, 700 and 900
OLTP transactions a second, and 700 transactions a second beside the
requests at 2, 4 and 6 a minute. A point runs 5 minutes, all of them
measured (no warm-up), and then nothing more arrives, no OLTP transaction
either (--oltp-seconds), while the requests still under way end, at most
the stage's 100 s deadline after their arrival. What a
point gives is the pair (OLTP transactions done a second, requests
completed a minute) in the measured time: the run line's `measured`
(--measure; task8_hybrid_ol.measured), which also has what became of the requests
that arrived in it, both backlogs, and how long the requests' database
transactions were open (plots/task8/plot_task8_hybrid_ol_cross.py draws
the points). Its methods are plain and the two Dory methods (on SQL
Server --methods long-ssi):

    hybrid-ol-cross        `run`: 4 x 5 = 20 requests at 4 a minute,
                           beside 50, 70 and 90 streams that each send a
                           transaction every 0.1 s (500, 700 and 900 a
                           second) for 300 s. The cross's other two
                           points: --workers 2 --arrival-rate 0.0333...
                           and --workers 6 --arrival-rate 0.1, with
                           --oltp-streams 70 (10 and 30 requests, 2 and
                           6 a minute)

A real model takes about 7 s a request (gpt-4o), so its runs give the
rate themselves (--llm real --reasoning-seconds 0 --arrival-rate 2.3).
From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m premise_bench.task8_hybrid_ol_compare oltp --stage hybrid-ol-cal-oltp \\
        --output results/hybrid-ol-capacity

    python -m premise_bench.task8_hybrid_ol_compare run --stage hybrid-ol-grid \\
        --output results/hybrid-ol-capacity

    python -m premise_bench.task8_hybrid_ol_compare run --stage hybrid-ol-grid \\
        --arrival-rate 0.35,0.45 --oltp-streams 20,28 --resume \\
        --output results/hybrid-ol-capacity

    python -m premise_bench.task8_hybrid_ol_compare summarize DIRECTORY... --output OUT

    python -m premise_bench.task8_hybrid_ol_compare remeasure DIRECTORY...

`oltp` runs the OLTP transactions of a configuration alone, for --seconds
(default 300, or the stage's) at each thread count: what they complete a minute, and the
conflict exposure E, the writes a request's row gets while a request
runs without conflicts (the row's committed writes a second x 4 d). Its
lines go to oltp_alone.jsonl and oltp_alone.md; a summary then also
shows each run's OLTP throughput as a share of the one alone.

The output directory is task8_compare's (named results/hybrid-ol-*: the
hybrid's test reads every results/task8-* set as one of its own):
config.json, manifests/, runs/
(each run's output and, as <name>.b_oltp_events.jsonl.gz, every OLTP
transaction's event), logs/, runs.jsonl, requests.jsonl,
model_calls.jsonl, summary.md, sweep.csv and timeline.csv. Keys are
task8_compare's with the rate, the OLTP threads and the think time,
before the model's suffix: w16-h0-d5-a0.4-c12-k5 (w16: the manifest of
16 workers; c: closed loop, t: open loop; -t0 without OLTP; -e60 after
the rate when the first request arrives 60 s after the release; with a
ramp -ar0.05-0.4x80 in place of the rate: its first and last level and a
level's seconds). A run
line is task8_compare's line of a run with b_oltp, with hybrid_ol (rate,
the first arrival, streams, think, the OLTP loop, the warm-up, the most
requests in flight, how many waited for a turn, the last arrival, how
late requests started), oltp_open or oltp_closed (the OLTP summary's
block of that loop), oltp_phases (the OLTP transactions done before the
first arrival and from the first to the last, each a minute, and the
second as a share of the first), feasibility (task8_hybrid_ol.feasibility: completion, the backlog, pass)
and exposure; a request line also has arrival and arrival_rate, and its
latency counts from the arrival. A run on a ramp has the ramp's average
as its rate, hybrid_ol's `ramp` (the levels' rates and seconds) and
`ramp` with the run level by level (task8_hybrid_ol.request_levels); it
is not judged, and is no point of the grids. A run with relaxed
durability has hybrid_ol's `durability`: what was asked for and the
setting its database reported, and one whose OLTP transactions arrived
for a given time only (--oltp-seconds) has hybrid_ol's `oltp_seconds`. A
run with a measured time (--measure) has `measured`. A
run is valid as a run with b_oltp is
(a timed-out request does not make it invalid, with or without OLTP;
b_oltp_check must pass), and when it ran at the rate and with the OLTP
loop asked for. Whether it passed is a result, not its validity.

summary.md has, per configuration and method, the requests' table (with
completion, the backlog's growth and pass), the OLTP table and Dory's;
then the grid of rates by OLTP threads, first with the methods that pass
at each point and then per method, and each method's feasible range: at
each rate the most OLTP transactions a minute among the passing points,
and at each thread count the largest passing rate. Runs whose requests
enter after the release are no points of these grids; their OLTP table
has the transactions a minute before the requests and with them.
summarize with --warmup, --pass-completion or --pass-backlog-growth
judges the recorded runs again with other limits. remeasure writes the
`measured` of each directory's run lines again, in the measured time the
line has, from the run's result and OLTP events in runs/ (so a line
written before `measured` had a field gets it); nothing else of a line
changes, and a line without `measured` or without its files is kept.

timeline.csv has each run with OLTP transactions over time: a row per
run and step of 5 s from the release to the last request's end, with
the OLTP transactions done and failed in the step, the requests that
arrived, ended and completed in it, and the requests in progress at its
end; an OLTP-alone run has rows too, as method oltp-alone. The OLTP
transactions of a configuration are the same in every run (open loop
they arrive at the same times; closed loop, with one seed, the threads
think the same times), so a step of a run reads against the same step
of the run alone.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import datetime as dt
import gzip
import json
import math
import re
from pathlib import Path
from typing import Any, Iterator

from premise_bench import task8_common as common
from premise_bench import task8_compare as compare
from premise_bench import task8_hybrid_ol as hybrid_ol
from premise_bench.task8_b_oltp import DEFAULT_MIX, KINDS

# method -> (module, its command-line arguments): every method through the launcher.
METHODS: dict[str, tuple[str, list[str]]] = {
    "plain": ("premise_bench.task8_hybrid_ol_method", ["--method", "plain"]),
    "long-ssi": ("premise_bench.task8_hybrid_ol_method", ["--method", "long-ssi"]),
    "dory": ("premise_bench.task8_hybrid_ol_method", ["--method", "dory", "--variant", "dory"]),
    "dory-facts": ("premise_bench.task8_hybrid_ol_method", ["--method", "dory-facts", "--variant", "dory-facts"]),
}

# What the first stages share with the hybrid's closed-loop stages (task8_compare.B_OLTP_FIXED) and its think time.
FIXED = {"reasoning_seconds": [5.0], "seeds": [0], "requests_per_worker": 3, "deadline": 300.0, "oltp_think": 15.0}
# The capacity stages: as many requests as the fixtures hold, the OLTP transactions closed loop. The methods
# are the ones without Dory: no transaction around the request, and one long transaction.
CAPACITY = {
    "workers": [16], "requests_per_worker": 10, "policies": ["hotspot:0"], "reasoning_seconds": [5.0],
    "seeds": [0], "deadline": 300.0, "oltp_loop": "closed", "oltp_think": 5.0,
    "methods": ["plain", "long-ssi"],
}
# Over time: the OLTP transactions, open loop as the requests are (4 streams that each send one every 0.25 s:
# 16 a second whatever the database does), run alone for a minute, then the requests enter; alone they run as
# long as the requests arrive.
TIMELINE = {
    **CAPACITY, "oltp_loop": "open", "oltp_think": 0.25, "oltp_streams": [4], "arrival_rates": [0.5],
    "arrival_start": 60.0, "alone_seconds": 380.0,
}
# The OLTP transactions' own capacity: alone, open loop, one run in which the arrival rate rises a level
# every 10 s, from 150 to 3600 transactions a second (a ramp); hotspot:0.8 puts 80% of them on one row. The
# commits do not wait for the log's flush, so the disk is not what the run measures.
OLTP_RATE = {
    **CAPACITY, "policies": ["hotspot:0.8"], "oltp_loop": "open", "oltp_streams": [16], "alone": True,
    "oltp_ramp": [150.0 * level for level in range(1, 25)], "ramp_seconds": 10.0,
    "oltp_durability": "relaxed",
}
# The requests' own capacity, the counterpart of the stage above: the requests alone, no OLTP transaction
# beside them, one run in which their arrival rate rises a level every 80 s, from 0.05 to 0.4 requests a second
# (3 to 24 a minute), on the same hotspot:0.8 and with the same relaxed durability. A request takes 20 s
# without conflicts (4 d), so a level is four of those; the ramp sends 4, 8, ..., 32 requests a level, 144,
# and the fixtures hold 160.
AGENTS_RATE = {
    **CAPACITY, "policies": ["hotspot:0.8"], "requests_per_worker": 9, "oltp_streams": [0],
    "arrival_ramp": [level / 20 for level in range(1, 9)], "ramp_seconds": 80.0, "durability": "relaxed",
}
# The hybrid at fixed rates, both loads open loop, in the two rate stages' setting: the points of a cross of
# five. 4 x 5 = 20 requests at 4 a minute arrive over 5 minutes, all of them measured (no warm-up), beside 500,
# 700 and 900 OLTP transactions a second (50, 70 and 90 streams that each send one every 0.1 s), which arrive for
# those 5 minutes only: the requests still under way then end with no new transaction beside them. The cross's
# other two points, the requests at 2 and 6 a minute beside 700 transactions a second, have 10 and 30 requests
# (--workers 2 and 6). A request has 100 s from its arrival (the other stages' 300 s would let a run of 5
# minutes go on for as long again). The methods on PostgreSQL: no transaction around the request, and one long
# transaction around it.
CROSS = {
    **CAPACITY, "workers": [4], "policies": ["hotspot:0.8"], "requests_per_worker": 5, "arrival_rates": [4 / 60],
    "deadline": 100.0,
    "oltp_loop": "open", "oltp_think": 0.1, "oltp_streams": [50, 70, 90], "oltp_seconds": 300.0,
    "durability": "relaxed", "warmup": 0.0, "measure": 300.0, "methods": ["plain", "long-ssi"],
}
STAGES: dict[str, dict[str, Any]] = {
    "hybrid-ol-smoke": {
        "workers": [8], "policies": ["private"], "arrival_rates": [0.4], "oltp_streams": [8], **FIXED,
    },
    "hybrid-ol-skew": {
        "workers": [16],
        "policies": ["hotspot:0", "hotspot:0.25", "hotspot:0.5", "hotspot:0.75", "hotspot:0.9", "hotspot:1"],
        "arrival_rates": [0.8], "oltp_streams": [16], **FIXED,
    },
    "hybrid-ol-cal-oltp": {**CAPACITY, "alone": True, "oltp_streams": [1, 2, 4, 8, 12, 16, 24, 36, 48]},
    "hybrid-ol-cal-agents": {**CAPACITY, "arrival_rates": [0.1, 0.2, 0.3, 0.4, 0.5], "oltp_streams": [0]},
    "hybrid-ol-pilot": {**CAPACITY, "arrival_rates": [0.1, 0.2, 0.4], "oltp_streams": [4, 12, 36]},
    "hybrid-ol-grid": {
        **CAPACITY, "arrival_rates": [0.1, 0.2, 0.3, 0.4, 0.5], "oltp_streams": [4, 8, 12, 16, 24, 36, 48],
    },
    "hybrid-ol-timeline": TIMELINE,
    "hybrid-ol-oltp-rate": OLTP_RATE,
    "hybrid-ol-agents-rate": AGENTS_RATE,
    "hybrid-ol-cross": CROSS,
}
DEFAULT_THINK = 15.0
DEFAULT_LOOP = "open"
DEFAULT_WARMUP = 40.0
ALONE_SECONDS = 300.0  # long enough for a few hundred transactions at the smallest thread counts
RAMP_SECONDS = 10.0  # a level of a ramp, without a stage's or the command line's
ALONE_SHARE = 0.95  # the feasible range by threads also wants this share of the OLTP throughput alone
REASONING_CALLS = 4  # a request's reasoning calls: without conflicts it takes this many times d


def config_key(
    workers: int, policy: str, d: float, rate: float, streams: int, think: float | None, backend: str,
    loop: str = "open", start: float = 0.0, ramp: dict[str, Any] | None = None,
) -> str:
    """
    task8_compare's key with the rate, the OLTP threads and the think time
    before the model's suffix: -t16-k15 open loop, -c12-k5 closed loop, -t0
    without OLTP; -e60 after the rate when the requests enter 60 s after
    the release. With a ramp of the requests, -ar0.05-0.4x80 in place of
    the rate: its first and last level and a level's seconds.
    """

    key = compare.config_key(workers, policy, d)
    if ramp is None:
        key += f"-a{rate:g}"
    else:
        key += f"-ar{ramp['rates'][0]:g}-{ramp['rates'][-1]:g}x{ramp['seconds']:g}"
    if start:
        key += f"-e{start:g}"
    key += "-t0" if streams == 0 else f"-{'t' if loop == 'open' else 'c'}{streams}-k{think:g}"
    return key if backend == "scripted" else f"{key}-{backend}"


def alone_key(
    workers: int, policy: str, d: float, streams: int, think: float, loop: str, ramp: dict[str, Any] | None = None
) -> str:
    """The key of an OLTP-alone run: no rate. With a ramp, its first and last level and a level's seconds."""

    key = f"{compare.config_key(workers, policy, d)}-oltp-"
    if ramp is not None:
        return key + f"r{ramp['rates'][0]:g}-{ramp['rates'][-1]:g}x{ramp['seconds']:g}"
    return key + f"{'t' if loop == 'open' else 'c'}{streams}-k{think:g}"


def ramp_id(ramp: dict[str, Any] | None, durability: str = "full") -> tuple:
    """
    What a ramp and relaxed durability add to a run's identity: the ramp's
    levels and a level's seconds, and "relaxed"; nothing without them.
    """

    return (() if ramp is None else ((*ramp["rates"], ramp["seconds"]),)) + (
        () if durability == "full" else (durability,)
    )


@contextlib.contextmanager
def launcher_methods() -> Iterator[None]:
    """task8_compare.run_method starting the methods through task8_hybrid_ol_method, in this process only."""

    saved = compare.METHODS
    compare.METHODS = METHODS
    try:
        yield
    finally:
        compare.METHODS = saved


# ============================================================
# The matrix
# ============================================================

def resolved(args: argparse.Namespace) -> argparse.Namespace:
    """task8_compare's arguments for the stage, with the command line's over it."""

    stage = STAGES[args.stage] if args.stage else {}

    def given(name: str) -> Any:
        return getattr(args, name, None)

    def joined(name: str) -> str | None:
        if given(name) is not None:
            return given(name)
        return ",".join(str(v) for v in stage[name]) if name in stage else None

    def over(name: str, default: Any) -> Any:
        return given(name) if given(name) is not None else stage.get(name, default)

    # The requests arrive at fixed rates or on a ramp; the command line's choice takes the stage's place.
    rates = given("arrival_rate")
    climb: list[float] | None = None
    if given("arrival_ramp") is not None:
        try:
            climb = [float(r) for r in str(given("arrival_ramp")).split(",")]
        except ValueError:
            raise SystemExit(f"--arrival-ramp {given('arrival_ramp')!r}: comma-separated rates, requests a second")
    elif rates is None and "arrival_ramp" in stage:
        climb = list(stage["arrival_ramp"])
    if rates is None and climb is None and "arrival_rates" in stage:
        rates = ",".join(str(r) for r in stage["arrival_rates"])
    streams: list[int | None] | None
    if given("oltp_streams") is not None:
        try:
            streams = [int(t) for t in str(given("oltp_streams")).split(",")]
        except ValueError:
            raise SystemExit(f"--oltp-streams {given('oltp_streams')!r}: comma-separated whole numbers")
    else:
        streams = list(stage["oltp_streams"]) if "oltp_streams" in stage else None
    ramp: list[float] | None
    if given("oltp_ramp") is not None:
        try:
            ramp = [float(r) for r in str(given("oltp_ramp")).split(",")]
        except ValueError:
            raise SystemExit(f"--oltp-ramp {given('oltp_ramp')!r}: comma-separated rates, transactions a second")
    else:
        ramp = list(stage["oltp_ramp"]) if "oltp_ramp" in stage else None
    return argparse.Namespace(
        stage=None,
        named=args.stage,
        alone=bool(stage.get("alone")),
        workers=joined("workers"),
        policies=joined("policies"),
        reasoning_seconds=joined("reasoning_seconds"),
        seeds=joined("seeds"),
        requests_per_worker=given("requests_per_worker") or stage.get("requests_per_worker", 3),
        methods=given("methods") or ",".join(stage.get("methods", METHODS)),
        calls=4,
        llm=given("llm"),
        llm_model=given("llm_model"),
        llm_base_url=given("llm_base_url"),
        b_oltp_ratio=None,
        b_oltp_think=None,
        arrival_rates=rates,
        arrival_ramp=climb,
        durability=over("durability", "full"),
        arrival_start=over("arrival_start", 0.0),
        seconds=over("seconds", stage.get("alone_seconds", ALONE_SECONDS)),
        oltp_loop=over("oltp_loop", DEFAULT_LOOP),
        oltp_streams=streams,
        oltp_ramp=ramp,
        ramp_seconds=over("ramp_seconds", RAMP_SECONDS),
        oltp_durability=over("oltp_durability", "full"),
        oltp_think=over("oltp_think", DEFAULT_THINK),
        oltp_mix=over("oltp_mix", None),
        oltp_seconds=over("oltp_seconds", None),
        oltp_procedures=over("oltp_procedures", False),
        measure=over("measure", None),
        deadline=over("deadline", common.DEADLINE_SECONDS),
        warmup=over("warmup", DEFAULT_WARMUP),
        pass_completion=over("pass_completion", hybrid_ol.PASS_COMPLETION),
        pass_backlog_growth=over("pass_backlog_growth", hybrid_ol.PASS_BACKLOG_GROWTH),
    )


def check_mix(text: str | None) -> dict[str, int | float]:
    """
    --oltp-mix's weights by kind, in b_oltp's order: KIND:W[,KIND:W...],
    numbers of 0 or more that add up to 100 (a whole number stays one; a
    decimal is for the open loop, task8_hybrid_ol.checked_spec); a kind
    that is not named gets 0. None: b_oltp's default mix.
    """

    if text is None:
        return dict(DEFAULT_MIX)
    weights: dict[str, int | float] = {}
    for item in str(text).split(","):
        kind, colon, weight = (part.strip() for part in item.partition(":"))
        try:
            number = int(weight) if weight.isdigit() else float(weight)
        except ValueError:
            number = -1.0
        if not colon or kind not in KINDS or kind in weights or not (0 <= number < float("inf")):
            raise ValueError(f"{item.strip()!r}: KIND:W, each of {', '.join(KINDS)} at most once, W 0 or more")
        weights[kind] = number
    if not math.isclose(sum(weights.values()), 100, abs_tol=1e-9):
        raise ValueError(f"the weights add up to {sum(weights.values()):g}, not 100")
    return {kind: weights.get(kind, 0) for kind in KINDS}


def check_limits(warmup: float, completion: float, growth: float) -> dict[str, float]:
    """The settings a run is judged with (task8_hybrid_ol.feasibility)."""

    if warmup < 0:
        raise SystemExit(f"--warmup {warmup}: 0 or more seconds")
    if not 0 < completion <= 1:
        raise SystemExit(f"--pass-completion {completion}: a share above 0, at most 1")
    if growth < 0:
        raise SystemExit(f"--pass-backlog-growth {growth}: 0 or more, a share of the arrival rate")
    return {"warmup": float(warmup), "completion": float(completion), "backlog_growth": float(growth)}


def matrix(args: argparse.Namespace, alone: bool = False) -> dict[str, Any]:
    """
    task8_compare's matrix with the arrival rates, the first arrival, the
    OLTP settings (loop, streams: a list, or None for as many as workers;
    think, mix) and the limits a run is judged with. alone: the matrix of the `oltp` command,
    which needs no rate and runs no thread count of 0, and may have a ramp
    (oltp_ramp, only with one: the open loop's arrival rate in levels, and
    a level's seconds).
    """

    with launcher_methods():  # the methods' names are checked against this family's
        chosen = compare.matrix(args)
    rates: list[float] = []
    climb = None
    if not alone and getattr(args, "arrival_ramp", None) is not None:
        if args.arrival_rates:
            raise SystemExit("--arrival-ramp takes the place of --arrival-rate: give one of them")
        try:
            levels, each = hybrid_ol.check_ramp(args.arrival_ramp, args.ramp_seconds)
        except ValueError as e:
            raise SystemExit(f"--arrival-ramp, --ramp-seconds: {e}")
        climb = {"rates": levels, "seconds": each}
        rates = [hybrid_ol.ramp_rate(levels, each)]  # the run's average, where a run has one rate
    elif not alone:
        if not args.arrival_rates:
            raise SystemExit("give --stage or --arrival-rate: the requests' arrival rate, requests a second")
        try:
            rates = [hybrid_ol.check_rate(r) for r in str(args.arrival_rates).split(",")]
        except ValueError as e:
            raise SystemExit(f"--arrival-rate: {e}")
    try:
        start = hybrid_ol.check_start(getattr(args, "arrival_start", 0.0))
    except ValueError as e:
        raise SystemExit(f"--arrival-start: {e}")
    try:
        loop = hybrid_ol.check_loop(args.oltp_loop)
    except ValueError as e:
        raise SystemExit(f"--oltp-loop: {e}")
    streams, think = args.oltp_streams, args.oltp_think
    if streams is not None:
        if alone:
            streams = [t for t in streams if t != 0]
        if not streams or any(t < 0 for t in streams):
            raise SystemExit(f"--oltp-streams {args.oltp_streams}: {'1' if alone else '0'} or more each")
        if len(set(streams)) != len(streams):
            raise SystemExit(f"--oltp-streams {args.oltp_streams}: a count twice")
    if think is None or think <= 0:
        raise SystemExit(f"--oltp-think {think}: a positive time, s")
    ramp = None
    if getattr(args, "oltp_ramp", None) is not None:
        if not alone or loop != "open":
            raise SystemExit("--oltp-ramp: the oltp command's open loop only")
        try:
            levels, each = hybrid_ol.check_ramp(args.oltp_ramp, args.ramp_seconds)
        except ValueError as e:
            raise SystemExit(f"--oltp-ramp, --ramp-seconds: {e}")
        ramp = {"rates": levels, "seconds": each}
    try:
        durability = hybrid_ol.check_durability(getattr(args, "oltp_durability", None) or "full")
    except ValueError as e:
        raise SystemExit(f"--oltp-durability: {e}")
    if durability != "full" and not alone:
        raise SystemExit("--oltp-durability: the oltp command only")
    try:
        relaxed = hybrid_ol.check_durability(getattr(args, "durability", None) or "full")
    except ValueError as e:
        raise SystemExit(f"--durability: {e}")
    try:
        until = hybrid_ol.check_oltp_seconds(getattr(args, "oltp_seconds", None))
    except ValueError as e:
        raise SystemExit(f"--oltp-seconds: {e}")
    if until is not None and not alone and loop != "open":
        raise SystemExit("--oltp-seconds ends the open loop's arrivals: the closed loop has none")
    measure = getattr(args, "measure", None)
    if measure is not None and not (isinstance(measure, (int, float)) and 0 < measure < float("inf")):
        raise SystemExit(f"--measure {measure}: a positive time, s")
    try:
        mix = check_mix(getattr(args, "oltp_mix", None))
    except ValueError as e:
        raise SystemExit(f"--oltp-mix: {e}")
    procedures = bool(getattr(args, "oltp_procedures", False))
    if procedures:
        if loop != "open":
            raise SystemExit("--oltp-procedures: the open loop's OLTP transactions only")
        try:
            hybrid_ol.check_procedures(mix or DEFAULT_MIX)
        except ValueError as e:
            raise SystemExit(f"--oltp-procedures: {e}")
    return {
        **chosen,
        "arrival_rates": rates,
        "arrival_start": start,
        **({} if climb is None else {"arrival_ramp": climb}),
        **({} if relaxed == "full" or alone else {"durability": relaxed}),
        **({} if until is None or alone else {"oltp_seconds": until}),
        **({} if measure is None or alone else {"measure": float(measure)}),
        **({} if ramp is None else {"oltp_ramp": ramp}),
        **({} if durability == "full" else {"oltp_durability": durability}),
        **({"oltp_procedures": True} if procedures else {}),
        "oltp": {"loop": loop, "streams": streams, "think": float(think), "mix": mix},
        "feasibility": check_limits(args.warmup, args.pass_completion, args.pass_backlog_growth),
    }


def streams_of(oltp: dict[str, Any], workers: int) -> list[int]:
    """The OLTP thread counts to run with a manifest of `workers`: the matrix's, or as many as workers."""

    return list(oltp["streams"]) if oltp["streams"] is not None else [workers]


def oltp_spec(oltp: dict[str, Any], streams: int) -> dict[str, Any] | None:
    """The method process's --b-oltp: the streams as threads, the think time and the mix; None for 0 streams."""

    if streams == 0:
        return None
    return {"threads": streams, "think": oltp["think"], "mix": oltp["mix"]}


def request_seconds(d: float) -> float | None:
    """The time a request takes without conflicts: its reasoning calls; None when d is 0 (a real model's own time)."""

    return REASONING_CALLS * d if d > 0 else None


def oltp_connections(manifest: dict[str, Any], streams: int, loop: str) -> int:
    """The connections the OLTP transactions hold: a thread's each (closed), or a requested row's each (open)."""

    if streams == 0:
        return 0
    return streams if loop == "closed" else len({r["date"] for r in manifest["requests"]})


# ============================================================
# Lines
# ============================================================

TIMED_OUT = re.compile(r"\d+ timed_out")


def run_line(
    method: str,
    run_id: str,
    workers: int,
    policy: str,
    d: float,
    seed: int,
    manifest: dict[str, Any],
    ran: dict[str, Any],
    llm: dict[str, Any] | None,
    key: str,
    rate: float,
    spec: dict[str, Any] | None,
    loop: str = "open",
    limits: dict[str, float] | None = None,
    start: float = 0.0,
    ramp: dict[str, Any] | None = None,
    durability: str = "full",
    oltp_seconds: float | None = None,
    measured: dict[str, Any] | None = None,
    procedures: bool = False,
) -> dict[str, Any]:
    """
    task8_compare's line of a run (with b_oltp when spec is given: the OLTP
    threads, think and mix; None: a run without OLTP), with this
    configuration's key, hybrid_ol, the OLTP block of its loop (oltp_open or
    oltp_closed), oltp_phases (the OLTP transactions done a minute before
    the first arrival, `start` seconds after the release, and from it to
    the last), feasibility (judged with limits: warmup, completion,
    backlog_growth), exposure, and the family's checks. ramp (the levels'
    rates and seconds): the requests arrived on it, `rate` is its average,
    the line adds `ramp` with the run level by level
    (task8_hybrid_ol.request_levels) and the run is not judged. durability
    relaxed: hybrid_ol adds what the run's database reported. oltp_seconds:
    the OLTP transactions arrived for that long only, and hybrid_ol has it.
    measured (measured_of): the run in its measured time, which the line
    has as `measured`. procedures: the OLTP transactions were asked to run
    as natively compiled procedures, and hybrid_ol has "oltp_procedures".
    """

    limits = limits or check_limits(DEFAULT_WARMUP, hybrid_ol.PASS_COMPLETION, hybrid_ol.PASS_BACKLOG_GROWTH)
    line = compare.run_line(
        method, run_id, workers, policy, d, seed, manifest, ran, 4, llm,
        {"ratio": spec["threads"] / workers, **spec} if spec else None,
    )
    # A timed-out request is a result to report without OLTP too: the run did not keep up.
    problems = [p for p in line["problems"] if spec or not TIMED_OUT.fullmatch(p)]
    block: dict[str, Any] = {
        "rate": rate,
        "first_arrival": start,
        "streams": spec["threads"] if spec else 0,
        "think": spec["think"] if spec else None,
        "oltp_loop": loop if spec else None,
        "warmup": limits["warmup"],
        **({} if ramp is None else {"ramp": ramp}),
        **({} if durability == "full" else {"durability": {"asked": durability, "database": None}}),
        **({} if oltp_seconds is None else {"oltp_seconds": oltp_seconds}),
    }
    of_loop = feasibility = exposure = phases = levels = None
    result = ran["result"]
    if result is not None:
        ran_open = result.get("hybrid_ol")
        if ran_open is None:
            problems.append("the run's requests did not arrive open loop")
        else:
            if ran_open["rate"] != rate:
                problems.append(f"the run's arrival rate ({ran_open['rate']:g}) is not the one asked for ({rate:g})")
            if ran_open.get("first_arrival", 0.0) != start:
                problems.append(
                    f"the run's first arrival ({ran_open.get('first_arrival', 0.0):g} s) is not the one asked for "
                    f"({start:g} s)"
                )
            if ran_open.get("ramp") != ramp:
                problems.append("the run's requests did not arrive on the ramp asked for")
            if ran_open.get("oltp_seconds") != oltp_seconds:
                problems.append("the run's OLTP transactions did not arrive for the time asked for")
            if bool(ran_open.get("oltp_procedures")) != procedures:
                problems.append(
                    "the run's OLTP transactions did " + ("not " if procedures else "")
                    + "run as natively compiled procedures"
                )
            if durability != "full":
                block["durability"]["database"] = ran_open.get("durability")
                if not ran_open.get("durability"):
                    problems.append(f"the run's database did not get {durability} durability")
            block.update({
                k: v for k, v in ran_open.items()
                if k not in ("rate", "oltp", "first_arrival", "ramp", "durability", "oltp_seconds")
            })
        if spec:
            oltp = result.get("b_oltp") or {}
            of_loop = oltp.get(loop)
            if loop == "open" and of_loop is None:
                problems.append("the run's OLTP transactions did not arrive open loop")
            if loop == "closed" and (of_loop is None or "open" in oltp):
                problems.append("the run's OLTP transactions did not run closed loop")
            exposure = hybrid_ol.exposure(oltp.get("rows") or {}, manifest, request_seconds(d))
            phases = oltp.get("phases")
        if ramp is None:
            feasibility = hybrid_ol.feasibility(
                result["records"], rate, limits["warmup"], limits["completion"], limits["backlog_growth"],
                start=start,
            )
        else:  # on a ramp no one rate is to keep up with
            levels = hybrid_ol.request_levels(result["records"], ramp["rates"], ramp["seconds"], start)
    ordered: dict[str, Any] = {}
    for name, value in line.items():
        if name in ("valid", "problems"):
            continue
        ordered[name] = value
        if name == "reasoning_seconds":
            ordered["hybrid_ol"] = block
        if name == "b_oltp_check" and spec:
            ordered[f"oltp_{loop}"] = of_loop
            ordered["oltp_phases"] = phases
    ordered["config"] = key
    if result is not None:
        ordered["feasibility"] = feasibility
        if spec:
            ordered["exposure"] = exposure
        if ramp is not None:
            ordered["ramp"] = {**ramp, "levels": levels}
        if measured is not None:
            ordered["measured"] = measured
    ordered["valid"] = not problems
    ordered["problems"] = problems
    return ordered


def request_lines(line: dict[str, Any], result: dict[str, Any]) -> list[dict[str, Any]]:
    return [{**l, "arrival_rate": line["hybrid_ol"]["rate"]} for l in compare.request_lines(line, result)]


def loop_of(line: dict[str, Any]) -> str | None:
    """The OLTP loop of a run line: None without OLTP, open on a line written before the loop was recorded."""

    block = line["hybrid_ol"]
    return None if block["streams"] == 0 else block.get("oltp_loop") or "open"


def start_of(line: dict[str, Any]) -> float:
    """The first arrival of a run line, seconds after the release: 0 on a line written before it was a setting."""

    return line["hybrid_ol"].get("first_arrival") or 0.0


def done_key(line: dict[str, Any]) -> tuple:
    block = line["hybrid_ol"]
    return (line["method"], line["workers"], line["policy"], line["reasoning_seconds"], line["seed"],
            block["rate"], block["streams"], block["think"], loop_of(line), start_of(line),
            *ramp_id(block.get("ramp"), (block.get("durability") or {}).get("asked", "full")),
            *until_id(block.get("oltp_seconds")))


# ============================================================
# A run of the matrix
# ============================================================

def check_resume(output: Path, config: dict[str, Any], chosen: dict[str, Any]) -> None:
    """
    A directory keeps one request count, model, think time, mix, OLTP
    loop and way of running the OLTP transactions (procedures or not);
    rates, threads and first arrivals may be added.
    """

    def kept(of: dict[str, Any]) -> dict[str, Any]:
        oltp = of.get("oltp") or {}
        return {
            "requests_per_worker": of.get("requests_per_worker"),
            "llm": of.get("llm"),
            "oltp": {"loop": oltp.get("loop", "open"), "think": oltp.get("think"), "mix": oltp.get("mix")},
            "oltp_procedures": bool(of.get("oltp_procedures")),
        }

    was, now = kept(config), kept(chosen)
    for name in was:
        if was[name] != now[name]:
            raise SystemExit(f"{output} was run with {name} {was[name]}, not {now[name]}")


def check_connections(server: dict[str, Any], requests: int, oltp: int) -> None:
    in_flight = min(requests, common.MAX_WORKERS)
    needed = common.required_connections(in_flight) + oltp
    if int(server["max_connections"]) < needed:
        raise SystemExit(f"max_connections {server['max_connections']} < {needed}")


def run(args: argparse.Namespace) -> None:
    given = resolved(args)
    if given.alone:
        raise SystemExit(f"stage {given.named} runs the OLTP transactions alone: use the oltp command")
    chosen = matrix(given)
    output: Path = args.output
    if (output / "runs.jsonl").exists() and not args.resume:
        raise SystemExit(f"{output} holds runs; give --resume or another --output")
    config_path = output / "config.json"
    config = json.loads(config_path.read_text()) if config_path.exists() else {}
    if args.resume and "requests_per_worker" in config:
        check_resume(output, config, chosen)
    llm = chosen.get("llm")
    backend = llm["backend"] if llm else "scripted"
    oltp, limits, start = chosen["oltp"], chosen["feasibility"], chosen["arrival_start"]
    loop = oltp["loop"]
    ramp, durability = chosen.get("arrival_ramp"), chosen.get("durability", "full")
    climb = (ramp["rates"], ramp["seconds"]) if ramp else None
    oltp_seconds, measure = chosen.get("oltp_seconds"), chosen.get("measure")
    procedures = bool(chosen.get("oltp_procedures"))
    if ramp is not None:
        sends = sum(hybrid_ol.ramp_counts(*climb))
        for workers in chosen["workers"]:
            if workers * chosen["requests_per_worker"] != sends:
                raise SystemExit(
                    f"the ramp sends {sends} requests; --workers {workers} x --requests-per-worker "
                    f"{chosen['requests_per_worker']} is {workers * chosen['requests_per_worker']}"
                )
    deadline = given.deadline
    llm_env = compare.llm_environment(given)
    for sub in ("manifests", "runs", "logs"):
        (output / sub).mkdir(parents=True, exist_ok=True)

    built = common.build_template()
    print(f"{common.TASK8_TEMPLATE}: {'built' if built else 'kept'}", flush=True)
    server = common.server_settings()

    keys = [
        (workers, policy, d, rate, streams)
        for workers in chosen["workers"]
        for policy in chosen["policies"]
        for d in chosen["reasoning_seconds"]
        for rate in chosen["arrival_rates"]
        for streams in streams_of(oltp, workers)
    ]
    manifests = {
        (workers, policy, seed): common.make_manifest(workers, policy, seed, chosen["requests_per_worker"])
        for seed in chosen["seeds"]
        for workers, policy in {(k[0], k[1]) for k in keys}
    }
    # At most MAX_WORKERS requests are in flight; the OLTP transactions have connections of their own.
    check_connections(
        server,
        max(chosen["workers"]) * chosen["requests_per_worker"],
        max(oltp_connections(manifests[(k[0], k[1], seed)], k[4], loop) for k in keys for seed in chosen["seeds"]),
    )

    def key_of(workers: int, policy: str, d: float, rate: float, streams: int) -> str:
        return config_key(workers, policy, d, rate, streams, oltp["think"], backend, loop, start, ramp)

    orders = {
        f"{key_of(*key)}-s{seed}": compare.method_order(chosen["methods"], key_of(*key), seed)
        for seed in chosen["seeds"]
        for key in keys
    }
    config.update({
        **chosen,
        "stage": args.stage,
        "deadline_seconds": deadline,
        "orders": {**config.get("orders", {}), **orders},
        "server": server,
        "versions": common.versions(),
        "pool_size": common.POOL_SIZE,
    })
    config_path.write_text(json.dumps(config, indent=2))

    kept = compare.kept_runs(output) if args.resume else []
    done = {done_key(l) for l in kept}
    # Start the three files again from the kept runs.
    files = {name: open(output / name, "w") for name in ("runs.jsonl", "requests.jsonl", "model_calls.jsonl")}
    try:
        for line in kept:
            files["runs.jsonl"].write(json.dumps(line) + "\n")
            result = compare.load_result(output, line)
            for l in request_lines(line, result):
                files["requests.jsonl"].write(json.dumps(l) + "\n")
            for l in compare.model_call_lines(line, result):
                files["model_calls.jsonl"].write(json.dumps(l) + "\n")
        for f in files.values():
            f.flush()

        lines = list(kept)
        for seed in chosen["seeds"]:
            for workers, policy, d, rate, streams in keys:
                key = key_of(workers, policy, d, rate, streams)
                spec = oltp_spec(oltp, streams)
                manifest = manifests[(workers, policy, seed)]
                manifest_path = output / "manifests" / f"{key}-s{seed}.json"
                manifest_path.write_text(json.dumps(manifest, indent=2))
                until = oltp_seconds if spec else None  # a run without OLTP transactions has no arrivals to end
                env = {
                    **llm_env, hybrid_ol.RATE_ENV: repr(rate), hybrid_ol.OLTP_ENV: loop,
                    hybrid_ol.START_ENV: repr(start),
                    **({} if ramp is None else {hybrid_ol.RAMP_ENV: json.dumps(ramp)}),
                    **({} if durability == "full" else {hybrid_ol.DURABILITY_ENV: durability}),
                    **({} if until is None else {hybrid_ol.OLTP_SECONDS_ENV: repr(until)}),
                    **({hybrid_ol.PROCEDURES_ENV: "1"} if procedures and spec else {}),
                }
                # A run lasts until its last arrival's request ends.
                timeout = max(hybrid_ol.arrivals(manifest, rate, start, climb).values()) + 4 * deadline + 600
                for method in orders[f"{key}-s{seed}"]:
                    asked = (method, workers, policy, d, seed, rate, streams,
                             spec["think"] if spec else None, loop if spec else None, start,
                             *ramp_id(ramp, durability), *until_id(until))
                    if asked in done:
                        continue
                    run_id = compare.new_run_id(key, seed)
                    print(f"{method} {key} seed {seed} ({run_id})", flush=True)
                    with launcher_methods():
                        ran = compare.run_method(
                            method, manifest_path, run_id, d, output, timeout, deadline, 4, env, spec
                        )
                    line = run_line(
                        method, run_id, workers, policy, d, seed, manifest, ran, llm, key, rate, spec, loop, limits,
                        start, ramp, durability, until,
                        measured_of(output, method, run_id, ran["result"], bool(spec), limits["warmup"], measure),
                        procedures=procedures and bool(spec),
                    )
                    files["runs.jsonl"].write(json.dumps(line) + "\n")
                    if ran["result"] is not None:
                        for l in request_lines(line, ran["result"]):
                            files["requests.jsonl"].write(json.dumps(l) + "\n")
                        for l in compare.model_call_lines(line, ran["result"]):
                            files["model_calls.jsonl"].write(json.dumps(l) + "\n")
                    for f in files.values():
                        f.flush()
                    lines.append(line)
                    print("  " + run_report(line), flush=True)
    finally:
        for f in files.values():
            f.close()
    print(write_summary(lines, read_requests([output]), output, read_alone([output])))
    write_timeline([output], output)


def measured_of(
    output: Path, method: str, run_id: str, result: dict[str, Any] | None, oltp: bool, warmup: float,
    measure: float | None,
) -> dict[str, Any] | None:
    """
    A run in the `measure` seconds after the warm-up
    (task8_hybrid_ol.measured), with its OLTP events read from the file
    beside its output; None without a measured time or a result.
    """

    if measure is None or result is None:
        return None
    events = read_events(events_path(output, {"method": method, "run_id": run_id})) if oltp else None
    return hybrid_ol.measured(result["records"], events, warmup, warmup + measure, result.get("transactions"))


def run_report(line: dict[str, Any]) -> str:
    report = compare.run_report(line)
    block = line["hybrid_ol"]
    if "max_in_flight" not in block:
        return report
    report += f"; in flight at most {block['max_in_flight']}"
    if block.get("waited"):
        report += f" ({block['waited']} waited for a turn)"
    judged = line.get("feasibility")
    if judged and judged["completion"] is not None:
        grown = judged["backlog"]["slope"]
        report += (
            f", completed {judged['completion']:.1%}, backlog "
            + ("not judged" if grown is None else f"{grown:+.4f}/s")
            + f": {verdict(judged['pass']) or 'not judged'}"
        )
    opened, closed = line.get("oltp_open"), line.get("oltp_closed")
    if opened:
        report += (
            f"; OLTP offered {opened['offered_tpm']:.0f} tpm, unfinished {opened['unfinished']}, "
            f"latency mean {opened['latency_ms']['mean']} ms"
        )
    if closed:
        report += f"; OLTP latency mean {closed['latency_ms']['mean']} ms"
    window = line.get("measured")
    if window:
        requests = window["requests"]
        report += (
            f"; measured {window['begin']:g}-{window['end']:g} s: {requests['completed_per_minute']:g} requests "
            f"a minute completed ({requests['booked_per_minute']:g} booked)"
        )
        if "oltp" in window:
            report += f", {window['oltp']['done_per_second']:g} OLTP transactions a second done"
        if "transactions" in window:
            report += f", a database transaction open {window['transactions']['open_ms']['mean']} ms on average"
    return report


def verdict(passed: bool | None) -> str | None:
    return None if passed is None else "pass" if passed else "FAIL"


# ============================================================
# The OLTP transactions alone
# ============================================================

ALONE_FILE = "oltp_alone.jsonl"


def until_id(seconds: float | None) -> tuple:
    """What an end of the OLTP transactions' arrivals adds to a run's identity; nothing without one."""

    return () if seconds is None else (("oltp_seconds", seconds),)


def alone_done_key(line: dict[str, Any]) -> tuple:
    return (line["workers"], line["requests_per_worker"], line["policy"], line["seed"], line["oltp_loop"],
            line["streams"], line["think"], line["seconds_asked"],
            *ramp_id(line.get("ramp"), (line.get("durability") or {}).get("asked", "full")))


def alone_line(
    run_id: str,
    key: str,
    workers: int,
    policy: str,
    d: float,
    seed: int,
    manifest: dict[str, Any],
    spec: dict[str, Any],
    loop: str,
    seconds: float,
    ran: dict[str, Any],
    ramp: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    oltp_alone.jsonl's line of an OLTP-alone run: what the transactions
    did, the rows' writes and the exposure; of a run with a ramp also the
    ramp with its levels (task8_hybrid_ol.ramp_levels), of a run with
    relaxed durability `durability`, the setting its database reported,
    and of a run of natively compiled procedures "procedures": true.
    """

    summary = ran["b_oltp"]
    rows = summary["rows"]
    rates = [float((rows.get(req["date"]) or {}).get("lambda") or 0.0) for req in manifest["requests"]]
    problems = []
    if ran["b_oltp_check"]:
        problems.append(f"{len(ran['b_oltp_check'])} b_oltp problems")
    if summary["failed"]:
        problems.append(f"{summary['failed']} failed transactions")
    return {
        "run_id": run_id,
        "config": key,
        "workers": workers,
        "requests_per_worker": manifest["requests_per_worker"],
        "policy": policy,
        "reasoning_seconds": d,
        "seed": seed,
        "manifest_sha256": manifest["sha256"],
        "oltp_loop": loop,
        "streams": spec["threads"],
        "think": spec["think"],
        "mix": spec["mix"],
        "seconds_asked": seconds,
        "b_oltp_summary": compare.b_oltp_line(summary),
        f"oltp_{loop}": summary.get(loop),
        "rows": {
            "count": len(rows),
            "writes_per_second": {
                "mean": round(sum(rates) / len(rates), 6) if rates else None,
                "max": round(max(rates), 6) if rates else None,
            },
        },
        "exposure": hybrid_ol.exposure(rows, manifest, request_seconds(d)),
        **({} if ramp is None else {
            "ramp": {**ramp, "levels": hybrid_ol.ramp_levels(ran["events"], ramp["rates"], ramp["seconds"])},
        }),
        **({"durability": {"asked": "relaxed", "database": ran["durability"]}} if "durability" in ran else {}),
        **({"procedures": True} if ran.get("procedures") else {}),
        "b_oltp_check": ran["b_oltp_check"],
        "valid": not problems,
        "problems": problems,
    }


def read_alone(directories: list[Path]) -> list[dict[str, Any]]:
    """The directories' OLTP-alone lines; none where the `oltp` command did not run."""

    lines = []
    for directory in directories:
        path = directory / ALONE_FILE
        if path.exists():
            lines += [json.loads(text) for text in path.read_text().splitlines()]
    return lines


ALONE_COLUMNS = [
    ("policy", "policy"), ("oltp_loop", "loop"), ("streams", "threads"), ("think", "think"),
    ("seconds", "seconds"), ("offered_tpm", "offered tpm"), ("tpm", "done tpm"),
    ("latency_mean_ms", "latency avg ms"), ("latency_p95_ms", "p95 ms"), ("lock_wait_mean_ms", "row wait avg ms"),
    ("failed", "failed"), ("skipped", "skipped"), ("rows", "rows"), ("row_writes", "row writes /s"),
    ("exposure_mean", "E avg"), ("exposure_max", "E max"), ("valid", "valid"),
]


def alone_row(line: dict[str, Any]) -> dict[str, Any]:
    summary = line["b_oltp_summary"]
    of_loop = line.get(f"oltp_{line['oltp_loop']}") or {}
    exposure = line.get("exposure") or {}
    return {
        "policy": line["policy"],
        "oltp_loop": line["oltp_loop"],
        "streams": line["streams"],
        "think": line["think"],
        "seconds": summary["seconds"],
        "offered_tpm": of_loop.get("offered_tpm"),
        "tpm": summary["tpm"],
        "latency_mean_ms": (of_loop.get("latency_ms") or {}).get("mean"),
        "latency_p95_ms": (of_loop.get("latency_ms") or {}).get("p95"),
        "lock_wait_mean_ms": summary["lock_wait_ms"]["mean"],
        "failed": summary["failed"],
        "skipped": summary["skipped"],
        "rows": line["rows"]["count"],
        "row_writes": line["rows"]["writes_per_second"]["mean"],
        "exposure_mean": exposure.get("mean"),
        "exposure_max": exposure.get("max"),
        "valid": "yes" if line["valid"] else "NO: " + "; ".join(line["problems"]),
    }


def markdown_table(shown: list[tuple[str, str]], of: list[dict[str, Any]]) -> list[str]:
    def cell(row: dict[str, Any], key: str) -> str:
        value = row.get(key)
        return "" if value is None else str(value)

    return [
        "| " + " | ".join(title for _, title in shown) + " |",
        "|" + "---|" * len(shown),
        *("| " + " | ".join(cell(row, key) for key, _ in shown) + " |" for row in of),
        "",
    ]


def alone_legend(lines: list[dict[str, Any]]) -> str:
    opened = any(l["oltp_loop"] == "open" for l in lines)
    return (
        "OLTP alone: the OLTP transactions of a configuration with no request beside them. threads: the "
        + ("closed loop's threads, or the open loop's streams" if opened else "OLTP threads")
        + ". done tpm: transactions that ran, per minute"
        + (" (offered tpm: the open loop's arrivals)" if opened else "")
        + ". latency: a transaction from its start"
        + (" (open loop: its planned arrival)" if opened else "")
        + " to its end; row wait: the time before it had its row. rows: the rows the "
        "requests name. row writes /s: the committed writes a second on a request's row, averaged over "
        "the requests. E: those writes times the time a request takes without conflicts (4 d): how many "
        "times a request's row changes while the request runs; avg over the requests, max the hottest row's."
    )


def alone_table(lines: list[dict[str, Any]]) -> list[str]:
    ordered = sorted(lines, key=lambda l: (l["workers"], l["policy"], l["oltp_loop"], l["think"], l["streams"], l["seed"]))
    # Only the open loop offers transactions at a rate of its own.
    opened = any(l["oltp_loop"] == "open" for l in lines)
    columns = [c for c in ALONE_COLUMNS if opened or c[0] != "offered_tpm"]
    return markdown_table(columns, [alone_row(l) for l in ordered])


RAMP_COLUMNS = [
    ("second", "from s"), ("rate", "rate /s"), ("arrived", "arrived /s"), ("done", "done /s"), ("failed", "failed"),
    ("hot_arrived", "hot row arrived /s"), ("hot_done", "hot row done /s"),
]


def ramp_tables(lines: list[dict[str, Any]]) -> list[str]:
    """Each run with a ramp, level by level: the transactions that arrived and that were done, a second."""

    text: list[str] = []
    for line in lines:
        ramp = line.get("ramp")
        if not ramp:
            continue
        each = ramp["seconds"]
        rates = ("arrived", "done", "hot_arrived", "hot_done")  # shown a second
        rows = [{**level, **{name: round(level[name] / each, 1) for name in rates}} for level in ramp["levels"]]
        relaxed = line.get("durability")
        text += [
            f"{line['config']} ({line['run_id']}), a level {each:g} s"
            + (f", commits without the log's flush ({relaxed['database']})" if relaxed else "") + ":",
            "", *markdown_table(RAMP_COLUMNS, rows),
        ]
    if text:
        text.append(
            "A ramp: the arrival rate rises a level at a time within one run. arrived: the transactions whose "
            "planned arrival is in the level; done: those that ended in it (committed or skipped), so one that "
            "waited counts where it ran; hot row: the same on the row with the most arrivals."
        )
    return text


def write_alone(lines: list[dict[str, Any]], output: Path) -> str:
    ramps = ramp_tables(lines)
    text = "\n".join(alone_table(lines) + [alone_legend(lines)] + ([""] + ramps if ramps else [])) + "\n"
    (output / "oltp_alone.md").write_text(text)
    return text


def run_alone(args: argparse.Namespace) -> None:
    """The `oltp` command: the configuration's OLTP transactions alone, at each thread count."""

    given = resolved(args)
    chosen = matrix(given, alone=True)
    if len(chosen["reasoning_seconds"]) != 1:
        raise SystemExit("the oltp command reports the exposure at one d: give one --reasoning-seconds")
    d = chosen["reasoning_seconds"][0]
    oltp = chosen["oltp"]
    loop, seconds = oltp["loop"], given.seconds
    ramp, durability = chosen.get("oltp_ramp"), chosen.get("oltp_durability", "full")
    procedures = bool(chosen.get("oltp_procedures"))
    if ramp is not None:  # a ramp runs to its last level's end
        seconds = len(ramp["rates"]) * ramp["seconds"]
    if seconds <= 0:
        raise SystemExit(f"--seconds {seconds}: a positive time")
    output: Path = args.output
    path = output / ALONE_FILE
    if path.exists() and not args.resume:
        raise SystemExit(f"{output} holds OLTP-alone runs; give --resume or another --output")
    (output / "runs").mkdir(parents=True, exist_ok=True)
    kept = read_alone([output]) if args.resume else []
    done = {alone_done_key(l) for l in kept}

    built = common.build_template()
    print(f"{common.TASK8_TEMPLATE}: {'built' if built else 'kept'}", flush=True)
    server = common.server_settings()
    keys = [
        (workers, policy, seed, streams)
        for seed in chosen["seeds"]
        for workers in chosen["workers"]
        for policy in chosen["policies"]
        for streams in streams_of(oltp, workers)
    ]
    manifests = {
        (workers, policy, seed): common.make_manifest(workers, policy, seed, chosen["requests_per_worker"])
        for workers, policy, seed, _ in keys
    }
    check_connections(server, 0, max(oltp_connections(manifests[k[:3]], k[3], loop) for k in keys))
    config_path = output / "config.json"
    config = json.loads(config_path.read_text()) if config_path.exists() else {}
    config["oltp_alone"] = {
        "stage": args.stage, "workers": chosen["workers"], "requests_per_worker": chosen["requests_per_worker"],
        "policies": chosen["policies"], "seeds": chosen["seeds"], "reasoning_seconds": d, "oltp": oltp,
        "ramp": ramp, "durability": durability, "seconds": seconds, "server": server,
        "versions": common.versions(), **({"procedures": True} if procedures else {}),
    }
    config_path.write_text(json.dumps(config, indent=2))

    lines = list(kept)
    with open(path, "w") as file:
        for line in kept:
            file.write(json.dumps(line) + "\n")
        file.flush()
        for workers, policy, seed, streams in keys:
            manifest = manifests[(workers, policy, seed)]
            spec = oltp_spec(oltp, streams)
            assert spec is not None
            if (workers, manifest["requests_per_worker"], policy, seed, loop, streams, spec["think"], seconds,
                    *ramp_id(ramp, durability)) in done:
                continue
            key = alone_key(workers, policy, d, streams, spec["think"], loop, ramp)
            run_id = compare.new_run_id(key, seed)
            print(f"OLTP alone {key} seed {seed} ({run_id})", flush=True)
            ran = hybrid_ol.oltp_alone(
                manifest, spec, seconds, loop, d, ramp=None if ramp is None else (ramp["rates"], ramp["seconds"]),
                durability=durability, **({"procedures": True} if procedures else {}),
            )
            with gzip.open(output / "runs" / f"oltp-{run_id}.b_oltp_events.jsonl.gz", "wt") as packed:
                for event in ran["events"]:
                    packed.write(json.dumps(event) + "\n")
            with gzip.open(output / "runs" / f"oltp-{run_id}.json.gz", "wt") as packed:
                json.dump({"b_oltp": ran["b_oltp"], "b_oltp_check": ran["b_oltp_check"]}, packed)
            line = alone_line(run_id, key, workers, policy, d, seed, manifest, spec, loop, seconds, ran, ramp)
            file.write(json.dumps(line) + "\n")
            file.flush()
            lines.append(line)
            exposure = line["exposure"] or {}
            print(
                f"  {line['b_oltp_summary']['tpm']:.0f} tpm, E avg {exposure.get('mean')} max {exposure.get('max')}; "
                + ("valid" if line["valid"] else "INVALID: " + "; ".join(line["problems"])),
                flush=True,
            )
    print(write_alone(lines, output))
    write_timeline([output], output)


# ============================================================
# Summaries
# ============================================================

def read_requests(directories: list[Path]) -> list[dict[str, Any]]:
    """Each directory's requests.jsonl; where it is left out, the same lines rebuilt from runs.jsonl and runs/."""

    requests = []
    for directory in directories:
        path = directory / "requests.jsonl"
        if path.exists():
            requests += [json.loads(text) for text in path.read_text().splitlines()]
            continue
        runs = directory / "runs.jsonl"
        if not runs.exists():
            continue
        for text in runs.read_text().splitlines():
            line = json.loads(text)
            if (directory / "runs" / f"{line['method']}-{line['run_id']}.json.gz").exists():
                requests += request_lines(line, compare.load_result(directory, line))
    return requests


COLUMNS = [
    ("method", "method"), ("requests_per_run", "requests"), ("policy", "policy"), ("reasoning_seconds", "d"),
    ("llm_label", "llm"), ("arrival_rate", "rate /s"), ("oltp_streams", "OLTP threads"),
    ("valid_runs", "valid / runs"), ("booked", "booked"),
    ("not_booked", "not booked"), ("timed_out", "timed out"), ("agent_error", "agent errors"),
    ("completion", "completed"), ("backlog_slope", "backlog /s"), ("pass", "pass"),
    ("batch_s", "batch s"), ("max_in_flight", "in flight max"), ("waited", "waited"),
    ("latency_all_mean_s", "latency avg s"),
    ("latency_all_p95_s", "p95 s"), ("reasoning_per_request", "reasoning / req"),
    ("db_step_executions_per_request", "db steps / req"), ("serialization_failures", "40001s"),
    ("consistent_share", "consistent"),
]
OLTP_COLUMNS = [
    ("method", "method"), ("policy", "policy"), ("arrival_rate", "rate /s"), ("oltp_loop", "loop"),
    ("oltp_streams", "threads"),
    ("b_oltp_think", "think"), ("oltp_offered_tpm", "offered tpm"), ("b_oltp_tpm", "done tpm"),
    ("oltp_alone_tpm", "alone tpm"), ("oltp_share", "of alone"),
    ("first_arrival", "requests from s"), ("oltp_before_tpm", "tpm before"),
    ("oltp_beside_tpm", "tpm with requests"), ("oltp_of_before", "of before"),
    ("oltp_unfinished", "unfinished"), ("oltp_latency_mean_ms", "latency avg ms"),
    ("oltp_latency_p95_ms", "p95 ms"), ("oltp_queue_mean_ms", "queue avg ms"), ("oltp_queue_max", "queue max"),
    ("b_oltp_lock_wait_ms", "row wait avg ms"),
    ("b_oltp_failed", "failed"), ("b_oltp_skipped", "skipped"), ("stale_fare", "stale fare"),
    ("exposure_mean", "E avg"), ("exposure_max", "E max"),
    ("hot_lambda_d", "hot λd"), ("oltp_lag_max_ms", "lag max ms"),
]
DORY_COLUMNS = [
    ("method", "method"), ("policy", "policy"), ("arrival_rate", "rate /s"), ("oltp_streams", "OLTP threads"),
    ("dory_validates_per_request", "validates / req"), ("dory_conflicts_per_request", "conflicts / req"),
    ("dory_conflicts_unchanged_per_request", "unchanged"), ("dory_deviations_per_request", "deviations / req"),
    ("dory_repairs_per_request", "repairs / req"), ("dory_reasoning_reused_per_request", "reused / req"),
    ("dory_max_step_executions", "max step executions"),
]
# Shown only when a summarized run has something to show there.
OPEN_ONLY = ("oltp_offered_tpm", "oltp_unfinished", "oltp_queue_mean_ms", "oltp_queue_max", "oltp_lag_max_ms")
ALONE_ONLY = ("oltp_alone_tpm", "oltp_share")
START_ONLY = ("first_arrival", "oltp_before_tpm", "oltp_beside_tpm", "oltp_of_before")


def judged(run: dict[str, Any], requests: list[dict[str, Any]], judge: dict[str, Any] | None) -> dict[str, Any] | None:
    """
    A run's feasibility: the one its line recorded, or, with judge (warmup,
    completion, backlog_growth; None each for the recorded value) or on a
    line without one, judged again from the run's request lines.
    """

    if run["hybrid_ol"].get("ramp"):
        return None  # on a ramp no one rate is to keep up with
    recorded = run.get("feasibility")
    if recorded is not None and not judge:
        return recorded
    if not requests or any("arrival" not in r for r in requests):
        return recorded
    limits = (recorded or {}).get("limits") or {}
    was = {
        "warmup": (recorded or {}).get("warmup", DEFAULT_WARMUP),
        "completion": limits.get("completion", hybrid_ol.PASS_COMPLETION),
        "backlog_growth": limits.get("backlog_growth", hybrid_ol.PASS_BACKLOG_GROWTH),
    }
    now = {k: (judge or {}).get(k) if (judge or {}).get(k) is not None else was[k] for k in was}
    return hybrid_ol.feasibility(
        requests, run["hybrid_ol"]["rate"], now["warmup"], now["completion"], now["backlog_growth"],
        start=start_of(run),
    )


def metrics(
    runs: list[dict[str, Any]],
    requests: list[dict[str, Any]],
    alone: list[dict[str, Any]] | None = None,
    judge: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    task8_compare's metrics of one method at one configuration, the open
    loop's, whether its runs kept up, and its OLTP throughput against the
    one alone (alone: OLTP-alone lines).
    """

    row = compare.metrics(runs, requests)
    first = runs[0]["hybrid_ol"]
    loop = loop_of(runs[0])
    climb = first.get("ramp")
    row["arrival_rate"] = compare.rounded(first["rate"], 4) if climb else first["rate"]
    if climb:  # only a run on a ramp has the field, so every other summary is as it was
        row["arrival_ramp"] = f"{climb['rates'][0]:g}-{climb['rates'][-1]:g} x {climb['seconds']:g} s"
    row["oltp_streams"] = first["streams"]
    row["oltp_loop"] = loop
    row.setdefault("b_oltp_think", first["think"])
    row.setdefault("not_booked", row["requests"] - row["booked"])
    row["requests_per_run"] = row["requests"] // len(runs) if row["requests"] % len(runs) == 0 else None
    row["max_in_flight"] = max((r["hybrid_ol"]["max_in_flight"] for r in runs if "max_in_flight" in r["hybrid_ol"]),
                               default=None)
    row["waited"] = sum(r["hybrid_ol"].get("waited") or 0 for r in runs)
    # Every request, also one that timed out (which then ran for its deadline) or failed.
    latencies = [r["latency"] for r in requests]
    row["latency_all_mean_s"] = compare.rounded(compare.mean(latencies))
    row["latency_all_p95_s"] = compare.rounded(compare.quantile(latencies, 0.95))
    row["start_lag_max_s"] = compare.rounded(max(
        (r["hybrid_ol"]["start_lag_seconds"]["max"] for r in runs if "start_lag_seconds" in r["hybrid_ol"]),
        default=None,
    ), 3)

    by_run: dict[str, list[dict[str, Any]]] = {}
    for r in requests:
        by_run.setdefault(r["run_id"], []).append(r)
    verdicts = [judged(run, by_run.get(run["run_id"], []), judge) for run in runs]
    known = [v for v in verdicts if v is not None and v["completion"] is not None]
    slopes = [v["backlog"]["slope"] for v in known if v["backlog"]["slope"] is not None]
    passes = [v["pass"] for v in verdicts if v is not None]
    row["warmup"] = known[0]["warmup"] if known else None
    row["judged_requests"] = sum(v["arrived"] for v in known)
    row["completion"] = compare.rounded(
        sum(v["completed"] for v in known) / sum(v["arrived"] for v in known) if known else None, 4
    )
    row["backlog_slope"] = compare.rounded(max(slopes, default=None), 4)
    row["backlog_max"] = max((v["backlog"]["max"] for v in known if v["backlog"]["max"] is not None), default=None)
    row["passed_runs"] = sum(1 for p in passes if p)
    # A configuration passes when every one of its runs was judged and passed; one failed run fails it.
    if any(p is False for p in passes):
        row["pass"] = "FAIL"
    elif len(passes) == len(runs) and all(passes):
        row["pass"] = "pass"
    else:
        row["pass"] = None

    exposures = [r["exposure"] for r in runs if r.get("exposure")]
    row["exposure_mean"] = compare.rounded(compare.mean([e["mean"] for e in exposures]), 2)
    row["exposure_max"] = compare.rounded(compare.mean([e["max"] for e in exposures]), 2)

    blocks = [r[f"oltp_{loop}"] for r in runs if loop and r.get(f"oltp_{loop}")]

    def over_runs(*path: str) -> float | None:
        values = []
        for block in blocks:
            value: Any = block
            for name in path:
                value = (value or {}).get(name)
            if value is not None:
                values.append(value)
        return compare.mean(values)

    row["oltp_latency_mean_ms"] = compare.rounded(over_runs("latency_ms", "mean"), 1)
    row["oltp_latency_p95_ms"] = compare.rounded(over_runs("latency_ms", "p95"), 1)
    if loop == "open":
        row["oltp_offered"] = sum(o["offered"] for o in blocks)
        row["oltp_offered_tpm"] = compare.rounded(over_runs("offered_tpm"), 1)
        row["oltp_unfinished"] = sum(o["unfinished"] for o in blocks)
        row["oltp_queue_mean_ms"] = compare.rounded(over_runs("queue_ms", "mean"), 1)
        row["oltp_queue_p95_ms"] = compare.rounded(over_runs("queue_ms", "p95"), 1)
        row["oltp_queue_max"] = max((o["queue_max"] for o in blocks), default=None)
        row["oltp_lag_max_ms"] = compare.rounded(max(
            (o["lag_ms"]["max"] for o in blocks if o["lag_ms"]["max"] is not None), default=None
        ), 1)

    # The OLTP transactions alone on the same manifest, with the same loop, threads and think time.
    matching = [
        l["b_oltp_summary"]["tpm"]
        for l in alone or []
        for run in runs
        if loop and l["valid"] and l["manifest_sha256"] == run["manifest_sha256"]
        and (l["oltp_loop"], l["streams"], l["think"]) == (loop, first["streams"], first["think"])
    ]
    row["oltp_alone_tpm"] = compare.rounded(compare.mean(matching), 1)
    done = row.get("b_oltp_tpm")
    row["oltp_share"] = compare.rounded(done / row["oltp_alone_tpm"], 3) if done is not None and matching and row["oltp_alone_tpm"] else None

    # The requests enter after the release: the OLTP transactions before them and beside them.
    row["first_arrival"] = start_of(runs[0])
    phases = [r["oltp_phases"] for r in runs if r.get("oltp_phases")]
    before = [p["alone"]["tpm"] for p in phases if p.get("alone")]
    beside = [p["requests"]["tpm"] for p in phases if p.get("alone") and p.get("requests")]
    row["oltp_before_tpm"] = compare.rounded(compare.mean(before), 1)
    row["oltp_beside_tpm"] = compare.rounded(compare.mean(beside), 1)
    row["oltp_of_before"] = (
        compare.rounded(row["oltp_beside_tpm"] / row["oltp_before_tpm"], 3)
        if row["oltp_before_tpm"] and row["oltp_beside_tpm"] is not None else None
    )
    return row


def grid_cell(row: dict[str, Any] | None) -> str:
    """A point of a method's grid: pass with the OLTP transactions done a minute, or what failed."""

    if row is None:
        return ""
    if row["pass"] is None:
        return "not judged"
    if row["pass"] == "pass":
        return "pass" if row.get("b_oltp_tpm") is None else f"pass, {row['b_oltp_tpm']:g} tpm"
    failed = f"FAIL, {row['completion']:.0%} completed" if row["completion"] is not None else "FAIL"
    if row["backlog_slope"] is not None:
        failed += f", backlog {row['backlog_slope']:+g}/s"
    return failed


def feasible_tables(rows: list[dict[str, Any]], alone_known: bool) -> list[str]:
    """
    Per group of configurations (requests, policy, d, model, OLTP loop and
    think time) and method: the grid of arrival rates by OLTP threads, and
    the feasible range read off it. Runs without OLTP (0 threads) are the
    first column of every grid of their requests.
    """

    def base(row: dict[str, Any]) -> tuple:
        return (row["workers"], row["requests_per_run"], row["policy"], row["reasoning_seconds"], row["llm_label"])

    lines: list[str] = []
    groups: dict[tuple, list[dict[str, Any]]] = {}
    for row in rows:
        if row["oltp_streams"]:
            groups.setdefault((*base(row), row["oltp_loop"], row["b_oltp_think"]), [])
    for row in rows:
        if not row["oltp_streams"] and not any(key[:5] == base(row) for key in groups):
            groups.setdefault((*base(row), None, None), [])
    for key, members in groups.items():
        for row in rows:
            if base(row) != key[:5]:
                continue
            if not row["oltp_streams"] or (row["oltp_loop"], row["b_oltp_think"]) == key[5:]:
                members.append(row)
    for key, members in groups.items():
        workers, per_run, policy, d, llm, loop, think = key
        title = f"{per_run} requests, {policy}, d {d:g}" + ("" if llm == "scripted" else f", {llm}")
        title += f", OLTP {loop} loop, think {think:g} s" if loop else ", no OLTP"
        lines += [f"Feasible range: {title}", ""]
        rates = sorted({r["arrival_rate"] for r in members})
        counts = sorted({r["oltp_streams"] for r in members})
        ranges_by_rate: list[dict[str, Any]] = []
        ranges_by_count: list[dict[str, Any]] = []
        methods = list(dict.fromkeys(r["method"] for r in members))
        columns = [
            (str(count), "no OLTP" if count == 0 else f"{count} thread{'' if count == 1 else 's'}")
            for count in counts
        ]

        def passing_methods(rate: float, count: int) -> str:
            ran = [r for r in members if (r["arrival_rate"], r["oltp_streams"]) == (rate, count)]
            if not ran:
                return ""
            judged_here = [r for r in ran if r["pass"] is not None]
            if not judged_here:
                return "not judged"
            passed = [r["method"] for r in judged_here if r["pass"] == "pass"]
            return "all" if len(passed) == len(ran) else ", ".join(passed) or "none"

        # Where the methods part: the methods that pass at each point.
        lines += markdown_table([("rate", "passing: rate /s"), *columns], [
            {"rate": f"{rate:g}", **{str(count): passing_methods(rate, count) for count in counts}}
            for rate in rates
        ])
        for method in methods:
            at = {(r["arrival_rate"], r["oltp_streams"]): r for r in members if r["method"] == method}
            lines += markdown_table([("rate", f"{method}: rate /s"), *columns], [
                {"rate": f"{rate:g}", **{str(count): grid_cell(at.get((rate, count))) for count in counts}}
                for rate in rates
            ])
            # A point that was not judged (a run too short) is not a point of a range.
            for rate in rates:
                points = [at[(rate, count)] for count in counts if (rate, count) in at]
                points = [p for p in points if p["pass"] is not None]
                passing = [p for p in points if p["pass"] == "pass"]
                with_oltp = [p for p in passing if p.get("b_oltp_tpm") is not None]
                best = max(with_oltp, key=lambda p: p["b_oltp_tpm"], default=None)
                ranges_by_rate.append({
                    "method": method, "rate": f"{rate:g}", "passing": f"{len(passing)} / {len(points)}",
                    "best": (
                        f"{best['b_oltp_tpm']:g}" if best
                        else "only without OLTP" if passing
                        else "no feasible point" if points else "not judged"
                    ),
                    "at": best["oltp_streams"] if best else None,
                })
            for count in counts:
                points = [at[(rate, count)] for rate in rates if (rate, count) in at]
                points = [p for p in points if p["pass"] is not None]
                passing = [p for p in points if p["pass"] == "pass"]
                kept = [p for p in passing if p.get("oltp_share") is not None and p["oltp_share"] >= ALONE_SHARE]
                none = "no feasible point" if points else "not judged"
                ranges_by_count.append({
                    "method": method, "count": "no OLTP" if count == 0 else count,
                    "passing": f"{len(passing)} / {len(points)}",
                    "largest": f"{max(p['arrival_rate'] for p in passing):g}" if passing else none,
                    "kept": (
                        None if count == 0 or not alone_known
                        else f"{max(p['arrival_rate'] for p in kept):g}" if kept else none
                    ),
                })
        lines += markdown_table(
            [("method", "method"), ("rate", "rate /s"), ("passing", "passing / points"),
             ("best", "most OLTP done tpm, passing"), ("at", "at threads")],
            ranges_by_rate,
        )
        lines += markdown_table(
            [("method", "method"), ("count", "OLTP threads"), ("passing", "passing / points"),
             ("largest", "largest passing rate /s")]
            + ([("kept", f"with OLTP at {ALONE_SHARE:.0%} of alone")] if alone_known else []),
            ranges_by_count,
        )
    return lines


REQUEST_RAMP_COLUMNS = [
    ("second", "from s"), ("rate_min", "rate /min"), ("arrived", "arrived"), ("completed", "completed"),
    ("completed_min", "completed /min"), ("booked", "booked"), ("timed_out", "timed out"), ("failed", "failed"),
    ("in_progress", "in progress"), ("hot_arrived", "hot date arrived"), ("hot_completed", "hot date completed"),
]


def request_ramp_tables(runs: list[dict[str, Any]]) -> list[str]:
    """Each run whose requests arrived on a ramp, level by level (task8_hybrid_ol.request_levels)."""

    text: list[str] = []
    for run in runs:
        climb = run.get("ramp")
        if not climb or not climb.get("levels"):
            continue
        each = climb["seconds"]
        rows = [
            {**level, "rate_min": round(level["rate"] * 60, 2),
             "completed_min": round(level["completed"] / each * 60, 2)}
            for level in climb["levels"]
        ]
        text += [
            f"{run['method']} {run['config']} ({run['run_id']}), a level {each:g} s:", "",
            *markdown_table(REQUEST_RAMP_COLUMNS, rows),
        ]
    return text


def write_summary(
    runs: list[dict[str, Any]],
    requests: list[dict[str, Any]],
    output: Path,
    alone: list[dict[str, Any]] | None = None,
    judge: dict[str, Any] | None = None,
) -> str:
    """
    summary.md and sweep.csv: per configuration and method the requests'
    table, the OLTP table and Dory's; per method the grid of rates by OLTP
    threads and the feasible range; and the OLTP-alone table when there
    are such lines (alone). judge: limits to judge the runs again with.
    """

    alone = alone or []
    groups: dict[tuple, list[dict[str, Any]]] = {}
    for run in runs:
        block = run["hybrid_ol"]
        groups.setdefault(
            (run["workers"], run["policy"], run["reasoning_seconds"], compare.llm_label(run),
             block["rate"], start_of(run), block["streams"], loop_of(run) or "", block["think"] or 0.0,
             run["method"]), []
        ).append(run)
    order = {m: i for i, m in enumerate(METHODS)}
    rows = []
    for key in sorted(groups, key=lambda k: (*k[:-1], order.get(k[-1], 99))):
        ids = {r["run_id"] for r in groups[key]}
        row = metrics(groups[key], [r for r in requests if r["run_id"] in ids and r["method"] == key[-1]], alone, judge)
        row["llm_label"] = compare.llm_label(row)
        rows.append(row)
    if not rows:
        if not alone:
            return "no runs"
        return write_alone(alone, output)

    fields = list(dict.fromkeys(k for row in rows for k in row if k != "llm_label"))
    with open(output / "sweep.csv", "w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    # The llm and agent-error columns appear only when a run with a model is summarized.
    llm_shown = any("llm" in row for row in rows)
    columns = [c for c in COLUMNS if llm_shown or c[0] not in ("llm_label", "agent_error")]
    loops = {row["oltp_loop"] for row in rows if row["oltp_loop"]}
    alone_known = any(row["oltp_alone_tpm"] is not None for row in rows)
    entering = any(row["first_arrival"] for row in rows)
    oltp_columns = [
        c for c in OLTP_COLUMNS
        if ("open" in loops or c[0] not in OPEN_ONLY) and (alone_known or c[0] not in ALONE_ONLY)
        and (entering or c[0] not in START_ONLY)
    ]

    def cell(row: dict[str, Any], key: str) -> str:
        if key == "valid_runs":
            return f"{row['valid_runs']} / {row['runs']}"
        value = row.get(key)
        if key == "completion" and value is not None:
            return f"{value:.1%}"
        return "" if value is None else str(value)

    def table(shown: list[tuple[str, str]], of: list[dict[str, Any]]) -> list[str]:
        return [
            "| " + " | ".join(title for _, title in shown) + " |",
            "|" + "---|" * len(shown),
            *("| " + " | ".join(cell(row, key) for key, _ in shown) + " |" for row in of),
            "",
        ]

    lines = table(columns, rows)
    oltp_rows = [r for r in rows if r["oltp_streams"]]
    if oltp_rows:
        lines += table(oltp_columns, oltp_rows)
    dory_rows = [r for r in rows if "dory_validates_per_request" in r]
    if dory_rows:
        lines += table(DORY_COLUMNS, dory_rows)
    # A run whose requests enter after the release shows the OLTP transactions over time; it is no grid point.
    # Neither is a run whose requests arrive on a ramp; it has its levels instead.
    grids = feasible_tables(
        [row for row in rows if not row["first_arrival"] and not row.get("arrival_ramp")], alone_known
    )
    lines += grids
    climbs = request_ramp_tables(runs)
    lines += climbs
    if alone:
        lines += ["OLTP alone", ""] + alone_table(alone)
    invalid = [r for r in runs if not r["valid"]]
    if invalid:
        lines += ["Invalid runs:", ""]
        lines += [f"- {r['method']} {r['run_id']}: {'; '.join(r['problems'])}" for r in invalid]
        lines.append("")
    warmups = sorted({row["warmup"] for row in rows if row["warmup"] is not None})
    warmup = "/".join(f"{w:g}" for w in warmups) or f"{DEFAULT_WARMUP:g}"
    lines += [
        "The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive "
        "rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, "
        f"as long as fewer than {common.MAX_WORKERS} are in flight; in flight max: the most that ran at once; "
        "waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions "
        "beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) "
        "and timed out count requests; a timed-out request does not make a run invalid. completed: of the "
        f"requests that arrived {warmup} s after the first or later, the share that ended booked or rejected. "
        "backlog /s: how fast the requests that had arrived and not ended grew from then to the last "
        "arrival (the slope of a line through samples 5 s apart). pass: completed at least "
        f"{hybrid_ol.PASS_COMPLETION:.0%} and the backlog grew by at most {hybrid_ol.PASS_BACKLOG_GROWTH:.0%} "
        "of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the "
        "release to the last request's end, the arrivals' time included. latency: every request, from "
        "its arrival to its end, retries and waits included; a timed-out one ran for its deadline, "
        "which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is "
        "not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the "
        "share of booked requests whose search saw the inventory and the price their booking changed.",
        "",
    ]
    if "closed" in loops:
        lines += [
            "OLTP, closed loop: threads that each think (think seconds on average), run one transaction and "
            "think again, so a slow transaction holds its thread back. done tpm: transactions that ran, per "
            "minute. latency: a transaction from its start to its end, the wait for its row and retries "
            "included; row wait: the time before it had its row.",
            "",
        ]
    if "open" in loops:
        lines += [
            "OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one "
            "arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: "
            "transactions that arrived per minute; done tpm: "
            "those that ran, per minute; unfinished: those still queued behind their row's transaction "
            "when the last request ended (not executed). latency: every arrival, from its planned arrival "
            "to its end, the queue, lock waits and retries included; an unfinished one counts with the "
            "time it had waited. queue: the time from arrival to the transaction's begin; queue max: the "
            "most transactions of one row in the system when another arrived. lag max ms: the latest a "
            "transaction was handed to its row after its planned arrival (inside its latency).",
            "",
        ]
    if oltp_rows:
        lines += [
            "failed: OLTP transactions still failing after their retries; skipped: holds that found no two "
            "seats; stale fare: requests plain's booking rejected because the price changed after its "
            "search. E: the committed OLTP writes a second on a request's row times the time a request "
            "takes without conflicts (4 d), so how many times its row changes while it runs; avg over the "
            "requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row "
            "times d."
            + (" alone tpm: the same OLTP transactions with no request beside them, in a run of its own "
               "length; of alone: done tpm as a share of it (think times are random, so a few percent either "
               "way say nothing)." if alone_known else ""),
            "",
        ]
    if entering:
        lines += [
            "requests from s: the first request arrives this many seconds after the release, and the OLTP "
            "transactions run alone until then. tpm before: the OLTP transactions done a minute in that time; "
            "tpm with requests: from the first arrival to the last; of before: the second as a share of the "
            f"first. {TIMELINE_FILE} has each run with OLTP transactions in steps of {TIMELINE_STEP:g} s.",
            "",
        ]
    if climbs:
        lines += [
            "A ramp: the requests' arrival rate rises a level at a time within one run, and the run's rate /s "
            "is the ramp's average; such a run is not judged. arrived: the requests whose arrival is in the "
            "level; completed (booked or rejected), booked, timed out and failed: those that ended in it, so a "
            "request counts where it ended; completed /min: the completed ones a minute; in progress: arrived "
            "and not ended at the level's end; hot date: the same on the date most requests want.",
            "",
        ]
    if grids:
        lines += [
            "Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first "
            "names the methods that passed at each point (all, none, or their names); a method's own says "
            "whether the point passed, with the OLTP transactions done a minute, or what failed. "
            "Below it, at each rate the most OLTP transactions done a minute among the passing points, and at "
            "each thread count the largest passing rate"
            + (f" (and the largest whose OLTP throughput stayed at {ALONE_SHARE:.0%} of the one alone)"
               if alone_known else "")
            + ". no feasible point: no tested point passed, which is not a throughput of 0.",
        ]
    if alone:
        lines += ["", alone_legend(alone)]
    summary = "\n".join(lines) + "\n"
    (output / "summary.md").write_text(summary)
    return summary


TIMELINE_FILE = "timeline.csv"
TIMELINE_STEP = 5.0  # seconds; a figure sums steps to the width it draws
ALONE_METHOD = "oltp-alone"  # the timeline's name for an OLTP-alone run
TIMELINE_FIELDS = [
    "config", "method", "run_id", "seed", "policy", "reasoning_seconds", "arrival_rate", "first_arrival",
    "last_arrival", "oltp_loop", "oltp_streams", "oltp_think", "second", "step", "oltp_done", "oltp_failed",
    "arrived", "ended", "completed", "backlog",
]


def events_path(directory: Path, line: dict[str, Any]) -> Path:
    return directory / "runs" / f"{line['method']}-{line['run_id']}.b_oltp_events.jsonl.gz"


def read_events(path: Path) -> list[dict[str, Any]]:
    with gzip.open(path, "rt") as packed:
        return [json.loads(event) for event in packed.read().splitlines()]


def timeline_rows(directory: Path, step: float = TIMELINE_STEP) -> list[dict[str, Any]]:
    """
    Each run of a directory with OLTP transactions, over time
    (task8_hybrid_ol.timeline): a row per run and step of `step` seconds,
    from the release to the run's last request's end, from the run's OLTP
    events (runs/) and its request lines; and each OLTP-alone run the same
    way, as method ALONE_METHOD with no requests. A configuration's OLTP
    transactions are the same in every run (the open loop's arrive at the
    same times; with one seed the closed loop's threads think the same
    times), so a run's step can be read against the same step of the run
    alone. A run without its events file is left out.
    """

    rows = []
    for line in read_alone([directory]):
        path = directory / "runs" / f"oltp-{line['run_id']}.b_oltp_events.jsonl.gz"
        if not line["valid"] or not path.exists():
            continue
        keys = {
            "config": line["config"], "method": ALONE_METHOD, "run_id": line["run_id"], "seed": line["seed"],
            "policy": line["policy"], "reasoning_seconds": line["reasoning_seconds"], "arrival_rate": None,
            "first_arrival": None, "last_arrival": None, "oltp_loop": line["oltp_loop"],
            "oltp_streams": line["streams"], "oltp_think": line["think"], "step": step,
        }
        ran = line["b_oltp_summary"]["seconds"]
        rows += [{**keys, **row} for row in hybrid_ol.timeline(read_events(path), [], step, ran)]
    runs_path = directory / "runs.jsonl"
    if not runs_path.exists():
        return rows
    requests: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for request in read_requests([directory]):
        requests.setdefault((request["method"], request["run_id"]), []).append(request)
    for text in runs_path.read_text().splitlines():
        line = json.loads(text)
        block = line["hybrid_ol"]
        mine = requests.get((line["method"], line["run_id"]), [])
        if not block["streams"] or not events_path(directory, line).exists() or not mine:
            continue
        events = read_events(events_path(directory, line))
        keys = {
            "config": line["config"], "method": line["method"], "run_id": line["run_id"], "seed": line["seed"],
            "policy": line["policy"], "reasoning_seconds": line["reasoning_seconds"],
            "arrival_rate": block["rate"], "first_arrival": start_of(line),
            "last_arrival": block.get("last_arrival"), "oltp_loop": loop_of(line), "oltp_streams": block["streams"],
            "oltp_think": block["think"], "step": step,
        }
        rows += [
            {**keys, **row}
            for row in hybrid_ol.timeline(events, mine, step, max(r["end"] for r in mine))
        ]
    return rows


def write_timeline(directories: list[Path], output: Path, step: float = TIMELINE_STEP) -> int:
    """timeline.csv in output: timeline_rows of every directory; not written when no run has rows. Returns the rows."""

    rows = [row for directory in directories for row in timeline_rows(directory, step)]
    if rows:
        with open(output / TIMELINE_FILE, "w", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=TIMELINE_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
    return len(rows)


def summarize(args: argparse.Namespace) -> None:
    runs = [
        json.loads(text)
        for directory in args.directories
        if (directory / "runs.jsonl").exists()
        for text in (directory / "runs.jsonl").read_text().splitlines()
    ]
    judge = {
        "warmup": args.warmup, "completion": args.pass_completion, "backlog_growth": args.pass_backlog_growth,
    }
    given = {k: v for k, v in judge.items() if v is not None}
    if given:
        check_limits(given.get("warmup", 0.0), given.get("completion", 1.0), given.get("backlog_growth", 0.0))
    args.output.mkdir(parents=True, exist_ok=True)
    print(write_summary(
        runs, read_requests(args.directories), args.output, read_alone(args.directories), judge if given else None
    ))
    write_timeline(args.directories, args.output)


def remeasure(args: argparse.Namespace) -> None:
    """
    Each directory's run lines with `measured` written again
    (task8_hybrid_ol.measured as it is now), each in the measured time it
    has, from the run's result and its OLTP events in runs/: runs.jsonl is
    replaced, a line's other fields as they were. A line without
    `measured`, or whose files in runs/ are gone, is kept as it is.
    """

    for directory in args.directories:
        path = directory / "runs.jsonl"
        if not path.exists():
            raise SystemExit(f"{directory} holds no runs.jsonl")
        lines = [json.loads(text) for text in path.read_text().splitlines()]
        again = 0
        for line in lines:
            window = line.get("measured")
            oltp = bool(line["hybrid_ol"]["streams"])
            packed = directory / "runs" / f"{line['method']}-{line['run_id']}.json.gz"
            if not window or not packed.exists() or (oltp and not events_path(directory, line).exists()):
                continue
            result = compare.load_result(directory, line)
            events = read_events(events_path(directory, line)) if oltp else None
            line["measured"] = hybrid_ol.measured(
                result["records"], events, window["begin"], window["end"], result.get("transactions")
            )
            again += 1
        rewritten = path.with_name(path.name + ".new")
        rewritten.write_text("".join(json.dumps(line) + "\n" for line in lines))
        rewritten.replace(path)
        print(f"{directory}: {again} of {len(lines)} runs measured again", flush=True)


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="hybrid-ol: the methods on the hybrid Task 8 with the requests open loop"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    def configuration(of: argparse.ArgumentParser) -> None:
        of.add_argument("--stage", choices=sorted(STAGES))
        of.add_argument("--workers", help="comma-separated; with --requests-per-worker, the manifest's size")
        of.add_argument("--policies", help="comma-separated, e.g. hotspot:0,hotspot:1")
        of.add_argument("--reasoning-seconds", help="comma-separated d values (real: 0, the model's time)")
        of.add_argument("--seeds", help="comma-separated")
        of.add_argument("--requests-per-worker", type=int,
                        help="requests per worker in the manifest (default 3, or the stage's); workers x this "
                             f"is at most {common.REQUEST_FIXTURES}")
        of.add_argument("--oltp-loop", choices=hybrid_ol.OLTP_LOOPS,
                        help="the OLTP transactions: closed (threads that think, run one and think again) or "
                             f"open (streams that send at a fixed rate); default {DEFAULT_LOOP}, or the stage's")
        of.add_argument("--oltp-streams", metavar="T[,T...]",
                        help="OLTP threads (closed) or arrival streams (open), comma-separated; 0: no OLTP "
                             "(default: the stage's, else as many as workers)")
        of.add_argument("--oltp-think", type=float, metavar="SECONDS",
                        help=f"closed: a thread's average think time; open: the time between a stream's "
                             f"transactions (default {DEFAULT_THINK:g}, or the stage's)")
        of.add_argument("--oltp-mix", metavar="KIND:W[,KIND:W...]",
                        help=f"the weights of the OLTP transactions' kinds ({', '.join(KINDS)}), numbers "
                             "that add up to 100 (the open loop takes decimals); a kind not named gets 0 "
                             "(default: b_oltp's mix, "
                             f"{', '.join(f'{kind}:{weight}' for kind, weight in DEFAULT_MIX.items())})")
        of.add_argument("--oltp-seconds", type=float, metavar="SECONDS",
                        help="the open loop's OLTP transactions arrive for SECONDS after the release only "
                             "(default: the stage's, else until the last request ends)")
        of.add_argument("--oltp-procedures", action="store_true",
                        help="the open loop's OLTP transactions as natively compiled procedures, one call each "
                             "(SQL Server's memory-optimized tables; a mix of seat_hold and ops_retime only)")
        of.add_argument("--measure", type=float, metavar="SECONDS",
                        help="a run line adds `measured`: the run in the SECONDS after the warm-up (default: the "
                             "stage's, else nothing)")
        of.add_argument("--resume", action="store_true", help="keep the complete runs already in --output")

    def limits(of: argparse.ArgumentParser, default: str) -> None:
        of.add_argument("--warmup", type=float, metavar="SECONDS",
                        help=f"requests that arrive in the first SECONDS after the first are not judged ({default})")
        of.add_argument("--pass-completion", type=float, metavar="SHARE",
                        help=f"a run passes when at least this share of the judged requests completes ({default})")
        of.add_argument("--pass-backlog-growth", type=float, metavar="SHARE",
                        help="and its backlog grows by at most this share of the arrival rate "
                             f"({default})")

    run_parser = commands.add_parser("run", help="run a stage or a matrix")
    configuration(run_parser)
    run_parser.add_argument("--arrival-rate", metavar="R[,R...]",
                            help="the requests' fixed arrival rate, requests a second (one every 1 / R "
                                 "seconds), comma-separated")
    run_parser.add_argument("--arrival-ramp", metavar="R[,R...]",
                            help="in place of --arrival-rate: one run in which the requests' arrival rate rises "
                                 "through these levels, requests a second; the ramp sends as many requests as "
                                 "the manifest has")
    run_parser.add_argument("--ramp-seconds", type=float, metavar="SECONDS",
                            help=f"how long a level of the ramp lasts (default {RAMP_SECONDS:g}, or the stage's)")
    run_parser.add_argument("--durability", choices=hybrid_ol.DURABILITIES,
                            help="relaxed: the run database's commits do not wait for the log's flush "
                                 "(PostgreSQL synchronous_commit off, SQL Server delayed durability; default "
                                 "full, or the stage's)")
    run_parser.add_argument("--arrival-start", type=float, metavar="SECONDS",
                            help="the first request arrives SECONDS after the release, and the OLTP transactions "
                                 "run alone until then (default 0, or the stage's)")
    limits(run_parser, f"default {DEFAULT_WARMUP:g} s, {hybrid_ol.PASS_COMPLETION:g} and "
                       f"{hybrid_ol.PASS_BACKLOG_GROWTH:g}")
    run_parser.add_argument("--llm", choices=common.LLM_BACKENDS,
                            help="the model behind the reasoning calls: scripted (the default, or "
                                 "TASK8_LLM), fake (dory.FakeLLMServer) or real")
    run_parser.add_argument("--llm-model", help="the model's name (TASK8_LLM_MODEL)")
    run_parser.add_argument("--llm-base-url", help="a real model's API base URL (TASK8_LLM_BASE_URL)")
    run_parser.add_argument("--methods", help="comma-separated (default: the stage's, else all four)")
    run_parser.add_argument("--deadline", type=float,
                            help="each request's deadline in seconds, from its arrival "
                                 f"(default {common.DEADLINE_SECONDS:g}, or the stage's)")
    run_parser.add_argument(
        "--output",
        type=Path,
        default=Path("results") / f"hybrid-ol-{dt.datetime.now(dt.timezone.utc):%Y%m%dT%H%M%SZ}",
    )

    alone_parser = commands.add_parser("oltp", help="run a configuration's OLTP transactions alone")
    configuration(alone_parser)
    alone_parser.add_argument("--seconds", type=float,
                              help=f"how long each thread count runs (default {ALONE_SECONDS:g}, or the stage's)")
    alone_parser.add_argument("--oltp-ramp", metavar="R[,R...]",
                              help="one run in which the open loop's arrival rate rises through these levels, "
                                   "transactions a second, in place of --oltp-think; it runs to the last level's end")
    alone_parser.add_argument("--oltp-durability", choices=hybrid_ol.DURABILITIES,
                              help="relaxed: the run database's commits do not wait for the log's flush "
                                   "(PostgreSQL synchronous_commit off, SQL Server delayed durability), so the "
                                   "disk's flush rate is not what the run measures (default full, or the stage's)")
    alone_parser.add_argument("--ramp-seconds", type=float, metavar="SECONDS",
                              help=f"how long a level of the ramp lasts (default {RAMP_SECONDS:g}, or the stage's)")
    alone_parser.add_argument("--output", type=Path, required=True)

    summarize_parser = commands.add_parser("summarize", help="summarize earlier runs")
    summarize_parser.add_argument("directories", type=Path, nargs="+")
    summarize_parser.add_argument("--output", type=Path, required=True)
    limits(summarize_parser, "default: as each run was judged")

    remeasure_parser = commands.add_parser(
        "remeasure", help="write the `measured` of earlier runs' lines again, from their records in runs/"
    )
    remeasure_parser.add_argument("directories", type=Path, nargs="+")
    return parser


def main() -> None:
    args = make_parser().parse_args()
    {"run": run, "oltp": run_alone, "summarize": summarize, "remeasure": remeasure}[args.command](args)


if __name__ == "__main__":
    main()
