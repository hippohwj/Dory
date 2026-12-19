#!/usr/bin/env python3
"""
The hybrid experiment's figures for the Dory paper (F12): hybrid-ol's cross
of five points with no price change, hotspot 0.8 and model calls of 3 s (the
sets results/hybrid-ol-cross-m50-0-50-d3-..., found and chosen as
plot_task8_hybrid_ol_cross.py finds and chooses them). The lines and points
are drawn the way that script draws its figures (the user's choice of
2026-12-14, who liked them better than plot_task8_paper.py's thick lines and
filled markers here): thin lines, hollow markers, a light grid, the names
above the panel. The two throughputs against a rate are grouped bars (the
user: what is a bar chart stays one) in that look: a bar is outlined in its
line's color and filled with a lighter tone of it. No title: the paper's
captions number the panels. No reference for what a load does alone (the
user: not needed).

Five lines, the user's choice (Plain is not drawn):

    Long-SSI          PostgreSQL, one long SERIALIZABLE transaction
    Long-2PL          SQL Server, lock-based, the seat rows read under update locks
    Long-OCC          SQL Server, memory-optimized tables
    Long-OCC + Cache  the same with a prompt cache and dory-facts' facts (the cross's
                      Long-OCC-prompt-cache), in a color of its own and with an x for its
                      points (the user: a new color, no hatching; an x)
    Dory              dory-facts on SQL Server as for Long-2PL (the cross's dory(2PL))

A booking request is an agent's task here. One panel per file, each 6.0 x
4.7 in with its plot at the same place, so that four line up in a row of
the paper's width and keep readable names (the cross's panels are larger).
What a panel holds fixed, and in (d) which line is solid, are not written in
the panel: the paper's captions under the panels say them (the user's word):

    task8-hybrid-ol-paper-agent-throughput  (a) the A-line (tasks at 4 a minute): the tasks
                                            completed a minute against the OLTP arrival rate,
                                            grouped bars
    task8-hybrid-ol-paper-oltp-latency      (b) the T-line (OLTP at 700 a second): the average
                                            latency of the OLTP transactions done in the measured
                                            time against the tasks' arrival rate (the P95 is not
                                            drawn, the user's word: it lies under the average
                                            where a few transactions in a hundred wait a second;
                                            the table has it). A point where the backlog grows
                                            is drawn like any other (the user: no mark for it),
                                            though its latency is no steady value: the table's
                                            oltp_backlog column says which points those are
                                            (the sweep's rule: the backlog's growth a second
                                            above 5% of the arrival rate)
    task8-hybrid-ol-paper-oltp-throughput   (c) the T-line: the OLTP transactions done a second
                                            against the tasks' arrival rate, grouped bars
    task8-hybrid-ol-paper-plane             (d) the five points by what was measured, the OLTP
                                            transactions done a second across and the tasks
                                            completed a minute up, as the cross's Figure 4: the
                                            A-line solid, the T-line dashed, the centre filled
    task8-hybrid-ol-paper.csv               the numbers behind them, a row a line and point
    task8-hybrid-ol-paper-llm-calls.csv     the LLM cost table, a row a line over the five
                                            points: the tasks that ended in the measured time,
                                            those of them booked, their model calls (a prompt
                                            cache's answers are not calls), the calls a task
                                            and a booked task, and the latter over Dory's

From tau-bench/ (needs numpy and matplotlib):

    python plots/task8/plot_task8_hybrid_ol_paper.py [--results DIRECTORY]
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matplotlib.colors  # noqa: E402
import matplotlib.lines as mlines  # noqa: E402
import matplotlib.patches as mpatches  # noqa: E402
import matplotlib.ticker  # noqa: E402
import plot_task8_hybrid_ol_cross as cross  # noqa: E402
import plot_task8_paper as paper  # noqa: E402
from plot_task8_hybrid_ol_oltp_sweep import BACKLOG_GROWS  # noqa: E402
from plot_task8_paper import plt  # noqa: E402

MIX, MODEL_SECONDS = "50-0-50", "3"  # the cross's sets this draws: no price change, model calls of 3 s
NAME = "task8-hybrid-ol-paper"
# A line: its name in the paper and the cross's line it is (the set's ending, the method, the cross's name, color
# and marker).
LINES = (
    ("Long-SSI", cross.LINES[1]),
    ("Long-2PL", cross.LINES[2]),
    ("Long-OCC", cross.LINES[3]),
    ("Long-OCC + Cache", cross.CACHED_LINES[2]),
    ("Dory", cross.LINES[4]),
)
NAMES = [name for name, _ in LINES]
CACHE = "Long-OCC + Cache"
# The cross's colors and markers, but for the prompt-cache line: a dark gold (the warm hue the other four leave
# free, so it stays apart from each of them, also for red-green color-blind readers) and an x (the user's choice;
# an x has no face, so it is drawn the same at the centre of (d)).
COLOR = {name: of[3] for name, of in LINES} | {CACHE: "#B7950B"}
MARKER = {name: of[4] for name, of in LINES} | {CACHE: "x"}
STROKE = {name: 1.6 for name, _ in LINES} | {CACHE: 2.2}  # a marker's edge; the x is all edge
DORY = "Dory"
A_LINE, T_LINE = cross.A_LINE, cross.T_LINE
RATES = {name: (requests, oltp) for name, requests, oltp in cross.CROSS}  # a point's tasks a minute, OLTP a second
INK, SIZE = cross.INK, cross.SIZE  # the cross's frame color and sizes
PANEL = (6.0, 4.7)  # inches, the names above the plot included: every panel the same, so that four line up in a row
PLOT = (0.19, 0.154, 0.775, 0.654)  # the plot in its panel: left, bottom, width, height
T_DASHES = (0, (4, 3))  # in (d) the T-line
TINT = 0.5  # a bar's fill: its line's color, this much of the way to white
COLUMNS = [
    "line", "point", "tasks_per_min", "oltp_per_s", "tasks_completed_per_min", "tasks_timed_out_share",
    "oltp_done_per_s", "oltp_latency_mean_ms", "oltp_latency_p95_ms", "oltp_backlog_growth_per_s", "oltp_backlog",
    "tasks_ended", "tasks_booked", "llm_calls", "run_id",
]
CALLS_COLUMNS = ["line", "tasks_ended", "tasks_booked", "llm_calls", "llm_calls_per_task",
                 "llm_calls_per_booked_task", "over_dory"]


# ============================================================
# The runs
# ============================================================

def runs(results: Path) -> dict[tuple[str, str], dict]:
    """What a line measured at a point: of a line's runs at a point the cross's choice, the last repetition."""

    chosen: dict[tuple[str, str], tuple] = {}
    for directory, repetition, ending, cpus, procedures in cross.directories(results):
        requests: dict[str, list[dict]] = {}
        for text in (directory / "requests.jsonl").read_text().splitlines():
            request = json.loads(text)
            requests.setdefault(request["run_id"], []).append(request)
        for text in (directory / "runs.jsonl").read_text().splitlines():
            run = json.loads(text)
            if not run.get("measured") or cross.point_of(run) is None:
                continue
            for name, (of_set, method, *_) in LINES:
                if (of_set, method) == (ending, run["method"]):
                    key, rank = (name, cross.point_of(run)), (repetition, procedures, cpus)
                    if key not in chosen or rank >= chosen[key][0]:
                        chosen[key] = (rank, run, requests[run["run_id"]])
    return {key: measured(key, run, records) for key, (_, run, records) in chosen.items()}


def measured(key: tuple[str, str], run: dict, records: list[dict]) -> dict:
    """A run's numbers in its measured time; the LLM calls as plot_task8_hybrid_ol_cross.row_of counts them."""

    window = run["measured"]
    requests, oltp = window["requests"], window["oltp"]
    ended = [record for record in records if window["begin"] <= record["end"] < window["end"]]
    growth = oltp["backlog"]["growth_per_second"]
    if not run["valid"]:
        print(f"  {key[0]} {key[1]}: the run {run['run_id']} is INVALID")
    return {
        "line": key[0],
        "point": key[1],
        "tasks_per_min": RATES[key[1]][0],
        "oltp_per_s": RATES[key[1]][1],
        "tasks_completed_per_min": requests["completed_per_minute"],
        "tasks_timed_out_share": requests["timed_out_share"],
        "oltp_done_per_s": oltp["done_per_second"],
        "oltp_latency_mean_ms": oltp["done_latency_ms"]["mean"],
        "oltp_latency_p95_ms": oltp["done_latency_ms"]["p95"],
        "oltp_backlog_growth_per_s": growth,
        "oltp_backlog": growth > BACKLOG_GROWS * oltp["arrived_per_second"],
        "tasks_ended": len(ended),
        "tasks_booked": sum(record["outcome"] == "booked" for record in ended),
        "llm_calls": sum(sum((record.get("reasoning") or {}).values()) for record in ended),
        "run_id": run["run_id"],
    }


# ============================================================
# The tables
# ============================================================

def tables(data: dict[tuple[str, str], dict]) -> list[dict]:
    """Write the numbers behind the figures and the LLM cost table; return the latter's rows."""

    with open(paper.OUT / f"{NAME}.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for name in NAMES:
            for point, _, _ in cross.CROSS:
                if (name, point) in data:
                    writer.writerow(data[(name, point)])
    print(f"wrote figures/{NAME}.csv")
    rows = []
    for name in NAMES:
        of_line = [row for (line, _), row in data.items() if line == name]
        ended, booked, calls = (sum(row[key] for row in of_line)
                                for key in ("tasks_ended", "tasks_booked", "llm_calls"))
        rows.append({"line": name, "tasks_ended": ended, "tasks_booked": booked, "llm_calls": calls,
                     "llm_calls_per_task": calls / ended if ended else None,
                     "llm_calls_per_booked_task": calls / booked if booked else None})
    dory = next(row for row in rows if row["line"] == DORY)["llm_calls_per_booked_task"]
    for row in rows:
        each = row["llm_calls_per_booked_task"]
        row["over_dory"] = each / dory if each and dory else None
    with open(paper.OUT / f"{NAME}-llm-calls.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CALLS_COLUMNS)
        writer.writeheader()
        writer.writerows({key: round(value, 2) if isinstance(value, float) else value for key, value in row.items()}
                         for row in rows)
    print(f"wrote figures/{NAME}-llm-calls.csv")
    print("| Method | Booked / ended tasks | LLM calls per task | LLM calls per booked task | vs. Dory |")
    print("| --- | --- | --- | --- | --- |")
    for row in rows:
        each, over = row["llm_calls_per_booked_task"], row["over_dory"]
        print(f"| {row['line']} | {row['tasks_booked']} / {row['tasks_ended']} | {row['llm_calls_per_task']:.1f} | "
              + ("none booked" if each is None else f"{each:.1f}") + " | " + ("-" if over is None else f"{over:.1f}x")
              + " |")
    return rows


# ============================================================
# The figures
# ============================================================

def panel():
    """A figure of the panels' one size with its plot at the panels' one place."""

    fig = plt.figure(figsize=PANEL)
    return fig, fig.add_axes(PLOT)


def save(fig, name: str) -> None:
    """Write the panel as it is, not cropped to its ink (paper.save crops): the four keep one size."""

    fig.savefig(paper.OUT / f"{name}.pdf")
    fig.savefig(paper.OUT / f"{name}.png", dpi=110)
    plt.close(fig)
    print(f"wrote figures/{name}.pdf and .png")


def draw(ax, name: str, xs: list[float], ys: list[float], size: float = 7.5, filled: list[bool] | None = None,
         dashes="-") -> None:
    """A line as the cross draws it: thin, with hollow markers (filled: the points drawn full)."""

    ax.plot(xs, ys, color=COLOR[name], linewidth=1.8, zorder=2, clip_on=False, linestyle=dashes)
    for x, y, full in zip(xs, ys, filled or [False] * len(xs)):
        ax.plot([x], [y], color=COLOR[name], marker=MARKER[name], markersize=size, linestyle="none",
                markerfacecolor=COLOR[name] if full else "white", markeredgewidth=STROKE[name], zorder=3,
                clip_on=False)


def tint(name: str) -> tuple:
    """A bar's fill: a lighter tone of its line's color."""

    return tuple(part + (1.0 - part) * TINT for part in matplotlib.colors.to_rgb(COLOR[name]))


def names_above(fig, ax, bars: bool = False) -> None:
    """The lines' names above the plot, two rows of three with Long-OCC above its prompt-cache line. What a panel
    holds fixed is not written in it: the paper's captions under the panels say it (the user's choice)."""

    handles = [mpatches.Patch(facecolor=tint(name), edgecolor=COLOR[name], linewidth=1.6, label=name) if bars else
               mlines.Line2D([], [], color=COLOR[name], marker=MARKER[name], markersize=7.5, linewidth=1.8,
                             markerfacecolor="white", markeredgewidth=STROKE[name], label=name)
               for name in NAMES]
    box = ax.get_position()
    fig.legend(handles=handles, fontsize=SIZE["name"] - 1, loc="lower center", ncol=3, frameon=False,
               bbox_to_anchor=((box.x0 + box.x1) / 2, box.y1), borderaxespad=0.3, columnspacing=0.7,
               handletextpad=0.4, handlelength=1.4 if bars else 2.2)


def rate_bars(data: dict, points: tuple, across: int, key: str, top: float, xlabel: str, ylabel: str,
              name: str) -> None:
    """A measured rate at a line's points against the rate asked for, grouped bars, one per line: the axis goes
    to `top`, the rate at which the measured load arrives, and a little above it. A 0 is written where a bar
    has no height."""

    fig, ax = panel()
    cross.axes(ax, xlabel, ylabel)
    ax.grid(False, axis="x")
    slot = 0.8 / len(NAMES)
    for number, line in enumerate(NAMES):
        for group, point in enumerate(points):
            x, value = group + (number - (len(NAMES) - 1) / 2) * slot, data[(line, point)][key]
            ax.bar(x, value, slot * 0.8, color=tint(line), edgecolor=COLOR[line], linewidth=1.6, zorder=3)
            if value == 0:
                ax.text(x, top * 0.012, "0", ha="center", va="bottom", fontsize=SIZE["number"], color=INK, zorder=4)
    ax.set_xticks(range(len(points)))
    ax.set_xticklabels([f"{RATES[point][across]:g}" for point in points])
    ax.set_xlim(-0.55, len(points) - 0.45)
    ax.set_ylim(0, top * 1.12)
    names_above(fig, ax, bars=True)
    save(fig, name)


def time_of(value: float, _=None) -> str:
    """A latency axis's label: milliseconds below a second, seconds from there on."""

    return f"{value / 1000:g} s" if value >= 1000 else f"{value:g} ms"


def oltp_latency(data: dict) -> None:
    """(b) The T-line: the OLTP transactions' average latency against the tasks' arrival rate."""

    fig, ax = panel()
    cross.axes(ax, "Agent arrival rate (tasks/min)", "OLTP average latency")
    xs = [RATES[point][0] for point in T_LINE]
    step = xs[1] - xs[0]
    for line in NAMES:
        ys = [data[(line, point)]["oltp_latency_mean_ms"] for point in T_LINE]
        draw(ax, line, xs, ys)
    ax.set_yscale("log")
    ax.set_ylim(0.5, 150_000)
    ax.yaxis.set_major_locator(matplotlib.ticker.FixedLocator([1, 10, 100, 1000, 10000, 100000]))
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(time_of))
    ax.yaxis.set_minor_locator(matplotlib.ticker.NullLocator())
    ax.set_xticks(xs)
    ax.set_xlim(xs[0] - step / 2, xs[-1] + step / 2)
    names_above(fig, ax)
    save(fig, f"{NAME}-oltp-latency")


def plane(data: dict) -> None:
    """(d) The five points by what was measured, as the cross's Figure 4: the OLTP transactions done a second
    across, the tasks completed a minute up; the A-line solid, the T-line dashed, the centre filled."""

    fig, ax = panel()
    for line in NAMES:
        at = {point: (data[(line, point)]["oltp_done_per_s"], data[(line, point)]["tasks_completed_per_min"])
              for point in RATES}
        for points, dashes in ((A_LINE, "-"), (T_LINE, T_DASHES)):
            ax.plot(*zip(*[at[point] for point in points]), color=COLOR[line], linewidth=1.8, linestyle=dashes,
                    zorder=2)
        for point, (x, y) in at.items():
            draw(ax, line, [x], [y], size=8.5, filled=[point == cross.CENTRE], dashes="none")
    ax.set_xlim(0, max(oltp for _, oltp in RATES.values()) * 1.06)
    ax.set_ylim(0, max(tasks for tasks, _ in RATES.values()) * 1.08)
    cross.axes(ax, "OLTP throughput (txn/s)", "Agent throughput (tasks/min)")
    names_above(fig, ax)
    save(fig, f"{NAME}-plane")


def main() -> None:
    parser = argparse.ArgumentParser(description="hybrid-ol: the cross of five points, the paper's four panels")
    parser.add_argument("--results", type=Path, default=paper.RESULTS,
                        help="the directory that holds the result sets (default: tau-bench/results)")
    args = parser.parse_args()
    cross.of_sets(None, MIX, MODEL_SECONDS)
    data = runs(args.results)
    missing = [(name, point) for name in NAMES for point in RATES if (name, point) not in data]
    if missing:
        print(f"no run in {args.results} for: " + ", ".join(f"{name} {point}" for name, point in missing))
        return
    paper.OUT.mkdir(parents=True, exist_ok=True)
    tables(data)
    rate_bars(data, A_LINE, 1, "tasks_completed_per_min", RATES[A_LINE[0]][0], "OLTP arrival rate (txn/s)",
              "Agent throughput (tasks/min)", f"{NAME}-agent-throughput")
    oltp_latency(data)
    rate_bars(data, T_LINE, 0, "oltp_done_per_s", RATES[T_LINE[0]][1], "Agent arrival rate (tasks/min)",
              "OLTP throughput (txn/s)", f"{NAME}-oltp-throughput")
    plane(data)

if __name__ == "__main__":
    main()
