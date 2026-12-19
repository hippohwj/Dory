#!/usr/bin/env python3
"""
The TPC-C cross: the agent's requests and go-tpc's transactions, both open
loop at fixed rates (cross.py's `point` lines in OUT/cross.jsonl). By default
seven points:

    A1 (15, 200)  A2 (15, 500)  A3 (15, 800)  A4 (15, 1100)  A5 (15, 1400)
                                T1 (6, 800)   A3 (15, 800)   T3 (30, 800)

(requests a minute, transactions a second). The A-line keeps the requests at
the centre's agent rate and raises the OLTP rate; the T-line keeps the OLTP
rate at the centre's and raises the requests. --agents (the T-line's rates,
requests a minute), --oltp (the A-line's, transactions a second) and --centre
(the point they share; by default the middle rate of each) choose other
points: with --agents 1,2,3,4,5,6 --oltp 200,400,600,800,1000,1200,1400
--centre 4,1200 the A-line has seven points, A1 to A7, and the T-line T1, T2,
T3, A6 (the centre, T4), T5 and T6. (Points at other rates in cross.jsonl are
left out.) A point gives what was measured in its 5 minutes of arrivals (no
warm-up): the requests that ended placed a minute and the OLTP transactions
committed a second (done and not rolled back: on SQL Server a transaction past
its time limit or out of retries is done but not committed).

Writes into OUT/figures (or --figures; with several directories, the last's):
Figure 0 (the design), 1 (the A-line: requests placed), 2 (the T-line: OLTP
committed), 3 (a throughput plane a method), 4 (the methods in one plane, also
with one method), 5 (model calls per placed request; a method that placed none is
named without a marker), 6 (the agent alone at the
T-line's rates) and 7 (OLTP alone at the A-line's rates, a line a database:
the transactions committed a second and the response times), as PDF and PNG,
and cross.csv (a row a run) and alone.csv (a row a run of a load alone:
cross.py's `agents` and `oltp` lines). No four or six colors stay
apart for every pair, so in Figure 4 the markers' shapes and the legend tell
the methods apart too, and its markers are hollow, so that methods at the same
point stay visible. A series of one database (--database pg|2pl|occ, with
--lines for its methods) draws only those methods and that database's OLTP
alone, and names the database in the subtitles. --alone-only draws only each
load alone, as Figures 1 and 2, e.g. two SQL Server series side by side;
--oltp-of names the databases whose OLTP alone is drawn, and --numbers the two
figures' numbers (0 leaves one out), e.g. PostgreSQL's OLTP alone as a third
figure beside SQL Server's when their rates lie far apart.

    python openai_agents/plot_cross.py OUT
    python openai_agents/plot_cross.py OUT --agents 2,4,6 --figures figures-a4
    python openai_agents/plot_cross.py OUT NEW --centre 4,1200 \\
        --agents 1,2,3,4,5,6 --oltp 200,400,600,800,1000,1200,1400
    python openai_agents/plot_cross.py ALONE OUT --database 2pl --lines long-2pl \\
        --agents 2,4,6 --oltp 100,150,200,250,300
    python openai_agents/plot_cross.py OUT_2PL OUT_OCC --alone-only --lines long-2pl,long-occ \\
        --agents 2,4,6 --oltp 200,300,400,500,600,700,800,900 --figures figures-alone
    python openai_agents/plot_cross.py OUT_PG --alone-only --database pg --numbers 0,3 \\
        --oltp 100,200,400,800,1600 --figures figures-alone
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.lines  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402

# A method: its name in the figures, color (the default palette's first four slots, in order; the SQL Server
# lines in task 8's colors for Long-2PL and Long-OCC) and marker.
LINES = (
    ("nocc", "nocc", "#257de0", "^"),
    ("postgres", "postgres", "#f47230", "o"),
    ("dory", "dory", "#00b894", "s"),
    ("dory-c2", "dory-c2", "#f2a600", "D"),
    ("long-2pl", "long-2pl", "#C0392B", "v"),
    ("long-occ", "long-occ", "#566573", "h"),
)
# OLTP alone (Figure 7): a line a database.
DATABASES = (("pg", "PostgreSQL", "#333333"), ("2pl", "SQL Server 2PL, disk tables", "#C0392B"),
             ("occ", "SQL Server OCC, memory-optimized tables", "#566573"))
# --database: the series' database, named in every subtitle (empty: none named, Figure 7 a line a database).
SERIES = ""
# --oltp-of: the databases whose OLTP runs alone are drawn (default: the series', or every one).
OLTP_OF: tuple[str, ...] = tuple(key for key, *_ in DATABASES)
# --warehouses: go-tpc's warehouses; only runs with that many are drawn, and a number other than 20 is named in the
# subtitles (runs from before cross.py recorded it had 20).
WAREHOUSES = 20
# --skewness: the agent's skew; only runs with it are drawn (OLTP runs have none), and the subtitles name it.
SKEWNESS = 1.5
# The T-line's requests a minute and the A-line's transactions a second, and the centre they share (the A-line's
# requests a minute, the T-line's transactions a second); configure() makes the points from them.
AGENTS_PER_MIN: tuple[float, ...] = (6.0, 15.0, 30.0)
OLTP_TPS: tuple[float, ...] = (200.0, 500.0, 800.0, 1100.0, 1400.0)
CENTRE_AGENT, CENTRE_OLTP = 15.0, 800.0
# A point: its name, the agent's requests a second and the OLTP transactions a second.
CROSS: tuple[tuple[str, float, float], ...] = ()
A_LINE: tuple[str, ...] = ()
T_LINE: tuple[str, ...] = ()
CENTRE, CENTRE_LABEL = "A3", "A3 / T2"
INK, GRID = "#333333", "#E6E6E6"
PANEL = (8.6, 5.4)
SIZE = {"axis": 17, "tick": 14, "name": 14}
COLUMNS = ["method", "point", "agent_offered_per_min", "oltp_offered_tps", "agent_placed_per_min",
           "agent_completed_per_min", "agent_placed", "agent_submitted", "agent_timed_out", "agent_avg_s",
           "agent_p95_s", "agent_p99_s", "agent_backlog_growth", "model_calls_per_placed", "tool_calls_per_placed",
           "aborts_per_placed", "agent_transactions_per_placed", "agent_txn_avg_ms", "agent_txn_p95_ms",
           "oltp_done_tps", "oltp_committed_tps", "oltp_unfinished", "oltp_avg_ms", "oltp_p95_ms", "oltp_p99_ms",
           "oltp_queue_max", "oltp_backlog_growth", "agent_cores", "go_tpc_cores", "db_cores", "machine_busy"]


def series_note() -> str:
    """The series' database for a subtitle (" · PostgreSQL"), or nothing."""

    return "".join(f" · {name}" for key, name, _ in DATABASES if key == SERIES) + (
        f" · {WAREHOUSES} warehouse{'' if WAREHOUSES == 1 else 's'}" if WAREHOUSES != 20 else "")


def configure(agents_per_min: tuple[float, ...], oltp_tps: tuple[float, ...],
              centre: tuple[float, float] | None = None) -> None:
    """
    The points from the T-line's agent rates (requests a minute), the A-line's OLTP rates (transactions a second)
    and the centre (agent rate, OLTP rate; by default the middle one of each): A1, A2, ... by OLTP rate at the
    centre's agent rate, and T1, T2, ... by agent rate at the centre's OLTP rate, the centre an A point.
    """

    global AGENTS_PER_MIN, OLTP_TPS, CENTRE_AGENT, CENTRE_OLTP, CROSS, A_LINE, T_LINE, CENTRE, CENTRE_LABEL
    agents, oltp = tuple(sorted(agents_per_min)), tuple(sorted(oltp_tps))
    if len(agents) < 2 or len(oltp) < 2:
        raise ValueError("the cross takes two agent rates or more and two OLTP rates or more")
    agent, tps = centre or (agents[len(agents) // 2], oltp[len(oltp) // 2])
    if not any(same(agent, a) for a in agents) or not any(same(tps, o) for o in oltp):
        raise ValueError("the centre must be one of the agent rates and one of the OLTP rates")
    a_points = [(f"A{i + 1}", agent / 60, rate) for i, rate in enumerate(oltp)]
    centre_name = next(name for name, _, rate in a_points if same(rate, tps))
    t_index = next(j for j, a in enumerate(agents) if same(a, agent)) + 1
    t_points = [(centre_name if same(a, agent) else f"T{j + 1}", a / 60, tps) for j, a in enumerate(agents)]
    AGENTS_PER_MIN, OLTP_TPS, CENTRE_AGENT, CENTRE_OLTP = agents, oltp, agent, tps
    CROSS = (*a_points, *(point for point in t_points if point[0] != centre_name))
    A_LINE, T_LINE = tuple(name for name, *_ in a_points), tuple(name for name, *_ in t_points)
    CENTRE, CENTRE_LABEL = centre_name, f"{centre_name} / T{t_index}"


def same(a: float, b: float) -> bool:
    # The runs record a rate with 7 decimals (2 a minute is 0.0333333 a second, 1.999998 a minute again).
    return abs(a - b) < 1e-4


configure(AGENTS_PER_MIN, OLTP_TPS)


def point_of(line: dict) -> str | None:
    for name, agent, oltp in CROSS:
        if same(line["agent_rate"], agent) and same(line["oltp_rate"], oltp):
            return name
    return None


def lines_of(outs: list[Path], name: str) -> list[str]:
    """The lines of OUT/name in each directory, in the order given, of the runs with --warehouses warehouses and,
    where a run has one (the agent's), --skewness."""

    def wanted(line: dict) -> bool:
        return line.get("warehouses", 20) == WAREHOUSES and same(line.get("skewness", SKEWNESS), SKEWNESS)

    return [raw for out in outs if (out / name).exists() for raw in (out / name).read_text().splitlines()
            if raw and wanted(json.loads(raw))]


def read(outs: list[Path]) -> dict[tuple[str, str], dict]:
    """(method, point) -> the measured values; a point run again keeps its last line (the last directory's)."""

    got: dict[tuple[str, str], dict] = {}
    for raw in lines_of(outs, "cross.jsonl"):
        line = json.loads(raw)
        point = point_of(line)
        if point is None or line["method"] not in {m for m, *_ in LINES}:
            continue
        a, o, u = line["agent"], line["oltp"], line["usage"]
        tx = a.get("transactions") or {}
        got[(line["method"], point)] = {
            "method": line["method"], "point": point,
            "agent_offered_per_min": round(line["agent_rate"] * 60, 2), "oltp_offered_tps": line["oltp_rate"],
            "agent_placed_per_min": a["succeeded_per_min"], "agent_completed_per_min": a["completed_per_min"],
            "agent_placed": a["succeeded"], "agent_submitted": a["submitted"], "agent_timed_out": a["timed_out"],
            "agent_avg_s": a["latency_capped_s"]["avg"], "agent_p95_s": a["latency_capped_s"]["p95"],
            "agent_p99_s": a["latency_capped_s"].get("p99"), "agent_backlog_growth": a.get("backlog_growth"),
            "model_calls_per_placed": a["model_calls_per_success"],
            "tool_calls_per_placed": a.get("tool_calls_per_success"),
            "aborts_per_placed": a.get("aborts_per_success"),
            "agent_transactions_per_placed": a.get("transactions_per_success"),
            "agent_txn_avg_ms": round(tx["ms"]["mean"], 1) if tx.get("ms") else None,
            "agent_txn_p95_ms": round(tx["ms"]["p95"], 1) if tx.get("ms") else None,
            "oltp_done_tps": o["done_per_second"],
            "oltp_committed_tps": o.get("committed_per_second", o["done_per_second"]),
            "oltp_unfinished": o["unfinished"], "oltp_avg_ms": o["response_ms"]["avg_ms"],
            "oltp_p95_ms": o["response_ms"]["95th_ms"], "oltp_p99_ms": o["response_ms"]["99th_ms"],
            "oltp_queue_max": o.get("queue_max"), "oltp_backlog_growth": o.get("backlog_growth"),
            "agent_cores": u.get("agent_cores"), "go_tpc_cores": u.get("go_tpc_cores"),
            "db_cores": u.get("db_cores"), "machine_busy": u.get("machine_busy"),
        }
    return got


def axes(ax, xlabel: str, ylabel: str) -> None:
    ax.set_xlabel(xlabel, fontsize=SIZE["axis"])
    ax.set_ylabel(ylabel, fontsize=SIZE["axis"])
    ax.tick_params(axis="both", labelsize=SIZE["tick"])
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda value, _: f"{value:g}"))
    ax.grid(True, color=GRID, linewidth=1.0)
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_color(INK)
        spine.set_linewidth(1.2)


def names_above(ax, shown: list[tuple], absent: frozenset = frozenset(), center: float = 0.5) -> float:
    handles = [
        matplotlib.lines.Line2D([], [], linestyle="none", label=f"{name} (none placed)") if name in absent else
        matplotlib.lines.Line2D([], [], color=color, marker=marker, markersize=8, linewidth=2, markerfacecolor="white",
                                markeredgewidth=1.8, label=name)
        for _, name, color, marker in shown
    ]
    columns = 4 if len(handles) <= 4 else 3  # six methods: two rows of three
    ax.legend(handles=handles, fontsize=SIZE["name"], bbox_to_anchor=(center, 1.0), loc="lower center",
              ncol=columns, borderaxespad=0.3, frameon=False, columnspacing=1.2, handletextpad=0.4, handlelength=1.6)
    return 1.13 + 0.08 * ((len(handles) - 1) // columns)


def rate_ticks(ax, values) -> None:
    """
    Ticks at the rates run. Where two labels would touch (1100 and 1200 TPS), the left one ends at its tick or the
    right one begins at its, whichever clears them; only if that is not enough are the labels made smaller.
    """

    values = list(values)
    ax.set_xticks(values, labels=[f"{v:g}" for v in values])
    labels = ax.get_xticklabels()
    renderer = ax.figure.canvas.get_renderer()

    def touch(i: int) -> bool:
        a, b = labels[i].get_window_extent(renderer), labels[i + 1].get_window_extent(renderer)
        return a.x1 + 6 > b.x0

    for size in range(SIZE["tick"], 9, -1):
        for label in labels:
            label.set_fontsize(size)
            label.set_horizontalalignment("center")
        for i in range(len(labels) - 1):
            if not touch(i):
                continue
            labels[i].set_horizontalalignment("right")
            if (i > 0 and touch(i - 1)) or touch(i):
                labels[i].set_horizontalalignment("center")
                labels[i + 1].set_horizontalalignment("left")
        if not any(touch(i) for i in range(len(labels) - 1)):
            return


def titled(ax, title: str, under: str, above: float) -> None:
    ax.text(0, above + 0.085, title, transform=ax.transAxes, fontsize=SIZE["axis"] - 1, fontweight="bold", color=INK,
            ha="left", va="bottom")
    ax.text(0, above, under, transform=ax.transAxes, fontsize=SIZE["name"], color=INK, ha="left", va="bottom")


def save(fig, figures: Path, name: str) -> None:
    fig.savefig(figures / f"{name}.pdf", bbox_inches="tight")
    fig.savefig(figures / f"{name}.png", bbox_inches="tight", dpi=110)
    plt.close(fig)
    print(f"wrote {figures / name}.pdf and .png")


def design(figures: Path) -> None:
    """Figure 0: the points as asked for; the A-line solid, the T-line dashed, the centre filled."""

    place = {point: (oltp, agent * 60) for point, agent, oltp in CROSS}
    fig, ax = plt.subplots(figsize=PANEL)
    ax.plot(*zip(*(place[p] for p in A_LINE)), color=INK, linewidth=2, zorder=2)
    ax.plot(*zip(*(place[p] for p in T_LINE)), color=INK, linewidth=2, linestyle=(0, (4, 3)), zorder=2)
    for point, (x, y) in place.items():
        ax.plot([x], [y], marker="o", markersize=9, color=INK, markerfacecolor=INK if point == CENTRE else "white",
                markeredgewidth=1.8, linestyle="none", zorder=3)
        ax.annotate(CENTRE_LABEL if point == CENTRE else point, (x, y), xytext=(8, 8), textcoords="offset points",
                    fontsize=SIZE["name"], color=INK)
    handles = [
        matplotlib.lines.Line2D([], [], color=INK, linewidth=2,
                                label=f"A-line: agent arrival = {CENTRE_AGENT:g} requests/min"),
        matplotlib.lines.Line2D([], [], color=INK, linewidth=2, linestyle=(0, (4, 3)),
                                label=f"T-line: OLTP arrival = {CENTRE_OLTP:g} TPS"),
    ]
    ax.legend(handles=handles, fontsize=SIZE["name"], bbox_to_anchor=(0, 1.0), loc="lower left", ncol=1,
              borderaxespad=0.3, frameon=False, handlelength=2.4)
    ax.set_xlim(0, OLTP_TPS[-1] * 8 / 7)
    ax.set_ylim(0, AGENTS_PER_MIN[-1] * 1.2)
    rate_ticks(ax, OLTP_TPS)
    ax.set_yticks(AGENTS_PER_MIN)
    axes(ax, "OLTP offered rate (TPS)", "Agent offered rate (requests/min)")
    titled(ax, f"Figure 0. {len(CROSS)}-point workload sampling design", series_note()[3:], 1.2)
    save(fig, figures, "tpcc-cross-design")


DASH = 3.0  # a shared stretch's dash, in line widths


def draw(ax, series: list[tuple[list[float], list[float], tuple]], within: float = 0.01) -> None:
    """
    Methods' lines (xs, ys, a LINES entry), each point at its own values: the lines; then every stretch that two
    or more lines share (between the same two x, values within `within` of each other, relative) again in dashes
    of their colors in turn, so that it shows each of them; then the markers, hollow, a method drawn earlier
    larger, so that markers at the same point show as rings.
    """

    def close(a: float, b: float) -> bool:
        return abs(a - b) <= within * max(abs(a), abs(b)) + 1e-9

    for xs, ys, (_, _, color, _) in series:
        ax.plot(xs, ys, color=color, linewidth=2, zorder=2, clip_on=False)
    stretches: dict[tuple[float, float], list[list[tuple[int, float, float]]]] = {}
    for index, (xs, ys, _) in enumerate(series):
        for (x1, y1), (x2, y2) in zip(zip(xs, ys), zip(xs[1:], ys[1:])):
            groups = stretches.setdefault((x1, x2), [])
            group = next((g for g in groups if close(g[0][1], y1) and close(g[0][2], y2)), None)
            if group is None:
                groups.append([(index, y1, y2)])
            else:
                group.append((index, y1, y2))
    for (x1, x2), groups in stretches.items():
        for group in groups:
            if len(group) < 2:
                continue
            for turn, (index, y1, y2) in enumerate(group):
                ax.plot([x1, x2], [y1, y2], color=series[index][2][2], linewidth=2, zorder=2.5, clip_on=False,
                        linestyle=(turn * DASH, (DASH, DASH * (len(group) - 1))))
    for index, (xs, ys, (_, _, color, marker)) in enumerate(series):
        ax.plot(xs, ys, color=color, marker=marker, markersize=8 + 2.5 * (len(series) - 1 - index), linestyle="none",
                markerfacecolor="none", markeredgewidth=1.8, zorder=3 + index * 0.1, clip_on=False)


def rate_line(got: dict, points: tuple[str, ...], across: str, up: str, xlabel: str, ylabel: str, title: tuple,
              top: float, figures: Path, name: str) -> None:
    shown = [line for line in LINES if any((line[0], p) in got for p in points)]
    ordered = sorted({of[across] for (_, p), of in got.items() if p in points})
    if not shown or len(ordered) < 2:
        return
    fig, ax = plt.subplots(figsize=PANEL)
    axes(ax, xlabel, ylabel)
    span = ordered[-1] - ordered[0]
    ax.set_xlim(ordered[0] - span * 0.08, ordered[-1] + span * 0.08)
    rate_ticks(ax, ordered)
    series = []
    for line in shown:
        have = [got[(line[0], p)] for p in points if (line[0], p) in got]
        series.append(([of[across] for of in have], [of[up] for of in have], line))
    draw(ax, series)
    ceiling = max([top] + [y for _, ys, _ in series for y in ys if y is not None]) * 1.12
    ax.set_ylim(-ceiling * 0.04, ceiling)  # a little below 0, so that the points at 0 are not on the axis
    titled(ax, title[0], title[1], names_above(ax, shown))
    save(fig, figures, name)


def plane(ax, got: dict, line: tuple, hollow: str = "white", size: float = 8.5, width: float = 2.0) -> None:
    """
    A method's points by what was measured; the A-line solid, the T-line dashed, the centre filled (the others
    filled with `hollow`: "none" lets a marker under another show); `size` and `width` are the markers' and the
    lines'.
    """

    method, _, color, marker = line
    for points, dashes in ((A_LINE, "-"), (T_LINE, (0, (4, 3)))):
        have = [got[(method, p)] for p in points if (method, p) in got]
        if len(have) > 1:
            ax.plot([of["oltp_committed_tps"] for of in have], [of["agent_placed_per_min"] for of in have],
                    color=color, linewidth=width, linestyle=dashes, zorder=2)
    for point, _, _ in CROSS:
        of = got.get((method, point))
        if of is not None:
            ax.plot([of["oltp_committed_tps"]], [of["agent_placed_per_min"]], color=color, marker=marker,
                    markersize=size, linestyle="none", markerfacecolor=color if point == CENTRE else hollow,
                    markeredgewidth=1.8, zorder=3, clip_on=False)


def plane_shown(got: dict) -> list[tuple]:
    """The methods with points of the cross, or none when no method has a line (the centre's run only)."""

    shown = [line for line in LINES if any((line[0], p) in got for p, _, _ in CROSS)]
    if not any(sum((line[0], p) in got for p, _, _ in CROSS) > 1 for line in shown):
        return []
    return shown


def plane_limits(got: dict) -> tuple[float, float]:
    right = max([OLTP_TPS[-1]] + [of["oltp_committed_tps"] for of in got.values()]) * 1.08
    top = max([AGENTS_PER_MIN[-1]] + [of["agent_placed_per_min"] for of in got.values()]) * 1.1
    return right, top


def of_plane() -> str:
    return f"{len(CROSS)} points · solid: A-line · dashed: T-line · filled: {CENTRE_LABEL.replace(' ', '')}"


def planes(got: dict, figures: Path) -> None:
    """Figure 3: a panel a method, its points by what was measured; the A-line solid, the T-line dashed."""

    shown = plane_shown(got)
    if not shown:
        return
    right, top = plane_limits(got)
    fig, panels = plt.subplots(1, len(shown), figsize=(4.3 * len(shown), 4.4), sharey=True, squeeze=False)
    for ax, line in zip(panels[0], shown):
        plane(ax, got, line)
        ax.set_xlim(0, right)
        ax.set_ylim(-top * 0.04, top)  # a little below 0, so that the points at 0 are not on the axis
        axes(ax, "", "Agent requests placed /min" if ax is panels[0][0] else "")
        ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(4))
        ax.set_title(line[1], fontsize=SIZE["name"], color=INK)
    fig.subplots_adjust(wspace=0.08)
    fig.supxlabel("OLTP transactions committed (TPS)", fontsize=SIZE["axis"], y=-0.04)
    titled(panels[0][0], "Figure 3. Hybrid throughput plane", of_plane() + series_note(), 1.13)
    save(fig, figures, "tpcc-cross-planes")


def one_plane(got: dict, figures: Path) -> None:
    """
    Figure 4: every method's points in one plane, hollow markers (the centre filled); drawn for one method too, so
    that every series has task 8's Figures 0 to 5. Methods at the same values
    (nocc and dory-c2 everywhere, postgres and dory at 0) cover each other, so a method drawn earlier has larger
    markers and a wider line and shows as a ring around the next; the plane starts a little below 0, so that the
    points at 0 are not on the axis.
    """

    shown = plane_shown(got)
    if not shown:
        return
    right, top = plane_limits(got)
    fig, ax = plt.subplots(figsize=PANEL)
    for index, line in enumerate(shown):
        later = len(shown) - 1 - index
        plane(ax, got, line, hollow="none", size=8.5 + 2.5 * later, width=2.0 + 0.8 * later)
    ax.set_xlim(0, right)
    ax.set_ylim(-top * 0.04, top)
    axes(ax, "OLTP transactions committed (TPS)", "Agent requests placed /min")
    titled(ax, "Figure 4. Joint throughput comparison", of_plane() + series_note(), names_above(ax, shown))
    save(fig, figures, "tpcc-cross-plane")


def llm_calls(got: dict, figures: Path) -> None:
    """Figure 5: model calls per placed request at the A-line's points (left) and the T-line's (right)."""

    shown = [line for line in LINES
             if any((got.get((line[0], p)) or {}).get("model_calls_per_placed") is not None for p, _, _ in CROSS)]
    run = [line for line in LINES if any((line[0], p) in got for p, _, _ in CROSS)]
    if not run:
        return
    sides = [side for side in (
        (A_LINE, "oltp_offered_tps", "OLTP offered rate (TPS)", f"A-line: agent {CENTRE_AGENT:g} requests/min"),
        (T_LINE, "agent_offered_per_min", "Agent offered rate (requests/min)", f"T-line: OLTP {CENTRE_OLTP:g} TPS"),
    ) if len({got[(m, p)][side[1]] for m, *_ in run for p in side[0] if (m, p) in got}) > 1]
    if not sides:
        return
    top = max([of["model_calls_per_placed"] for of in got.values() if of.get("model_calls_per_placed") is not None]
              or [5])  # nothing placed: the axes and the lines' names alone, as task 8's Figure 5 has them
    fig, panels = plt.subplots(1, len(sides), figsize=(12.0, 5.4) if len(sides) > 1 else PANEL, sharey=True,
                               squeeze=False)
    for ax, (points, across, xlabel, heading) in zip(panels[0], sides):
        axes(ax, xlabel, "Model calls per placed request" if ax is panels[0][0] else "")
        ordered = sorted({got[(m, p)][across] for m, *_ in run for p in points if (m, p) in got})
        span = ordered[-1] - ordered[0]
        ax.set_xlim(ordered[0] - span * 0.08, ordered[-1] + span * 0.08)
        rate_ticks(ax, ordered)
        series = []
        for line in shown:
            have = [got[(line[0], p)] for p in points
                    if (got.get((line[0], p)) or {}).get("model_calls_per_placed") is not None]
            if have:
                series.append(([of[across] for of in have], [of["model_calls_per_placed"] for of in have], line))
        draw(ax, series, within=0.03)  # log scale: 5.0 and 5.1 lie on each other
        ax.set_yscale("log")
        ax.set_ylim(3, max(top * 2, 20))
        ax.set_yticks([t for t in (5, 10, 20, 50, 100, 200, 500, 1000) if t <= max(top * 2, 20)])
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda value, _: f"{value:g}"))
        ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
        ax.text(0.03, 0.96, heading, transform=ax.transAxes, fontsize=SIZE["name"] - 1, color=INK, ha="left",
                va="top")
    fig.subplots_adjust(wspace=0.08)
    absent = frozenset(line[1] for line in run if line not in shown)
    above = names_above(panels[0][0], run, absent=absent, center=0.5 if len(sides) == 1 else 1.04)
    titled(panels[0][0], "Figure 5. Model calls per placed request",
           "Model calls of the requests that ended in the 5 minutes / those placed · log scale" + series_note(),
           above)
    save(fig, figures, "tpcc-cross-llm-calls")


ALONE_COLUMNS = ["load", "method", "database", "offered", "unit", "placed_per_min", "completed_per_min", "placed",
                 "submitted",
                 "timed_out", "failed", "avg_s", "p95_s", "p99_s", "model_calls_per_placed", "aborts_per_placed",
                 "done_tps", "committed_tps", "errors", "timeouts", "committed_share", "unfinished", "avg_ms",
                 "p95_ms", "p99_ms", "queue_max", "client_cores", "db_cores"]


def read_alone(outs: list[Path]) -> tuple[list[dict], list[dict]]:
    """Each load alone at the cross's rates: the agent's runs (cross.py `agents`, at the T-line's rates) and the
    OLTP runs (cross.py `oltp`, at the A-line's); a run made again keeps its last line."""

    agents: dict[tuple[str, float], dict] = {}
    for raw in lines_of(outs, "agents.jsonl"):
        line = json.loads(raw)
        per_min = line["rate"] * 60
        if line["method"] in {m for m, *_ in LINES} and any(same(per_min, rate) for rate in AGENTS_PER_MIN):
            capped = line["latency_capped_s"]
            agents[(line["method"], round(per_min, 6))] = {
                "load": "agent", "method": line["method"], "offered": round(per_min, 2), "unit": "requests/min",
                "placed_per_min": line["succeeded_per_min"], "completed_per_min": line["completed_per_min"],
                "placed": line["succeeded"], "submitted": line["submitted"], "timed_out": line["timed_out"],
                "failed": line["failed"], "avg_s": capped["avg"], "p95_s": capped["p95"], "p99_s": capped.get("p99"),
                "model_calls_per_placed": line["model_calls_per_success"],
                "aborts_per_placed": line.get("aborts_per_success"),
                "client_cores": line["usage"].get("client_cores"), "db_cores": line["usage"].get("db_cores"),
            }
    oltp: dict[tuple[str, float], dict] = {}
    for raw in lines_of(outs, "oltp.jsonl"):
        line = json.loads(raw)
        database = line.get("database", "pg")
        if database in OLTP_OF and any(same(line["rate"], rate) for rate in OLTP_TPS):
            response = line["response_ms"]
            oltp[(database, line["rate"])] = {
                "load": "oltp", "method": "go-tpc", "database": database, "offered": line["rate"], "unit": "TPS",
                "done_tps": line["done_per_second"],
                "committed_tps": line.get("committed_per_second", line["done_per_second"]),
                "errors": line.get("errors"), "timeouts": line.get("timeouts"),
                "committed_share": line.get("committed_share"), "unfinished": line["unfinished"],
                "avg_ms": response["avg_ms"],
                "p95_ms": response["95th_ms"], "p99_ms": response["99th_ms"], "queue_max": line.get("queue_max"),
                "client_cores": line["usage"].get("client_cores"), "db_cores": line["usage"].get("db_cores"),
            }
    order = {m: i for i, (m, *_) in enumerate(LINES)}
    return (sorted(agents.values(), key=lambda r: (order.get(r["method"], 9), r["offered"])),
            sorted(oltp.values(), key=lambda r: ([d for d, *_ in DATABASES].index(r["database"]), r["offered"])))


def agents_alone(rows: list[dict], figures: Path, number: int = 6) -> None:
    """Figure 6 (or NUMBER): the agent alone at the T-line's rates, a line a method: requests placed a minute, and the
    average and P95 latency (a timed-out request counted at its deadline)."""

    shown = [line for line in LINES if any(r["method"] == line[0] for r in rows)]
    rates = sorted({r["offered"] for r in rows})
    if not shown or len(rates) < 2:
        return
    span = rates[-1] - rates[0]
    measures = (("placed_per_min", "Requests placed /min", rates[-1]), ("avg_s", "Average latency (s)", 0),
                ("p95_s", "P95 latency (s)", 0))
    fig, panels = plt.subplots(1, len(measures), figsize=(15.6, 5.0), squeeze=False)
    for ax, (key, ylabel, floor) in zip(panels[0], measures):
        axes(ax, "Agent offered rate (requests/min)", ylabel)
        ax.set_xlim(rates[0] - span * 0.08, rates[-1] + span * 0.08)
        ax.set_xticks(rates)
        series = []
        for line in shown:
            have = [r for r in rows if r["method"] == line[0] and r.get(key) is not None]
            series.append(([r["offered"] for r in have], [r[key] for r in have], line))
        draw(ax, series)
        ax.set_ylim(0, max([floor] + [r[key] for r in rows if r.get(key) is not None]) * 1.15)
    fig.subplots_adjust(wspace=0.28)
    above = names_above(panels[0][0], shown, center=1.7)
    titled(panels[0][0], f"Figure {number}. The agent alone",
           f"No OLTP load · 5 minutes a rate · skewness {SKEWNESS:g} · deadline 100 s, a timed-out request counted at it"
           + series_note(), above)
    save(fig, figures, "tpcc-alone-agents")


def oltp_alone(rows: list[dict], figures: Path, number: int = 7) -> None:
    """Figure 7 (or NUMBER): go-tpc's transactions alone at the A-line's rates, a line a database: committed a
    second (done and not rolled back: a transaction past its time limit or out of retries is not), and the
    average (solid) and P95 (dashed) response time (from arrival), on a log scale. With one database its two
    latency lines are named at their ends; with more, the databases are named above."""

    shown = [d for d in DATABASES if sum(r["database"] == d[0] for r in rows) > 1]
    if not shown:
        return
    rates = sorted({r["offered"] for r in rows if r["database"] in {d[0] for d in shown}})
    span = rates[-1] - rates[0]
    fig, panels = plt.subplots(1, 2, figsize=(13.0, 5.0), squeeze=False)
    done, latency = panels[0]
    axes(done, "OLTP offered rate (TPS)", "OLTP transactions committed (TPS)")
    axes(latency, "OLTP offered rate (TPS)", "Response time (ms)")
    for key, _, color in shown:
        have = [r for r in rows if r["database"] == key]
        xs = [r["offered"] for r in have]
        done.plot(xs, [r["committed_tps"] for r in have], color=color, linewidth=2, marker="o", markersize=8,
                  markerfacecolor="white", markeredgewidth=1.8, clip_on=False)
        for measure, label, dashes in (("avg_ms", "average", "-"), ("p95_ms", "P95", (0, (4, 3)))):
            ys = [r[measure] for r in have]
            latency.plot(xs, ys, color=color, linewidth=2, linestyle=dashes, marker="o", markersize=8,
                         markerfacecolor="white", markeredgewidth=1.8, clip_on=False)
            if len(shown) == 1:
                latency.annotate(label, (xs[-1], ys[-1]), xytext=(10, 0), textcoords="offset points",
                                 fontsize=SIZE["name"], color=INK, va="center")
    done.set_ylim(0, max(rates) * 1.12)
    latency.set_yscale("log")
    top = max(r["p95_ms"] for r in rows) * 2
    latency.set_ylim(1, top)
    ticks = (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000) if top <= 2000 else (1, 10, 100, 1000, 10000, 100000, 1000000)
    latency.set_yticks([t for t in ticks if t <= top])
    latency.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda value, _: f"{value:g}"))
    latency.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    for ax in (done, latency):
        ax.set_xlim(rates[0] - span * 0.08, rates[-1] + span * 0.08)
        rate_ticks(ax, rates)
    fig.subplots_adjust(wspace=0.25)
    under = "No agent · go-tpc open loop, 32 connections · 5 minutes a rate" + series_note()
    above = 1.04
    if len(shown) > 1:
        under += " · right: solid average, dashed P95"
        above = names_above(done, [(key, name, color, "o") for key, name, color in shown], center=1.07)
    titled(done, f"Figure {number}. OLTP alone", under, above)
    save(fig, figures, "tpcc-alone-oltp")


def rates_of(text: str) -> tuple[float, ...]:
    return tuple(float(x) for x in text.split(",") if x.strip())


def main() -> None:
    parser = argparse.ArgumentParser(description="The TPC-C cross's figures and table")
    parser.add_argument("out", type=Path, nargs="+",
                        help="the directories with cross.jsonl, agents.jsonl and oltp.jsonl; where two have the same "
                             "run, the later one's is drawn; the figures go into the last")
    parser.add_argument("--agents", type=rates_of, default=AGENTS_PER_MIN,
                        help="the T-line's agent rates, requests a minute (default 6,15,30)")
    parser.add_argument("--oltp", type=rates_of, default=OLTP_TPS,
                        help="the A-line's OLTP rates, transactions a second (default 200,500,800,1100,1400)")
    parser.add_argument("--centre", type=rates_of, default=None,
                        help="the point both lines share, requests a minute and transactions a second "
                             "(default: the middle rate of each)")
    parser.add_argument("--figures", default="figures", help="the directory in OUT for the figures and tables")
    parser.add_argument("--lines", default="", help="the methods to draw, comma-separated (default: all)")
    parser.add_argument("--alone-only", action="store_true",
                        help="only each load alone, as Figures 1 (the agent) and 2 (OLTP), a line a method and a "
                             "database")
    parser.add_argument("--database", choices=[key for key, *_ in DATABASES], default=None,
                        help="a series of one database: its OLTP alone only, and its name in the subtitles")
    parser.add_argument("--oltp-of", default="",
                        help="the databases whose OLTP alone is drawn, comma-separated (default: --database's, "
                             "or every one)")
    parser.add_argument("--numbers", type=rates_of, default=None,
                        help="the numbers of the figures of the agent alone and of OLTP alone (default 1,2 with "
                             "--alone-only, else 6,7); 0 leaves that figure out")
    parser.add_argument("--warehouses", type=int, default=20,
                        help="go-tpc's warehouses: only those runs, and a number other than 20 in the subtitles")
    parser.add_argument("--skewness", type=float, default=1.5,
                        help="the agent's skew: only those runs (OLTP runs have none), named in the subtitles")
    args = parser.parse_args()
    global LINES, SERIES, OLTP_OF, WAREHOUSES, SKEWNESS
    WAREHOUSES, SKEWNESS = args.warehouses, args.skewness
    if args.lines:
        wanted = [name.strip() for name in args.lines.split(",") if name.strip()]
        unknown = set(wanted) - {m for m, *_ in LINES}
        if unknown:
            parser.error(f"--lines: no such method: {', '.join(sorted(unknown))}")
        LINES = tuple(line for line in LINES if line[0] in wanted)
    SERIES = args.database or ""
    if args.oltp_of:
        OLTP_OF = tuple(name.strip() for name in args.oltp_of.split(",") if name.strip())
        unknown = set(OLTP_OF) - {key for key, *_ in DATABASES}
        if unknown:
            parser.error(f"--oltp-of: no such database: {', '.join(sorted(unknown))}")
    elif SERIES:
        OLTP_OF = (SERIES,)
    numbers = args.numbers or ((1, 2) if args.alone_only else (6, 7))
    if len(numbers) != 2:
        parser.error("--numbers takes two figure numbers")
    try:
        if args.centre is not None and len(args.centre) != 2:
            raise ValueError("--centre takes an agent rate and an OLTP rate")
        configure(args.agents, args.oltp, args.centre)
    except ValueError as exc:
        parser.error(str(exc))
    figures = args.out[-1] / args.figures
    figures.mkdir(exist_ok=True)
    agents, oltp = read_alone(args.out)
    if agents or oltp:
        with (figures / "alone.csv").open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=ALONE_COLUMNS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(agents + oltp)
        print(f"wrote {figures / 'alone.csv'} ({len(agents) + len(oltp)} runs)")
        if numbers[0]:
            agents_alone(agents, figures, int(numbers[0]))
        if numbers[1]:
            oltp_alone(oltp, figures, int(numbers[1]))
    if args.alone_only:
        return
    got = read(args.out)
    if not got:
        print(f"no point of the cross in {' '.join(map(str, args.out))}")
        return
    order = {m: i for i, (m, *_) in enumerate(LINES)}
    rows = sorted(got.values(), key=lambda r: ([p for p, *_ in CROSS].index(r["point"]), order.get(r["method"], 9)))
    with (figures / "cross.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {figures / 'cross.csv'} ({len(rows)} runs)")
    design(figures)
    rate_line(got, A_LINE, "oltp_offered_tps", "agent_placed_per_min", "OLTP offered rate (TPS)",
              "Agent requests placed /min",
              ("Figure 1. Agent progress under increasing OLTP pressure",
               f"Fixed agent arrival = {CENTRE_AGENT:g} requests/min · skewness {SKEWNESS:g}" + series_note()), CENTRE_AGENT,
              figures, "tpcc-cross-a-line")
    rate_line(got, T_LINE, "agent_offered_per_min", "oltp_committed_tps", "Agent offered rate (requests/min)",
              "OLTP transactions committed (TPS)",
              ("Figure 2. OLTP throughput under increasing agent pressure",
               f"Fixed OLTP arrival = {CENTRE_OLTP:g} TPS · skewness {SKEWNESS:g}" + series_note()), CENTRE_OLTP, figures,
              "tpcc-cross-t-line")
    planes(got, figures)
    one_plane(got, figures)
    llm_calls(got, figures)


if __name__ == "__main__":
    main()
