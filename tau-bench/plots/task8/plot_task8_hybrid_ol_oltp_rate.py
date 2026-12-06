#!/usr/bin/env python3
"""
hybrid-ol, the OLTP transactions' own capacity: the transactions alone,
open loop, in one run whose arrival rate rises a level at a time (the
stage hybrid-ol-oltp-rate of task8_hybrid_ol_compare: no request,
hotspot:0.8, so 80% of the transactions want one row; 150 to 3600
transactions a second in steps of 150, 10 s a level; commits that do
not wait for the log's flush). One figure: the transactions done in a
level against the level's arrival rate, a line for each database.

It reads the `oltp` command's oltp_alone.jsonl in

    results/hybrid-ol-oltp-rate-pg                PostgreSQL (SSI)
    results/hybrid-ol-oltp-rate-mssql-2pl-ulock   SQL Server, the seat rows read under update locks (2PL)
    results/hybrid-ol-oltp-rate-mssql-occ         SQL Server, memory-optimized tables (OCC)

and draws a line for each directory that exists (its last run with a
ramp):

    task8-hybrid-ol-oltp-rate      the transactions that ended in a level (committed or skipped), a
                                   second, against the arrival rate asked for in it. A transaction
                                   that waited counts in the level it ran in, however long it
                                   waited, and what is queued at a level's end goes on into the
                                   next. Each line's name and its highest point's number stand at
                                   the line's right end
    task8-hybrid-ol-oltp-rate.csv  the numbers behind it, per database and level: the level's begin,
                                   the rate asked for, the transactions that arrived and those done,
                                   a second, those that failed, and the first two on the row with
                                   the most arrivals

The panel is the timeline figure's: a light grid, thin lines with open
markers, no legend box, the names in the lines' colors and the numbers
in the frame's ink; a line's highest point is filled. With one database
the line is drawn in the frame's ink and has no name, since it is no
method's.

From tau-bench/ (needs numpy and matplotlib):

    python plots/task8/plot_task8_hybrid_ol_oltp_rate.py [--results DIRECTORY]
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matplotlib.ticker  # noqa: E402
import plot_task8_paper as paper  # noqa: E402
from plot_task8_paper import plt  # noqa: E402

PREFIX = "hybrid-ol-oltp-rate-"
INK = "#333333"  # the frame, the numbers and, with one database, its line
GRID = "#E6E6E6"
# A result set: the directory's ending, the line's name, and its color and marker when there are several.
SETS = (
    ("pg", "PostgreSQL (SSI)", paper.C["PURPLE"], "o"),
    ("mssql-2pl-ulock", "SQL Server (2PL)", paper.C["RED"], "v"),
    ("mssql-occ", "SQL Server (OCC)", paper.C["SKYS"], "X"),
)
PANEL = (8.6, 4.6)  # inches
SIZE = {"axis": 17, "tick": 14, "name": 15, "number": 13}
NAME = "task8-hybrid-ol-oltp-rate"


def read(directory: Path) -> dict | None:
    """
    A directory's last OLTP-alone run with a ramp: its policy, a level's
    seconds and its levels, a second.
    """

    found = None
    for text in (directory / "oltp_alone.jsonl").read_text().splitlines():
        line = json.loads(text)
        if line.get("ramp"):
            found = line
    if found is None:
        return None
    each = found["ramp"]["seconds"]
    return {
        "policy": found["policy"],
        "seconds": each,
        "valid": found["valid"],
        "problems": found["problems"],
        "levels": [
            {
                "second": level["second"],
                "rate": level["rate"],
                "failed": level["failed"],
                **{name: level[name] / each for name in ("arrived", "done", "hot_arrived", "hot_done")},
            }
            for level in found["ramp"]["levels"]
        ],
    }


def plain(value: float, _=None) -> str:
    """A tick without 10^n or a thousands mark: 500, 1k, 2.5k."""

    return f"{value / 1000:g}k" if value >= 1000 else f"{value:g}"


def step_of(span: float) -> float:
    """A round tick step that gives an axis of this span about six ticks."""

    for step in (50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000):
        if span / step <= 7:
            return step
    return 20000


def panel(lines: list[dict], right: float, top: float):
    """The figure and its axes: the arrival rate to `right`, the transactions done to `top`."""

    fig, ax = plt.subplots(figsize=PANEL)
    ax.set_xlim(0, right)
    ax.set_ylim(0, top)
    ax.xaxis.set_major_locator(matplotlib.ticker.MultipleLocator(step_of(right)))
    ax.yaxis.set_major_locator(matplotlib.ticker.MultipleLocator(step_of(top)))
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(plain))
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(plain))
    each = lines[0]["seconds"]
    rise = lines[0]["levels"][1]["rate"] - lines[0]["levels"][0]["rate"] if len(lines[0]["levels"]) > 1 else 0
    ax.set_xlabel(f"OLTP arrival rate [txns/s], +{rise:g} every {each:g} s", fontsize=SIZE["axis"])
    ax.set_ylabel("OLTP completed [txns/s]", fontsize=SIZE["axis"])
    ax.tick_params(axis="both", labelsize=SIZE["tick"])
    ax.grid(True, color=GRID, linewidth=1.0)
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_color(INK)
        spine.set_linewidth(1.2)
    return fig, ax


def curve(ax, line: dict, several: bool) -> tuple[dict, dict]:
    """A line with its highest point filled; returns that level and the line's look."""

    levels = line["levels"]
    look = {"color": line["color"] if several else INK, "marker": line["marker"], "markeredgewidth": 1.6}
    ax.plot([level["rate"] for level in levels], [level["done"] for level in levels], markersize=6.5, linewidth=1.8,
            markerfacecolor="white", zorder=3, **look)
    best = max(levels, key=lambda level: level["done"])
    ax.plot([best["rate"]], [best["done"]], markersize=8.5, linestyle="none", zorder=4, **look)
    return best, look


def figure(lines: list[dict], name: str) -> None:
    """The transactions done in each level; the names and the numbers at the lines' right ends."""

    several = len(lines) > 1
    right = max(level["rate"] for line in lines for level in line["levels"]) * 1.04
    top = max(level["done"] for line in lines for level in line["levels"]) * 1.3  # room for the names
    fig, ax = panel(lines, right, top)
    # Only the lowest of several lines has its name under it; the others over them.
    ends = sorted(lines, key=lambda line: line["levels"][-1]["done"], reverse=True)
    for line in lines:
        levels = line["levels"]
        best, look = curve(ax, line, several)
        place = ends.index(line)
        over = not several or line is not ends[-1]
        above = ends[place - 1]["levels"] if place else None  # the next line up at the right end
        texts = [(f"max {best['done']:.0f}/s", INK, SIZE["number"])]
        if several:  # with one database the axis names the line
            texts.append((line["database"], look["color"], SIZE["name"]))
        if not over:
            texts.reverse()
        # The texts end at the line's last level, or further left where the line above leaves them room, clear
        # of the stretch of the line they stand beside.
        needed = (7.0 + sum(size * 1.25 for _, _, size in texts) + 6.0) * top / (PANEL[1] * 72 * 0.78)
        anchor = None
        for end in range(len(levels) - 1, max(len(levels) - 10, 0), -1):
            stretch = [n for n in range(end + 1) if levels[n]["rate"] >= levels[end]["rate"] - 0.36 * right]
            beside = [levels[n]["done"] for n in stretch]
            at = (levels[end]["rate"], max(beside) if over else min(beside))
            anchor = anchor or at
            if not over or above is None or min(above[n]["done"] for n in stretch) - max(beside) >= needed:
                anchor = at
                break
        offset = 7.0
        for text, ink, size in texts:
            ax.annotate(text, anchor, xytext=(0, offset if over else -offset), textcoords="offset points",
                        ha="right", va="bottom" if over else "top", color=ink, fontsize=size, zorder=5)
            offset += size * 1.25
    paper.save(fig, name)


def table(lines: list[dict], name: str) -> None:
    with open(paper.OUT / f"{name}.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["database", "policy", "from_second", "arrival_rate_txns_per_s", "arrived_txns_per_s",
                         "done_txns_per_s", "failed", "hot_row_arrived_txns_per_s", "hot_row_done_txns_per_s"])
        for line in lines:
            for level in line["levels"]:
                writer.writerow([line["database"], line["policy"], f"{level['second']:g}", f"{level['rate']:g}",
                                 f"{level['arrived']:.1f}", f"{level['done']:.1f}", level["failed"],
                                 f"{level['hot_arrived']:.1f}", f"{level['hot_done']:.1f}"])
    print(f"wrote figures/{name}.csv")


def main() -> None:
    parser = argparse.ArgumentParser(description="hybrid-ol: the OLTP transactions alone at a rising arrival rate")
    parser.add_argument("--results", type=Path, default=paper.RESULTS,
                        help="the directory that holds the result sets (default: tau-bench/results)")
    args = parser.parse_args()
    paper.OUT.mkdir(parents=True, exist_ok=True)
    lines = []
    for ending, database, color, marker in SETS:
        directory = args.results / (PREFIX + ending)
        if not (directory / "oltp_alone.jsonl").exists():
            continue
        ran = read(directory)
        if ran is None:
            continue
        lines.append({"database": database, "color": color, "marker": marker, **ran})
        best = max(ran["levels"], key=lambda level: level["done"])
        print(f"  {database} ({ran['policy']}, a level {ran['seconds']:g} s"
              + ("" if ran["valid"] else "; INVALID: " + "; ".join(ran["problems"]))
              + f"): most done {best['done']:.0f}/s at {best['rate']:g}/s")
        for level in ran["levels"]:
            print(f"    {level['rate']:6g}/s  arrived {level['arrived']:7.1f}/s  done {level['done']:7.1f}/s"
                  f"  failed {level['failed']:4d}  hot row {level['hot_arrived']:7.1f}/s -> done"
                  f" {level['hot_done']:6.1f}/s")
    if not lines:
        print(f"no run with a ramp in {args.results / (PREFIX + SETS[0][0])}")
        return
    figure(lines, NAME)
    table(lines, NAME)


if __name__ == "__main__":
    main()
