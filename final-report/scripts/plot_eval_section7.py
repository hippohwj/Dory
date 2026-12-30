#!/usr/bin/env python3
"""The Section 7 rerun's figures and tables, drawn with the paper's plotting code.

The style, panel sizes, colors and markers are plot_task8_evaluation.py's (its
helpers are imported, the file is unchanged); the data are the rerun's result
sets, in which every model call was answered by the LLM replay. In E1, E3,
E8 and E10 a call replays one of 100 real gpt-4o calls of its class, its
answer with the request's own values put in and its latency (premise_bench.
replay_model; tau-bench/results/eval-calibration-gpt-4o/task8-replay.json for
task 8, agent-tpcc/results/eval-calibration-gpt-4o/tpcc-replay.json for
TPC-C); in E6 the scripted answer is held to a latency drawn from such calls
(history-from-task8.json); in E5 to a fixed delay d.

    python final-report/scripts/plot_eval_section7.py [--results DIR] [--out-dir DIR] [WHAT ...]

WHAT (all by default):

    scaling        E1, Figure 6: (a)(b) completed bookings a minute and mean
                   latency against the arrival rate (h = 0.9), (c)(d) against
                   the skewness h at 64 tasks/min (eval-e1-skew-64-*, and at
                   h = 0.9 the rate sweep's run); the points that a request
                   deadline of 300 s changes are eval-e1-dl300-*'s and
                   eval-e1-wide-dl300-*'s runs, with 300 s
    backends       Dory on each database: Figure 6 (a)(b)'s requests with
                   Dory on PostgreSQL (SSI), SQL Server with update locks
                   (2PL) and memory-optimized tables (OCC); its CSV also has
                   h = 1 at 64 tasks/min, which is not drawn
    backends-db    the same runs without the model's time: (a) the time a
                   request spends in its tools' SQL, (b) its latency less the
                   time of its model calls; the bars are 95% intervals of the
                   mean over the requests
    backends-rate-tpcc
                   backends for TPC-C: Figure 6's TPC-C version (a)(b)'s
                   requests with Dory on the three databases; a point with
                   several runs is their mean
    backends-tpcc  the same three beside TPC-C's OLTP transactions: E10's 4
                   requests a minute and 100, 200 and 300 transactions a
                   second; a point with several runs is their mean with a bar
                   from the least to the most
    scaling-tpcc   E3, Figure 6's TPC-C version: (a)(b) orders a minute and
                   mean latency against the arrival rate at the skewness
                   E3_SKEWNESS, 1 warehouse (eval-e3-s<S>-<set>-r<REP>),
                   (c)(d) the same against the skewness at E3_SKEW_RATE
                   tasks/min, E3_SKEW_WAREHOUSES warehouses
                   (eval-e3-w<W>-s<S>-<set>-r<REP>); where
                   a point has several repetitions their mean with a bar from
                   the least to the most; a run made again alone
                   (eval-e3-s<S>-<set>-<what>-alone-r<REP>) replaces the set's
                   run of the same name; the points that a request deadline
                   of 300 s changes are eval-e3-dl300-*'s runs, and Long-OCC
                   + Cache's are all from eval-e3-dl300-*-occ-cache-r1
    success-rate   the share of all requests that succeeded, of both versions of
                   Figure 6's runs: (a) task 8 against the arrival rate and (b)
                   against the skewness, (c)(d) the same for TPC-C
    sensitivity    E5 and E6, Figure 7: (a) mean latency against d, (b) the
                   paper's measured call latencies (not rerun), (c) mean latency
                   against the calls a task makes without retries, N
    hybrid         E8, Figure 9's four panels
    hybrid-tpcc    E10, the same four panels for TPC-C, with Dory on PostgreSQL only
                   (Dory (2PL) is in the CSV)
    hybrid-high    Figure 9's T-line further on, at 32 and 64 requests a minute
                   (eval-e8-high-<set>, eval-e10-high-s<S>-<set>-r<REP>), for
                   Plain, Long-2PL, Dory (PG) and Dory (2PL): CSVs only
    hybrid-seven   Figure 9 for task 8 at seven points a line, even from almost
                   nothing to each load's limit, with Plain (eval-e8-seven-<set>)
    hybrid-seven-tpcc
                   the same for TPC-C, with Dory on PostgreSQL only; its OLTP
                   throughput is the transactions committed
                   (eval-e10-seven-s<S>-<set>-r<REP>; a point with several runs
                   is their mean)
    tables         Table 3 (task 8 and TPC-C) as LaTeX and CSV, at 32
                   tasks/min (--cost-rate R for another); every figure
                   writes its numbers as CSV too

Reads the result sets in final-report/data (--results) and writes
<out-dir>/<name>.pdf, .png and .csv (default final-report/figures/). Runs no benchmark and calls no
model.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.ticker import NullLocator  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tau-bench" / "plots" / "task8"))  # the paper's plotting code
import plot_task8_evaluation as ev  # noqa: E402
import plot_task8_paper as paper  # noqa: E402

TASK8 = TPCC = HERE.parent / "data"
OUT = HERE.parent / "figures"

# The lines, as the paper names them: (name, color, marker, set, method in the task 8 runs, method in TPC-C's).
LINES = [
    ("Plain", paper.COLOR["plain"], "^", "pg", "plain", "nocc"),
    ("Long-SSI", "#9853aa", "o", "pg", "long-ssi", "postgres"),
    ("Long-2PL", "#878c68", "v", "2pl", "long-ssi", "long-2pl"),
    ("Long-OCC", "#c54440", "P", "occ", "long-ssi", "long-occ"),
    ("Long-OCC + Cache", "#cc9217", "D", "occ", "long-cache", "long-occ-cache"),
    ("Dory", paper.COLOR["dory-facts"], "s", "pg", "dory-c2", "dory-c2"),
]
# TPC-C's Long-OCC + Cache reading what Dory reads (dory-c2's views and handles) has a set of its own. The "occ" sets hold
# its earlier runs, whose tools returned whole results.
TPCC_CACHE_SET = "occ-cache"
# Figure 9 calls Dory on PostgreSQL "Dory (PG)", beside Dory (2PL); its CSVs too.
HYBRID_NAMES = {"Dory": "Dory (PG)"}
HYBRID_LINES = [(HYBRID_NAMES.get(line[0], line[0]), *line[1:])
                for line in LINES if line[0] != "Plain"]  # Figure 9 has no Plain line, its seven-point version has
# Figure 9 also has Dory on SQL Server's disk-based tables: in task 8 with the seat rows read under update locks, dory-c2
# in the 2pl database, its runs in eval-e8-2pl-dory; in TPC-C dory-2pl, its runs in eval-e10-s1.5-2pl-dory-r1*.
HYBRID_EXTRA = [("Dory (2PL)", paper.COLOR["dory"], "X", "2pl-dory", "dory-c2", "dory-2pl")]
RATES = [2, 4, 8, 16, 32, 64, 128]  # requests a minute, E1 and E3 (E1 at 128: 160 requests, the fixtures' limit)
# The figures end at 128 a minute. RATES_HIGH = [256] draws that rate too where --results has its runs
# (eval-e1-high-<set> with 1024 request fixtures, eval-e1-dory-high-<set>, eval-e3-s1.5-<set>-r1).
RATES_HIGH: list[int] = []
FIGURE_6_RATES = RATES[1:]  # both versions of Figure 6 begin at 4 a minute; at 2 every line is where it is at 4
SKEWS = [0, .25, .5, .75, .9, 1]
SKEW_RATE = 64  # E1 (c)(d)'s arrival rate: eval-e1-skew-64-<set>, h = 0.9 from the rate sweep (32: eval-e1-skew-<set>)
DELAYS = [.1, .25, .5, 1, 2, 4, 5, 8]  # E5's d
CALLS = [4, 6, 8, 10]  # E6's N = K + 3
REPS = (1, 2, 3)
E3_RATES = [*FIGURE_6_RATES, *RATES_HIGH]
E3_SKEWNESS = 1.5  # E3 (a)(b)'s and Table 3's skewness (eval-tpcc-run.sh's SKEWNESS)
E3_SKEW_RATE = 64  # E3 (c)(d)'s arrival rate
E3_SKEW_WAREHOUSES = 8  # E3 (c)(d)'s warehouses: at one, requests overlap in its ten districts at skewness 0 too
E3_SKEWS = [0, .5, 1, 1.5, 2, 2.5]
E10_SKEWNESS = 1.5
# GPT-4o's list price, dollars a million tokens (input, cached input, output): the calibration's
# (premise_bench.sampled_model.GPT_4O_PRICE), as of 2026-12-19. A replayed call counts the tokens of the real
# call it replays.
PRICE = {"input": 2.50, "cached_input": 1.25, "output": 10.00}


def dollars(prompt: float, cached: float, completion: float) -> float:
    return ((prompt - cached) * PRICE["input"] + cached * PRICE["cached_input"]
            + completion * PRICE["output"]) / 1e6


def cost_columns(n: int, succeeded: int, usages: list[dict], latency_mean: float) -> dict:
    """The plan's cost metrics of a point: success rate, model calls, tokens and dollars per succeeded task
    (all of the point's calls, failed and timed-out tasks' and retries' included, over the succeeded tasks),
    and a task's mean latency split into inference (its calls' time) and the rest."""

    total = {k: sum(u.get(k, 0) for u in usages) for k in ("calls", "prompt_tokens", "cached_tokens",
                                                            "completion_tokens", "seconds")}
    per = (lambda v: round(v / succeeded, 3)) if succeeded else (lambda v: None)
    inference = total["seconds"] / n if n else None
    usd = dollars(total["prompt_tokens"], total["cached_tokens"], total["completion_tokens"])
    return {"success_rate": round(succeeded / n, 4) if n else None,
            "calls_per_success": per(total["calls"]),
            "prompt_tokens_per_success": per(total["prompt_tokens"]),
            "cached_tokens_per_success": per(total["cached_tokens"]),
            "completion_tokens_per_success": per(total["completion_tokens"]),
            "usd_per_success": round(usd / succeeded, 5) if succeeded else None,
            "inference_s": round(inference, 3) if inference is not None else None,
            "other_s": round(latency_mean - inference, 3) if inference is not None else None}


# ============================================================
# Reading the result sets
# ============================================================

def jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def kept(experiment: str, set_name: str, r: dict) -> bool:
    """A valid run, or one of Figure 9's Long-SSI whose only problem is failed requests: they count as not booked."""

    only_failed = bool(r["problems"]) and all(re.fullmatch(r"\d+ failed", p) for p in r["problems"])
    long_ssi = (set_name, r["method"]) == ("pg", "long-ssi") and experiment in ("e8", "e8-seven")
    return r["valid"] or long_ssi and only_failed


def task8_runs(experiment: str, set_name: str, method: str) -> list[dict]:
    """The runs kept of a method in results/eval-<experiment>-<set>, the last one of a configuration."""

    last: dict[str, dict] = {}
    for r in jsonl(TASK8 / f"eval-{experiment}-{set_name}" / "runs.jsonl"):
        if r["method"] == method and kept(experiment, set_name, r):
            last[r["config"] if "config" in r else r["run_id"]] = r
    return list(last.values())


def task8_sweep(experiment: str, set_name: str, method: str) -> list[dict]:
    path = TASK8 / f"eval-{experiment}-{set_name}" / "sweep.csv"
    if not path.exists():
        return []
    with path.open(newline="") as f:
        return [r for r in csv.DictReader(f) if r["method"] == method and int(r["valid_runs"]) >= 1]


def per_minute(rate: float) -> float:
    return round(rate * 60, 3)


def tpcc_lines(experiment: str, skewness: float, set_name: str, lines: str) -> dict[int, list[dict]]:
    """
    Each repetition's lines of agent-tpcc/results/eval-<experiment>-s<S>-<set>-r<REP>/<lines>, the last of a run.
    A run made again alone, in eval-<experiment>-s<S>-<set>-<what>-alone-r<REP>, takes the place of the run of
    the same name in the set (each line's "_dir" says where it was read, for its records).
    """

    out = {}
    experiment = f"{experiment}-s{skewness:g}"
    for rep in REPS:
        last: dict[str, dict] = {}
        dirs = [TPCC / f"eval-{experiment}-{set_name}-r{rep}"]
        dirs += sorted(TPCC.glob(f"eval-{experiment}-{set_name}-*-alone-r{rep}"))
        for directory in dirs:
            for r in jsonl(directory / lines):
                last[r["run"]] = {**r, "_dir": directory.name}
        out[rep] = list(last.values())
    return out


def spread(values: list[float]) -> tuple[float, float, float]:
    """The mean and the least and most of a point's repetitions."""

    return statistics.mean(values), min(values), max(values)


# ============================================================
# Drawing (the paper's helpers)
# ============================================================

def line(ax, xs, ys, name, color, mark, low=None, high=None):
    ev.booking_line(ax, xs, ys, name, color, mark)
    if low is not None:
        ax.errorbar(xs, ys, yerr=[[y - lo for y, lo in zip(ys, low)], [hi - y for y, hi in zip(ys, high)]],
                    fmt="none", ecolor=color, elinewidth=.6, capsize=1.4, capthick=.6)


def save(fig, name: str) -> None:
    fig.savefig(OUT / f"{name}.pdf", metadata={"CreationDate": None})
    fig.savefig(OUT / f"{name}.png", dpi=200)
    plt.close(fig)


def write_csv(name: str, rows: list[dict]) -> None:
    if not rows:
        return
    keys: list[str] = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with (OUT / f"{name}.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def log_axis(ax, axis: str, ticks, lim=None) -> None:
    getattr(ax, f"set_{axis}scale")("log")
    if lim:
        getattr(ax, f"set_{axis}lim")(*lim)
    ev.labels(ax, axis, ticks)


def linear_axis(ax, most: float) -> None:
    """A vertical axis from 0 to just past the panel's highest value."""

    step = next(s for s in (5, 10, 20, 25, 50) if most <= 5.2 * s)
    top = step * math.ceil(most / step)
    ax.set_ylim(0, max(top, most * 1.06))
    ev.labels(ax, "y", list(range(0, top + 1, step)))


def auto_log_ticks(values: list[float]) -> list[float]:
    candidates = [1, 2, 3, 5, 10, 20, 30, 50, 100, 200, 300, 500, 1000]
    lo, hi = min(values), max(values)
    ticks = [c for c in candidates if lo / 1.5 <= c <= hi * 1.5]
    return ticks or [lo, hi]


# ============================================================
# E1: Figure 6 (task 8)
# ============================================================

_REQUESTS: dict[Path, list[dict]] = {}


def task8_requests(experiment: str, set_name: str, method: str, run_id: str) -> list[dict]:
    path = TASK8 / f"eval-{experiment}-{set_name}" / "requests.jsonl"
    if path not in _REQUESTS:
        _REQUESTS[path] = jsonl(path)
    return [r for r in _REQUESTS[path] if r["method"] == method and r["run_id"] == run_id]


def e1_row(panel: str, name: str, x: float, experiment: str, set_name: str, method: str, r: dict) -> dict:
    m = r["measured"]["requests"]
    requests = task8_requests(experiment, set_name, method, r["run_id"])
    assert len(requests) == m["arrived"], (experiment, set_name, method, r["run_id"])
    booked = sum(q["outcome"] == "booked" for q in requests)
    return {"panel": panel, "line": name, "x": x,
            "booked_per_min": m["booked_per_minute"], "completed_per_min": m["completed_per_minute"],
            "latency_mean_s": m["latency_s"]["mean"], "latency_p95_s": m["latency_s"]["p95"],
            "latency_p99_s": m["latency_s"]["p99"],
            "timed_out_share": m["timed_out_share"], "arrived": m["arrived"],
            **cost_columns(len(requests), booked, [q["model_usage"] for q in requests],
                           statistics.mean(q["latency"] for q in requests)),
            "outcomes": json.dumps(r["outcomes"]), "run_id": r["run_id"]}


def mean_row(rows: list[dict]) -> dict:
    """A point's runs as one row: each number's mean, and what is no number of every run."""

    if len(rows) == 1:
        return rows[0]
    out = {}
    for key in rows[0]:
        values = [r[key] for r in rows]
        if all(isinstance(v, (int, float)) for v in values):
            out[key] = values[0] if len(set(values)) == 1 else round(statistics.mean(values), 4)
        else:
            out[key] = values[0] if len(set(values)) == 1 else " | ".join(map(str, values))
    return out


def e1_runs(experiment: str, set_name: str, method: str, wanted) -> list[tuple[float, float, list[tuple[str, str, dict]]]]:
    """
    E1's points of a method that are wanted(rate, h), as (rate, h, [(experiment, set, run)]).
    The points that a request deadline of 300 s in place of 100 s can change are its runs
    (eval-e1-dl300-<set>; at 64 tasks/min and h = 0.9 three, eval-e1-wide-dl300-<set>[-again<N>], the row being
    their mean), with up to 256 requests in flight. The others are the runs with 100 s, in which no request timed out.
    """

    at = {}
    for source, repeated in ((experiment, False), ("e1-dl300", False), ("e1-wide-dl300", True)):
        found: dict[tuple, list] = defaultdict(list)
        for s in [set_name, *(f"{set_name}-again{n}" for n in (1, 2) if repeated)]:
            for r in task8_runs(source, s, method):
                rate, h = per_minute(r["hybrid_ol"]["rate"]), paper.h_of({"policy": r["policy"]})
                if wanted(rate, h):
                    found[round(rate), h].append((rate, h, (source, s, r)))
        at |= {point: (runs[0][0], runs[0][1], [run for *_, run in runs]) for point, runs in found.items()}
    return sorted(at.values(), key=lambda point: point[:2])


def e1_points() -> list[dict]:
    rows = []
    for name, _, _, set_name, method, _ in LINES:
        def row(panel: str, x: float, runs: list[tuple[str, str, dict]]) -> dict:
            return mean_row([e1_row(panel, name, x, source, s, method, r) for source, s, r in runs])

        rows += [row("rate", rate, runs)
                 for rate, _, runs in e1_runs("e1-rate", set_name, method,
                                              lambda rate, h: h == .9 and round(rate) in FIGURE_6_RATES)]
        if (TASK8 / f"eval-e1-high-{set_name}" / "runs.jsonl").exists():
            for r in task8_runs("e1-high", set_name, method):
                if round(per_minute(r["hybrid_ol"]["rate"])) in RATES_HIGH:
                    rows.append(e1_row("rate", name, per_minute(r["hybrid_ol"]["rate"]), "e1-high", set_name, method, r))
        # The rate sweep's run at (c)(d)'s arrival rate is h = 0.9.
        rows += [row("skew", h, runs)
                 for _, h, runs in (e1_runs(f"e1-skew-{SKEW_RATE}", set_name, method,
                                            lambda rate, h: rate == SKEW_RATE and h != .9)
                                    + e1_runs("e1-rate", set_name, method, lambda rate, h: rate == SKEW_RATE and h == .9))]
    return rows


def scaling() -> None:
    rows = e1_points()
    write_csv("e1-scaling", rows)
    fig, (tr, lr, th, lh) = plt.subplots(1, 4, figsize=(7, 1.78))
    fig.subplots_adjust(left=.067, right=.991, bottom=.235, top=.83, wspace=.51)
    for name, color, mark, *_ in LINES:
        for panel, tput, lat, points in (("rate", tr, lr, FIGURE_6_RATES), ("skew", th, lh, SKEWS)):
            sample = sorted((r for r in rows if r["line"] == name and r["panel"] == panel), key=lambda r: r["x"])
            if not sample:
                continue
            xs = [r["x"] for r in sample]
            missing = sorted(set(points) - set(xs))
            if missing:
                print(f"scaling: {name} has no run at {panel} {missing}")
            line(tput, xs, [r["booked_per_min"] for r in sample], name, color, mark)
            line(lat, xs, [r["latency_mean_s"] for r in sample], name, color, mark)
    ev.key(fig, tr, 1.1)
    # 128 a minute where the runs have it (the axis keeps the points that were run).
    rates = FIGURE_6_RATES + [x for x in RATES_HIGH if any(r["panel"] == "rate" and round(r["x"]) == x for r in rows)]
    for ax in (tr, lr):
        rate_axis(ax, rates)
    for ax in (th, lh):
        ax.set_xticks(SKEWS, ["0", ".25", ".5", ".75", ".9", "1"])
    for panel, tput, lat in (("rate", tr, lr), ("skew", th, lh)):
        for ax, column in ((tput, "booked_per_min"), (lat, "latency_mean_s")):
            linear_axis(ax, max(r[column] for r in rows if r["panel"] == panel))
    ev.setup(tr, "(a) Arrival rate (tasks/min)", "Bookings/min")
    ev.setup(lr, "(b) Arrival rate (tasks/min)", "Mean latency (s)")
    ev.setup(th, "(c) Skewness $h$", "Bookings/min")
    ev.setup(lh, "(d) Skewness $h$", "Mean latency (s)")
    corner_note((th, lh), f"{SKEW_RATE} tasks/min")
    save(fig, "scaling")


# ============================================================
# Dory on each database (task 8)
# ============================================================

# The same Dory (dory-c2) and requests as Figure 6 (a)(b): (name, color, marker, set, its experiments).
BACKENDS = [
    ("Dory (SSI)", paper.COLOR["dory-facts"], "s", "pg", ("e1-rate", "e1-high")),
    ("Dory (2PL)", "#878c68", "v", "2pl", ("e1-dory", "e1-dory-high")),
    ("Dory (OCC)", "#c54440", "P", "occ", ("e1-dory", "e1-dory-high")),
]


def backends_points() -> list[dict]:
    rows = []
    for name, _, _, set_name, experiments in BACKENDS:
        for experiment in experiments:
            for r in task8_runs(experiment, set_name, "dory-c2"):
                rate = round(per_minute(r["hybrid_ol"]["rate"]))
                if rate in (RATES_HIGH if experiment.endswith("high") else RATES):
                    rows.append(e1_row("rate", name, rate, experiment, set_name, "dory-c2", r))
    for name, _, _, set_name, _ in BACKENDS:  # one hot date for every request: not drawn, in the CSV and the report
        experiment = "e1-skew-64" if set_name == "pg" else "e1-dory-h1"
        rows += [e1_row("h = 1", name, SKEW_RATE, experiment, set_name, "dory-c2", r)
                 for r in task8_runs(experiment, set_name, "dory-c2") if r["policy"] == "hotspot:1"]
    return rows


def backends() -> None:
    rows = backends_points()
    write_csv("e1-backends", rows)
    rows = [r for r in rows if r["panel"] == "rate"]
    fig, (t, lat) = plt.subplots(1, 2, figsize=(4.0, 2.05))
    fig.subplots_adjust(left=.12, right=.975, bottom=.25, top=.84, wspace=.42)
    rates = RATES + RATES_HIGH
    for name, color, mark, *_ in BACKENDS:
        sample = sorted((r for r in rows if r["line"] == name), key=lambda r: r["x"])
        missing = sorted(set(rates) - {r["x"] for r in sample})
        if missing:
            print(f"backends: {name} has no run at {missing}")
        if sample:
            xs = [r["x"] for r in sample]
            line(t, xs, [r["booked_per_min"] for r in sample], name, color, mark)
            line(lat, xs, [r["latency_mean_s"] for r in sample], name, color, mark)
    handles, names = t.get_legend_handles_labels()
    fig.legend(handles, names, loc="upper center", ncol=3, columnspacing=1.0, bbox_to_anchor=(.53, 1.03))
    for ax in (t, lat):
        ax.set_xscale("log")
        ev.labels(ax, "x", rates)
        for label in ax.get_xticklabels():
            label.set_rotation(90)
    log_axis(t, "y", auto_log_ticks([r["booked_per_min"] for r in rows if r["booked_per_min"]] or [1]))
    ev.setup(t, "(a) Arrival rate (tasks/min)", "Bookings/min")
    ev.setup(lat, "(b) Arrival rate (tasks/min)", "Mean latency (s)")
    lat.set_ylim(0, 5 * math.ceil(max((r["latency_mean_s"] for r in rows), default=5) / 5))  # the lines coincide
    save(fig, "backends")


def backends_db_points() -> list[dict]:
    """
    Per request, in ms: sql, the time in the tools' SQL (every execution, lock waits included, the commit not), and
    without_model, the latency less the time of the model calls (Dory, the SDK, the database, the commit).
    """

    rows = []
    for name, _, _, set_name, experiments in BACKENDS:
        for experiment in experiments:
            requests = defaultdict(list)
            for x in jsonl(TASK8 / f"eval-{experiment}-{set_name}" / "requests.jsonl"):
                requests[x["run_id"]].append(x)
            for r in task8_runs(experiment, set_name, "dory-c2"):
                rate = round(per_minute(r["hybrid_ol"]["rate"]))
                if rate not in (RATES_HIGH if experiment.endswith("high") else RATES):
                    continue
                of = requests[r["run_id"]]
                assert len(of) == r["hybrid_ol"]["requests"], (name, rate, len(of))
                row = {"line": name, "tasks_per_min": rate, "requests": len(of)}
                for column, values in {
                        "sql_ms": [1000 * sum(x["tool_seconds"].values()) for x in of],
                        "without_model_ms": [1000 * (x["latency"] - x["model_usage"]["sampled_seconds"])
                                             for x in of]}.items():
                    mean, half = statistics.mean(values), 1.96 * statistics.stdev(values) / math.sqrt(len(values))
                    row |= {column: round(mean, 1), f"{column}_low": round(mean - half, 1),
                            f"{column}_high": round(mean + half, 1)}
                row |= {"latency_ms": round(1000 * statistics.mean(x["latency"] for x in of), 1),
                        "requests_with_conflicts": sum(x["dory"]["conflicts"] > 0 for x in of),
                        "model_calls_per_request": round(statistics.mean(x["model_usage"]["calls"] for x in of), 3)}
                rows.append(row)
    return rows


def backends_db() -> None:
    rows = backends_db_points()
    write_csv("e1-backends-db", rows)
    fig, axes = plt.subplots(1, 2, figsize=(4.0, 2.05))
    fig.subplots_adjust(left=.13, right=.975, bottom=.25, top=.84, wspace=.42)
    for name, color, mark, *_ in BACKENDS:
        sample = sorted((r for r in rows if r["line"] == name), key=lambda r: r["tasks_per_min"])
        for ax, column in zip(axes, ("sql_ms", "without_model_ms")):
            line(ax, [r["tasks_per_min"] for r in sample], [r[column] for r in sample], name, color, mark,
                 [r[f"{column}_low"] for r in sample], [r[f"{column}_high"] for r in sample])
    handles, names = axes[0].get_legend_handles_labels()
    fig.legend(handles, names, loc="upper center", ncol=3, columnspacing=1.0, bbox_to_anchor=(.53, 1.03))
    for ax in axes:
        ax.set_xscale("log")
        ev.labels(ax, "x", RATES + RATES_HIGH)
        for label in ax.get_xticklabels():
            label.set_rotation(90)
    ev.setup(axes[0], "(a) Arrival rate (tasks/min)", "Time in SQL (ms)")
    ev.setup(axes[1], "(b) Arrival rate (tasks/min)", "Latency − model (ms)")
    for ax, column in zip(axes, ("sql_ms_high", "without_model_ms_high")):
        linear_axis(ax, max(r[column] for r in rows))
    save(fig, "backends-db")


# Dory on each database, TPC-C's requests alone (Figure 6's TPC-C version (a)(b)): the sets and Dory's method in them.
# A set named -dl300- has the points run again with a request deadline of 300 s, which take the place of the others' runs.
BACKENDS_RATE_TPCC = {"Dory (SSI)": (["eval-e3-s1.5-pg-r1", "eval-e3-dl300-s1.5-pg-dory-r1"], "dory-c2"),
                      "Dory (2PL)": (["eval-e3-s1.5-2pl-dory-r1", "eval-e3-s1.5-2pl-dory-r1-again1",
                                      "eval-e3-s1.5-2pl-dory-r1-again2"], "dory-2pl"),
                      "Dory (OCC)": (["eval-e3-s1.5-occ-dory-r1", "eval-e3-dl300-s1.5-occ-dory-r1"], "dory-occ")}


def backends_rate_tpcc_points() -> list[dict]:
    rows = []
    for name, (sets, method) in BACKENDS_RATE_TPCC.items():
        runs: dict[int, list[dict]] = defaultdict(list)
        for directory in sets:
            at = {per_minute(r["rate"]): {**r, "_dir": directory} for r in jsonl(TPCC / directory / "agents.jsonl")
                  if r["method"] == method}  # the last of a run made again
            for rate, r in at.items():
                runs[rate] = [r] if "-dl300-" in directory else [*runs[rate], r]
        for rate in E3_RATES:
            if rate not in runs:
                print(f"backends-rate-tpcc: {name} has no run at {rate}")
                continue
            reps = runs[rate]
            assert all((r["warehouses"], r["skewness"]) == (1, E3_SKEWNESS) for r in reps), (name, rate)
            records = [x for r in reps for x in tpcc_records(r, method)]
            rows.append(e3_row("rate", name, rate, method, reps) | {
                "conflicts_per_request": round(statistics.mean(x["dory"]["conflicts"] for x in records), 3),
                "validates_per_request": round(statistics.mean(x["dory"]["validates"] for x in records), 3),
                "without_model_s": round(statistics.mean(x["end_to_end_latency_s"] - sum(c["seconds"] for c in x["calls"])
                                                         for x in records), 3)})
    return rows


def backends_rate_tpcc() -> None:
    rows = backends_rate_tpcc_points()
    write_csv("e3-backends-tpcc", rows)
    fig, (t, lat) = plt.subplots(1, 2, figsize=(4.0, 2.05))
    fig.subplots_adjust(left=.12, right=.975, bottom=.25, top=.84, wspace=.42)
    for name, color, mark, *_ in BACKENDS:
        sample = [r for r in rows if r["line"] == name]
        line(t, [r["x"] for r in sample], [r["orders_per_min"] for r in sample], name, color, mark)
        line(lat, [r["x"] for r in sample], [r["latency_mean_s"] for r in sample], name, color, mark)
    handles, names = t.get_legend_handles_labels()
    fig.legend(handles, names, loc="upper center", ncol=3, columnspacing=1.0, bbox_to_anchor=(.53, 1.03))
    for ax in (t, lat):
        ax.set_xscale("log")
        ev.labels(ax, "x", E3_RATES)
        for label in ax.get_xticklabels():
            label.set_rotation(90)
    log_axis(t, "y", auto_log_ticks([r["orders_per_min"] for r in rows if r["orders_per_min"]] or [1]))
    ev.setup(t, "(a) Arrival rate (tasks/min)", "Orders/min")
    ev.setup(lat, "(b) Arrival rate (tasks/min)", "Mean latency (s)")
    linear_axis(lat, max((r["latency_mean_s"] for r in rows), default=5))
    save(fig, "backends-rate-tpcc")


# Dory on each database beside TPC-C's OLTP load (E10's A1, A2, A3): the sets and Dory's method in them.
BACKENDS_TPCC = {"Dory (SSI)": (["eval-e10-s1.5-pg-r1", "eval-e10-s1.5-pg-r1-again1", "eval-e10-s1.5-pg-r1-again2"],
                                "dory-c2"),
                 "Dory (2PL)": (["eval-e10-s1.5-2pl-dory-r1", "eval-e10-s1.5-2pl-dory-r1-again1",
                                 "eval-e10-s1.5-2pl-dory-r1-again2"], "dory-2pl"),
                 "Dory (OCC)": (["eval-e10-s1.5-occ-dory-r1", "eval-e10-s1.5-occ-dory-r1-again1",
                                 "eval-e10-s1.5-occ-dory-r1-again2"], "dory-occ")}


def backends_tpcc_points() -> list[dict]:
    rows = []
    for name, (sets, method) in BACKENDS_TPCC.items():
        at: dict[int, list[tuple[dict, list[dict]]]] = defaultdict(list)
        for d in sets:
            for r in jsonl(TPCC / d / "cross.jsonl"):
                if r["method"] == method and per_minute(r["agent_rate"]) == 4:
                    at[round(r["oltp_rate"])].append((r, jsonl(TPCC / d / f"{r['run']}.records.jsonl")))
        for rate, runs in sorted(at.items()):
            requests = [x for _, records in runs for x in records]
            assert len(requests) == sum(r["agent"]["submitted"] for r, _ in runs), (name, rate)
            row = {"line": name, "oltp_per_s": rate, "tasks_per_min": 4, "repetitions": len(runs)}
            for column, of in {
                    "orders_per_min": lambda r: r["agent"]["succeeded_per_min"],
                    "latency_mean_s": lambda r: r["agent"]["latency_capped_s"]["avg"],
                    "latency_p95_s": lambda r: r["agent"]["latency_capped_s"]["p95"],
                    "oltp_done_per_s": lambda r: r["oltp"]["done_per_second"],
                    "oltp_latency_mean_ms": lambda r: r["oltp"]["response_ms"]["avg_ms"],
                    "oltp_latency_p95_ms": lambda r: r["oltp"]["response_ms"]["95th_ms"]}.items():
                mean, low, high = spread([of(r) for r, _ in runs])
                row |= {column: round(mean, 3), f"{column}_min": low, f"{column}_max": high}
            row |= {"model_seconds": round(statistics.mean(sum(c["seconds"] for c in x["calls"]) for x in requests), 3),
                    "conflicts_per_request": round(statistics.mean(x["dory"]["conflicts"] for x in requests), 3),
                    "model_calls_per_request": round(statistics.mean(x["model_calls"] for x in requests), 3),
                    "succeeded": sum(r["agent"]["succeeded"] for r, _ in runs), "submitted": len(requests)}
            rows.append(row)
    return rows


def backends_tpcc() -> None:
    rows = backends_tpcc_points()
    write_csv("e10-backends-tpcc", rows)
    fig, axes = plt.subplots(1, 3, figsize=(5.6, 1.95))
    fig.subplots_adjust(left=.075, right=.985, bottom=.215, top=.83, wspace=.44)
    for name, color, mark, *_ in BACKENDS:
        sample = [r for r in rows if r["line"] == name]
        for ax, column in zip(axes, ("orders_per_min", "latency_mean_s", "oltp_latency_mean_ms")):
            line(ax, [r["oltp_per_s"] for r in sample], [r[column] for r in sample], name, color, mark,
                 [r[f"{column}_min"] for r in sample], [r[f"{column}_max"] for r in sample])
    handles, names = axes[0].get_legend_handles_labels()
    fig.legend(handles, names, loc="upper center", ncol=3, columnspacing=1.0, bbox_to_anchor=(.53, 1.03))
    for ax in axes:
        ax.set_xlim(70, 330)
        ev.labels(ax, "x", [100, 200, 300])
    orders, latency, oltp = axes
    ev.setup(orders, "(a) OLTP rate (txn/s)", "Orders/min")
    orders.set_ylim(0, 4.4)
    ev.labels(orders, "y", [0, 1, 2, 3, 4])
    ev.setup(latency, "(b) OLTP rate (txn/s)", "Mean latency (s)")
    latency.set_ylim(0, 80)
    ev.setup(oltp, "(c) OLTP rate (txn/s)", "OLTP latency (ms)")
    log_axis(oltp, "y", [1, 10, 100, 1000, 10000], (1, 10000))
    save(fig, "backends-tpcc")


# ============================================================
# E3: Figure 6's TPC-C version
# ============================================================

def tpcc_records(r: dict, method: str) -> list[dict]:
    records = jsonl(TPCC / r["_dir"] / f"agents-{method}-a{r['rate']:g}.records.jsonl")
    assert len(records) == r["submitted"], (r["_dir"], method, r["rate"])
    return records


def e3_row(panel: str, name: str, x: float, method: str, reps: list[dict]) -> dict:
    orders = [r["succeeded_per_min"] for r in reps]
    latency = [r["latency_capped_s"]["avg"] for r in reps]
    o, olo, ohi = spread(orders)
    lat, llo, lhi = spread(latency)
    records = [x for r in reps for x in tpcc_records(r, method)]
    return {"panel": panel, "line": name, "x": x, "warehouses": reps[0]["warehouses"], "repetitions": len(reps),
            "orders_per_min": round(o, 3), "orders_min": olo, "orders_max": ohi,
            "latency_mean_s": round(lat, 3), "latency_min_s": llo, "latency_max_s": lhi,
            "latency_p95_s": round(statistics.mean(r["latency_capped_s"]["p95"] for r in reps), 3),
            "latency_p99_s": round(statistics.mean(r["latency_capped_s"]["p99"] for r in reps), 3),
            "model_calls_per_request": round(statistics.mean(r["model_calls_per_request"] for r in reps), 3),
            **cost_columns(len(records), sum(r["succeeded"] for r in reps), [x["model_usage"] for x in records],
                           statistics.mean(r["latency_capped_s"]["avg"] for r in reps)),
            "succeeded": sum(r["succeeded"] for r in reps), "failed": sum(r["failed"] for r in reps),
            "timed_out": sum(r["timed_out"] for r in reps),
            "submitted": sum(r["submitted"] for r in reps)}


def e3_long_deadline(experiment: str, k: float, set_name: str, method: str) -> dict[tuple[int, float, float], list[dict]]:
    """The points at one skewness that were run again with a request deadline of 300 s in place of 100 s, which take the
    place of the earlier runs: eval-e3-dl300-[w<W>-]s<S>-<set>-r1, <set>-dory for Dory. Long-OCC + Cache is in the
    TPCC_CACHE_SET alone, all of its points with 300 s; in the other lines' other points no request timed out."""

    set_name = TPCC_CACHE_SET if method == "long-occ-cache" else f"{set_name}-dory" if method == "dory-c2" else set_name
    lines = tpcc_lines(experiment.replace("e3", "e3-dl300", 1), k, set_name, "agents.jsonl")
    return {(r["warehouses"], r["skewness"], per_minute(r["rate"])): [{**r, "rep": rep}]
            for rep, runs in lines.items() for r in runs if r["method"] == method}


def e3_runs(set_name: str, method: str) -> dict[tuple[int, float, float], list[dict]]:
    """E3's runs of a method by (warehouses, skewness, requests a minute)."""

    at: dict[tuple[int, float, float], list[dict]] = defaultdict(list)
    for experiment, warehouses, skews in (("e3", 1, [E3_SKEWNESS]),
                                          (f"e3-w{E3_SKEW_WAREHOUSES}", E3_SKEW_WAREHOUSES, E3_SKEWS)):
        for k in skews:
            for rep, lines in tpcc_lines(experiment, k, set_name, "agents.jsonl").items():
                for r in lines:
                    if r["method"] == method:
                        assert r["warehouses"] == warehouses and r["skewness"] == k, (method, warehouses, k)
                        at[warehouses, k, per_minute(r["rate"])].append({**r, "rep": rep})
            at |= e3_long_deadline(experiment, k, set_name, method)
    return at


def e3_points() -> list[dict]:
    """(a)(b): the arrival rates at E3_SKEWNESS, one warehouse; (c)(d): the skewnesses at E3_SKEW_RATE, E3_SKEW_WAREHOUSES."""

    rows = []
    for name, _, _, set_name, _, method in LINES:
        at = e3_runs(set_name, method)
        rows += [e3_row("rate", name, x, method, reps) for x in E3_RATES if (reps := at[1, E3_SKEWNESS, x])]
        rows += [e3_row("skew", name, k, method, reps) for k in E3_SKEWS
                 if (reps := at[E3_SKEW_WAREHOUSES, k, E3_SKEW_RATE])]
    return rows


def tpcc_panels(rows: list[dict], panels: tuple) -> None:
    for name, color, mark, *_ in LINES:
        for panel, tput, lat, points in panels:
            sample = sorted((r for r in rows if r["line"] == name and r["panel"] == panel), key=lambda r: r["x"])
            if not sample:
                continue
            xs = [r["x"] for r in sample]
            missing = sorted(set(points) - set(xs))
            if missing:
                print(f"scaling-tpcc: {name} has no run at {panel} {missing}")
            line(tput, xs, [r["orders_per_min"] for r in sample], name, color, mark,
                 [r["orders_min"] for r in sample], [r["orders_max"] for r in sample])
            line(lat, xs, [r["latency_mean_s"] for r in sample], name, color, mark,
                 [r["latency_min_s"] for r in sample], [r["latency_max_s"] for r in sample])
    for panel, tput, lat, points in panels:
        for ax in (tput, lat):
            if panel == "rate":
                rate_axis(ax, points)
            else:
                ax.set_xticks(points, [f"{p:g}" for p in points])
        for ax, column in ((tput, "orders_max"), (lat, "latency_max_s")):
            linear_axis(ax, max(r[column] for r in rows if r["panel"] == panel))


def rate_axis(ax, rates: list) -> None:
    """Figure 6 (a)(b)'s linear axis of arrival rates: a tick at every rate, no number at 8 and 16, which have no room."""

    ax.set_xticks(rates, ["" if rate in (8, 16) else f"{rate:g}" for rate in rates])


def corner_note(axes: tuple, text: str) -> None:
    """(c)(d)'s arrival rate (and TPC-C's warehouses) at the left, where no line is: below the throughputs and above the latencies."""

    for ax, y, va in ((axes[0], .05, "bottom"), (axes[1], .94, "top")):
        ax.text(.04, y, text, transform=ax.transAxes, ha="left", va=va, fontsize=7, color="#555555")


def scaling_tpcc() -> None:
    """Figure 6's TPC-C version: (a)(b) against the arrival rate, (c)(d) against the skewness."""

    rows = e3_points()
    write_csv("e3-scaling-tpcc", rows)
    fig, (tr, lr, tk, lk) = plt.subplots(1, 4, figsize=(7, 1.78))
    fig.subplots_adjust(left=.067, right=.991, bottom=.235, top=.83, wspace=.51)
    tpcc_panels(rows, (("rate", tr, lr, E3_RATES), ("skew", tk, lk, E3_SKEWS)))
    ev.key(fig, tr, 1.1)
    ev.setup(tr, "(a) Arrival rate (tasks/min)", "Orders/min")
    ev.setup(lr, "(b) Arrival rate (tasks/min)", "Mean latency (s)")
    ev.setup(tk, "(c) Skewness", "Orders/min")
    ev.setup(lk, "(d) Skewness", "Mean latency (s)")
    corner_note((tk, lk), f"{E3_SKEW_RATE:g} tasks/min\n{E3_SKEW_WAREHOUSES} warehouses")
    for ax in (tr, lr):
        ax.text(.04, .94, "1 warehouse", transform=ax.transAxes, ha="left", va="top", fontsize=7, color="#555555")
    save(fig, "scaling-tpcc")


def success_rate() -> None:
    """The share of all requests that succeeded, of the same runs as both versions of Figure 6."""

    rows = [{"workload": workload, "panel": r["panel"], "line": r["line"], "x": r["x"],
             "succeeded": round(r["success_rate"] * r[requests]), "requests": r[requests],
             "success_rate": r["success_rate"]}
            for workload, points, requests in (("task 8", e1_points(), "arrived"), ("TPC-C", e3_points(), "submitted"))
            for r in points]
    write_csv("success-rate", rows)
    fig, axes = plt.subplots(1, 4, figsize=(7, 1.78))
    fig.subplots_adjust(left=.067, right=.991, bottom=.235, top=.83, wspace=.51)
    panels = (("task 8", "rate", FIGURE_6_RATES), ("task 8", "skew", SKEWS),
              ("TPC-C", "rate", E3_RATES), ("TPC-C", "skew", E3_SKEWS))
    for ax, (workload, panel, points) in zip(axes, panels):
        for name, color, mark, *_ in LINES:
            sample = sorted((r for r in rows if (r["workload"], r["panel"], r["line"]) == (workload, panel, name)),
                            key=lambda r: r["x"])
            missing = sorted(set(points) - {r["x"] for r in sample})
            if missing:
                print(f"success-rate: {name} has no run of {workload} at {panel} {missing}")
            line(ax, [r["x"] for r in sample], [100 * r["success_rate"] for r in sample], name, color, mark)
        if panel == "rate":
            rate_axis(ax, points)
        else:
            ax.set_xticks(points, [f"{p:g}".removeprefix("0") or "0" if workload == "task 8" else f"{p:g}" for p in points])
        ax.set_ylim(0, 106)
        ev.labels(ax, "y", [0, 25, 50, 75, 100])
    ev.key(fig, axes[0], 1.1)
    ev.setup(axes[0], "(a) Arrival rate (tasks/min)", "Task 8 success (%)")
    ev.setup(axes[1], "(b) Skewness $h$", "Task 8 success (%)")
    ev.setup(axes[2], "(c) Arrival rate (tasks/min)", "TPC-C success (%)")
    ev.setup(axes[3], "(d) Skewness", "TPC-C success (%)")
    save(fig, "success-rate")


# ============================================================
# E5, E6: Figure 7 (a)(c); (b) is the paper's
# ============================================================

def percentile(values: list[float], p: float) -> float:
    """Linear between order statistics, as the runners' P95 is."""

    values = sorted(values)
    k = (len(values) - 1) * p
    i = int(k)
    return values[i] + (values[min(i + 1, len(values) - 1)] - values[i]) * (k - i)


def sensitivity_row(panel: str, name: str, x: float, experiment: str, set_name: str, method: str, r: dict,
                    key: str) -> dict:
    """A point of E5 or E6 (one run); P99, which sweep.csv leaves out, and the bookings a minute from its requests."""

    path = TASK8 / f"eval-{experiment}-{set_name}" / "requests.jsonl"
    if path not in _REQUESTS:
        _REQUESTS[path] = jsonl(path)
    latencies = [q["latency"] for q in _REQUESTS[path] if q["method"] == method and float(q[key]) == float(r[key])]
    assert len(latencies) == int(r["requests"]), (experiment, set_name, method, x, len(latencies))
    assert abs(percentile(latencies, .95) - float(r["latency_p95_s"])) < .01, (experiment, set_name, method, x)
    booked, requests, batch = int(r["booked"]), int(r["requests"]), float(r["batch_s"])
    return {"panel": panel, "line": name, "x": x,
            "latency_mean_s": paper.latency(r), "latency_p95_s": float(r["latency_p95_s"]),
            "latency_p99_s": round(percentile(latencies, .99), 3),
            "calls_per_request": float(r["reasoning_per_request"]), "booked": booked, "requests": requests,
            "success_rate": round(booked / requests, 4), "batch_s": batch,
            "booked_per_min": round(60 * booked / batch, 2)}


def sensitivity_points() -> list[dict]:
    rows = []
    for name, _, _, set_name, method, _ in LINES:
        rows += [sensitivity_row("delay", name, float(r["reasoning_seconds"]), "e5", set_name, method, r,
                                 "reasoning_seconds") for r in task8_sweep("e5", set_name, method)]
        rows += [sensitivity_row("calls", name, int(r["calls_per_task"]), "e6", set_name, method, r, "history")
                 for r in task8_sweep("e6", set_name, method)]
    return rows


def sensitivity() -> None:
    rows = sensitivity_points()
    write_csv("e5-e6-sensitivity", rows)
    fig, (d, cdf, n) = ev.three_panels()
    for name, color, mark, *_ in LINES:
        for panel, ax in (("delay", d), ("calls", n)):
            sample = sorted((r for r in rows if r["line"] == name and r["panel"] == panel), key=lambda r: r["x"])
            if sample:
                line(ax, [r["x"] for r in sample], [r["latency_mean_s"] for r in sample], name, color, mark)
    handles, names = d.get_legend_handles_labels()
    fig.legend(handles, names, loc="upper center", ncol=len(handles), columnspacing=1.0,
               bbox_to_anchor=(.52, 1.015))
    d.set_xscale("log")
    ev.labels(d, "x", [.1, .25, .5, 1, 2, 4, 8])
    delay = [r["latency_mean_s"] for r in rows if r["panel"] == "delay"] or [1]
    log_axis(d, "y", auto_log_ticks(delay))
    ev.setup(d, "(a) Scripted delay $d$ (s)", "Mean latency (s)")
    try:
        ev.measured_latency(paper, cdf, set(DELAYS))
    except (AssertionError, FileNotFoundError, KeyError) as e:  # the paper's runs are not in this tree
        print(f"sensitivity: panel (b) left empty ({type(e).__name__}: {e})")
        ev.setup(cdf, "(b) Measured call latency (s)", "CDF of calls (%)")
    ev.labels(n, "x", CALLS)
    calls = [r["latency_mean_s"] for r in rows if r["panel"] == "calls"] or [1]
    log_axis(n, "y", auto_log_ticks(calls))
    ev.setup(n, "(c) Calls without retries $N$", "Mean latency (s)")
    save(fig, "sensitivity")


# ============================================================
# E8, E10: Figure 9's four panels
# ============================================================

E8_POINTS = {"A1": (4, 500), "A2": (4, 700), "A3": (4, 900), "T1": (2, 700), "T3": (6, 700), "T4": (8, 700),
             "T5": (10, 700), "T6": (12, 700)}
E10_POINTS = {"A1": (4, 100), "A2": (4, 200), "A3": (4, 300), "T1": (2, 200), "T3": (6, 200), "T4": (8, 200),
              "T5": (12, 200), "T6": (16, 200)}
# The T-line's points after Figure 9's, not drawn: a table in the report.
E8_HIGH_POINTS = {"T7": (32, 700), "T8": (64, 700)}
E10_HIGH_POINTS = {"T7": (32, 200), "T8": (64, 200)}
# Seven points a line, even from almost nothing to the limit of each load alone; the lines cross at (60, 1500).
SEVEN_A = [(60, oltp) for oltp in (1, 500, 1000, 1500, 2000, 2500, 3000)]
SEVEN_T = [(agents, 1500) for agents in (1, 20, 40, 60, 80, 100, 120)]
E8_SEVEN_POINTS = {f"{agents:g}-{oltp:g}": (agents, oltp) for agents, oltp in [*SEVEN_A, *SEVEN_T]}
# TPC-C's seven points a line cross at (45, 300).
SEVEN_A_TPCC = [(45, oltp) for oltp in (1, 100, 200, 300, 400, 500, 600)]
SEVEN_T_TPCC = [(agents, 300) for agents in (1, 15, 30, 45, 60, 75, 90)]
E10_SEVEN_POINTS = {f"{agents:g}-{oltp:g}": (agents, oltp) for agents, oltp in [*SEVEN_A_TPCC, *SEVEN_T_TPCC]}


def e8_points(experiment: str = "e8", points: dict = E8_POINTS) -> list[dict]:
    rows = []
    for name, _, _, set_name, method, _ in [*LINES, *HYBRID_EXTRA]:
        for r in task8_runs(experiment, set_name, method):
            h = r["hybrid_ol"]
            agents = per_minute(h["rate"])
            oltp = round(h["streams"] / h["think"]) if h.get("think") else 0
            point = next((p for p, v in points.items() if v == (agents, oltp)), None)
            m, o = r["measured"]["requests"], r["measured"]["oltp"]
            calls, success = calls_and_success(TASK8 / f"eval-{experiment}-{set_name}", method, r["run_id"])
            rows.append({"line": HYBRID_NAMES.get(name, name), "point": point, "tasks_per_min": agents, "oltp_per_s": oltp,
                         "tasks_completed_per_min": m["completed_per_minute"],
                         "tasks_booked_per_min": m["booked_per_minute"],
                         "task_latency_mean_s": m["latency_s"]["mean"], "task_latency_p95_s": m["latency_s"]["p95"],
                         "task_latency_p99_s": m["latency_s"]["p99"], "task_success_rate": success,
                         "timed_out_share": m["timed_out_share"],
                         "oltp_done_per_s": o["done_per_second"], "oltp_failed": o["failed"],
                         "oltp_latency_mean_ms": o["done_latency_ms"]["mean"],
                         "oltp_latency_p95_ms": o["done_latency_ms"]["p95"],
                         "llm_calls_per_succeeded_task": calls, "run_id": r["run_id"]})
            if "capped_latency_ms" in o:
                rows[-1] |= {"oltp_capped_latency_mean_ms": o["capped_latency_ms"]["mean"],
                             "oltp_capped_latency_p95_ms": o["capped_latency_ms"]["p95"]}
            failed = next((int(p.split()[0]) for p in r["problems"]), 0)
            if experiment == "e8-seven":
                rows[-1]["tasks_failed"] = failed
    return rows


def calls_and_success(directory: Path, method: str, run_id: str) -> tuple[float | None, float]:
    """A run's model calls (every request's, timed-out ones included) over its booked requests, and the share of its
    requests that booked, those that ended after the OLTP transactions stopped too."""

    requests = [r for r in jsonl(directory / "requests.jsonl") if r["method"] == method and r["run_id"] == run_id]
    booked = sum(r["outcome"] == "booked" for r in requests)
    calls = round(sum(sum(r["reasoning"].values()) for r in requests) / booked, 2) if booked else None
    return calls, round(booked / len(requests), 4)


def e10_points(experiment: str = "e10", points: dict = E10_POINTS) -> list[dict]:
    """A point's repetitions: its runs in eval-<experiment>-s<S>-<set>-r<REP> and those made again with the same seed,
    in eval-<experiment>-s<S>-<set>-r<REP>-again<N>; the row holds their mean."""

    rows = []
    for name, _, _, set_name, _, method in [*LINES, *HYBRID_EXTRA]:
        by_point: dict[str, list[dict]] = defaultdict(list)
        if experiment == "e10-seven" and method == "long-occ-cache":
            set_name = TPCC_CACHE_SET
        for rep, lines in tpcc_lines(experiment, E10_SKEWNESS, set_name, "cross.jsonl").items():
            again = sorted(TPCC.glob(f"eval-{experiment}-s{E10_SKEWNESS:g}-{set_name}-r{rep}-again*/cross.jsonl"))
            for r in [*lines, *(r for path in again for r in jsonl(path))]:
                if r["method"] != method:
                    continue
                key = (per_minute(r["agent_rate"]), round(r["oltp_rate"]))
                point = next((p for p, v in points.items() if v == key), None)
                by_point[point].append(r)
        for point, reps in by_point.items():
            agents, oltp = points.get(point, (None, None))
            mean = lambda f: round(statistics.mean(f(r) for r in reps), 3)  # noqa: E731
            rows.append({"line": HYBRID_NAMES.get(name, name), "point": point, "tasks_per_min": agents, "oltp_per_s": oltp,
                         "repetitions": len(reps),
                         "tasks_completed_per_min": mean(lambda r: r["agent"]["succeeded_per_min"]),
                         "task_latency_mean_s": mean(lambda r: r["agent"]["latency_capped_s"]["avg"]),
                         "task_latency_p95_s": mean(lambda r: r["agent"]["latency_capped_s"]["p95"]),
                         "task_latency_p99_s": mean(lambda r: r["agent"]["latency_capped_s"]["p99"]),
                         "task_success_rate": mean(lambda r: r["agent"]["succeeded"] / r["agent"]["submitted"]),
                         "oltp_done_per_s": mean(lambda r: r["oltp"]["done_per_second"]),
                         "oltp_committed_per_s": mean(lambda r: r["oltp"]["committed_per_second"]),
                         "oltp_committed_share": mean(lambda r: r["oltp"]["committed_share"]),
                         "oltp_latency_mean_ms": mean(lambda r: r["oltp"]["response_ms"]["avg_ms"]),
                         "oltp_latency_p95_ms": mean(lambda r: r["oltp"]["response_ms"]["95th_ms"]),
                         "llm_calls_per_succeeded_task": None if any(r["agent"]["model_calls_per_success"] is None for r in reps)
                         else mean(lambda r: r["agent"]["model_calls_per_success"])})
    return rows


def hybrid_panels(rows: list[dict], points: dict, name: str, oltp_ticks: list[int], task_label: str,
                  lines: list[tuple] = HYBRID_LINES, key_above: bool = False) -> None:
    """Figure 9's four panels (plot_task8_evaluation.hybrid, with the points and axes given; key_above: panel (d)'s
    key in one row above its points, by default where it covers the least)."""

    a_line = ("A1", "A2", "A3")
    t_line = tuple(sorted((p for p in points if p[0] == "T" or p == "A2"), key=lambda p: points[p][0]))
    sweeps = [(a_line, "-", "A-line"), (t_line, "--", "T-line")]
    data = {(r["line"], r["point"]): r for r in rows}
    fig, (a, b, c, d) = plt.subplots(1, 4, figsize=(7, 1.78))
    fig.subplots_adjust(left=.047, right=.973, bottom=.235, top=.83, wspace=.59)
    count = len(lines)
    for i, (label, color, marker, *_) in enumerate(lines):
        records = {p: data.get((label, p)) for p in points}
        if not all(records.values()):
            print(f"{name}: {label} lacks {[p for p, r in records.items() if not r]}")
            continue
        kw = dict(marker=marker, color=color, markeredgecolor="#222222", markeredgewidth=.42)
        for ax, sweep, metric in [(a, a_line, "tasks_completed_per_min"), (c, t_line, "oltp_done_per_s")]:
            x = [j + (i - (count - 1) / 2) * .16 for j in range(len(sweep))]
            ax.bar(x, [float(records[p][metric]) for p in sweep], width=.145, color=color,
                   edgecolor="#222222", linewidth=.4)
        b.plot([points[p][0] for p in t_line], [max(float(records[p]["oltp_latency_mean_ms"]), .01) for p in t_line],
               linestyle="-", label=label, **kw)
        coords = {p: (float(r["oltp_done_per_s"]), float(r["tasks_completed_per_min"])) for p, r in records.items()}
        for sweep, style, _ in sweeps:
            d.plot(*zip(*(coords[p] for p in sweep)), color=color, ls=style, zorder=2)
        for p, (x, y) in coords.items():
            d.plot(x, y, ls="none", ms=[5.4, 5.8, 3.8, 3.6, 3.2][i % 5], zorder=3,
                   markerfacecolor=color if p == "A2" else "white", markeredgecolor=color,
                   markeredgewidth=.95, marker=marker)
    if b.get_legend_handles_labels()[0]:
        ev.key(fig, b, 1.25)
    a.set_xticks(range(3), [points[p][1] for p in a_line])
    c.set_xticks(range(len(t_line)), [points[p][0] for p in t_line])
    for ax, sweep in ((a, a_line), (c, t_line)):
        ax.set_xlim(-.51, len(sweep) - .49)
    ev.setup(a, "OLTP arrival rate (txn/s)", task_label)
    b.set_yscale("log")
    b.set_yticks([1, 10, 100, 1000, 10000], ["1", "10", "100", "1k", "10k"])
    b.yaxis.set_minor_locator(NullLocator())
    rates = [points[p][0] for p in t_line]
    b.set_xlim(rates[0] - .5, rates[-1] + .5)
    ev.labels(b, "x", rates)
    ev.setup(b, "Agent rate (tasks/min)", "OLTP latency (ms)")
    ev.labels(c, "y", oltp_ticks)
    ev.setup(c, "Agent rate (tasks/min)", "OLTP (txn/s)")
    ev.setup(d, "OLTP throughput (txn/s)", task_label)
    top = max((float(r["tasks_completed_per_min"]) for r in rows if r["point"] in points), default=0)
    d.set_ylim(top=max(d.get_ylim()[1], top * (1.3 if key_above else 1.12)))  # room for the highest marker (and key)
    d.legend(handles=[Line2D([], [], color="#222222", ls=ls, label=lab) for _, ls, lab in sweeps],
             loc="upper center" if key_above else "best", ncol=2 if key_above else 1, columnspacing=.8,
             fontsize=7, handlelength=1.7, handletextpad=.4, frameon=True, facecolor="white",
             edgecolor="none", framealpha=1, borderpad=.1, borderaxespad=.35, labelspacing=.3)
    save(fig, name)


def hybrid() -> None:
    rows = e8_points()
    write_csv("e8-hybrid", rows)
    hybrid_panels(rows, E8_POINTS, "hybrid-panels", [0, 200, 400, 600, 700, 900], "Bookings/min",
                  HYBRID_LINES + HYBRID_EXTRA, key_above=True)


def hybrid_tpcc() -> None:
    rows = e10_points()
    write_csv("e10-hybrid-tpcc", rows)
    # Dory (2PL) is in the CSV and the report's tables; the figure draws Dory on PostgreSQL alone.
    hybrid_panels(rows, E10_POINTS, "hybrid-panels-tpcc", [0, 50, 100, 150, 200], "Orders/min", key_above=True)


def seven_panels(rows: list[dict], a_points: list[tuple], t_points: list[tuple], lines: list[tuple], name: str,
                 latency: str, throughput: str, ylabels: tuple, ticks: dict) -> None:
    """Figure 9's four panels at seven points a line: lines where Figure 9 has bars. latency and throughput: the rows'
    columns of the OLTP load; ylabels: (a) and (d)'s, (c)'s and (d)'s x-axis's; ticks: each axis's numbers."""

    data = {(r["line"], r["point"]): r for r in rows}
    shared = next(p for p in a_points if p in t_points)
    fig, axes = plt.subplots(1, 4, figsize=(7, 1.78))
    fig.subplots_adjust(left=.052, right=.985, bottom=.235, top=.83, wspace=.5)
    a, b, c, d = axes
    for i, (label, color, marker, *_) in enumerate(lines):
        a_line, t_line = ([data.get((label, f"{agents:g}-{oltp:g}")) for agents, oltp in sweep]
                          for sweep in (a_points, t_points))
        missing = [x for x, r in zip([*a_points, *t_points], [*a_line, *t_line]) if r is None]
        if missing:
            print(f"{name}: {label} lacks {missing}")
        a_line, t_line = ([r for r in sweep if r] for sweep in (a_line, t_line))
        for ax, sweep, x, y in [(a, a_line, "oltp_per_s", "tasks_completed_per_min"),
                                (b, t_line, "tasks_per_min", latency), (c, t_line, "tasks_per_min", throughput)]:
            ev.booking_line(ax, [r[x] for r in sweep], [r[y] for r in sweep], label, color, marker)
            if label == "Plain":  # Dory's points lie on its own: larger, so that they show around them
                ax.lines[-1].set_markersize(6.8)
        size = 7 if label == "Plain" else [5.4, 5.8, 3.8, 3.6, 3.2][(i - 1) % 5]
        for sweep, style in ((a_line, "-"), (t_line, "--")):
            xs, ys = [r[throughput] for r in sweep], [r["tasks_completed_per_min"] for r in sweep]
            d.plot(xs, ys, color=color, ls=style, zorder=2, lw=1.1)
            for r, x, y in zip(sweep, xs, ys):
                d.plot(x, y, ls="none", ms=size, zorder=3, marker=marker, markeredgecolor=color, markeredgewidth=.95,
                       markerfacecolor=color if r["point"] == f"{shared[0]:g}-{shared[1]:g}" else "white")
    ev.key(fig, a, .9)
    ev.labels(a, "x", ticks["oltp"])
    ev.setup(a, "OLTP arrival rate (txn/s)", ylabels[0])
    ev.labels(a, "y", ticks["tasks"])
    a.set_ylim(-ticks["tasks"][-1] / 30, 1.1 * ticks["tasks"][-1])
    b.set_yscale("log")
    b.set_yticks([1, 10, 100, 1000, 10000, 100000], ["1", "10", "100", "1k", "10k", "100k"])
    b.yaxis.set_minor_locator(NullLocator())
    for ax in (b, c):
        ev.labels(ax, "x", ticks["agents"])
    ev.setup(b, "Agent rate (tasks/min)", "OLTP latency (ms)")
    c.set_ylim(-ticks["throughput"][-1] / 37.5, 16 / 15 * ticks["throughput"][-1])
    ev.labels(c, "y", ticks["throughput"])
    ev.setup(c, "Agent rate (tasks/min)", ylabels[1])
    ev.labels(d, "x", ticks["plane"])
    ev.setup(d, ylabels[2], ylabels[0])
    top = max((r["tasks_completed_per_min"] for r in rows), default=1)
    d.set_ylim(-.04 * top, 1.3 * top)
    d.legend(handles=[Line2D([], [], color="#222222", ls=ls, label=lab)
                      for ls, lab in (("-", "A-line"), ("--", "T-line"))],
             loc="upper center", ncol=2, columnspacing=.8, fontsize=7, handlelength=1.7, handletextpad=.4, frameon=True,
             facecolor="white", edgecolor="none", framealpha=1, borderpad=.1, borderaxespad=.35, labelspacing=.3)
    save(fig, name)


def hybrid_seven() -> None:
    """Figure 9 for task 8 at SEVEN_A and SEVEN_T, with Plain, and the OLTP latency of every transaction that arrived,
    until the arrivals' end at the most, since from 1500 a second on most lines leave transactions queued."""

    rows = e8_points("e8-seven", E8_SEVEN_POINTS)
    write_csv("e8-hybrid-seven", rows)
    seven_panels(rows, SEVEN_A, SEVEN_T, [LINES[0], *HYBRID_LINES, *HYBRID_EXTRA], "hybrid-panels-seven",
                 "oltp_capped_latency_mean_ms", "oltp_done_per_s", ("Bookings/min", "OLTP (txn/s)", "OLTP throughput (txn/s)"),
                 {"oltp": [1, 1000, 2000, 3000], "agents": [1, 40, 80, 120], "tasks": [0, 20, 40, 60],
                  "throughput": [0, 500, 1000, 1500], "plane": [0, 500, 1000, 1500]})


def hybrid_seven_tpcc() -> None:
    """Figure 9 for TPC-C at SEVEN_A_TPCC and SEVEN_T_TPCC, with Plain and Dory on PostgreSQL. The OLTP throughput is the
    transactions committed: one that failed after its retries is done too, but wrote nothing. Its latency is over the
    transactions done; those still queued when the arrivals end are not in it."""

    rows = [r for r in e10_points("e10-seven", E10_SEVEN_POINTS) if r["point"]]
    write_csv("e10-hybrid-seven-tpcc", rows)
    seven_panels(rows, SEVEN_A_TPCC, SEVEN_T_TPCC, [LINES[0], *HYBRID_LINES], "hybrid-panels-seven-tpcc",
                 "oltp_latency_mean_ms", "oltp_committed_per_s", ("Orders/min", "OLTP commits/s", "OLTP commits/s"),
                 {"oltp": [1, 200, 400, 600], "agents": [1, 30, 60, 90], "tasks": [0, 10, 20, 30, 40],
                  "throughput": [0, 100, 200, 300], "plane": [0, 200, 400, 600]})


def hybrid_high() -> None:
    write_csv("e8-hybrid-high", e8_points("e8-high", E8_HIGH_POINTS))
    write_csv("e10-hybrid-high-tpcc", e10_points("e10-high", E10_HIGH_POINTS))


# ============================================================
# Table 3 (task 8 and TPC-C)
# ============================================================

def booking_cost(rate: float | None) -> list[dict]:
    """Table 3: per line, the requests of the E1 run at the given rate (h = 0.9): calls a task (retries included),
    the LLM replay's time a task (the sum of its calls' drawn latencies), the other time and the total."""

    out = []
    for name, _, _, set_name, method, _ in LINES:
        runs = [run for _, _, point in e1_runs("e1-rate", set_name, method, lambda x, h: x == rate and h == .9) for run in point]
        if not runs:
            continue
        requests = [q for source, s, r in runs for q in task8_requests(source, s, method, r["run_id"])]
        calls = statistics.mean(sum(r["reasoning"].values()) for r in requests)
        total = statistics.mean(r["latency"] for r in requests)
        # the time the request spent in model calls: the LLM replay's drawn latencies, as model_calls.jsonl's
        # seconds add up per request
        inference = statistics.mean(r["model_usage"]["seconds"] for r in requests)
        out.append({"line": name, "requests": len(requests), "calls_per_task": calls, "inference_s": inference,
                    "other_s": total - inference, "total_s": total,
                    "outcomes": json.dumps(dict(sorted(_count(r["outcome"] for r in requests).items())))})
    return out


def _count(values) -> dict:
    counts: dict = defaultdict(int)
    for v in values:
        counts[v] += 1
    return counts


def booking_cost_tpcc(rate: float | None) -> list[dict]:
    out = []
    for name, _, _, set_name, _, method in LINES:
        reps = [(r["rep"], r) for r in e3_runs(set_name, method).get((1, E3_SKEWNESS, rate), [])]
        if not reps:
            continue
        calls = statistics.mean(r["model_calls_per_request"] for _, r in reps)
        total = statistics.mean(r["latency_capped_s"]["avg"] for _, r in reps)
        # Inference: the model's time a request (the LLM replay's sampled waits), from the run's records;
        # each repetition's mean, then the mean of those, as total is.
        inference = []
        for rep, r in reps:
            records = list(jsonl(TPCC / r["_dir"] / f"agents-{method}-a{r['rate']:g}.records.jsonl"))
            capped = statistics.mean(min(x["end_to_end_latency_s"], r["deadline_s"]) if x.get("timed_out")
                                     else x["end_to_end_latency_s"] for x in records)
            assert len(records) == r["submitted"] and abs(capped - r["latency_capped_s"]["avg"]) < 0.01, (name, rep)
            inference.append(statistics.mean(x["model_usage"]["seconds"] for x in records))
        inference_s = statistics.mean(inference)
        out.append({"line": name, "repetitions": len(reps), "calls_per_task": calls, "inference_s": inference_s,
                    "other_s": total - inference_s, "total_s": total})
    return out


def latex_cost(rows: list[dict], caption: str, label: str) -> str:
    sys_name = "\\sys"
    body = "\n".join(f"    {(sys_name if r['line'] == 'Dory' else r['line']):16s} & {r['calls_per_task']:6.2f} & "
                     f"{r.get('inference_s', float('nan')):7.2f} & {r.get('other_s', float('nan')):7.2f} & "
                     f"{r['total_s']:7.2f} \\\\" for r in rows)
    return ("\\begin{table}[!ht]\n"
            f"  \\caption{{{caption}}}\n  \\label{{{label}}}\n  \\centering\\footnotesize\n"
            "  \\setlength{\\tabcolsep}{3pt}\n"
            "  \\begin{tabular*}{\\linewidth}{@{\\extracolsep{\\fill}}lrrrr@{}}\n    \\toprule\n"
            "    & \\multicolumn{1}{c}{LLM cost} & \\multicolumn{3}{c@{}}{Latency breakdown (s)} \\\\\n"
            "    \\cmidrule(lr){2-2}\\cmidrule(l){3-5}\n"
            "    Method & Calls/task & Inference & Other & Total \\\\\n    \\midrule\n"
            f"{body}\n    \\bottomrule\n  \\end{{tabular*}}\n\\end{{table}}\n")


COST_RATE = 32.0  # Table 3's arrival rate, --cost-rate


def tables() -> None:
    rate = COST_RATE
    rows = booking_cost(rate)
    write_csv("table3-booking-cost", rows)
    if rows:
        (OUT / "table3-booking-cost.tex").write_text(latex_cost(
            rows, "\\textbf{Booking cost and latency at " + f"{rate:g}" + " tasks/min.} \\normalfont{Means over "
            "the requests of each method's run at $h=0.9$ (\\figref{fig:evalnew:scale}a,b). Inference is the "
            "LLM replay's latency, drawn per call from 100 real GPT-4o calls of its kind; other time includes "
            "database work, waits, back-off, and runtime overhead.}", "tab:evalnew:booking-cost"))
    rows = booking_cost_tpcc(rate)
    write_csv("table3-tpcc-cost", rows)
    if rows:
        n = max(r["repetitions"] for r in rows)
        runs = "run" if n == 1 else f"runs, averaged over {n} repetitions"
        (OUT / "table3-tpcc-cost.tex").write_text(latex_cost(
            rows, "\\textbf{New-order cost and latency at " + f"{rate:g}" + " requests/min (TPC-C).} \\normalfont{Means "
            f"over the requests of each method's {runs} at one warehouse, skewness {E3_SKEWNESS:g}; a request "
            "that timed out counts as its 100~s deadline. Inference is the LLM replay's latency, drawn per call from "
            "100 real GPT-4o calls of its kind; other time includes database work, waits, back-off, and runtime "
            "overhead.}", "tab:evalnew:tpcc-cost"))


WHAT = {"scaling": scaling, "backends": backends, "backends-db": backends_db, "backends-tpcc": backends_tpcc,
        "backends-rate-tpcc": backends_rate_tpcc, "scaling-tpcc": scaling_tpcc, "success-rate": success_rate, "sensitivity": sensitivity, "hybrid": hybrid, "hybrid-tpcc": hybrid_tpcc,
        "hybrid-high": hybrid_high, "hybrid-seven": hybrid_seven, "hybrid-seven-tpcc": hybrid_seven_tpcc,
        "tables": tables}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", nargs="*", metavar="WHAT", help=", ".join(WHAT))
    parser.add_argument("--out-dir", type=Path, default=OUT)
    parser.add_argument("--cost-rate", type=float, default=COST_RATE,
                        help="Table 3's arrival rate (tasks a minute), 32 by default")
    parser.add_argument("--results", type=Path, default=TASK8,
                        help="a directory holding the result sets, task 8's and TPC-C's")
    args = parser.parse_args()
    unknown = [w for w in args.what if w not in WHAT]
    if unknown:
        parser.error(f"unknown: {unknown}; choose from {list(WHAT)}")
    OUT = args.out_dir.resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    COST_RATE = args.cost_rate
    TASK8 = TPCC = args.results.resolve()
    plt.rcParams.update({"font.size": 8, "axes.labelsize": 8.3, "axes.linewidth": .55,
                         "xtick.labelsize": 7.3, "ytick.labelsize": 7.3, "legend.fontsize": 8,
                         "legend.frameon": False, "legend.handletextpad": .4, "lines.linewidth": 1.4,
                         "lines.markersize": 3.6, "pdf.fonttype": 42})
    for what in args.what or list(WHAT):
        WHAT[what]()
