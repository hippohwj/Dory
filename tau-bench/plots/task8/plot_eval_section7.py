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

Run from the AoDAgents root:

    python tau-bench/plots/task8/plot_eval_section7.py [--out-dir DIR] [WHAT ...]

WHAT (all by default):

    scaling        E1, Figure 6: (a)(b) completed bookings a minute and mean
                   latency against the arrival rate (h = 0.9), (c)(d) against
                   the skewness h at the rate of eval-e1-skew-*
    scaling-tpcc   E3, Figure 6's TPC-C version: (a)(b) orders a minute and
                   mean latency against the arrival rate (1 warehouse), the mean
                   of three repetitions with a bar from the least to the most
    sensitivity    E5 and E6, Figure 7: (a) mean latency against d, (b) the
                   paper's measured call latencies (not rerun), (c) mean latency
                   against the calls a task makes without retries, N
    hybrid         E8, Figure 9's four panels
    hybrid-tpcc    E10, the same four panels for TPC-C (three repetitions)
    tables         Table 3 (task 8 and TPC-C) as LaTeX and CSV, at the rate of
                   the skew runs (--cost-rate R for another); every figure
                   writes its numbers as CSV too

Writes <out-dir>/<name>.pdf, .png and .csv (default
tau-bench/plots/task8/figures/eval-section7/). Runs no benchmark and calls no
model.
"""

from __future__ import annotations

import argparse
import csv
import json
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
sys.path.insert(0, str(HERE))
import plot_task8_evaluation as ev  # noqa: E402
import plot_task8_paper as paper  # noqa: E402

ROOT = HERE.parents[2]
TASK8 = ROOT / "tau-bench" / "results"
TPCC = ROOT / "agent-tpcc" / "results"
OUT = HERE / "figures" / "eval-section7"

# The lines, as the paper names them: (name, color, marker, set, method in the task 8 runs, method in TPC-C's).
LINES = [
    ("Plain", paper.COLOR["plain"], "^", "pg", "plain", "nocc"),
    ("Long-SSI", "#9853aa", "o", "pg", "long-ssi", "postgres"),
    ("Long-2PL", "#878c68", "v", "2pl", "long-ssi", "long-2pl"),
    ("Long-OCC", "#c54440", "P", "occ", "long-ssi", "long-occ"),
    ("Long-OCC + Cache", "#cc9217", "D", "occ", "long-cache", "long-occ-cache"),
    ("Dory", paper.COLOR["dory-facts"], "s", "pg", "dory-c2", "dory-c2"),
]
HYBRID_LINES = [line for line in LINES if line[0] != "Plain"]  # Figure 9 has no Plain line
RATES = [2, 4, 8, 16, 32, 64]  # requests a minute, E1 and E3
SKEWS = [0, .25, .5, .75, .9, 1]
DELAYS = [.25, .5, 1, 2, 4, 5, 8]  # E5's d
CALLS = [4, 6, 8, 10]  # E6's N = K + 3
REPS = (1, 2, 3)


# ============================================================
# Reading the result sets
# ============================================================

def jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def task8_runs(experiment: str, set_name: str, method: str) -> list[dict]:
    """The valid runs of a method in results/eval-<experiment>-<set>, the last one of a configuration kept."""

    last: dict[str, dict] = {}
    for r in jsonl(TASK8 / f"eval-{experiment}-{set_name}" / "runs.jsonl"):
        if r["method"] == method and r["valid"]:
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


def tpcc_lines(experiment: str, set_name: str, lines: str) -> dict[int, list[dict]]:
    """Each repetition's lines of agent-tpcc/results/eval-<experiment>-<set>-r<REP>/<lines>, the last of a run."""

    out = {}
    for rep in REPS:
        last: dict[str, dict] = {}
        for r in jsonl(TPCC / f"eval-{experiment}-{set_name}-r{rep}" / lines):
            last[r["run"]] = r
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


def auto_log_ticks(values: list[float]) -> list[float]:
    candidates = [1, 2, 3, 5, 10, 20, 30, 50, 100, 200, 300, 500, 1000]
    lo, hi = min(values), max(values)
    ticks = [c for c in candidates if lo / 1.5 <= c <= hi * 1.5]
    return ticks or [lo, hi]


# ============================================================
# E1: Figure 6 (task 8)
# ============================================================

def e1_points() -> tuple[list[dict], float | None]:
    rows = []
    skew_rate = None
    for name, _, _, set_name, method, _ in LINES:
        for r in task8_runs("e1-rate", set_name, method):
            m = r["measured"]["requests"]
            rows.append({"panel": "rate", "line": name, "x": per_minute(r["hybrid_ol"]["rate"]),
                         "booked_per_min": m["booked_per_minute"], "completed_per_min": m["completed_per_minute"],
                         "latency_mean_s": m["latency_s"]["mean"], "latency_p95_s": m["latency_s"]["p95"],
                         "timed_out_share": m["timed_out_share"], "arrived": m["arrived"],
                         "outcomes": json.dumps(r["outcomes"]), "run_id": r["run_id"]})
        for r in task8_runs("e1-skew", set_name, method):
            m = r["measured"]["requests"]
            skew_rate = per_minute(r["hybrid_ol"]["rate"])
            rows.append({"panel": "skew", "line": name, "x": paper.h_of({"policy": r["policy"]}),
                         "booked_per_min": m["booked_per_minute"], "completed_per_min": m["completed_per_minute"],
                         "latency_mean_s": m["latency_s"]["mean"], "latency_p95_s": m["latency_s"]["p95"],
                         "timed_out_share": m["timed_out_share"], "arrived": m["arrived"],
                         "outcomes": json.dumps(r["outcomes"]), "run_id": r["run_id"]})
    return rows, skew_rate


def scaling() -> None:
    rows, skew_rate = e1_points()
    write_csv("e1-scaling", rows)
    fig, (tr, lr, th, lh) = plt.subplots(1, 4, figsize=(7, 1.78))
    fig.subplots_adjust(left=.067, right=.991, bottom=.235, top=.83, wspace=.51)
    for name, color, mark, *_ in LINES:
        for panel, tput, lat, points in (("rate", tr, lr, RATES), ("skew", th, lh, SKEWS)):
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
    for ax in (tr, lr):
        ax.set_xscale("log")
        ev.labels(ax, "x", RATES)
    for ax in (th, lh):
        ax.set_xticks(SKEWS, ["0", ".25", ".5", ".75", ".9", "1"])
    for ax in (tr, th):
        values = [r["booked_per_min"] for r in rows if r["booked_per_min"]] or [1]
        log_axis(ax, "y", auto_log_ticks(values))
    for ax in (lr, lh):
        values = [r["latency_mean_s"] for r in rows if r["latency_mean_s"]] or [1]
        log_axis(ax, "y", auto_log_ticks(values))
    ev.setup(tr, "(a) Arrival rate (tasks/min)", "Bookings/min")
    ev.setup(lr, "(b) Arrival rate (tasks/min)", "Mean latency (s)")
    ev.setup(th, "(c) Skewness $h$", "Bookings/min")
    ev.setup(lh, "(d) Skewness $h$", "Mean latency (s)")
    if skew_rate:  # the skew runs' arrival rate, in each panel's empty corner
        for ax, y, va in ((th, .05, "bottom"), (lh, .95, "top")):
            ax.text(.04, y, f"{skew_rate:g} tasks/min", transform=ax.transAxes, ha="left", va=va, fontsize=8,
                    color="#555555")
    save(fig, "scaling")


# ============================================================
# E3: Figure 6's TPC-C version
# ============================================================

def e3_points() -> list[dict]:
    rows = []
    for name, _, _, set_name, _, method in LINES:
        by_rate: dict[float, list[dict]] = defaultdict(list)
        for rep, lines in tpcc_lines("e3", set_name, "agents.jsonl").items():
            for r in lines:
                if r["method"] == method:
                    by_rate[per_minute(r["rate"])].append({**r, "rep": rep})
        for x, reps in sorted(by_rate.items()):
            orders = [r["succeeded_per_min"] for r in reps]
            latency = [r["latency_capped_s"]["avg"] for r in reps]
            o, olo, ohi = spread(orders)
            lat, llo, lhi = spread(latency)
            rows.append({"line": name, "x": x, "repetitions": len(reps),
                         "orders_per_min": round(o, 3), "orders_min": olo, "orders_max": ohi,
                         "latency_mean_s": round(lat, 3), "latency_min_s": llo, "latency_max_s": lhi,
                         "latency_p95_s": round(statistics.mean(r["latency_capped_s"]["p95"] for r in reps), 3),
                         "model_calls_per_request": round(statistics.mean(r["model_calls_per_request"]
                                                                          for r in reps), 3),
                         "succeeded": sum(r["succeeded"] for r in reps), "failed": sum(r["failed"] for r in reps),
                         "timed_out": sum(r["timed_out"] for r in reps),
                         "submitted": sum(r["submitted"] for r in reps)})
    return rows


def scaling_tpcc() -> None:
    rows = e3_points()
    write_csv("e3-scaling-tpcc", rows)
    fig, (tr, lr) = plt.subplots(1, 2, figsize=(4.0, 2.05))
    fig.subplots_adjust(left=.12, right=.95, bottom=.2, top=.75, wspace=.42)
    for name, color, mark, *_ in LINES:
        sample = [r for r in rows if r["line"] == name]
        if not sample:
            continue
        xs = [r["x"] for r in sample]
        line(tr, xs, [r["orders_per_min"] for r in sample], name, color, mark,
             [r["orders_min"] for r in sample], [r["orders_max"] for r in sample])
        line(lr, xs, [r["latency_mean_s"] for r in sample], name, color, mark,
             [r["latency_min_s"] for r in sample], [r["latency_max_s"] for r in sample])
    handles, names = tr.get_legend_handles_labels()
    fig.legend(handles, names, loc="upper center", ncol=3, columnspacing=1.0, bbox_to_anchor=(.52, 1.03))
    for ax in (tr, lr):
        ax.set_xscale("log")
        ev.labels(ax, "x", RATES)
    log_axis(tr, "y", auto_log_ticks([r["orders_min"] for r in rows if r["orders_min"]] or [1]))
    log_axis(lr, "y", auto_log_ticks([r["latency_min_s"] for r in rows if r["latency_min_s"]] or [1]))
    ev.setup(tr, "(a) Arrival rate (tasks/min)", "Orders/min")
    ev.setup(lr, "(b) Arrival rate (tasks/min)", "Mean latency (s)")
    save(fig, "scaling-tpcc")


# ============================================================
# E5, E6: Figure 7 (a)(c); (b) is the paper's
# ============================================================

def sensitivity_points() -> list[dict]:
    rows = []
    for name, _, _, set_name, method, _ in LINES:
        for r in task8_sweep("e5", set_name, method):
            rows.append({"panel": "delay", "line": name, "x": float(r["reasoning_seconds"]),
                         "latency_mean_s": paper.latency(r), "latency_p95_s": float(r["latency_p95_s"]),
                         "calls_per_request": float(r["reasoning_per_request"]), "booked": int(r["booked"]),
                         "requests": int(r["requests"]), "batch_s": float(r["batch_s"])})
        for r in task8_sweep("e6", set_name, method):
            rows.append({"panel": "calls", "line": name, "x": int(r["calls_per_task"]),
                         "latency_mean_s": paper.latency(r), "latency_p95_s": float(r["latency_p95_s"]),
                         "calls_per_request": float(r["reasoning_per_request"]), "booked": int(r["booked"]),
                         "requests": int(r["requests"]), "batch_s": float(r["batch_s"])})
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
    ev.labels(d, "x", [.25, .5, 1, 2, 4, 8])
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

E8_POINTS = {"A1": (4, 500), "A2": (4, 700), "A3": (4, 900), "T1": (2, 700), "T3": (6, 700)}
E10_POINTS = {"A1": (4, 100), "A2": (4, 200), "A3": (4, 300), "T1": (2, 200), "T3": (6, 200)}


def e8_points() -> list[dict]:
    rows = []
    for name, _, _, set_name, method, _ in LINES:
        for r in task8_runs("e8", set_name, method):
            h = r["hybrid_ol"]
            agents = per_minute(h["rate"])
            oltp = round(h["streams"] / h["think"]) if h.get("think") else 0
            point = next((p for p, v in E8_POINTS.items() if v == (agents, oltp)), None)
            m, o = r["measured"]["requests"], r["measured"]["oltp"]
            calls = llm_calls_per_booked(TASK8 / f"eval-e8-{set_name}", method, r["run_id"])
            rows.append({"line": name, "point": point, "tasks_per_min": agents, "oltp_per_s": oltp,
                         "tasks_completed_per_min": m["completed_per_minute"],
                         "tasks_booked_per_min": m["booked_per_minute"],
                         "task_latency_mean_s": m["latency_s"]["mean"], "task_latency_p95_s": m["latency_s"]["p95"],
                         "timed_out_share": m["timed_out_share"],
                         "oltp_done_per_s": o["done_per_second"], "oltp_failed": o["failed"],
                         "oltp_latency_mean_ms": o["done_latency_ms"]["mean"],
                         "oltp_latency_p95_ms": o["done_latency_ms"]["p95"],
                         "llm_calls_per_succeeded_task": calls, "run_id": r["run_id"]})
    return rows


def llm_calls_per_booked(directory: Path, method: str, run_id: str) -> float | None:
    """A run's model calls (every request's, timed-out ones included) over its booked requests."""

    requests = [r for r in jsonl(directory / "requests.jsonl") if r["method"] == method and r["run_id"] == run_id]
    booked = sum(r["outcome"] == "booked" for r in requests)
    return round(sum(sum(r["reasoning"].values()) for r in requests) / booked, 2) if booked else None


def e10_points() -> list[dict]:
    rows = []
    for name, _, _, set_name, _, method in LINES:
        by_point: dict[str, list[dict]] = defaultdict(list)
        for rep, lines in tpcc_lines("e10", set_name, "cross.jsonl").items():
            for r in lines:
                if r["method"] != method:
                    continue
                key = (per_minute(r["agent_rate"]), round(r["oltp_rate"]))
                point = next((p for p, v in E10_POINTS.items() if v == key), None)
                by_point[point].append(r)
        for point, reps in by_point.items():
            agents, oltp = E10_POINTS.get(point, (None, None))
            mean = lambda f: round(statistics.mean(f(r) for r in reps), 3)  # noqa: E731
            rows.append({"line": name, "point": point, "tasks_per_min": agents, "oltp_per_s": oltp,
                         "repetitions": len(reps),
                         "tasks_completed_per_min": mean(lambda r: r["agent"]["succeeded_per_min"]),
                         "task_latency_mean_s": mean(lambda r: r["agent"]["latency_capped_s"]["avg"]),
                         "task_latency_p95_s": mean(lambda r: r["agent"]["latency_capped_s"]["p95"]),
                         "oltp_done_per_s": mean(lambda r: r["oltp"]["done_per_second"]),
                         "oltp_committed_share": mean(lambda r: r["oltp"]["committed_share"]),
                         "oltp_latency_mean_ms": mean(lambda r: r["oltp"]["response_ms"]["avg_ms"]),
                         "oltp_latency_p95_ms": mean(lambda r: r["oltp"]["response_ms"]["95th_ms"]),
                         "llm_calls_per_succeeded_task": mean(lambda r: r["agent"]["model_calls_per_success"] or 0)})
    return rows


def hybrid_panels(rows: list[dict], points: dict, name: str, oltp_ticks: list[int], task_label: str) -> None:
    """Figure 9's four panels (plot_task8_evaluation.hybrid, with the points and axes given)."""

    a_line, t_line = ("A1", "A2", "A3"), ("T1", "A2", "T3")
    sweeps = [(a_line, "-", "A-line"), (t_line, "--", "T-line")]
    data = {(r["line"], r["point"]): r for r in rows}
    fig, (a, b, c, d) = plt.subplots(1, 4, figsize=(7, 1.78))
    fig.subplots_adjust(left=.047, right=.973, bottom=.235, top=.83, wspace=.59)
    count = len(HYBRID_LINES)
    for i, (label, color, marker, *_) in enumerate(HYBRID_LINES):
        records = {p: data.get((label, p)) for p in points}
        if not all(records.values()):
            print(f"{name}: {label} lacks {[p for p, r in records.items() if not r]}")
            continue
        kw = dict(marker=marker, color=color, markeredgecolor="#222222", markeredgewidth=.42)
        for ax, sweep, metric in [(a, a_line, "tasks_completed_per_min"), (c, t_line, "oltp_done_per_s")]:
            x = [j + (i - (count - 1) / 2) * .16 for j in range(3)]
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
    c.set_xticks(range(3), [points[p][0] for p in t_line])
    for ax in (a, c):
        ax.set_xlim(-.51, 2.51)
    ev.setup(a, "OLTP arrival rate (txn/s)", task_label)
    b.set_yscale("log")
    b.set_yticks([1, 10, 100, 1000, 10000], ["1", "10", "100", "1k", "10k"])
    b.yaxis.set_minor_locator(NullLocator())
    b.set_xlim(1.5, 6.5)
    ev.labels(b, "x", [2, 4, 6])
    ev.setup(b, "Agent rate (tasks/min)", "OLTP latency (ms)")
    ev.labels(c, "y", oltp_ticks)
    ev.setup(c, "Agent rate (tasks/min)", "OLTP (txn/s)")
    ev.setup(d, "OLTP throughput (txn/s)", task_label)
    d.legend(handles=[Line2D([], [], color="#222222", ls=ls, label=lab) for _, ls, lab in sweeps],
             loc="upper left", fontsize=7, handlelength=1.7, handletextpad=.4, frameon=True, facecolor="white",
             edgecolor="none", framealpha=1, borderpad=.1, borderaxespad=.35, labelspacing=.3)
    save(fig, name)


def hybrid() -> None:
    rows = e8_points()
    write_csv("e8-hybrid", rows)
    hybrid_panels(rows, E8_POINTS, "hybrid-panels", [0, 200, 400, 600, 700, 900], "Bookings/min")


def hybrid_tpcc() -> None:
    rows = e10_points()
    write_csv("e10-hybrid-tpcc", rows)
    hybrid_panels(rows, E10_POINTS, "hybrid-panels-tpcc", [0, 100, 200, 300], "Orders/min")


# ============================================================
# Table 3 (task 8 and TPC-C)
# ============================================================

def booking_cost(rate: float | None) -> list[dict]:
    """Table 3: per line, the requests of the E1 run at the given rate (h = 0.9): calls a task (retries included),
    the LLM replay's time a task (the sum of its calls' drawn latencies), the other time and the total."""

    out = []
    for name, _, _, set_name, method, _ in LINES:
        runs = [r for r in task8_runs("e1-rate", set_name, method) if rate and per_minute(r["hybrid_ol"]["rate"]) == rate]
        if not runs:
            continue
        run_id = runs[-1]["run_id"]
        directory = TASK8 / f"eval-e1-rate-{set_name}"
        requests = [r for r in jsonl(directory / "requests.jsonl") if r["method"] == method and r["run_id"] == run_id]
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
        reps = [(rep, r) for rep, lines in tpcc_lines("e3", set_name, "agents.jsonl").items() for r in lines
                if r["method"] == method and rate and per_minute(r["rate"]) == rate]
        if not reps:
            continue
        calls = statistics.mean(r["model_calls_per_request"] for _, r in reps)
        total = statistics.mean(r["latency_capped_s"]["avg"] for _, r in reps)
        # Inference: the model's time a request (the LLM replay's sampled waits), from the run's records;
        # each repetition's mean, then the mean of those, as total is.
        inference = []
        for rep, r in reps:
            records = list(jsonl(TPCC / f"eval-e3-{set_name}-r{rep}" / f"agents-{method}-a{r['rate']:g}.records.jsonl"))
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


COST_RATE: float | None = None  # --cost-rate; by default the rate of eval-e1-skew-*


def tables() -> None:
    _, rate = e1_points()
    rate = COST_RATE or rate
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
        (OUT / "table3-tpcc-cost.tex").write_text(latex_cost(
            rows, "\\textbf{New-order cost and latency at " + f"{rate:g}" + " requests/min (TPC-C).} \\normalfont{Means "
            "over the requests of each method's runs at one warehouse, skew 0, averaged over 3 repetitions; a request "
            "that timed out counts as its 100~s deadline. Inference is the LLM replay's latency, drawn per call from "
            "100 real GPT-4o calls of its kind; other time includes database work, waits, back-off, and runtime "
            "overhead.}", "tab:evalnew:tpcc-cost"))


WHAT = {"scaling": scaling, "scaling-tpcc": scaling_tpcc, "sensitivity": sensitivity, "hybrid": hybrid,
        "hybrid-tpcc": hybrid_tpcc, "tables": tables}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", nargs="*", metavar="WHAT", help=", ".join(WHAT))
    parser.add_argument("--out-dir", type=Path, default=OUT)
    parser.add_argument("--cost-rate", type=float, default=None,
                        help="Table 3's arrival rate (tasks a minute); by default the skew runs' rate")
    parser.add_argument("--results", type=Path, default=None,
                        help="a directory holding both trees' result sets (task 8's and TPC-C's), for checks")
    args = parser.parse_args()
    unknown = [w for w in args.what if w not in WHAT]
    if unknown:
        parser.error(f"unknown: {unknown}; choose from {list(WHAT)}")
    OUT = args.out_dir.resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    COST_RATE = args.cost_rate
    if args.results:
        TASK8 = TPCC = args.results.resolve()
    plt.rcParams.update({"font.size": 8, "axes.labelsize": 8.3, "axes.linewidth": .55,
                         "xtick.labelsize": 7.3, "ytick.labelsize": 7.3, "legend.fontsize": 8,
                         "legend.frameon": False, "legend.handletextpad": .4, "lines.linewidth": 1.4,
                         "lines.markersize": 3.6, "pdf.fonttype": 42})
    for what in args.what or list(WHAT):
        WHAT[what]()
