#!/usr/bin/env python3
"""
Task 8 figures for the Dory paper, in the plotting style of the Nemo paper
(stylelib.py is Nemo's, unchanged): one 10 x 8 in panel per file, no title
(the caption is the paper's), axis labels 30 pt, ticks and legends 25 pt,
4 pt lines with markers, black-edged bars, hatched parts of stacked bars,
a dashed y grid, PDF and PNG.

Methods, as the paper names them: Dory (the benchmark's dory-facts, BLUE,
the proposed system: its confirmation call sees only whether seats
suffice), Dory-Full-History (the benchmark's dory, GREEN: every call sees
the whole history), Long-SSI (PURPLE) and Plain (ORANGE, plain DBOS without
isolation). Throughput is committed tasks per minute (correct_per_s x 60): tasks
(requests) the business check finds no problem with, per minute of the batch.

The data are the committed results in tau-bench/results/:

    F1 task8-d5-v5-concurrency    h = 0.9, d = 5 s, 1-48 workers (F1d: its traces)
    F2 task8-d5-v5-skew           30 workers, d = 5 s, h = 0-1
    F3 task8-d5-v5-skew           its traces: where long-ssi's and dory's (Dory-Full-History's) time goes
    F4 task8-v5-reasoning-w30-h0.9 (+ the skew sweep's h = 0.9 run as d = 5 s)
    F5 task8-v5-3call-skew-w20    the three-call variant, 20 workers

From tau-bench/ (needs numpy and matplotlib):

    python plots/task8/plot_task8_paper.py

writes plots/task8/figures/<name>.pdf and .png.
"""

from __future__ import annotations

import csv
import glob
import gzip
import json
import os
import sys
from pathlib import Path

import numpy as np
import matplotlib
import matplotlib.ticker

matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stylelib import select_color_idx  # noqa: E402

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parents[1] / "results"
OUT = HERE / "figures"

# Nemo's sizes and conventions.
txtsize, ticksize = 30, 25
line_width, ms, lw = 4, 10, 1.5
plt.rcParams["pdf.fonttype"] = 42  # TrueType fonts in the PDFs (looks the same)
plt.rcParams["hatch.linewidth"] = lw

_, C = select_color_idx(4)
METHODS = ["plain", "long-ssi", "dory", "dory-facts"]
LABEL = {"plain": "Plain", "long-ssi": "Long-SSI", "dory": "Dory-Full-History", "dory-facts": "Dory"}
COLOR = {"plain": C["ORANGE"], "long-ssi": C["PURPLE"], "dory": C["GREEN"], "dory-facts": C["BLUE"]}
MARKER = {"plain": "^", "long-ssi": "o", "dory": "D", "dory-facts": "s"}
D = 5.0  # seconds per reasoning call in every stage but the reasoning-time sweep


# ============================================================
# Data
# ============================================================

def sweep(name: str) -> list[dict]:
    with open(RESULTS / name / "sweep.csv") as f:
        return list(csv.DictReader(f))


def h_of(row: dict) -> float:
    return float(row["policy"].split(":")[1])


def series(rows: list[dict], method: str, x, y) -> tuple[list[float], list[float]]:
    pts = sorted((x(r), y(r)) for r in rows if r["method"] == method)
    return [p[0] for p in pts], [p[1] for p in pts]


def throughput(r: dict) -> float:
    return float(r["correct_per_s"]) * 60.0


def latency(r: dict) -> float:
    return float(r["latency_mean_s"])


def calls(r: dict) -> float:
    return float(r["reasoning_per_request"])


# ============================================================
# Styling
# ============================================================

def log_ticks(ax) -> None:
    """A log y axis labelled 1, 2, 5, 10, 20, 50, ... within its range, not 10^n."""

    low, high = ax.get_ylim()
    ticks = [m * 10 ** e for e in range(-2, 5) for m in (1, 2, 5) if low <= m * 10 ** e <= high]
    ax.yaxis.set_major_locator(matplotlib.ticker.FixedLocator(ticks))
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    ax.yaxis.set_minor_locator(matplotlib.ticker.NullLocator())


def finish(ax, xlabel: str, ylabel: str) -> None:
    ax.set_xlabel(xlabel, fontsize=txtsize)
    ax.set_ylabel(ylabel, fontsize=txtsize)
    ax.tick_params(axis="both", labelsize=ticksize)
    ax.grid(axis="y", linestyle="--", linewidth=0.25)


def legend_above(ax, handles=None, ncol=2) -> None:
    kwargs = dict(fontsize=ticksize, bbox_to_anchor=(0.5, 1.0), loc="lower center", ncol=ncol,
                  borderaxespad=0.2, frameon=False, columnspacing=0.9, handletextpad=0.3,
                  handlelength=1.3)
    if handles is None:
        ax.legend(**kwargs)
    else:
        ax.legend(handles=handles, **kwargs)


def save(fig, name: str) -> None:
    fig.savefig(OUT / f"{name}.pdf", bbox_inches="tight")
    fig.savefig(OUT / f"{name}.png", bbox_inches="tight", dpi=110)
    plt.close(fig)
    print(f"wrote figures/{name}.pdf and .png")


def line_figure(rows, x, y, name, xlabel, ylabel, xticks=None, xticklabels=None, logy=False,
                logx=False, methods=METHODS, ylim=None, refs=()):
    fig, ax = plt.subplots(figsize=(10, 8))
    for m in methods:
        xs, ys = series(rows, m, x, y)
        ax.plot(xs, ys, color=COLOR[m], marker=MARKER[m], markersize=ms, linewidth=line_width,
                markeredgecolor="black", markeredgewidth=0.8, label=LABEL[m])
    if logx:
        ax.set_xscale("log", base=2)
    if logy:
        ax.set_yscale("log")
    if xticks is not None:
        ax.set_xticks(xticks)
        ax.set_xticklabels(xticklabels or [f"{v:g}" for v in xticks])
        ax.minorticks_off()
    if ylim is not None:
        ax.set_ylim(*ylim)
    elif not logy:
        ax.set_ylim(bottom=0)
    if logy:
        log_ticks(ax)
    for value, text in refs:  # reference levels, dashed grey, labelled at the right
        ax.axhline(value, color="grey", linestyle="--", linewidth=2, zorder=0)
        ax.text(xticks[-1], value - 0.12, text, fontsize=ticksize - 3, ha="right", va="top", color="dimgrey")
    finish(ax, xlabel, ylabel)
    legend_above(ax)
    save(fig, name)


def bar_figure(rows, groups, group_of, y, name, xlabel, ylabel, logy=False, ylim=None):
    fig, ax = plt.subplots(figsize=(10, 8))
    width = 0.2
    indices = np.arange(len(groups))
    for i, m in enumerate(METHODS):
        by_group = {group_of(r): y(r) for r in rows if r["method"] == m}
        ax.bar(indices + (i - 1.5) * width, [by_group[g] for g in groups], width,
               edgecolor="black", linewidth=lw, color=COLOR[m], label=LABEL[m])
    ax.set_xticks(indices)
    ax.set_xticklabels([f"{g:g}" for g in groups])
    if logy:
        ax.set_yscale("log")
    if ylim is not None:
        ax.set_ylim(*ylim)
    if logy:
        log_ticks(ax)
    finish(ax, xlabel, ylabel)
    legend_above(ax)
    save(fig, name)


# ============================================================
# F3: where the time goes, from the traces
# ============================================================

def breakdown(directory: str, method: str, config: str) -> dict[str, float]:
    """Mean seconds per task (request) of one run, config w<workers>-h<h>: reasoning
    calls, waiting on the seat row's lock (long-ssi's failed UPDATEs), DBOS's
    back-off between attempts, and the rest (database steps, Dory's validation and
    the runtime)."""

    path = glob.glob(str(RESULTS / directory / "runs" / f"{method}-{config}-d5-s0-*.json.gz"))
    assert len(path) == 1, path
    with gzip.open(path[0], "rt") as f:
        records = json.load(f)["records"]
    total = {"reasoning": 0.0, "lock": 0.0, "backoff": 0.0, "rest": 0.0}
    for x in records:
        reasoning = sum(e["seconds"] for e in x["trace"] if e["kind"] == "reason")
        lock = backoff = 0.0
        attempts: list[list[dict]] = []
        for e in x["trace"]:
            if e["kind"] == "attempt":
                attempts.append([e])
            elif attempts:
                attempts[-1].append(e)
        for i, attempt in enumerate(attempts):
            error = next((e for e in attempt if e["kind"] == "db_error"), None)
            if error is None:
                continue
            lock += sum(e["seconds"] for e in attempt if e["kind"] == "tool" and e["name"] == "book_reservation")
            if i + 1 < len(attempts):
                backoff += attempts[i + 1][0]["t"] - error["t"]
        total["reasoning"] += reasoning
        total["lock"] += lock
        total["backoff"] += backoff
        total["rest"] += x["latency"] - reasoning - lock - backoff
    return {k: v / len(records) for k, v in total.items()}


PARTS = [("reasoning", "", "LLM calls"), ("lock", "////", "Lock wait"),
         ("backoff", "xxxx", "Retry back-off"), ("rest", "....", "DB & runtime")]


def latency_breakdown_figure(directory: str, configs: list[str], ticks: list[str], xlabel: str,
                             name: str) -> None:
    fig, ax = plt.subplots(figsize=(10, 8))
    width = 0.2
    indices = np.arange(len(configs))
    for i, m in enumerate(METHODS):
        offset = (i - 1.5) / 1.0
        parts = [breakdown(directory, m, c) for c in configs]
        bottom = np.zeros(len(configs))
        for key, hatch, _ in PARTS:
            values = np.array([p[key] for p in parts])
            ax.bar(indices + offset * width, values, width, bottom=bottom, color=COLOR[m],
                   edgecolor="black", linewidth=lw, hatch=hatch)
            bottom += values
        for c, p in zip(configs, parts):
            print(f"  {m:8s} {c:9s} " + "  ".join(f"{k} {p[k]:7.1f}" for k, _, _ in PARTS))
    ax.set_xticks(indices)
    ax.set_xticklabels(ticks)
    ax.set_ylim(bottom=0)
    finish(ax, xlabel, "Avg Latency (s)")
    # The parts' legend inside, the methods' above (an extra legend artist is clipped to the
    # axes, so the one outside them is the axes' own legend).
    hatches = [mpatches.Patch(facecolor=(1, 1, 1, 0), edgecolor="black", hatch=hatch, label=label)
               for _, hatch, label in PARTS]
    ax.add_artist(ax.legend(handles=hatches, fontsize=ticksize, loc="upper left", frameon=True))
    colors = [mpatches.Patch(facecolor=COLOR[m], edgecolor="black", label=LABEL[m]) for m in METHODS]
    legend_above(ax, handles=colors, ncol=2)
    save(fig, name)


# ============================================================
# The figures
# ============================================================

def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    # F1: concurrency sweep at h = 0.9.
    conc = sweep("task8-d5-v5-concurrency")
    workers = [1, 8, 16, 32, 48]
    wx = lambda r: int(r["workers"])  # noqa: E731
    bar_figure(conc, workers, wx, throughput, "task8-concurrency-throughput", "Number of Workers",
               "Throughput (Tasks/min)", logy=True, ylim=(1, 200))
    bar_figure(conc, workers, wx, latency, "task8-concurrency-latency", "Number of Workers",
               "Avg Latency (s)")
    bar_figure(conc, workers, wx, calls, "task8-concurrency-llm-calls", "Number of Workers",
               "LLM Calls per Task")
    latency_breakdown_figure("task8-d5-v5-concurrency", [f"w{w}-h0.9" for w in workers],
                             [str(w) for w in workers], "Number of Workers",
                             "task8-concurrency-latency-breakdown")

    # F2: skew sweep at 30 workers.
    skew = sweep("task8-d5-v5-skew")
    hs = [0, 0.25, 0.5, 0.75, 0.9, 1]
    line_figure(skew, h_of, throughput, "task8-skew-throughput", "Hotspot Share (h)",
                "Throughput (Tasks/min)", xticks=hs, logy=True)
    line_figure(skew, h_of, latency, "task8-skew-latency", "Hotspot Share (h)",
                "Avg Latency (s)", xticks=hs)
    line_figure(skew, h_of, calls, "task8-skew-llm-calls", "Hotspot Share (h)",
                "LLM Calls per Task", xticks=hs)

    # F3: where long-ssi's and dory's time goes in the skew sweep.
    skew_hs = ["0", "0.25", "0.5", "0.75", "0.9", "1"]
    latency_breakdown_figure("task8-d5-v5-skew", [f"w30-h{h}" for h in skew_hs], skew_hs,
                             "Hotspot Share (h)", "task8-skew-latency-breakdown")

    # F4: reasoning-time sweep at 30 workers and h = 0.9, with the skew sweep's
    # h = 0.9 run as d = 5 s (same requests: 79 of 90 to the hot date).
    dsweep = sweep("task8-v5-reasoning-w30-h0.9") + [r for r in skew if r["policy"] == "hotspot:0.9"]
    ds = [0.25, 0.5, 1, 2, 4, 5, 8]
    dx = lambda r: float(r["reasoning_seconds"])  # noqa: E731
    line_figure(dsweep, dx, throughput, "task8-dsweep-throughput", "LLM Call Latency d (s)",
                "Throughput (Tasks/min)", xticks=ds, logx=True, logy=True)
    hot = 79
    line_figure(dsweep, dx, lambda r: float(r["batch_s"]) / hot / float(r["reasoning_seconds"]),
                "task8-dsweep-per-hot", "LLM Call Latency d (s)", "Time per Hot Booking (× d)",
                xticks=ds, logx=True, ylim=(0, 8),
                refs=[(4, "4d: a whole attempt"), (2, "2d: the calls after the search")])

    # F5: the three-call variant at 20 workers.
    three = sweep("task8-v5-3call-skew-w20")
    groups = [0, 0.5, 0.75]
    bar_figure(three, groups, h_of, throughput, "task8-3call-throughput", "Hotspot Share (h)",
               "Throughput (Tasks/min)", logy=True, ylim=(1, 100))
    bar_figure(three, groups, h_of, latency, "task8-3call-latency", "Hotspot Share (h)",
               "Avg Latency (s)")
    bar_figure(three, groups, h_of, calls, "task8-3call-llm-calls", "Hotspot Share (h)",
               "LLM Calls per Task")


if __name__ == "__main__":
    main()
