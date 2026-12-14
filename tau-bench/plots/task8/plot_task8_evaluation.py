#!/usr/bin/env python3
"""Rebuild Figures 6–9 of the Dory evaluation with NumPy and Matplotlib.

Run from the AoDAgents root:

    python tau-bench/plots/task8/plot_task8_evaluation.py

By default the four PDFs go to tau-bench/plots/task8/figures/revised/.
Use --out-dir to write to another directory, or --hybrid-only for Figure 9.
The paper supplies the hybrid panel captions in LaTeX.

Reads the saved runs and CSVs and prints the TPC-C summaries for checking
the paper tables. No benchmark or LLM is invoked.
"""

import argparse
import csv
import json
import re
import statistics
from collections import defaultdict
from pathlib import Path

import matplotlib as mpl
import numpy as np

mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import NullLocator

import plot_task8_paper as paper


HERE = Path(__file__).resolve().parent
OUT = HERE / "figures" / "revised"
CONCURRENCY = "task8-d5-v5-concurrency"
SKEW = "task8-d5-v5-skew"
METHODS = {"plain": ("Plain", "^"), "long-ssi": ("Long-SSI", "o"),
           "dory-facts": ("Dory", "s")}
PROTOCOLS = (
    ("Long-SSI", "#9853aa", "o"), ("Long-2PL", "#878c68", "v"),
    ("Long-OCC", "#c54440", "P"),
)
SKEW_POINTS = [0, .25, .5, .75, .9, 1]


def read_table(source, name):
    with (source.OUT / f"task8-{name}.csv").open(newline="") as stream:
        return list(csv.DictReader(stream))


def labels(ax, axis, ticks):
    getattr(ax, f"set_{axis}ticks")(ticks, [f"{n:g}" for n in ticks])
    getattr(ax, f"{axis}axis").set_minor_locator(NullLocator())


def setup(ax, x, y):
    ax.grid(axis="y", color="#c9c9c9", linestyle=(0, (3, 3)), linewidth=.45)
    ax.set_axisbelow(True)
    ax.set_xlabel(x, labelpad=2)
    ax.set_ylabel(y, labelpad=2)
    ax.tick_params(length=2.3, pad=2)


def booking_line(ax, xs, ys, name, color, mark):
    ax.plot(xs, ys, "-", color=color, marker=mark, label=name,
            markeredgecolor="#222222", markeredgewidth=.42, markerfacecolor=color,
            markersize={"Plain": 5, "Long-OCC": 4.2}.get(name, 3.45))


def chart(source, ax, rows, x, y):
    for method, (name, mark) in METHODS.items():
        xs, ys = source.series(rows, method, x, y)
        booking_line(ax, xs, ys, name, source.COLOR[method], mark)


def three_panels():
    fig, axes = plt.subplots(1, 3, figsize=(7, 1.78))
    fig.subplots_adjust(left=.077, right=.992, bottom=.235, top=.83, wspace=.48)
    return fig, axes


def key(fig, ax, spacing=2):
    handles, names = ax.get_legend_handles_labels()
    fig.legend(handles, names, loc="upper center", ncol=len(handles),
               columnspacing=spacing, bbox_to_anchor=(.52, 1.015))


def save(fig, name):
    fig.savefig(OUT / f"{name}.pdf", metadata={"CreationDate": None})
    plt.close(fig)


def scale(source):
    """Use the same five measured methods for both booking sweeps."""
    pg = source.sweep(CONCURRENCY) + source.sweep(SKEW)
    # All three drivers call their long-transaction variant "long-ssi" in
    # sweep.csv. The SQL Server run directory identifies the actual protocol.
    runs = {"Plain": (pg, "plain"), "Long-SSI": (pg, "long-ssi"),
            "Long-2PL": (source.sweep("task8-mssql-2pl-ulock-d5"), "long-ssi"),
            "Long-OCC": (source.sweep("task8-mssql-occ-d5"), "long-ssi"),
            "Dory": (pg, "dory-facts")}
    methods = [("Plain", source.COLOR["plain"], "^"), *PROTOCOLS,
               ("Dory", source.COLOR["dory-facts"], "s")]
    worker_points = [1, 8, 16, 32, 48]
    fig, (tw, lw, th, lh) = plt.subplots(1, 4, figsize=(7, 1.78))
    fig.subplots_adjust(left=.067, right=.991, bottom=.235, top=.83, wspace=.51)

    def workers(r):
        return int(r["workers"])

    for name, color, mark in methods:
        rows, method = runs[name]
        rows = [r for r in rows if r["method"] == method and float(r["reasoning_seconds"]) == 5]
        concurrency = [r for r in rows if source.h_of(r) == .9 and workers(r) in worker_points]
        skew = [r for r in rows if workers(r) == 30]
        for points, x, sample, throughput, latency in [
                (worker_points, workers, concurrency, tw, lw),
                (SKEW_POINTS, source.h_of, skew, th, lh)]:
            sample.sort(key=x)
            assert [x(r) for r in sample] == points, (name, points)
            assert all(int(r["valid_runs"]) == 1 and int(r["booked"]) ==
                       int(r["requests"]) == 3 * workers(r) for r in sample)
            rates = [60 * int(r["booked"]) / float(r["batch_s"]) for r in sample]
            means = [source.latency(r) for r in sample]
            for ax, values in [(throughput, rates), (latency, means)]:
                booking_line(ax, points, values, name, color, mark)

    key(fig, tw)
    for ax in (tw, th):
        ax.set_yscale("log")
        ax.set_ylim(2.25, 155)
        labels(ax, "y", [3, 6, 15, 30, 60, 120])
    for ax in (lw, lh):
        ax.set_yscale("log")
        ax.set_ylim(15, 560)
        labels(ax, "y", [20, 40, 100, 200, 500])
    for ax in (tw, lw):
        labels(ax, "x", worker_points)
    for ax in (th, lh):
        ax.set_xticks(SKEW_POINTS, ["0", ".25", ".5", ".75", ".9", "1"])
    setup(tw, "(a) Workers", "Bookings/min")
    setup(lw, "(b) Workers", "Mean latency (s)")
    setup(th, "(c) Skewness $h$", "Bookings/min")
    setup(lh, "(d) Skewness $h$", "Mean latency (s)")
    save(fig, "scaling")

    # Report the original trace diagnostics for both booking sweeps.
    for experiment, worker_count in [(CONCURRENCY, 32), (SKEW, 30)]:
        for method in METHODS:
            parts = source.time_breakdown(experiment, method, f"w{worker_count}-h0.9")
            print(worker_count, "workers", method, parts)


def measured_latency(source, ax, delays):
    """Plot each model's empirical CDF directly from the per-invocation log."""
    covered = total = 0
    for model in source.MODELS:
        samples = np.sort([float(call["seconds"]) for call in source.real_calls(model)])
        count = len(samples)
        assert count == 360 and np.all(np.isfinite(samples)) and samples.min() > 0
        total += count
        covered += np.count_nonzero((samples >= min(delays)) & (samples <= max(delays)))
        # Draw the steps at every observation, with markers only at five quantiles.
        xs = np.r_[0, samples, 10]
        ys = np.r_[0, 100 * np.arange(1, count + 1) / count, 100]
        ax.step(xs, ys, where="post", label=source.MODEL_LABEL[model],
                color=source.MODEL_COLOR[model], marker=source.MODEL_MARKER[model],
                markevery=[round(p * count / 100) for p in (10, 30, 50, 70, 90)],
                markeredgecolor="#222222", markeredgewidth=.42, markersize=3.35)
        print(model, count, "calls, p5/p50/p95", np.percentile(samples, [5, 50, 95]),
              "share >= 5s", np.mean(samples >= 5))
    print("Calls within the simulated range:", covered, "/", total)
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 104)
    labels(ax, "x", [0, 2, 4, 6, 8, 10])
    labels(ax, "y", [0, 25, 50, 75, 100])
    ax.legend(loc="lower right", fontsize=7, labelspacing=.2, handlelength=1.45,
              borderaxespad=.28, borderpad=.18, frameon=True, framealpha=1,
              facecolor="white", edgecolor="none")
    setup(ax, "(b) Measured call latency (s)", "CDF of calls (%)")


def sensitivity(source):
    fig, (d, cdf, n) = three_panels()
    rows = source.sweep("task8-v5-reasoning-w30-h0.9")
    rows.extend(r for r in source.sweep(SKEW) if source.h_of(r) == .9)
    real = read_table(source, "real-latency")
    d.axvspan(min(float(r["p5_s"]) for r in real), max(float(r["p95_s"]) for r in real),
              color="#c5d5e2", zorder=-1)
    chart(source, d, rows, lambda r: float(r["reasoning_seconds"]), source.latency)
    key(fig, d)
    d.set_xscale("log")
    d.set_yscale("log")
    d.set_ylim(1, 750)
    labels(d, "x", [.25, .5, 1, 2, 4, 8])
    labels(d, "y", [1, 5, 20, 100, 500])
    setup(d, "(a) Scripted delay $d$ (s)", "Mean latency (s)")
    measured_latency(source, cdf, {float(r["reasoning_seconds"]) for r in rows})
    chart(source, n, source.sweep("task8-real-complexity-w16-h0.9-gpt-4o"),
          lambda r: int(r["calls_per_task"]), source.latency)
    labels(n, "x", [4, 6, 8, 10])
    labels(n, "y", [0, 30, 60, 90, 120])
    n.set_ylim(0, 135)
    setup(n, "(c) Calls without retries $N$", "Mean latency (s)")
    save(fig, "sensitivity")


def ablation(source):
    rows = read_table(source, "ablation")
    fig, axes = plt.subplots(1, 2, sharey=True, figsize=(3.36, 1.80))
    fig.subplots_adjust(left=.14, right=.99, bottom=.218, top=.756, wspace=.11)
    # The CSV codes identify cumulative configurations in task8_ablation.py.
    variants = [
        ("C0", "Prefix repair", "#d5dce2"),
        ("C1", "+ Selective reuse", "#a569bd"),
        ("C2", "+ Observation reduction", "#45b39d"),
        ("C3", "+ Early repair", "#5499c7"),
    ]
    for ax, agent, title in zip(axes, ["react", "workflow"],
                                ["(a) ReAct Agent", "(b) Agentic Workflow"]):
        for i, (code, _, color) in enumerate(variants):
            for r in rows:
                if r["agent"] == agent and r["line"] == code:
                    ax.bar(int(r["a"]) + (i - 1.5)*.42, float(r["latency_all_mean_s"]),
                           width=.4, color=color, edgecolor="#161616", linewidth=.45)
        ax.set_ylim(0, 200)
        labels(ax, "y", [0, 50, 100, 150, 200])
        labels(ax, "x", [2, 4, 6, 8])
        setup(ax, title, "")
    axes[0].set_ylabel("Mean latency (s)")
    handles = [Patch(facecolor=color, edgecolor="black", linewidth=.5, label=name)
               for _, name, color in variants]
    # Matplotlib fills columns first. Read across each row in bar order.
    fig.legend(handles=handles[::2] + handles[1::2], loc="upper center", ncol=2,
               columnspacing=1.45, handlelength=1.15, labelspacing=.28,
               bbox_to_anchor=(.52, 1.02))
    save(fig, "ablation")


def hybrid(source):
    """Use the same five measured arrival pairs in all four views."""
    methods = list(PROTOCOLS)
    methods += [("Long-OCC + Cache", "#cc9217", "D"),
                ("Dory", source.COLOR["dory-facts"], "s")]
    a_line = ("A1", "A2", "A3")
    t_line = ("T1", "A2", "T3")
    sweeps = [(a_line, "-", "A-line"), (t_line, "--", "T-line")]
    points = {"A1": (4, 500), "A2": (4, 700), "A3": (4, 900),
              "T1": (2, 700), "T3": (6, 700)}
    rows = read_table(source, "hybrid-ol-paper")
    data = {(r["line"], r["point"]): r for r in rows}
    assert len(data) == len(rows) == len(methods) * len(points)
    fig, (a, b, c, d) = plt.subplots(1, 4, figsize=(7, 1.78))
    fig.subplots_adjust(left=.047, right=.973, bottom=.235, top=.83, wspace=.59)
    for i, (name, color, marker) in enumerate(methods):
        records = {p: data[name, p] for p in points}
        for p, (agents, oltp) in points.items():
            r = records[p]
            assert (int(r["tasks_per_min"]), int(r["oltp_per_s"])) == (agents, oltp)
        kw = dict(marker=marker, color=color, markeredgecolor="#222222", markeredgewidth=.42)
        # Group bars to separate coincident throughputs.
        for ax, sweep, metric in [(a, a_line, "tasks_completed_per_min"),
                                  (c, t_line, "oltp_done_per_s")]:
            x = [j + (i - 2) * .16 for j in range(3)]
            y = [float(records[p][metric]) for p in sweep]
            ax.bar(x, y, width=.145, color=color, edgecolor="#222222", linewidth=.4)
        b.plot([points[p][0] for p in t_line],
               [float(records[p]["oltp_latency_mean_ms"]) for p in t_line],
               linestyle="-", label=name, **kw)
        coords = {p: (float(r["oltp_done_per_s"]), float(r["tasks_completed_per_min"]))
                  for p, r in records.items()}
        for sweep, line, _ in sweeps:
            d.plot(*zip(*(coords[p] for p in sweep)), color=color, ls=line, zorder=2)
        # Use nested symbols where SSI/OCC and 2PL/Dory coincide.
        for p, (x, y) in coords.items():
            d.plot(x, y, ls="none", ms=[5.4, 5.8, 3.8, 3.6, 3.2][i], zorder=3,
                   markerfacecolor=color if p == "A2" else "white",
                   markeredgecolor=color, markeredgewidth=.95, marker=marker)
    key(fig, b, 1.25)
    for ax, ticks in [(a, [500, 700, 900]), (c, [2, 4, 6])]:
        ax.set_xticks(range(3), ticks)
        ax.set_xlim(-.51, 2.51)
    a.set_ylim(0, 4.55)
    labels(a, "y", [0, 1, 2, 3, 4])
    setup(a, "OLTP arrival rate (txn/s)", "Bookings/min")
    b.set_yscale("log")
    b.set_ylim(.85, 35000)
    b.set_yticks([1, 10, 100, 1000, 10000], ["1", "10", "100", "1k", "10k"])
    b.yaxis.set_minor_locator(NullLocator())
    b.set_xlim(1.5, 6.5)
    labels(b, "x", [2, 4, 6])
    setup(b, "Agent rate (tasks/min)", "OLTP latency (ms)")
    c.set_ylim(0, 765)
    labels(c, "y", [0, 200, 400, 600, 700])
    setup(c, "Agent rate (tasks/min)", "OLTP (txn/s)")
    d.set_xlim(0, 1000)
    d.set_ylim(-.4, 6.45)
    labels(d, "x", [0, 200, 400, 600, 800])
    labels(d, "y", [0, 2, 4, 6])
    setup(d, "OLTP throughput (txn/s)", "Bookings/min")
    d.legend(handles=[Line2D([], [], color="#222222", ls=ls, label=label)
                      for _, ls, label in sweeps],
             loc="upper left", fontsize=7, handlelength=1.7, handletextpad=.4,
             frameon=True, facecolor="white", edgecolor="none", framealpha=1,
             borderpad=.1, borderaxespad=.35, labelspacing=.3)
    # The paper typesets the two-line subcaptions in the same font as Figure 9.
    save(fig, "hybrid-panels")


def tpcc(root):
    # Read the agent summary and New-Order rate from the same run. The
    # *_history.txt files duplicate these summaries and must not be added.
    groups = defaultdict(list)
    failures = serialization = 0
    for log in sorted((root / "logs").glob("oltp_interference_20261117_*.log")):
        parts = re.split(r"^System: +", log.read_text(), flags=re.M)[1:]
        assert len(parts) == 12
        for part in parts:
            method = part.splitlines()[0].strip()
            start = re.search(r"Results saved to baseline_tpcc_\w+\.txt\s+", part).end()
            r = json.JSONDecoder().raw_decode(part[start:])[0]
            assert r["logical_workflow_count"] == 60 and r["concurrency"] == 20
            rate = re.search(r"\[Summary\] NEW_ORDER .*?TPM: ([\d.]+)", part)
            groups[method, r["skewness"]].append((r["success_count"], r["latency_seconds"]["mean"],
                                                  r["latency_seconds"]["p95"], float(rate[1])))
            if method == "postgres":
                for category in r["error"].values():
                    for e in category["errors"]:
                        failures += 1
                        serialization += "40001" in str(e["exception_chain"])
    assert len(groups) == 12
    print("Hybrid: successes/300, mean, mean p95, mean New-Order kTPM")
    for key, group in sorted(groups.items()):
        assert len(group) == 5
        successes, means, tails, rates = zip(*group)
        print(key, sum(successes), *(round(statistics.mean(v), 1) for v in (means, tails)),
              round(statistics.mean(rates) / 1000, 1))
    print("SQLSTATE 40001 / failed attempts:", serialization, failures)
    # Separately recorded agent-only sweeps, one observation per point.
    for variant in ["nocc1", "postgre1", "dory", "postgre_witherror1"]:
        data = (root / f"baseline_tpcc_{variant}.txt").read_text()
        rows = [json.JSONDecoder().raw_decode(data[m.start():])[0]
                for m in re.finditer(r'\{\s*"concurrency":', data)]
        if variant == "postgre_witherror1":
            print("Design demo (theta, successes, retries):",
                  [(r["skewness"], r["success_count"], r["total_retries"]) for r in rows[-6:]])
        else:
            print(variant, "(workers, tasks/min, mean latency):",
                  [(r["concurrency"], round(60*r["throughput"], 1),
                    round(r["latency_seconds"]["mean"], 1)) for r in rows if r["skewness"] == 1.2])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=OUT, help="Directory for the four PDFs")
    parser.add_argument("--hybrid-only", action="store_true", help="Only redraw the four hybrid panels")
    args = parser.parse_args()
    OUT = args.out_dir.resolve()
    OUT.mkdir(parents=True, exist_ok=True)

    plt.rcParams.update({"font.size": 8, "axes.labelsize": 8.3, "axes.linewidth": .55,
                         "xtick.labelsize": 7.3, "ytick.labelsize": 7.3, "legend.fontsize": 8,
                         "legend.frameon": False, "legend.handletextpad": .4, "lines.linewidth": 1.4,
                         "lines.markersize": 3.6, "pdf.fonttype": 42})
    hybrid(paper)
    if not args.hybrid_only:
        scale(paper)
        sensitivity(paper)
        ablation(paper)
        tpcc(HERE.parents[2] / "agent-tpcc")
