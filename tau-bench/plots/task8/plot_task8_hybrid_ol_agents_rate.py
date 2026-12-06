#!/usr/bin/env python3
"""
hybrid-ol, the booking requests' own capacity: the requests alone, open
loop, in one run whose arrival rate rises a level at a time (the stage
hybrid-ol-agents-rate of task8_hybrid_ol_compare: no OLTP transaction
beside them, hotspot:0.8, so 80% of the requests want one date; 0.05 to
0.4 requests a second in steps of 0.05, 3 to 24 a minute, 80 s a level;
d 5 s, so a request takes 20 s without conflicts; commits that do not
wait for the log's flush). One figure: the requests completed in a level
against the level's arrival rate, a line for each method.

It reads the `run` command's runs.jsonl, a line for each method that a
directory has a run on a ramp of (its last):

    Plain     results/hybrid-ol-agents-rate-pg               PostgreSQL, no transaction around
                                                             the request
    Long-SSI  results/hybrid-ol-agents-rate-pg               PostgreSQL, one SERIALIZABLE
                                                             transaction around the request
    Long-2PL  results/hybrid-ol-agents-rate-mssql-2pl-ulock  SQL Server, lock-based, the seat rows
                                                             read under update locks
    Long-OCC  results/hybrid-ol-agents-rate-mssql-occ        SQL Server, memory-optimized tables

and writes

    task8-hybrid-ol-agents-rate      the requests that completed in a level (booked or rejected), a
                                     minute, against the arrival rate asked for in it. A request
                                     counts in the level it ended in, and what is still running at a
                                     level's end goes on into the next; a request that times out is
                                     not completed. Each line's name and its highest point's number
                                     stand to the right of the line's end
    task8-hybrid-ol-agents-rate.csv  the numbers behind it, per method and level: the level's begin,
                                     the rate asked for, the requests that arrived, completed,
                                     booked, timed out and failed in it, those still running at its
                                     end, and the first two on the date most requests want

The panel is the OLTP figure's (plot_task8_hybrid_ol_oltp_rate.py): a
light grid, thin lines with open markers, no legend box, the names in
the lines' colors and the numbers in the frame's ink; a line's highest
point is filled. The methods' colors and markers are the timeline
figure's; Long-OCC's line is dashed, because it lies on Long-SSI's for
most of the ramp.

From tau-bench/ (needs numpy and matplotlib):

    python plots/task8/plot_task8_hybrid_ol_agents_rate.py [--results DIRECTORY]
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
from matplotlib.offsetbox import AnnotationBbox, HPacker, TextArea  # noqa: E402
import plot_task8_paper as paper  # noqa: E402
from plot_task8_paper import plt  # noqa: E402

PREFIX = "hybrid-ol-agents-rate-"
INK = "#333333"  # the frame and the numbers
GRID = "#E6E6E6"
# A line: the result set's ending, the method run there, the line's name, color, marker and dashes. Long-OCC
# is dashed and drawn last: it lies on Long-SSI for most of the ramp, and a solid line would hide that one.
LINES = (
    ("pg", "plain", "Plain", paper.COLOR["plain"], paper.MARKER["plain"], "-"),
    ("pg", "long-ssi", "Long-SSI", paper.COLOR["long-ssi"], paper.MARKER["long-ssi"], "-"),
    ("mssql-2pl-ulock", "long-ssi", "Long-2PL", paper.C["RED"], "v", "-"),
    ("mssql-occ", "long-ssi", "Long-OCC", paper.C["SKYS"], "X", (0, (4, 3))),
)
PANEL = (8.6, 4.6)  # inches
SIZE = {"axis": 17, "tick": 14, "name": 15, "number": 13}
NAME = "task8-hybrid-ol-agents-rate"
COUNTS = ("arrived", "completed", "booked", "timed_out", "failed", "in_progress", "hot_arrived", "hot_completed")


def read(directory: Path, method: str) -> dict | None:
    """
    A directory's last run of the method on a ramp: its policy, a level's
    seconds and its levels, the rates and the completed requests a minute.
    """

    found = None
    for text in (directory / "runs.jsonl").read_text().splitlines():
        line = json.loads(text)
        if line["method"] == method and (line.get("ramp") or {}).get("levels"):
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
                "rate": level["rate"] * 60,
                "done": level["completed"] / each * 60,
                **{name: level[name] for name in COUNTS},
            }
            for level in found["ramp"]["levels"]
        ],
    }


def step_of(span: float) -> float:
    """A round tick step that gives an axis of this span about six ticks."""

    for step in (1, 2, 3, 6, 12, 30, 60, 120):
        if span / step <= 7:
            return step
    return 300


def spread(wanted: list[float], gap: float) -> list[float]:
    """
    Heights for labels that want the ascending heights `wanted` and need
    `gap` between neighbours: as near the wanted ones as that allows (the
    least squares, by pooling the neighbours that touch).
    """

    blocks: list[list[float]] = []  # the sum and the count of a pool's wanted heights, less its labels' gaps
    for number, height in enumerate(wanted):
        blocks.append([height - number * gap, 1])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
            total, count = blocks.pop()
            blocks[-1][0] += total
            blocks[-1][1] += count
    placed: list[float] = []
    for total, count in blocks:
        first = len(placed)
        placed += [total / count + (first + n) * gap for n in range(int(count))]
    return placed


def panel(lines: list[dict], right: float, top: float):
    """The figure and its axes: the arrival rate to `right`, the requests completed to `top`."""

    fig, ax = plt.subplots(figsize=PANEL)
    ax.set_xlim(0, right)
    ax.set_ylim(0, top)
    rates = [level["rate"] for level in lines[0]["levels"]]
    rise = rates[1] - rates[0] if len(rates) > 1 else 0
    ax.xaxis.set_major_locator(matplotlib.ticker.MultipleLocator(rise if 0 < right / rise <= 9 else step_of(right)))
    ax.yaxis.set_major_locator(matplotlib.ticker.MultipleLocator(step_of(top)))
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda value, _: f"{value:g}"))
    each = lines[0]["seconds"]
    ax.set_xlabel(f"Booking task arrival rate [tasks/min], +{rise:g} every {each:g} s", fontsize=SIZE["axis"])
    ax.set_ylabel("Completed [tasks/min]", fontsize=SIZE["axis"])
    ax.tick_params(axis="both", labelsize=SIZE["tick"])
    ax.grid(True, color=GRID, linewidth=1.0)
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_color(INK)
        spine.set_linewidth(1.2)
    return fig, ax


def curve(ax, line: dict) -> dict:
    """A line with its highest point filled; returns that level."""

    levels = line["levels"]
    look = {"color": line["color"], "marker": line["marker"], "markeredgewidth": 1.6}
    ax.plot([level["rate"] for level in levels], [level["done"] for level in levels], markersize=6.5, linewidth=1.8,
            markerfacecolor="white", zorder=3, clip_on=False, linestyle=line["dashes"], **look)
    best = max(levels, key=lambda level: level["done"])
    ax.plot([best["rate"]], [best["done"]], markersize=8.5, linestyle="none", zorder=4, clip_on=False, **look)
    return best


def figure(lines: list[dict], name: str) -> None:
    """The requests completed in each level; the names and the numbers to the right of the lines' ends."""

    right = max(level["rate"] for line in lines for level in line["levels"])
    top = max(level["done"] for line in lines for level in line["levels"]) * 1.08
    top = max(top, right)  # the two axes have one unit, so a line that keeps up is the diagonal
    fig, ax = panel(lines, right, top)
    best = {line["name"]: curve(ax, line) for line in lines}
    # A label stands beside its line's end, or as near it as the labels of the lines that end close by allow.
    points = ax.get_position().height * fig.get_figheight() * 72 / top  # of the page, a task a minute
    ends = sorted(lines, key=lambda line: line["levels"][-1]["done"])
    heights = spread([line["levels"][-1]["done"] for line in ends], SIZE["name"] * 1.45 / points)
    for line, height in zip(ends, heights):
        end = line["levels"][-1]
        texts = HPacker(
            children=[
                TextArea(line["name"], textprops={"color": line["color"], "fontsize": SIZE["name"]}),
                TextArea(f"max {best[line['name']]['done']:.1f}/min",
                         textprops={"color": INK, "fontsize": SIZE["number"]}),
            ],
            align="baseline", pad=0, sep=7,
        )
        moved = abs(height - end["done"]) * points > 2
        ax.add_artist(AnnotationBbox(
            texts, (end["rate"], end["done"]), xybox=(20, (height - end["done"]) * points),
            xycoords="data", boxcoords="offset points", box_alignment=(0, 0.5), frameon=False, pad=0,
            annotation_clip=False,
            arrowprops={"arrowstyle": "-", "color": line["color"], "linewidth": 0.9, "shrinkA": 2, "shrinkB": 6}
            if moved else None,
        ))
    paper.save(fig, name)


def table(lines: list[dict], name: str) -> None:
    with open(paper.OUT / f"{name}.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["method", "policy", "from_second", "arrival_rate_tasks_per_min", "arrived", "completed",
                         "completed_tasks_per_min", "booked", "timed_out", "failed", "in_progress_at_end",
                         "hot_date_arrived", "hot_date_completed"])
        for line in lines:
            for level in line["levels"]:
                writer.writerow([line["name"], line["policy"], f"{level['second']:g}", f"{level['rate']:g}",
                                 level["arrived"], level["completed"], f"{level['done']:.2f}", level["booked"],
                                 level["timed_out"], level["failed"], level["in_progress"], level["hot_arrived"],
                                 level["hot_completed"]])
    print(f"wrote figures/{name}.csv")


def main() -> None:
    parser = argparse.ArgumentParser(description="hybrid-ol: the booking requests alone at a rising arrival rate")
    parser.add_argument("--results", type=Path, default=paper.RESULTS,
                        help="the directory that holds the result sets (default: tau-bench/results)")
    args = parser.parse_args()
    paper.OUT.mkdir(parents=True, exist_ok=True)
    lines = []
    for ending, method, name, color, marker, dashes in LINES:
        directory = args.results / (PREFIX + ending)
        if not (directory / "runs.jsonl").exists():
            continue
        ran = read(directory, method)
        if ran is None:
            continue
        lines.append({"name": name, "color": color, "marker": marker, "dashes": dashes, **ran})
        best = max(ran["levels"], key=lambda level: level["done"])
        print(f"  {name} ({ran['policy']}, a level {ran['seconds']:g} s"
              + ("" if ran["valid"] else "; INVALID: " + "; ".join(ran["problems"]))
              + f"): most completed {best['done']:.1f}/min at {best['rate']:g}/min")
        for level in ran["levels"]:
            print(f"    {level['rate']:5g}/min  arrived {level['arrived']:3d}  completed {level['completed']:3d}"
                  f" ({level['done']:5.2f}/min)  timed out {level['timed_out']:3d}  failed {level['failed']:2d}"
                  f"  running at end {level['in_progress']:3d}  hot date {level['hot_arrived']:3d} ->"
                  f" {level['hot_completed']:3d}")
    if not lines:
        print(f"no run on a ramp in {args.results / (PREFIX + LINES[0][0])}")
        return
    figure(lines, NAME)
    table(lines, NAME)


if __name__ == "__main__":
    main()
