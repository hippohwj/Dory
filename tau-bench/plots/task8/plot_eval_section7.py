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
                   the skewness h at 64 tasks/min (eval-e1-skew-64-*, and at
                   h = 0.9 the rate sweep's run)
    scaling-tpcc   E3, Figure 6's TPC-C version: (a)(b) orders a minute and
                   mean latency against the arrival rate (1 warehouse); one run
                   a point since 2026-12-20, and where a point has several
                   repetitions their mean with a bar from the least to the most;
                   a run made again alone (eval-e3-<set>-<what>-alone-r<REP>)
                   replaces the set's run of the same name; (c)(d) the same
                   against the skewness at 1 warehouse and 32 tasks/min
                   (eval-e3-w1-s<S>-<set>-r<REP>, S = 0.5, 1, 1.5, 2), and
                   scaling-tpcc-warehouses against the number of warehouses
                   at 32 tasks/min (eval-e3-w<N>-s1.5-<set>-r<REP>; without
                   an e3-w1 run, the rate sweep's run at 32 tasks/min is the
                   point at 1); the skewness 0 sets (--tpcc-skewness 0) have
                   no skewness sweep, and (c)(d) are their warehouses
    sensitivity    E5 and E6, Figure 7: (a) mean latency against d, (b) the
                   paper's measured call latencies (not rerun), (c) mean latency
                   against the calls a task makes without retries, N
    hybrid         E8, Figure 9's four panels
    hybrid-tpcc    E10, the same four panels for TPC-C (one run a point)
    tables         Table 3 (task 8 and TPC-C) as LaTeX and CSV, at 32
                   tasks/min (--cost-rate R for another); every figure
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
# Figure 9 calls Dory on PostgreSQL "Dory (PG)", beside Dory (2PL); its CSVs too.
HYBRID_NAMES = {"Dory": "Dory (PG)"}
HYBRID_LINES = [(HYBRID_NAMES.get(line[0], line[0]), *line[1:])
                for line in LINES if line[0] != "Plain"]  # Figure 9 has no Plain line
# Figure 9 (task 8) also has Dory on SQL Server with the seat rows read under update locks: dory-c2 in the 2pl
# database, its runs in eval-e8-2pl-dory (no TPC-C run of it).
E8_EXTRA = [("Dory (2PL)", paper.COLOR["dory"], "X", "2pl-dory", "dory-c2", None)]
RATES = [2, 4, 8, 16, 32, 64]  # requests a minute, E3
RATES_E1 = RATES + [128]  # E1 adds 128 a minute (160 requests, 75 s: the fixtures' limit)
# Above 128 a minute (results/eval-e1-high-<set>: 1024 request fixtures, up to 256 in flight) the figure draws
# 256 only. The sets also hold 512, and eval-e1-high-pg 128, a check against e1-rate-128, and 1024, where Plain's
# client is overloaded too (a fifth of its requests timed out, some after their booking had committed).
RATES_E1_HIGH = [256]
SKEWS = [0, .25, .5, .75, .9, 1]
SKEW_RATE = 64  # E1 (c)(d)'s arrival rate: eval-e1-skew-64-<set>, h = 0.9 from the rate sweep (32: eval-e1-skew-<set>)
DELAYS = [.25, .5, 1, 2, 4, 5, 8]  # E5's d
CALLS = [4, 6, 8, 10]  # E6's N = K + 3
REPS = (1, 2, 3)
WAREHOUSES = [1, 2, 4, 8, 16]  # E3's warehouse panels (scaling-tpcc-warehouses)
TPCC_SKEWS = [.5, 1, 1.5, 2]  # E3 (c)(d) at skewness 1.5's sets: 1 warehouse, 32 tasks/min (eval-e3-w1-s<S>-*)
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


# The TPC-C sets' skewness (eval_run.sh's SKEWNESS): 1.5 since 2026-12-20, whose sets are named
# eval-<experiment>-s1.5-<set>-r<REP>; --tpcc-skewness 0 draws the earlier sets, named without it.
TPCC_SKEWNESS = 1.5


def tpcc_named(experiment: str, skewness: float | None = None) -> str:
    skewness = TPCC_SKEWNESS if skewness is None else skewness
    return experiment if skewness == 0 else f"{experiment}-s{skewness:g}"


def tpcc_lines(experiment: str, set_name: str, lines: str, skewness: float | None = None) -> dict[int, list[dict]]:
    """
    Each repetition's lines of agent-tpcc/results/eval-<experiment>-<set>-r<REP>/<lines>, the last of a run.
    A run made again alone, in eval-<experiment>-<set>-<what>-alone-r<REP>, takes the place of the run of the
    same name in the set (each line's "_dir" says where it was read, for its records).
    """

    out = {}
    experiment = tpcc_named(experiment, skewness)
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


def e1_points() -> list[dict]:
    rows = []
    for name, _, _, set_name, method, _ in LINES:
        for r in task8_runs("e1-rate", set_name, method):
            rows.append(e1_row("rate", name, per_minute(r["hybrid_ol"]["rate"]), "e1-rate", set_name, method, r))
        if (TASK8 / f"eval-e1-high-{set_name}" / "runs.jsonl").exists():
            for r in task8_runs("e1-high", set_name, method):
                if round(per_minute(r["hybrid_ol"]["rate"])) in RATES_E1_HIGH:
                    rows.append(e1_row("rate", name, per_minute(r["hybrid_ol"]["rate"]), "e1-high", set_name, method, r))
        for experiment in (f"e1-skew-{SKEW_RATE}", "e1-rate"):  # the rate sweep's run at that rate is h = 0.9
            for r in task8_runs(experiment, set_name, method):
                if per_minute(r["hybrid_ol"]["rate"]) == SKEW_RATE:
                    rows.append(e1_row("skew", name, paper.h_of({"policy": r["policy"]}), experiment, set_name,
                                       method, r))
    return rows


def scaling() -> None:
    rows = e1_points()
    write_csv("e1-scaling", rows)
    fig, (tr, lr, th, lh) = plt.subplots(1, 4, figsize=(7, 1.78))
    fig.subplots_adjust(left=.067, right=.991, bottom=.235, top=.83, wspace=.51)
    for name, color, mark, *_ in LINES:
        for panel, tput, lat, points in (("rate", tr, lr, RATES_E1), ("skew", th, lh, SKEWS)):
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
    rates = RATES_E1 if any(r["panel"] == "rate" and r["x"] == 128 for r in rows) else RATES
    rates = rates + [x for x in RATES_E1_HIGH if any(r["panel"] == "rate" and round(r["x"]) == x for r in rows)]
    for ax in (tr, lr):
        ax.set_xscale("log")
        ev.labels(ax, "x", rates)
        if len(rates) > len(RATES_E1):  # every rate stays labelled, upright where the axis goes past 128
            for label in ax.get_xticklabels():
                label.set_rotation(90)
            fig.subplots_adjust(bottom=.29)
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
    for ax, x, y, ha in ((th, .04, .05, "left"), (lh, .98, .145, "right")):  # (c)(d)'s arrival rate, where no line is
        ax.text(x, y, f"{SKEW_RATE} tasks/min", transform=ax.transAxes, ha=ha, va="bottom", fontsize=7,
                color="#555555")
    save(fig, "scaling")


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
    return {"panel": panel, "line": name, "x": x, "repetitions": len(reps),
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


def e3_points() -> list[dict]:
    """
    (a)(b): the rate sweep at 1 warehouse; (c)(d): 1 warehouse and 32 tasks/min against the skewness (the sets'
    skewness from its e3-w1 run, else the sweep's); the warehouse panels: 32 tasks/min against the warehouses
    (1 from the sweep when it has no run of its own).
    """

    rows = []
    for name, _, _, set_name, _, method in LINES:
        by_rate: dict[float, list[dict]] = defaultdict(list)
        for rep, lines in tpcc_lines("e3", set_name, "agents.jsonl").items():
            for r in lines:
                if r["method"] == method:
                    by_rate[per_minute(r["rate"])].append({**r, "rep": rep})
        for x, reps in sorted(by_rate.items()):
            rows.append(e3_row("rate", name, x, method, reps))
        for w in WAREHOUSES:
            reps = [{**r, "rep": rep} for rep, lines in tpcc_lines(f"e3-w{w}", set_name, "agents.jsonl").items()
                    for r in lines if r["method"] == method and per_minute(r["rate"]) == 32.0]
            assert all(r["warehouses"] == w for r in reps), (name, w)
            if not reps and w == 1:  # no run of its own: the rate sweep's at 32 tasks/min
                reps = by_rate.get(32.0, [])
            if reps:
                rows.append(e3_row("warehouses", name, w, method, reps))
        if TPCC_SKEWNESS == 0:  # the earlier sets have no skewness sweep
            continue
        for k in TPCC_SKEWS:
            reps = [{**r, "rep": rep} for rep, lines in tpcc_lines("e3-w1", set_name, "agents.jsonl", k).items()
                    for r in lines if r["method"] == method and per_minute(r["rate"]) == 32.0]
            assert all(r["warehouses"] == 1 and r["skewness"] == k for r in reps), (name, k)
            if not reps and k == TPCC_SKEWNESS:
                reps = by_rate.get(32.0, [])
            if reps:
                rows.append(e3_row("skew", name, k, method, reps))
    return rows


def tpcc_panels(rows: list[dict], panels: tuple, ncol_key: bool) -> None:
    for name, color, mark, *_ in LINES:
        for panel, tput, lat, points, _ in panels:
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
    for _, tput, lat, points, log_x in panels:
        for ax in (tput, lat):
            if log_x:
                ax.set_xscale("log")
                ev.labels(ax, "x", points)
            else:
                ax.set_xticks(points, [f"{p:g}" for p in points])
        for ax, what in ((tput, "orders_{}"), (lat, "latency_{}_s")):  # from the least run's to the most's
            log_axis(ax, "y", auto_log_ticks([r[what.format(end)] for r in rows for end in ("min", "max")
                                              if r[what.format(end)]] or [1]))


def corner_note(axes: tuple, text: str) -> None:
    for ax, y, va in ((axes[0], .05, "bottom"), (axes[1], .95, "top")):
        ax.text(.96, y, text, transform=ax.transAxes, ha="right", va=va, fontsize=8, color="#555555")


def scaling_tpcc() -> None:
    """
    Figure 6's TPC-C version: (a)(b) against the arrival rate, (c)(d) against the skewness where the sets have
    a skewness sweep (else against the warehouses, as the skewness 0 sets were drawn); the warehouse panels
    are a figure of their own (scaling-tpcc-warehouses) when the skewness panels take (c)(d).
    """

    rows = e3_points()
    write_csv("e3-scaling-tpcc", rows)
    by_k = [r for r in rows if r["panel"] == "skew" and r["x"] != TPCC_SKEWNESS]
    by_w = [r for r in rows if r["panel"] == "warehouses" and r["x"] != 1]
    second = ("skew", TPCC_SKEWS, False, "Skewness", "32 tasks/min") if by_k else \
        ("warehouses", WAREHOUSES, True, "Warehouses", "32 tasks/min") if by_w else None
    if second:  # Figure 6's four panels
        fig, (tr, lr, t2, l2) = plt.subplots(1, 4, figsize=(7, 1.78))
        fig.subplots_adjust(left=.067, right=.991, bottom=.235, top=.83, wspace=.51)
        panels = (("rate", tr, lr, RATES, True), (second[0], t2, l2, second[1], second[2]))
    else:
        fig, (tr, lr) = plt.subplots(1, 2, figsize=(4.0, 2.05))
        fig.subplots_adjust(left=.12, right=.95, bottom=.2, top=.75, wspace=.42)
        panels = (("rate", tr, lr, RATES, True),)
    tpcc_panels(rows, panels, bool(second))
    if second:
        ev.key(fig, tr, 1.1)
    else:
        handles, names = tr.get_legend_handles_labels()
        fig.legend(handles, names, loc="upper center", ncol=3, columnspacing=1.0, bbox_to_anchor=(.52, 1.03))
    ev.setup(tr, "(a) Arrival rate (tasks/min)", "Orders/min")
    ev.setup(lr, "(b) Arrival rate (tasks/min)", "Mean latency (s)")
    if second:
        ev.setup(t2, f"(c) {second[3]}", "Orders/min")
        ev.setup(l2, f"(d) {second[3]}", "Mean latency (s)")
        corner_note((t2, l2), second[4])
    save(fig, "scaling-tpcc")
    if by_k and by_w:  # the warehouses beside the skewness: a figure of two panels
        fig, (tw, lw) = plt.subplots(1, 2, figsize=(4.0, 2.05))
        fig.subplots_adjust(left=.12, right=.95, bottom=.2, top=.75, wspace=.42)
        tpcc_panels(rows, (("warehouses", tw, lw, WAREHOUSES, True),), False)
        handles, names = tw.get_legend_handles_labels()
        fig.legend(handles, names, loc="upper center", ncol=3, columnspacing=1.0, bbox_to_anchor=(.52, 1.03))
        ev.setup(tw, "(a) Warehouses", "Orders/min")
        ev.setup(lw, "(b) Warehouses", "Mean latency (s)")
        corner_note((tw, lw), f"32 tasks/min\nskewness {TPCC_SKEWNESS:g}")
        save(fig, "scaling-tpcc-warehouses")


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
    for name, _, _, set_name, method, _ in [*LINES, *E8_EXTRA]:
        for r in task8_runs("e8", set_name, method):
            h = r["hybrid_ol"]
            agents = per_minute(h["rate"])
            oltp = round(h["streams"] / h["think"]) if h.get("think") else 0
            point = next((p for p, v in E8_POINTS.items() if v == (agents, oltp)), None)
            m, o = r["measured"]["requests"], r["measured"]["oltp"]
            calls = llm_calls_per_booked(TASK8 / f"eval-e8-{set_name}", method, r["run_id"])
            rows.append({"line": HYBRID_NAMES.get(name, name), "point": point, "tasks_per_min": agents, "oltp_per_s": oltp,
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
            rows.append({"line": HYBRID_NAMES.get(name, name), "point": point, "tasks_per_min": agents, "oltp_per_s": oltp,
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


def hybrid_panels(rows: list[dict], points: dict, name: str, oltp_ticks: list[int], task_label: str,
                  lines: list[tuple] = HYBRID_LINES) -> None:
    """Figure 9's four panels (plot_task8_evaluation.hybrid, with the points and axes given)."""

    a_line, t_line = ("A1", "A2", "A3"), ("T1", "A2", "T3")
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
    top = max((float(r["tasks_completed_per_min"]) for r in rows if r["point"] in points), default=0)
    d.set_ylim(top=max(d.get_ylim()[1], top * 1.12))  # room for the highest marker (the T-line goes to 6/min)
    d.legend(handles=[Line2D([], [], color="#222222", ls=ls, label=lab) for _, ls, lab in sweeps],
             loc="best", fontsize=7, handlelength=1.7, handletextpad=.4, frameon=True, facecolor="white",
             edgecolor="none", framealpha=1, borderpad=.1, borderaxespad=.35, labelspacing=.3)
    save(fig, name)


def hybrid() -> None:
    rows = e8_points()
    write_csv("e8-hybrid", rows)
    # Dory (2PL) where its runs exist.
    lines = HYBRID_LINES + [x for x in E8_EXTRA if any(r["line"] == x[0] for r in rows)]
    hybrid_panels(rows, E8_POINTS, "hybrid-panels", [0, 200, 400, 600, 700, 900], "Bookings/min", lines)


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
            f"over the requests of each method's {runs} at one warehouse, skewness {TPCC_SKEWNESS:g}; a request "
            "that timed out counts as its 100~s deadline. Inference is the LLM replay's latency, drawn per call from "
            "100 real GPT-4o calls of its kind; other time includes database work, waits, back-off, and runtime "
            "overhead.}", "tab:evalnew:tpcc-cost"))


WHAT = {"scaling": scaling, "scaling-tpcc": scaling_tpcc, "sensitivity": sensitivity, "hybrid": hybrid,
        "hybrid-tpcc": hybrid_tpcc, "tables": tables}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", nargs="*", metavar="WHAT", help=", ".join(WHAT))
    parser.add_argument("--out-dir", type=Path, default=OUT)
    parser.add_argument("--cost-rate", type=float, default=COST_RATE,
                        help="Table 3's arrival rate (tasks a minute), 32 by default")
    parser.add_argument("--tpcc-skewness", type=float, default=TPCC_SKEWNESS,
                        help="the TPC-C sets' skewness: 1.5 (eval-*-s1.5-*) or 0, the earlier sets")
    parser.add_argument("--results", type=Path, default=None,
                        help="a directory holding both trees' result sets (task 8's and TPC-C's), for checks")
    args = parser.parse_args()
    unknown = [w for w in args.what if w not in WHAT]
    if unknown:
        parser.error(f"unknown: {unknown}; choose from {list(WHAT)}")
    OUT = args.out_dir.resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    COST_RATE = args.cost_rate
    TPCC_SKEWNESS = args.tpcc_skewness
    if args.results:
        TASK8 = TPCC = args.results.resolve()
    plt.rcParams.update({"font.size": 8, "axes.labelsize": 8.3, "axes.linewidth": .55,
                         "xtick.labelsize": 7.3, "ytick.labelsize": 7.3, "legend.fontsize": 8,
                         "legend.frameon": False, "legend.handletextpad": .4, "lines.linewidth": 1.4,
                         "lines.markersize": 3.6, "pdf.fonttype": 42})
    for what in args.what or list(WHAT):
        WHAT[what]()
