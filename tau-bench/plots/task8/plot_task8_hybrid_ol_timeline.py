#!/usr/bin/env python3
"""
hybrid-ol over time: what the agents' requests do to the OLTP transactions
beside them, in the form of Figure 1 of Alhomssi and Leis, "Scalable and
Robust Snapshot Isolation for High-Performance Storage Engines" (PVLDB
16(6), 2023), where TPC-C's throughput against its peak collapses once a
long-running query enters.

Here the OLTP transactions (closed loop) run alone from the release, and
the agents' requests enter a minute later at a fixed rate (the stage
hybrid-ol-timeline of task8_hybrid_ol_compare). The lines are the ways to
run a request without Dory, each on the database that has it, from the
timeline.csv files the runner writes into

    Plain     results/hybrid-ol-timeline-pg               PostgreSQL, no transaction around
                                                          the request
    Long-SSI  results/hybrid-ol-timeline-pg               PostgreSQL, one SERIALIZABLE
                                                          transaction
    Long-2PL  results/hybrid-ol-timeline-mssql-2pl-ulock  SQL Server, lock-based, the seat rows
                                                          read under update locks
    Long-OCC  results/hybrid-ol-timeline-mssql-occ        SQL Server, memory-optimized tables

The panel is that figure's: wide and low, with a light grid, thin lines
with open markers, no legend. Each line's name stands beside it in its
color, a thick line marks the level without interference ("ideal"), a
dotted line the moment the agents enter, and each line's number is at its
right end in its color. The colors and markers are
plot_task8_hybrid_real.py's (Plain's orange and Long-2PL's red are close,
so nothing is told by color alone: a name is beside its line, a number at
its line's end). It is the one figure (the user: "keep only the figure of
the paper's Figure 1, no other figures"):

    task8-hybrid-ol-timeline      the OLTP transactions done in each step of --bin seconds,
                                  as a percentage of what the same threads did in that step
                                  of the run without requests on the same database (the
                                  stage's `oltp` run: with one seed the threads think the
                                  same times, so the two runs differ only by what the
                                  requests do); without such a run, of the average before
                                  the requests entered. At the left: the transactions a
                                  minute before the first arrival (the lowest and the
                                  highest of the lines); at a line's end: those from the
                                  first arrival to the last
    task8-hybrid-ol-timeline.csv  the numbers behind it, per line and step

A step counts the OLTP transactions that ended in it, committed or
skipped, as the run's throughput does. The time shown ends at the last
request's arrival: after it the requests only drain.

From tau-bench/ (needs numpy and matplotlib):

    python plots/task8/plot_task8_hybrid_ol_timeline.py [--bin SECONDS] [--results DIRECTORY]
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402
import plot_task8_paper as paper  # noqa: E402
from plot_task8_paper import plt  # noqa: E402

# The result sets: a directory's ending and its database.
PREFIX = "hybrid-ol-timeline-"
SETS = {
    "pg": "PostgreSQL",
    "mssql-2pl-ulock": "SQL Server, update locks",
    "mssql-occ": "SQL Server, memory-optimized tables",
}
# A line: its result set and the method's name there, then its name, color and marker in the figure.
LINES = (
    ("pg", "plain", "Plain", paper.COLOR["plain"], paper.MARKER["plain"]),
    ("pg", "long-ssi", "Long-SSI", paper.COLOR["long-ssi"], paper.MARKER["long-ssi"]),
    ("mssql-2pl-ulock", "long-ssi", "Long-2PL", paper.C["RED"], "v"),
    ("mssql-occ", "long-ssi", "Long-OCC", paper.C["SKYS"], "X"),
)
ALONE = "oltp-alone"  # the runner's name for the OLTP-alone run in timeline.csv

# The panel.
PANEL = (10.0, 3.6)  # inches
TOP = 125.0  # the y axis' end, percent: room over the lines for their names
LEVEL = 100.0  # the OLTP transactions alone
SIZE = {"axis": 18, "tick": 15, "name": 17, "number": 14}
INK = "#333333"  # the frame, the mark where the agents enter, the number before them
IDEAL = "#808080"  # the level without interference
GRID = "#E6E6E6"
GAP = 0.03  # between a label and its line, as a fraction of the panel's height
APART = 0.03  # between two labels side by side, as a fraction of the panel's width


def read(directory: Path) -> dict[str, list[dict]]:
    """A directory's timeline.csv: each method's rows by time (one run a method)."""

    by_method: dict[str, list[dict]] = {}
    with open(directory / "timeline.csv") as f:
        for row in csv.DictReader(f):
            by_method.setdefault(row["method"], []).append(row)
    for method, rows in by_method.items():
        assert len({r["run_id"] for r in rows}) == 1, (directory, method, "more than one run")
        rows.sort(key=lambda r: float(r["second"]))
    return by_method


def steps(rows: list[dict], width: float, until: float) -> list[list[dict]]:
    """The rows in whole steps of `width` seconds that end by `until`."""

    step = float(rows[0]["step"])
    per = round(width / step)
    assert per >= 1 and abs(per * step - width) < 1e-9, f"--bin {width:g}: a multiple of {step:g} s"
    chunks = [rows[number * per:(number + 1) * per] for number in range(len(rows) // per)]
    return [c for c in chunks if float(c[0]["second"]) + width <= until + 1e-9]


def series(rows: list[dict], alone: list[dict] | None, width: float) -> dict:
    """
    One run in steps of `width` seconds, from the release to the last
    arrival: each step's middle, the OLTP transactions done a minute in
    it, and that as a percentage of the same step of the run alone (or,
    without one, of the average before the first arrival).
    """

    first, last = float(rows[0]["first_arrival"]), float(rows[0]["last_arrival"])
    assert first > 0 and abs(round(first / width) * width - first) < 1e-9, (
        f"the first arrival, {first:g} s, ends no step")
    mine = steps(rows, width, last)
    done = [sum(int(r["oltp_done"]) for r in chunk) for chunk in mine]
    before = sum(n for chunk, n in zip(mine, done) if float(chunk[0]["second"]) < first)  # in `first` seconds
    if alone is not None:
        base = [sum(int(r["oltp_done"]) for r in chunk) for chunk in steps(alone, width, last)]
        assert len(base) >= len(mine), "the run alone is shorter than the requests' arrivals"
        assert (rows[0]["seed"], rows[0]["oltp_streams"], rows[0]["oltp_think"]) == (
            alone[0]["seed"], alone[0]["oltp_streams"], alone[0]["oltp_think"]), "the run alone has other settings"
    else:
        base = [before * width / first] * len(mine)
    t = [float(chunk[0]["second"]) + width / 2 for chunk in mine]
    seconds = width * sum(1 for x in t if x > first)  # the time shown from the first arrival on
    return {
        "first": first, "last": last,
        "t": t,
        "tpm": [n * 60.0 / width for n in done],
        "base_tpm": [n * 60.0 / width for n in base[:len(mine)]],
        "oltp": [100.0 * n / b for n, b in zip(done, base)],
        "before_tpm": before * 60.0 / first,
        "beside_tpm": sum(n for x, n in zip(t, done) if x > first) * 60.0 / seconds,
        "beside_base_tpm": sum(n for x, n in zip(t, base) if x > first) * 60.0 / seconds,
    }


def spread(values: list[float], gap: float, low: float, high: float) -> list[float]:
    """
    Where to write labels that belong at `values` (ascending) so that they
    are `gap` apart and between `low` and `high`: labels that would touch
    form a block around the mean of their values.
    """

    def placed(block: list[float]) -> list[float]:
        half = gap * (len(block) - 1) / 2
        middle = min(max(sum(block) / len(block), low + half), high - half)
        return [middle - half + gap * number for number in range(len(block))]

    blocks = [[value] for value in values]
    number = 0
    while number < len(blocks) - 1:
        if placed(blocks[number])[-1] + gap > placed(blocks[number + 1])[0] + 1e-9:
            blocks[number:number + 2] = [blocks[number] + blocks[number + 1]]
            number = 0
        else:
            number += 1
    return [y for block in blocks for y in placed(block)]


def sampled(xs: list[float], ys: list[float], right: float, top: float) -> np.ndarray:
    """A line as points close together, in fractions of the panel."""

    x = np.linspace(xs[0], xs[-1], 400)
    return np.column_stack([x / right, np.interp(x, xs, ys) / top])


def extent(ax, text) -> tuple[float, float]:
    """A written text's width and height as fractions of the panel."""

    box = text.get_window_extent(ax.figure.canvas.get_renderer()).transformed(ax.transAxes.inverted())
    return box.width, box.height


def write(ax, string: str, places, drawn: np.ndarray, labels: list[tuple], **style) -> None:
    """
    Write a label in the panel at the first of `places` (a function of the
    label's width and height that gives places for its middle, as fractions
    of the panel, the best first) where it stays inside the panel, covers
    nothing of `drawn` (points of the lines) and no earlier label (`labels`,
    which gets this one) and stands apart from the labels beside it; if
    there is none, where it covers least.
    """

    text = ax.text(0.5, 0.5, string, transform=ax.transAxes, ha="center", va="center", zorder=6, **style)
    w, h = extent(ax, text)
    best = (float("inf"), 0.5, 0.5)
    for u, v in places(w, h):
        left, right, low, high = u - w / 2 - GAP / 3, u + w / 2 + GAP / 3, v - h / 2 - 0.8 * GAP, v + h / 2 + 0.8 * GAP
        cost = int(np.sum((drawn[:, 0] > left) & (drawn[:, 0] < right) & (drawn[:, 1] > low) & (drawn[:, 1] < high)))
        cost += 1000 * sum(
            1 for a, b, c, d in labels if left - APART < c and a < right + APART and low < d and b < high)
        cost += 1000 * (left < 0 or right > 1 or low < 0 or high > 1)
        if cost < best[0]:
            best = (cost, u, v)
        if cost == 0:
            break
    _, u, v = best
    text.set_position((u, v))
    labels.append((u - w / 2, v - h / 2, u + w / 2, v + h / 2))


def beside(points: np.ndarray, prefer: float, low: float, high: float, sides: tuple = (1, -1)):
    """
    Places for a line's label: over or under the line (`sides`, the
    preferred first), the best being against the line at `prefer`; a place
    further from the line or from `prefer` is worse. `points` are the
    line's; `low` to `high` is the span the label has to stay in
    (fractions of the panel's width).
    """

    def places(w: float, h: float):
        found = []
        for u in np.linspace(low + w / 2, max(high - w / 2, low + w / 2), 60):
            under = points[(points[:, 0] >= u - w / 2) & (points[:, 0] <= u + w / 2), 1]
            for away in (0.0, 0.6, 1.2, 2.0, 3.0) if len(under) else ():
                for order, side in enumerate(sides):
                    v = (under.max() if side > 0 else under.min()) + side * (GAP + h * (0.5 + away))
                    found.append((away + 3 * abs(u - prefer), order, u, v))
        return [(u, v) for *_, u, v in sorted(found)]

    return places


def figure(lines: list[dict], name: str) -> None:
    """
    The panel in the paper figure's form: each line's OLTP throughput over
    time as a percentage of the run alone, with its name beside it, the
    level without interference as a thick line that ends in "ideal", and a
    dotted line where the requests enter. At a line's right end, in its
    color: its transactions a minute while the requests arrive; under the
    lines before the requests: the transactions a minute there.
    """

    fig, ax = plt.subplots(figsize=PANEL)
    first, last = lines[0]["first"], lines[0]["last"]
    until = max(line["t"][-1] for line in lines)  # the last step's middle
    right = until + 0.17 * last  # room for the texts at the lines' ends
    ax.set_xlim(0, right)
    ax.set_ylim(0, TOP)
    step = first
    while last / step > 8:
        step *= 2
    ax.set_xticks(sorted({0.0, first, *np.arange(step, last + 1e-9, step)}))
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_xlabel("Time [s]", fontsize=SIZE["axis"])
    ax.set_ylabel("OLTP perf vs alone [%]", fontsize=SIZE["axis"])
    ax.tick_params(axis="both", labelsize=SIZE["tick"])
    ax.grid(True, color=GRID, linewidth=1.0)
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_color(INK)
        spine.set_linewidth(1.2)

    span = [first, until + 0.012 * last]
    ax.plot(span, [LEVEL, LEVEL], color=IDEAL, linewidth=6, solid_capstyle="butt", zorder=2)
    ax.axvline(first, color=INK, linestyle=":", linewidth=3, zorder=2)
    points = [sampled(line["t"], line["oltp"], right, TOP) for line in lines]
    for line in lines:
        ax.plot(line["t"], line["oltp"], color=line["color"], marker=line["marker"], markersize=8, linewidth=2.2,
                markerfacecolor="white", markeredgewidth=2, zorder=3)
    drawn = np.vstack([*points, sampled(span, [LEVEL, LEVEL], right, TOP),
                       np.column_stack([np.full(200, first / right), np.linspace(0, 1, 200)])])
    fig.canvas.draw()  # the labels' sizes are measured in the panel as drawn

    labels: list[tuple] = []
    probe = ax.text(0.5, 0.5, "0", transform=ax.transAxes, fontsize=SIZE["number"])
    row = extent(ax, probe)[1] + GAP / 2  # a row of numbers, as a fraction of the panel's height
    probe.remove()
    # At each line's right end its number, and "ideal" at that level's; one over the other where they end together.
    ends = [(sum(line["oltp"][-3:]) / 3, f"{line['beside_tpm']:.0f}/min", line["color"]) for line in lines]
    # "ideal" stays on the outside of the lines that end at its level: under them if most lines end over it.
    floor = sum(value > LEVEL for value, *_ in ends) > len(ends) / 2
    ends = [((max(value, LEVEL + 1e-6) if floor else min(value, LEVEL - 1e-6)), *rest) for value, *rest in ends]
    ends = sorted([*ends, (LEVEL, "ideal", IDEAL)])
    heights = spread([value for value, *_ in ends], row * TOP, row * TOP / 2, TOP - row * TOP / 2)
    for y, (_, string, color) in zip(heights, ends):
        write(ax, string, lambda w, h, y=y: [((until + 0.03 * last) / right + w / 2, y / TOP)], drawn, labels,
              color=color, fontsize=SIZE["number"])
    # Before the requests the lines run together: one text for them all, below them, with the lowest and the
    # highest of their numbers.
    before = sorted({f"{line['before_tpm']:.0f}" for line in lines}, key=int)
    start = "\N{EN DASH}".join(before[::len(before) - 1] if len(before) > 1 else before) + "\ntxns/min"
    low = min(point[1] for line_points in points for point in line_points if point[0] <= first / right)
    write(ax, start, lambda w, h: [(first / 2 / right, low - GAP - h / 2)], drawn, labels,
          color=INK, fontsize=SIZE["number"], linespacing=1.1)
    write(ax, "Agents\nenter", lambda w, h: [(first / right - 0.012 - w / 2, v) for v in np.arange(0.14, 0.85, 0.04)],
          drawn, labels, color=INK, fontsize=SIZE["name"], linespacing=1.0)
    for number, line in enumerate(lines):
        prefer = (first + (until - first) * (number + 1) / (len(lines) + 1)) / right
        write(ax, line["name"], beside(points[number], prefer, first / right + 0.01, until / right),
              drawn, labels, color=line["color"], fontsize=SIZE["name"])
    paper.save(fig, name)


def table(lines: list[dict], name: str) -> None:
    with open(paper.OUT / f"{name}.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["line", "database", "time_s", "oltp_txns_per_min", "oltp_alone_txns_per_min",
                         "oltp_vs_alone_pct", "requests_from_s"])
        for line in lines:
            for t, tpm, base, oltp in zip(line["t"], line["tpm"], line["base_tpm"], line["oltp"]):
                writer.writerow([line["name"], line["database"], f"{t:g}", f"{tpm:.1f}", f"{base:.1f}",
                                 f"{oltp:.1f}", f"{line['first']:g}"])
    print(f"wrote figures/{name}.csv")


def main() -> None:
    parser = argparse.ArgumentParser(description="hybrid-ol over time, in the form of a throughput-collapse figure")
    parser.add_argument("--bin", type=float, default=20.0, help="seconds per plotted step (default 20)")
    parser.add_argument("--results", type=Path, default=paper.RESULTS,
                        help="the directory that holds the result sets (default: tau-bench/results)")
    args = parser.parse_args()
    paper.OUT.mkdir(parents=True, exist_ok=True)
    sets: dict[str, dict[str, list[dict]]] = {}
    for ending, database in SETS.items():
        directory = args.results / (PREFIX + ending)
        if (directory / "timeline.csv").exists():
            sets[ending] = read(directory)
            if ALONE not in sets[ending]:
                print(f"  {database}: no OLTP-alone run, so against the average before the requests entered")
        else:
            print(f"no {directory / 'timeline.csv'}: {database} left out")
    lines = []
    for ending, method, name, color, marker in LINES:
        if method not in sets.get(ending, {}):
            continue
        line = series(sets[ending][method], sets[ending].get(ALONE), args.bin)
        lines.append({"name": name, "color": color, "marker": marker, "database": SETS[ending], **line})
        print(f"  {name:9s} {SETS[ending]:36s} OLTP before the requests {line['before_tpm']:6.1f} txns/min, "
              f"with them {line['beside_tpm']:6.1f} ({100 * line['beside_tpm'] / line['beside_base_tpm']:.0f}% "
              f"of alone)")
    if not lines:
        return
    same = {(line["first"], line["last"]) for line in lines}
    assert len(same) == 1, f"the lines' requests arrive differently: {sorted(same)}"
    figure(lines, "task8-hybrid-ol-timeline")
    table(lines, "task8-hybrid-ol-timeline")


if __name__ == "__main__":
    main()
