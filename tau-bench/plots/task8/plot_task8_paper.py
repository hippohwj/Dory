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
    F6 task8-real-w30-h0.9-<model> real model latency: plain, 30 workers, h = 0.9,
                                  no added d (GPT-4o-mini and GPT-4o), against the
                                  simulated d range of F4
    M1 task8-mssql-2pl-d5         on SQL Server (lock-based SERIALIZABLE): average latency,
                                  h = 0.9, d = 5 s, 1-48 workers
    M2 task8-mssql-2pl-d5         on SQL Server: average latency, 30 workers, d = 5 s, h = 0-1
    M3 task8-mssql-occ-d5         M1 on SQL Server's memory-optimized tables (its optimistic
                                  protocol)
    M4 task8-mssql-occ-d5         M2 there
    M5 task8-mssql-2pl-ulock-d5   M1 with the seat rows read under update locks, 1-32 workers
    M6 task8-mssql-2pl-ulock-d5   M2 with them

M1 to M6 are drawn only when named: long-ssi, dory and dory-facts; plain was not
run there. long-ssi's legend entry says what the long transaction runs under
there: Long-2PL (two-phase locking) in M1, M2, M5 and M6, Long-OCC in M3 and M4.

From tau-bench/ (needs numpy and matplotlib):

    python plots/task8/plot_task8_paper.py [F1 ... F6] [M1 ... M6]

writes plots/task8/figures/<name>.pdf and .png, for the figures named (all
by default); F6 also writes figures/task8-real-latency.csv and prints it as
a markdown table.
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


def bar_figure(rows, groups, group_of, y, name, xlabel, ylabel, logy=False, ylim=None, methods=METHODS,
               legend_columns=2, labels=LABEL):
    fig, ax = plt.subplots(figsize=(10, 8))
    width = 0.8 / len(methods)
    indices = np.arange(len(groups))
    for i, m in enumerate(methods):
        by_group = {group_of(r): y(r) for r in rows if r["method"] == m}
        ax.bar(indices + (i - (len(methods) - 1) / 2) * width, [by_group[g] for g in groups], width,
               edgecolor="black", linewidth=lw, color=COLOR[m], label=labels[m])
    ax.set_xticks(indices)
    ax.set_xticklabels([f"{g:g}" for g in groups])
    if logy:
        ax.set_yscale("log")
    if ylim is not None:
        ax.set_ylim(*ylim)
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
# F6: a real model's call latency against the simulated d
# ============================================================

REAL = {"gpt-4o-mini": "task8-real-w30-h0.9-gpt-4o-mini", "gpt-4o": "task8-real-w30-h0.9-gpt-4o"}
MODEL_LABEL = {"gpt-4o-mini": "GPT-4o-mini", "gpt-4o": "GPT-4o"}
MODEL_COLOR = {"gpt-4o-mini": C["SKYS"], "gpt-4o": C["RED"]}
MODEL_HATCH = {"gpt-4o-mini": "", "gpt-4o": "////"}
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
    ax.axvspan(SIMULATED[0], SIMULATED[-1], color="lightgrey", alpha=0.5, zorder=0, linewidth=0)
    ax.axvline(D, color="black", linestyle="--", linewidth=2, zorder=1)
    ax.text(SIMULATED[0] * 1.08, 0.97, "Simulated d", fontsize=ticksize - 3, ha="left", va="top",
            color="dimgrey")
    ax.text(D * 0.93, 0.5, "d = 5 s", fontsize=ticksize - 3, ha="right", va="center", rotation=90,
            color="black")
    for m in REAL:
        s = np.sort([c["seconds"] for c in real_calls(m)])
        y = np.arange(1, len(s) + 1) / len(s)
        ax.step(np.r_[s[0], s], np.r_[0, y], where="post", color=MODEL_COLOR[m], linewidth=line_width,
                label=MODEL_LABEL[m], zorder=2)
    ax.set_xscale("log")
    ax.set_xlim(0.15, 12)
    seconds_axis(ax.xaxis, [0.25, 0.5, 1, 2, 4, 8])
    ax.set_ylim(0, 1.02)
    finish(ax, "LLM Call Latency (s)", "Fraction of Calls")
    legend_above(ax)
    save(fig, name)


def real_latency_stage(name: str) -> None:
    fig, ax = plt.subplots(figsize=(10, 8))
    width = 0.34
    indices = np.arange(len(STAGES))
    for i, m in enumerate(REAL):
        by_stage = [[c["seconds"] for c in real_calls(m) if c["stage"] == s] for s in STAGES]
        boxes = ax.boxplot(by_stage, positions=indices + (i - 0.5) * width * 1.15, widths=width,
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
    ax.set_ylim(0.2, 10)
    seconds_axis(ax.yaxis, [0.25, 0.5, 1, 2, 4, 8])
    ax.text(len(STAGES) - 0.45, D * 1.06, "d = 5 s", fontsize=ticksize - 3, ha="right", va="bottom")
    ax.set_xticks(indices)
    ax.set_xticklabels([STAGE_LABEL[s] for s in STAGES])
    ax.set_xlim(-0.6, len(STAGES) - 0.4)
    finish(ax, "LLM Call", "LLM Call Latency (s)")
    patches = [mpatches.Patch(facecolor=MODEL_COLOR[m], edgecolor="black", hatch=MODEL_HATCH[m],
                              label=MODEL_LABEL[m]) for m in REAL]
    legend_above(ax, handles=patches)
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
# The figures
# ============================================================

FIGURES = ["F1", "F2", "F3", "F4", "F5", "F6"]


# ============================================================
# M1 to M6: the SQL Server runs
# ============================================================

# Drawn only when named. A result directory holds both sweeps: per protocol,
# its directory, its part of the figures' names, the long transaction's
# legend entry, the names of its concurrency and skew figures, and the
# concurrency figure's workers (at h = 0.9).
MSSQL_FIGURES = ["M1", "M2", "M3", "M4", "M5", "M6"]
MSSQL_SETS = (
    ("task8-mssql-2pl-d5", "mssql", "Long-2PL", "M1", "M2", [1, 8, 16, 32, 48]),
    ("task8-mssql-occ-d5", "mssql-occ", "Long-OCC", "M3", "M4", [1, 8, 16, 32, 48]),
    ("task8-mssql-2pl-ulock-d5", "mssql-2pl-ulock", "Long-2PL", "M5", "M6", [1, 8, 16, 32]),
)
MSSQL_METHODS = ["long-ssi", "dory", "dory-facts"]
MSSQL_SKEW_WORKERS, MSSQL_HS = 30, [0, 0.25, 0.5, 0.75, 0.9, 1]


def mssql_figures(wanted: set[str]) -> None:
    """Average latency on SQL Server, by workers at h = 0.9 and by h at 30 workers."""

    wx = lambda r: int(r["workers"])  # noqa: E731
    for results, part, long_label, concurrency, skew_name, workers in MSSQL_SETS:
        if not wanted & {concurrency, skew_name}:
            continue
        rows = [r for r in sweep(results) if r["method"] in MSSQL_METHODS]
        style = dict(methods=MSSQL_METHODS, legend_columns=3, labels={**LABEL, "long-ssi": long_label})
        if concurrency in wanted:
            conc = [r for r in rows if h_of(r) == 0.9 and wx(r) in workers]
            bar_figure(conc, workers, wx, latency, f"task8-{part}-concurrency-latency",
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
        latency_breakdown_figure("task8-d5-v5-concurrency", [f"w{w}-h0.9" for w in workers],
                                 [str(w) for w in workers], "Number of Workers",
                                 "task8-concurrency-latency-breakdown")

    # F2: skew sweep at 30 workers.
    if "F2" in wanted:
        skew = sweep("task8-d5-v5-skew")
        hs = [0, 0.25, 0.5, 0.75, 0.9, 1]
        line_figure(skew, h_of, throughput, "task8-skew-throughput", "Hotspot Share (h)",
                    "Throughput (Tasks/min)", xticks=hs, logy=True)
        line_figure(skew, h_of, latency, "task8-skew-latency", "Hotspot Share (h)",
                    "Avg Latency (s)", xticks=hs)
        line_figure(skew, h_of, calls, "task8-skew-llm-calls", "Hotspot Share (h)",
                    "LLM Calls per Task", xticks=hs)

    # F3: where long-ssi's and dory's time goes in the skew sweep.
    if "F3" in wanted:
        skew_hs = ["0", "0.25", "0.5", "0.75", "0.9", "1"]
        latency_breakdown_figure("task8-d5-v5-skew", [f"w30-h{h}" for h in skew_hs], skew_hs,
                                 "Hotspot Share (h)", "task8-skew-latency-breakdown")

    # F4: reasoning-time sweep at 30 workers and h = 0.9, with the skew sweep's
    # h = 0.9 run as d = 5 s (same requests: 79 of 90 to the hot date).
    if "F4" in wanted:
        skew = sweep("task8-d5-v5-skew")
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
    if "F5" in wanted:
        three = sweep("task8-v5-3call-skew-w20")
        groups = [0, 0.5, 0.75]
        bar_figure(three, groups, h_of, throughput, "task8-3call-throughput", "Hotspot Share (h)",
                   "Throughput (Tasks/min)", logy=True, ylim=(1, 100))
        bar_figure(three, groups, h_of, latency, "task8-3call-latency", "Hotspot Share (h)",
                   "Avg Latency (s)")
        bar_figure(three, groups, h_of, calls, "task8-3call-llm-calls", "Hotspot Share (h)",
                   "LLM Calls per Task")


if __name__ == "__main__":
    unknown = set(sys.argv[1:]) - set(FIGURES) - set(MSSQL_FIGURES)
    if unknown:
        raise SystemExit(f"unknown figures {sorted(unknown)}; expected some of {FIGURES}")
    main(set(sys.argv[1:]) or set(FIGURES))
