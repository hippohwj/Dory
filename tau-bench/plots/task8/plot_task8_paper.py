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
the whole history), Long-SSI (PURPLE) and Plain (ORANGE, each tool call a
transaction of its own). Throughput is committed tasks per minute (correct_per_s x 60): tasks
(requests) the business check finds no problem with, per minute of the batch.

The data are the committed results in tau-bench/results/:

    F1 task8-d5-v5-concurrency    h = 0.9, d = 5 s, 1-48 workers (its latency breakdown: the
                                  traces at 32 workers)
    F2 task8-d5-v5-skew           30 workers, d = 5 s, h = 0-1
    F3 task8-d5-v5-skew           its traces at h = 0.9: where each method's time goes
    F4 task8-v5-reasoning-w30-h0.9 (+ the skew sweep's h = 0.9 run as d = 5 s)
    F5 task8-v5-3call-skew-w20    the three-call variant, 20 workers
    F6 task8-real-w30-h0.9-<model> real model latency: plain, 30 workers, h = 0.9,
                                  no added d (GPT-4o-mini, GPT-4o, and GPT-5-mini at
                                  reasoning effort medium), against the simulated d
                                  range of F4
    F7 hybrid workload, hotspot   task 8's agents plus b_oltp's OLTP transactions
                                  (r = 1, think 15 s, d = 5 s), h = 0.9, 1-16 workers
    F8 hybrid workload, skew      the same at 16 workers, h = 0-0.9
    F9 the long transaction under three concurrency controls against Dory, 30 workers,
                                  d = 5 s, h = 0-1: PostgreSQL's SSI (task8-d5-v5-skew),
                                  SQL Server's 2PL with the seat rows read under update
                                  locks (task8-mssql-2pl-ulock-d5) and its OCC on
                                  memory-optimized tables (task8-mssql-occ-d5): the
                                  speedup over Dory and over Dory-Full-History (h = 0.9
                                  left out), then each one's average latency
    M1 task8-mssql-2pl-d5        on SQL Server (lock-based SERIALIZABLE): average latency,
                                  h = 0.9, d = 5 s, 1-48 workers
    M2 task8-mssql-2pl-d5         on SQL Server: average latency, 30 workers, d = 5 s, h = 0-1
    M3 task8-mssql-occ-d5         M1 on SQL Server's memory-optimized tables (its optimistic
                                  protocol)
    M4 task8-mssql-occ-d5         M2 there
    M5 task8-mssql-2pl-ulock-d5   M1 with the seat rows read under update locks
    M6 task8-mssql-2pl-ulock-d5   M2 with them

F7 and F8 use the numbers of the b_oltp results tab (HYBRID below: median
and tail latency per method and point), transcribed until the raw run
directories are in tau-bench/results/; the bars become averages then.

M1 to M6 are drawn only when named: long-ssi, dory and dory-facts; plain was not
run there. long-ssi's legend entry says what the long transaction runs under
there: Long-2PL (two-phase locking) in M1, M2, M5 and M6, Long-OCC in M3 and M4.

From tau-bench/ (needs numpy and matplotlib):

    python plots/task8/plot_task8_paper.py [F1 ... F9] [M1 ... M6]

writes plots/task8/figures/<name>.pdf and .png, for the figures named (all
by default); F6 also writes figures/task8-real-latency.csv and prints it as
a markdown table, F7 and F8 figures/task8-hybrid-latency.csv, F9
figures/task8-protocols.csv.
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
import matplotlib.colors
import matplotlib.lines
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
                logx=False, methods=METHODS, ylim=None, refs=(), legend_columns=2, labels=LABEL):
    fig, ax = plt.subplots(figsize=(10, 8))
    for m in methods:
        xs, ys = series(rows, m, x, y)
        ax.plot(xs, ys, color=COLOR[m], marker=MARKER[m], markersize=ms, linewidth=line_width,
                markeredgecolor="black", markeredgewidth=0.8, label=labels[m])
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
    legend_above(ax, ncol=legend_columns)
    save(fig, name)


def bar_value(v: float) -> str:
    """A bar's label: one decimal below 10 (4.8), whole numbers from 10 on (42); no trailing .0."""

    text = f"{v:.1f}" if v < 10 else f"{v:.0f}"
    return text[:-2] if text.endswith(".0") else text


def bar_figure(rows, groups, group_of, y, name, xlabel, ylabel, logy=False, ylim=None, values=False,
               methods=METHODS, legend_columns=2, labels=LABEL):
    """Grouped bars, one per method; values=True writes each bar's value above it."""

    fig, ax = plt.subplots(figsize=(10, 8))
    width = 0.8 / len(methods)
    indices = np.arange(len(groups))
    top = 0.0
    for i, m in enumerate(methods):
        by_group = {group_of(r): y(r) for r in rows if r["method"] == m}
        heights = [by_group[g] for g in groups]
        xs = indices + (i - (len(methods) - 1) / 2) * width
        ax.bar(xs, heights, width, edgecolor="black", linewidth=lw, color=COLOR[m], label=labels[m])
        top = max(top, max(heights))
        if values:
            for x, v in zip(xs, heights):
                ax.text(x, v, " " + bar_value(v), ha="center", va="bottom", rotation=90,
                        fontsize=ticksize - 7)
    ax.set_xticks(indices)
    ax.set_xticklabels([f"{g:g}" for g in groups])
    if logy:
        ax.set_yscale("log")
    if ylim is not None:
        ax.set_ylim(*ylim)
    elif values and not logy:
        ax.set_ylim(0, top * 1.15)
    if logy:
        log_ticks(ax)
    finish(ax, xlabel, ylabel)
    legend_above(ax, ncol=legend_columns)
    save(fig, name)


# ============================================================
# F3: where the time goes, from the traces
# ============================================================

def breakdown(directory: str, method: str, config: str) -> dict[str, float]:
    """Mean seconds per task (request) of one run, config w<workers>-h<h>: reasoning
    calls, waiting on the seat row's lock (long-ssi's failed UPDATEs), the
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


def time_breakdown(directory: str, method: str, config: str) -> dict[str, float]:
    """Mean seconds per task of one run (config w<workers>-h<h>), in three parts that add up to
    its latency: LLM calls (every execution, long-ssi's aborted attempts and Dory's repairs
    included), waiting (long-ssi blocked on the seat row's lock, plus the back-off before a
    rerun) and the rest (database steps, Dory's validation and the runtime)."""

    path = glob.glob(str(RESULTS / directory / "runs" / f"{method}-{config}-d5-s0-*.json.gz"))
    assert len(path) == 1, path
    with gzip.open(path[0], "rt") as f:
        records = json.load(f)["records"]
    total = {"llm": 0.0, "wait": 0.0, "rest": 0.0}
    for x in records:
        reasoning = sum(e["seconds"] for e in x["trace"] if e["kind"] == "reason")
        wait = 0.0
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
            wait += sum(e["seconds"] for e in attempt if e["kind"] == "tool" and e["name"] == "book_reservation")
            if i + 1 < len(attempts):
                wait += attempts[i + 1][0]["t"] - error["t"]
        total["llm"] += reasoning
        total["wait"] += wait
        total["rest"] += x["latency"] - reasoning - wait
    return {k: v / len(records) for k, v in total.items()}


TIME_PARTS = [("llm", "", "LLM calls"), ("wait", "////", "Lock wait & back-off"),
              ("rest", "....", "DB (Query Execution)")]
METHOD_TICK = {"plain": "Plain", "long-ssi": "Long-SSI", "dory": "Dory-Full-\nHistory", "dory-facts": "Dory"}


def single_breakdown_figure(directory: str, config: str, name: str) -> None:
    """One wide stacked bar per method at one point, its total latency above it."""

    fig, ax = plt.subplots(figsize=(10, 8))
    width = 0.62
    parts = {m: time_breakdown(directory, m, config) for m in METHODS}
    top = max(sum(p.values()) for p in parts.values())
    for i, m in enumerate(METHODS):
        bottom = 0.0
        for key, hatch, _ in TIME_PARTS:
            value = parts[m][key]
            ax.bar(i, value, width, bottom=bottom, color=matplotlib.colors.to_rgba(COLOR[m], 0.45),
                   edgecolor="black", linewidth=lw, hatch=hatch)
            bottom += value
        ax.text(i, bottom + 0.015 * top, f"{bottom:.1f} s", ha="center", va="bottom", fontsize=ticksize - 3)
        print(f"  {m:10s} {config} " + "  ".join(f"{k} {parts[m][k]:6.1f}" for k, _, _ in TIME_PARTS))
    ax.set_xticks(range(len(METHODS)))
    ax.set_xticklabels([METHOD_TICK[m] for m in METHODS])
    ax.set_xlim(-0.6, len(METHODS) - 0.4)
    ax.set_ylim(0, top * 1.1)
    finish(ax, "", "Avg Latency (s)")
    hatches = [mpatches.Patch(facecolor=(1, 1, 1, 0), edgecolor="black", hatch=hatch, label=label)
               for _, hatch, label in TIME_PARTS]
    legend_above(ax, handles=hatches, ncol=2)
    save(fig, name)


# ============================================================
# F6: a real model's call latency against the simulated d
# ============================================================

MODELS = ["gpt-4o-mini", "gpt-4o", "gpt-5-mini"]  # gpt-5-mini reasons (effort medium); the others do not
REAL = {m: f"task8-real-w30-h0.9-{m}" for m in MODELS}
MODEL_LABEL = {"gpt-4o-mini": "GPT-4o-mini", "gpt-4o": "GPT-4o", "gpt-5-mini": "GPT-5-mini"}
MODEL_COLOR = {"gpt-4o-mini": C["SKYS"], "gpt-4o": C["RED"], "gpt-5-mini": C["PURPLE"]}
MODEL_HATCH = {"gpt-4o-mini": "", "gpt-4o": "////", "gpt-5-mini": "xxxx"}
MODEL_MARKER = {"gpt-4o-mini": "o", "gpt-4o": "s", "gpt-5-mini": "D"}
SECOND_TICKS = [0.25, 0.5, 1, 2, 4, 8, 16, 32, 64]
STAGES = ["pick_history", "search_params", "confirm_booking", "final_response"]
STAGE_LABEL = {"pick_history": "Pick\nHistory", "search_params": "Search\nParams",
               "confirm_booking": "Confirm\nBooking", "final_response": "Final\nResponse"}
SIMULATED = [0.25, 0.5, 1, 2, 4, 5, 8]  # F4's values of d


def jsonl(path: Path) -> list[dict]:
    with open(path) as f:
        return [json.loads(line) for line in f]


def real_calls(model: str) -> list[dict]:
    """The model's reasoning calls; seconds is a call as the agent waits for it (retries included)."""

    return jsonl(RESULTS / REAL[model] / "model_calls.jsonl")


def seconds_axis(axis, values) -> None:
    axis.set_major_locator(matplotlib.ticker.FixedLocator(values))
    axis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    axis.set_minor_locator(matplotlib.ticker.NullLocator())


def real_latency_cdf(name: str) -> None:
    fig, ax = plt.subplots(figsize=(10, 8))
    # F4's simulated range of d, shaded in Nemo's lightest-but-one red.
    ax.axvspan(SIMULATED[0], SIMULATED[-1], color=(250 / 255, 219 / 255, 216 / 255), zorder=0, linewidth=0)
    ax.text(SIMULATED[0] * 1.08, 0.97, "Simulated Range", fontsize=ticksize - 3, ha="left", va="top",
            color="dimgrey")
    longest = 0.0
    handles = []
    for m in REAL:
        s = np.sort([c["seconds"] for c in real_calls(m)])
        longest = max(longest, float(s[-1]))
        y = np.arange(1, len(s) + 1) / len(s)
        style = dict(color=MODEL_COLOR[m], linewidth=line_width)
        marks = dict(marker=MODEL_MARKER[m], markersize=ms + 2, markeredgecolor="black", markeredgewidth=0.8)
        ax.step(np.r_[s[0], s], np.r_[0, y], where="post", zorder=2, **style)
        # Markers at the 10th, 30th, ... 90th percentiles tell the lines apart without color.
        q = np.array([0.1, 0.3, 0.5, 0.7, 0.9])
        ax.plot(np.quantile(s, q), q, linestyle="none", color=MODEL_COLOR[m], zorder=3, **marks)
        handles.append(matplotlib.lines.Line2D([], [], label=MODEL_LABEL[m], **style, **marks))
    ax.set_xscale("log")
    right = max(12.0, longest * 1.3)
    ax.set_xlim(0.15, right)
    seconds_axis(ax.xaxis, [t for t in SECOND_TICKS if t <= right])
    ax.set_ylim(0, 1.02)
    finish(ax, "LLM Call Latency (s)", "CDF of LLM Calls")
    legend_above(ax, handles=handles, ncol=len(handles))
    save(fig, name)


def real_latency_stage(name: str) -> None:
    fig, ax = plt.subplots(figsize=(10, 8))
    width = 0.26
    indices = np.arange(len(STAGES))
    top = 10.0
    for i, m in enumerate(REAL):
        by_stage = [[c["seconds"] for c in real_calls(m) if c["stage"] == s] for s in STAGES]
        top = max(top, 1.3 * max(float(np.percentile(v, 95)) for v in by_stage))
        boxes = ax.boxplot(by_stage, positions=indices + (i - (len(REAL) - 1) / 2) * width * 1.1, widths=width,
                           whis=(5, 95), showfliers=False, patch_artist=True,
                           medianprops=dict(color="black", linewidth=3),
                           boxprops=dict(edgecolor="black", linewidth=lw),
                           whiskerprops=dict(color="black", linewidth=2), capprops=dict(color="black", linewidth=2))
        for box in boxes["boxes"]:
            box.set_facecolor(MODEL_COLOR[m])
            box.set_hatch(MODEL_HATCH[m])
    for d in SIMULATED:
        if d != D:
            ax.axhline(d, color="grey", linestyle=":", linewidth=1.5, zorder=0)
    ax.axhline(D, color="black", linestyle="--", linewidth=2, zorder=0)
    ax.set_yscale("log")
    ax.set_ylim(0.2, top)
    seconds_axis(ax.yaxis, [t for t in SECOND_TICKS if t <= top])
    ax.text(-0.55, D * 1.06, "d = 5 s", fontsize=ticksize - 3, ha="left", va="bottom")
    ax.set_xticks(indices)
    ax.set_xticklabels([STAGE_LABEL[s] for s in STAGES])
    ax.set_xlim(-0.6, len(STAGES) - 0.4)
    finish(ax, "LLM Call", "LLM Call Latency (s)")
    patches = [mpatches.Patch(facecolor=MODEL_COLOR[m], edgecolor="black", hatch=MODEL_HATCH[m],
                              label=MODEL_LABEL[m]) for m in REAL]
    legend_above(ax, handles=patches, ncol=len(patches))
    save(fig, name)


def real_latency_table(name: str) -> None:
    """One row per model: what the doc's table shows; figures/<name>.csv and a markdown table."""

    rows = []
    for m, directory in REAL.items():
        calls = real_calls(m)
        (run,) = jsonl(RESULTS / directory / "runs.jsonl")
        requests = jsonl(RESULTS / directory / "requests.jsonl")
        s = np.array([c["seconds"] for c in calls])
        http = np.array([c["model_seconds"] for c in calls])
        per_task: dict[str, float] = {}
        for c in calls:
            per_task[c["request_id"]] = per_task.get(c["request_id"], 0.0) + c["seconds"]
        p = np.percentile(s, [5, 50, 95, 99])
        rows.append({
            "model": MODEL_LABEL[m],
            "served": " ".join(sorted({c.get("served_model", "?") for c in calls})),
            "tasks": len(requests),
            "calls": len(calls),
            "agent_errors": sum(r["outcome"] == "agent_error" for r in requests),
            "retries": sum(c.get("retries", 0) for c in calls),
            "p5_s": round(p[0], 2), "p50_s": round(p[1], 2), "p95_s": round(p[2], 2),
            "p99_s": round(p[3], 2), "max_s": round(float(s.max()), 2),
            "http_p50_s": round(float(np.percentile(http, 50)), 2),
            "http_p95_s": round(float(np.percentile(http, 95)), 2),
            "prompt_tokens": round(float(np.mean([c["prompt_tokens"] for c in calls])), 0),
            "completion_tokens": round(float(np.mean([c["completion_tokens"] for c in calls])), 1),
            "task_p50_s": round(float(np.percentile(list(per_task.values()), 50)), 2),
            "batch_s": round(float(run["batch_seconds"]), 1),
            "started_utc": run["run_id"].rsplit("-", 1)[-1],
        })
    with open(OUT / f"{name}.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print("| " + " | ".join(rows[0]) + " |")
    print("|" + "---|" * len(rows[0]))
    for r in rows:
        print("| " + " | ".join(str(v) for v in r.values()) + " |")
    print(f"wrote figures/{name}.csv")


# ============================================================
# F7, F8: the hybrid workload (agents plus b_oltp)
# ============================================================

# The b_oltp results tab (all 13 points done 2026-11-10 11:45 UTC; r = 1, think
# 15 s, d = 5 s, 3 tasks per worker, deadline 5400 s, seed 0, scripted model):
# per method, the agent latency p50 / p95 (s; a timed-out task counts at its
# 5400 s deadline), the b_oltp transaction latency p50 / p99 (ms; issue to
# commit, lock waits and retries included) and the tasks that timed out.
# None: not run. Long-SSI at hotspot 16 workers is the skew h = 0.9 run, the
# same configuration (16 workers, hotspot:0.9, r = 1, think 15 s).
HYBRID_METHODS = ["plain", "long-ssi", "dory", "dory-facts"]
HYBRID = {
    "hotspot": [  # (workers, hot-row lambda d, {method: (agent p50, p95, oltp p50, p99, timed out)})
        (1, 0.3, {"plain": (20, 20, 2.5, 2.9, 0), "long-ssi": (35, 35, 3.3, 2077, 0),
                  "dory": (20, 29, 2.6, 2.7, 0), "dory-facts": (20, 20, 2.4, 2.7, 0)}),
        (4, 1.2, {"plain": (20, 20, 2.9, 5.5, 0), "long-ssi": (420, 3370, 2.1, 6.1, 0),
                  "dory": (41, 218, 2.5, 4.6, 0), "dory-facts": (20, 35, 2.9, 51, 0)}),
        (8, 2.4, {"plain": (20, 21, 2.9, 5.1, 0), "long-ssi": (5400, 5400, 2.0, 3.7, 20),
                  "dory": (96, 668, 2.3, 10, 0), "dory-facts": (20, 38, 3.0, 36, 0)}),
        (16, 4.8, {"plain": (20, 21, 2.6, 115, 0), "long-ssi": (5400, 5400, 1.8, 4.1, 42),
                   "dory": (215, 1128, 1.8, 7.3, 0), "dory-facts": (43, 117, 2.5, 28, 0)}),
    ],
    "skew": [  # (h, hot-row lambda d, {method: ...}) at 16 workers
        (0, 0.08, {"plain": (20, 21, 2.5, 5.4, 0), "long-ssi": (20, 65, 2.4, 3379, 0),
                   "dory": (21, 32, 2.3, 13, 0), "dory-facts": (21, 31, 2.6, 14, 0)}),
        (0.25, 1.4, {"plain": (20, 21, 2.8, 18, 0), "long-ssi": (20, 3263, 2.0, 3.9, 0),
                     "dory": (21, 135, 2.3, 12, 0), "dory-facts": (21, 31, 2.7, 14, 0)}),
        (0.5, 2.7, {"plain": (20, 21, 2.4, 4.8, 0), "long-ssi": (5400, 5400, 1.9, 3.7, 30),
                    "dory": (81, 854, 2.2, 9.8, 0), "dory-facts": (23, 40, 2.1, 63, 0)}),
        (0.75, 4.0, {"plain": (20, 21, 2.9, 16, 0), "long-ssi": None,
                     "dory": (149, 1046, 1.8, 6.6, 0), "dory-facts": (23, 56, 2.4, 12, 0)}),
        (0.9, 4.8, {"plain": (20, 21, 2.5, 33, 0), "long-ssi": (5400, 5400, 1.8, 4.1, 42),
                    "dory": (223, 835, 2.0, 6.3, 0), "dory-facts": (38, 119, 2.4, 29, 0)}),
    ],
}
DEADLINE_S = 5400


def hybrid_figure(group: str, which: str, name: str, xlabel: str, ylabel: str, ylim: tuple) -> None:
    """Grouped bars per point: the median, a whisker to the tail (agent p95, OLTP p99);
    a hatched bar is a median at the deadline (the tasks timed out), \"not run\" a gap."""

    points = HYBRID[group]
    fig, ax = plt.subplots(figsize=(10, 8))
    width = 0.2
    indices = np.arange(len(points))
    lo, hi = (0, 1) if which == "agent" else (2, 3)
    for i, m in enumerate(HYBRID_METHODS):
        xs = indices + (i - 1.5) * width
        for x, (_, _, cells) in zip(xs, points):
            cell = cells[m]
            if cell is None:
                ax.text(x, ylim[0] * 1.15, "not run", rotation=90, ha="center", va="bottom",
                        fontsize=ticksize - 9, color="dimgrey")
                continue
            median, tail = cell[lo], cell[hi]
            capped = which == "agent" and median >= DEADLINE_S
            ax.bar(x, median, width, color=COLOR[m], edgecolor="black", linewidth=lw,
                   hatch="xxxx" if capped else "")
            if tail > median:
                ax.errorbar(x, median, yerr=[[0], [tail - median]], fmt="none", ecolor="black",
                            elinewidth=1.5, capsize=5, capthick=1.5)
    ax.set_xticks(indices)
    ax.set_xticklabels([f"{x:g}" for x, _, _ in points])
    ax.set_yscale("log")
    ax.set_ylim(*ylim)
    log_ticks(ax)
    finish(ax, xlabel, ylabel)
    colors = [mpatches.Patch(facecolor=COLOR[m], edgecolor="black", label=LABEL[m]) for m in HYBRID_METHODS]
    if which == "agent":
        deadline = mpatches.Patch(facecolor=(1, 1, 1, 0), edgecolor="black", hatch="xxxx",
                                  label="Deadline (5400 s)")
        ax.add_artist(ax.legend(handles=[deadline], fontsize=ticksize - 3, loc="upper left", frameon=True))
    legend_above(ax, handles=colors, ncol=2)
    save(fig, name)


def hybrid_table(name: str) -> None:
    with open(OUT / f"{name}.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["group", "x", "hot_row_lambda_d", "method", "agent_p50_s", "agent_p95_s",
                         "oltp_p50_ms", "oltp_p99_ms", "timed_out"])
        for group, points in HYBRID.items():
            for x, ld, cells in points:
                for m in HYBRID_METHODS:
                    cell = cells[m]
                    writer.writerow([group, x, ld, m, *(cell if cell else [""] * 5)])
    print(f"wrote figures/{name}.csv")


# ============================================================
# The figures
# ============================================================

FIGURES = ["F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9"]


# ============================================================
# F9: the long transaction under three concurrency controls, against Dory
# ============================================================

# Per protocol: the part of the latency figure's name, the result set (its skew
# sweep at 30 workers, d = 5 s), the long transaction's legend entry, color and
# marker. Dory is dory-facts. SQL Server's 2PL set is the one with the seat rows
# read under update locks.
PROTOCOLS = (
    ("ssi", "task8-d5-v5-skew", "Long-SSI", C["PURPLE"], "o"),
    ("2pl", "task8-mssql-2pl-ulock-d5", "Long-2PL", C["RED"], "v"),
    ("occ", "task8-mssql-occ-d5", "Long-OCC", C["YELLOW"], "D"),
)
PROTOCOL_WORKERS, PROTOCOL_HS = 30, [0, 0.25, 0.5, 0.75, 0.9, 1]
SPEEDUP_HS = [h for h in PROTOCOL_HS if h != 0.9]  # F9a and F9b leave h = 0.9 out (the user's choice)
PROTOCOL_YLIM = (0, 360)  # one latency axis for the three, so they compare at a glance


def protocol_latency(results: str) -> dict[tuple[str, float], float]:
    """Average latency (s) of long-ssi, dory and dory-facts per h at 30 workers."""

    return {
        (r["method"], h_of(r)): latency(r)
        for r in sweep(results)
        if int(r["workers"]) == PROTOCOL_WORKERS and r["method"] in ("long-ssi", "dory", "dory-facts")
    }


def speedup_figure(speedup: dict[str, list[float]], ylabel: str, yticks: list[float], name: str) -> None:
    """The long transaction's speedup over one Dory method per protocol, at SPEEDUP_HS."""

    fig, ax = plt.subplots(figsize=(10, 8))
    shown = [i for i, h in enumerate(PROTOCOL_HS) if h in SPEEDUP_HS]
    for key, _, label, color, marker in PROTOCOLS:
        protocol_line(ax, [speedup[key][i] for i in shown], color, marker, label, SPEEDUP_HS)
    ax.axhline(1, color="grey", linestyle="--", linewidth=2, zorder=0)
    top = max(speedup[key][i] for key in speedup for i in shown)
    ax.set_yticks(yticks)
    ax.set_ylim(0, max(top * 1.07, yticks[-1]))
    protocol_axes(ax, ylabel, SPEEDUP_HS)
    legend_above(ax, ncol=3)
    save(fig, name)


def protocol_line(ax, ys, color, marker, label, hs=PROTOCOL_HS) -> None:
    ax.plot(hs, ys, color=color, marker=marker, markersize=ms, linewidth=line_width,
            markeredgecolor="black", markeredgewidth=0.8, label=label)


def protocol_axes(ax, ylabel: str, hs=PROTOCOL_HS) -> None:
    ax.set_xticks(hs)
    ax.set_xticklabels([f"{h:g}" for h in hs])
    ax.minorticks_off()
    finish(ax, "Skewness (h)", ylabel)


def protocol_figures(name: str) -> None:
    """F9a: the long transaction's speedup over Dory (its latency / Dory's) per protocol;
    F9b: the same over Dory-Full-History; F9c-e: each protocol's average latency, the long
    transaction and Dory; and the table."""

    data = {key: protocol_latency(results) for key, results, *_ in PROTOCOLS}

    def over(method: str) -> dict[str, list[float]]:
        return {key: [data[key][("long-ssi", h)] / data[key][(method, h)] for h in PROTOCOL_HS]
                for key in data}

    speedup, speedup_full = over("dory-facts"), over("dory")
    top = max(max(s) for s in speedup.values())
    speedup_figure(speedup, "Dory Speedup", list(range(0, int(top) + 4, 4)), f"{name}-speedup")
    speedup_figure(speedup_full, "Speedup over\nDory-Full-History (×)", [0, 0.5, 1, 1.5, 2],
                   f"{name}-speedup-full-history")

    for key, _, label, color, marker in PROTOCOLS:
        fig, ax = plt.subplots(figsize=(10, 8))
        protocol_line(ax, [data[key][("long-ssi", h)] for h in PROTOCOL_HS], color, marker, label)
        protocol_line(ax, [data[key][("dory-facts", h)] for h in PROTOCOL_HS], COLOR["dory-facts"],
                      MARKER["dory-facts"], LABEL["dory-facts"])
        ax.set_ylim(*PROTOCOL_YLIM)
        protocol_axes(ax, "Avg Latency (s)")
        legend_above(ax)
        save(fig, f"{name}-latency-{key}")

    header = ["protocol", "results", "h", "long_latency_s", "dory_latency_s", "speedup",
              "dory_full_history_latency_s", "speedup_full_history"]
    rows = [
        [label, results, h, round(data[key][("long-ssi", h)], 2), round(data[key][("dory-facts", h)], 2),
         round(speedup[key][i], 2), round(data[key][("dory", h)], 2), round(speedup_full[key][i], 2)]
        for key, results, label, *_ in PROTOCOLS
        for i, h in enumerate(PROTOCOL_HS)
    ]
    with open(OUT / f"{name}.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)
    print(f"wrote figures/{name}.csv")
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    for row in rows:
        print("| " + " | ".join(str(v) for v in row) + " |")


# ============================================================
# M1 to M6: the SQL Server runs
# ============================================================

# Drawn only when named. A result directory holds both sweeps: per protocol,
# its directory, its part of the figures' names, the long transaction's
# legend entry, and the names of its concurrency and skew figures.
MSSQL_FIGURES = ["M1", "M2", "M3", "M4", "M5", "M6"]
MSSQL_SETS = (
    ("task8-mssql-2pl-d5", "mssql", "Long-2PL", "M1", "M2"),
    ("task8-mssql-occ-d5", "mssql-occ", "Long-OCC", "M3", "M4"),
    ("task8-mssql-2pl-ulock-d5", "mssql-2pl-ulock", "Long-2PL", "M5", "M6"),
)
MSSQL_METHODS = ["long-ssi", "dory", "dory-facts"]
MSSQL_WORKERS = [1, 8, 16, 32, 48]  # at h = 0.9
MSSQL_SKEW_WORKERS, MSSQL_HS = 30, [0, 0.25, 0.5, 0.75, 0.9, 1]


def mssql_figures(wanted: set[str]) -> None:
    """Average latency on SQL Server, by workers at h = 0.9 and by h at 30 workers."""

    wx = lambda r: int(r["workers"])  # noqa: E731
    for results, part, long_label, concurrency, skew_name in MSSQL_SETS:
        if not wanted & {concurrency, skew_name}:
            continue
        rows = [r for r in sweep(results) if r["method"] in MSSQL_METHODS]
        style = dict(methods=MSSQL_METHODS, legend_columns=3, labels={**LABEL, "long-ssi": long_label})
        if concurrency in wanted:
            conc = [r for r in rows if h_of(r) == 0.9 and wx(r) in MSSQL_WORKERS]
            bar_figure(conc, MSSQL_WORKERS, wx, latency, f"task8-{part}-concurrency-latency",
                       "Number of Workers", "Avg Latency (s)", **style)
        if skew_name in wanted:
            skew = [r for r in rows if wx(r) == MSSQL_SKEW_WORKERS]
            line_figure(skew, h_of, latency, f"task8-{part}-skew-latency", "Skewness (h)", "Avg Latency (s)",
                        xticks=MSSQL_HS, **style)


def main(wanted: set[str]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    if wanted & set(MSSQL_FIGURES):
        mssql_figures(wanted)
    if "F6" in wanted:
        real_latency_cdf("task8-real-latency-cdf")
        real_latency_stage("task8-real-latency-stage")
        real_latency_table("task8-real-latency")
    if "F7" in wanted:
        hybrid_figure("hotspot", "agent", "task8-hybrid-hotspot-agent-latency",
                      "Number of Workers", "Median Agent Latency (s)", (10, 20000))
        hybrid_figure("hotspot", "oltp", "task8-hybrid-hotspot-oltp-latency",
                      "Number of Workers", "Median OLTP Txn Latency (ms)", (1, 10000))
    if "F8" in wanted:
        hybrid_figure("skew", "agent", "task8-hybrid-skew-agent-latency",
                      "Skewness (h)", "Median Agent Latency (s)", (10, 20000))
        hybrid_figure("skew", "oltp", "task8-hybrid-skew-oltp-latency",
                      "Skewness (h)", "Median OLTP Txn Latency (ms)", (1, 10000))
    if wanted & {"F7", "F8"}:
        hybrid_table("task8-hybrid-latency")
    if "F9" in wanted:
        protocol_figures("task8-protocols")

    # F1: concurrency sweep at h = 0.9.
    if "F1" in wanted:
        conc = sweep("task8-d5-v5-concurrency")
        workers = [1, 8, 16, 32, 48]
        wx = lambda r: int(r["workers"])  # noqa: E731
        bar_figure(conc, workers, wx, throughput, "task8-concurrency-throughput", "Number of Workers",
                   "Throughput (Tasks/min)", logy=True, ylim=(1, 200))
        bar_figure(conc, workers, wx, latency, "task8-concurrency-latency", "Number of Workers",
                   "Avg Latency (s)")
        bar_figure(conc, workers, wx, calls, "task8-concurrency-llm-calls", "Number of Workers",
                   "LLM Calls per Task")
        single_breakdown_figure("task8-d5-v5-concurrency", "w32-h0.9", "task8-concurrency-latency-breakdown")

    # F2: skew sweep at 30 workers.
    if "F2" in wanted:
        skew = sweep("task8-d5-v5-skew")
        hs = [0, 0.25, 0.5, 0.75, 0.9, 1]
        line_figure(skew, h_of, throughput, "task8-skew-throughput", "Skewness (h)",
                    "Throughput (Tasks/min)", xticks=hs, logy=True)
        line_figure(skew, h_of, latency, "task8-skew-latency", "Skewness (h)",
                    "Avg Latency (s)", xticks=hs)
        bar_figure(skew, hs, h_of, calls, "task8-skew-llm-calls", "Skewness (h)",
                   "LLM Calls per Task")

    # F3: where the time goes in the skew sweep, at h = 0.9 (30 workers).
    if "F3" in wanted:
        single_breakdown_figure("task8-d5-v5-skew", "w30-h0.9", "task8-skew-latency-breakdown")

    # F4: reasoning-time sweep at 30 workers and h = 0.9, with the skew sweep's
    # h = 0.9 run as d = 5 s (same requests: 79 of 90 to the hot date).
    if "F4" in wanted:
        skew = sweep("task8-d5-v5-skew")
        dsweep = sweep("task8-v5-reasoning-w30-h0.9") + [r for r in skew if r["policy"] == "hotspot:0.9"]
        # Ticks on the doublings only: on the log axis d = 5 s (plotted) sits a third of a
        # step after 4 and its label would crowd 4's.
        ds = [0.25, 0.5, 1, 2, 4, 8]
        dx = lambda r: float(r["reasoning_seconds"])  # noqa: E731
        line_figure(dsweep, dx, latency, "task8-dsweep-latency", "LLM Call Latency d (s)",
                    "Avg Latency (s)", xticks=ds, logx=True, logy=True)
        line_figure(dsweep, dx, latency, "task8-dsweep-latency-linear", "LLM Call Latency d (s)",
                    "Avg Latency (s)", xticks=list(range(0, 9)), logy=True)
        hot = 79
        line_figure(dsweep, dx, lambda r: float(r["batch_s"]) / hot / float(r["reasoning_seconds"]),
                    "task8-dsweep-per-hot", "LLM Call Latency d (s)", "Time per Hot Booking (× d)",
                    xticks=ds, logx=True, ylim=(0, 8),
                    refs=[(4, "4d: a whole attempt"), (2, "2d: the calls after the search")])

    # F5: the three-call variant at 20 workers.
    if "F5" in wanted:
        three = sweep("task8-v5-3call-skew-w20")
        groups = [0, 0.5, 0.75]
        bar_figure(three, groups, h_of, throughput, "task8-3call-throughput", "Skewness (h)",
                   "Throughput (Tasks/min)", logy=True, ylim=(1, 100))
        bar_figure(three, groups, h_of, latency, "task8-3call-latency", "Skewness (h)",
                   "Avg Latency (s)")
        bar_figure(three, groups, h_of, calls, "task8-3call-llm-calls", "Skewness (h)",
                   "LLM Calls per Task")


if __name__ == "__main__":
    unknown = set(sys.argv[1:]) - set(FIGURES) - set(MSSQL_FIGURES)
    if unknown:
        raise SystemExit(f"unknown figures {sorted(unknown)}; expected some of {FIGURES}")
    main(set(sys.argv[1:]) or set(FIGURES))
