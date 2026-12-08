#!/usr/bin/env python3
"""
hybrid-ol, the hybrid at fixed rates: the booking requests and the OLTP
transactions both open loop, each at a fixed arrival rate (the stage
hybrid-ol-cross of task8_hybrid_ol_compare: hotspot:0.8, so four of five
requests and four of five transactions want one date; d 5 s; a 100 s
deadline; commits that do not wait for the log's flush; the database
server at one processor). A run is one point (requests a minute, OLTP
transactions a second) of a cross of five:

    A1 (4, 500)   A2 (4, 700)   A3 (4, 900)      the A-line: the requests at 4 a minute
    T1 (2, 700)   A2 (4, 700)   T3 (6, 700)      the T-line: the OLTP at 700 a second

What a run gives is the pair measured in its 5 minutes of arrivals (no
warm-up): the requests completed a minute (booked or rejected; a request
that times out is not completed) and the OLTP transactions done a second
(run to their end: committed, or a hold that found no seats).

It reads the `run` command's runs.jsonl and requests.jsonl of the
directories results/hybrid-ol-cross-r<repetition>-<set>, a line for each
method and set:

    Plain (pg)  pg               PostgreSQL, no transaction around the request
    Long-SSI    pg               PostgreSQL, one long SERIALIZABLE transaction
    Long-2PL    mssql-2pl-ulock  SQL Server, lock-based, one long transaction, the seat rows
                                 read under update locks
    Long-OCC    mssql-occ        SQL Server, memory-optimized tables, one long transaction
    dory-facts(2PL)  mssql-2pl-ulock-dory
                                 SQL Server as for Long-2PL, the method dory-facts (Dory's
                                 short transactions); drawn at the points that were run

and, for what each load does alone at the cross's rates, the directories
results/hybrid-ol-cross-agents-<set>[-<rate>] (the requests alone at 2, 4
and 6 a minute) and results/hybrid-ol-cross-oltp-<set> (the `oltp`
command's oltp_alone.jsonl: the OLTP transactions alone at 500, 700 and
900 a second); with --hotspot 0.5 the sets of another share of the
requests on the one date, results/hybrid-ol-cross-h0.5-..., whose files
it names task8-hybrid-ol-cross-h0.5-..., and with --mix 50-0-50 the sets
of another OLTP mix (the weights of seat_hold, price_change and
ops_retime as the run script names them),
results/hybrid-ol-cross-m50-0-50-..., whose files it names
task8-hybrid-ol-cross-m50-0-50-.... Sets that hold the A-line only give
Figures 1, 3 and 4,

and writes

    task8-hybrid-ol-cross.csv        a row a run: the line, the point, the repetition, the two
                                     rates asked for and, in the measured time, the requests
                                     completed a minute, the OLTP transactions done a second,
                                     the shares of the requests that arrived in it that completed
                                     and that timed out, their latency (P95, P99; a request that
                                     timed out counts the time until it gave up), the OLTP
                                     transactions' P99 latency from their planned arrival, the
                                     aborts and the database steps a completed request (aborts:
                                     the serialization failures, lock timeouts and deadlocks that
                                     made a transaction run again; Dory: validates that met a
                                     conflict), how long a database transaction of the requests
                                     was open on average, and the growth of both backlogs a
                                     second; then what the plan's columns leave out: the requests
                                     booked a minute, the mean latencies, the OLTP transactions
                                     that committed a second, the requests rejected because the
                                     fare changed after their search, the bookings whose search
                                     saw another fare or inventory (the whole run's), and the run
    task8-hybrid-ol-cross-mean.csv   a row a line and point: the repetitions' mean, least and
                                     most of the two measured rates
    task8-hybrid-ol-cross-alone.csv  a row a load, line (the requests) or database (the OLTP
                                     transactions) and rate: what the load did alone, the rate
                                     asked for and the rate measured, the shares that completed
                                     and timed out, the latency and the backlog's growth
    task8-hybrid-ol-cross-design     Figure 0: the five points, the requests a minute against
                                     the OLTP transactions a second, as asked for
    task8-hybrid-ol-cross-a-line     Figure 1: the requests completed a minute against the OLTP
                                     transactions a second asked for (500, 700, 900), the
                                     requests at 4 a minute
    task8-hybrid-ol-cross-t-line     Figure 2: the OLTP transactions done a second against the
                                     requests a minute asked for (2, 4, 6), the OLTP at 700 a
                                     second
    task8-hybrid-ol-cross-planes     Figure 3: a panel a line, the cross's five points by what
                                     was measured, the OLTP transactions done a second across
                                     and the requests completed a minute up; the A-line solid,
                                     the T-line dashed
    task8-hybrid-ol-cross-plane      Figure 4: the same for all lines in one panel

The figures carry the titles and the axes' words of the experiment's plan
(agent: a booking request; goodput: what completed in the measured time).
Where two lines lie on each other, the stretch shows both colors in dashes.

A point is the mean of its repetitions, with a bar from the least to the
most of them when there are several. A figure draws what the directories
have: lines and points that were not run are left out, and a figure with
nothing to draw is not written.

From tau-bench/ (needs numpy and matplotlib):

    python plots/task8/plot_task8_hybrid_ol_cross.py [--results DIRECTORY] [--hotspot SHARE] [--mix WEIGHTS]
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matplotlib.lines  # noqa: E402
import matplotlib.ticker  # noqa: E402
import plot_task8_paper as paper  # noqa: E402
from plot_task8_paper import plt  # noqa: E402

DIRECTORY = re.compile(r"hybrid-ol-cross-r(\d+)-(pg|mssql-2pl-ulock|mssql-occ|mssql-2pl-ulock-dory)")
# Each load alone: the requests' directories (one a set, or one a set and rate) and the OLTP transactions'.
AGENTS_ALONE = re.compile(r"hybrid-ol-cross-agents-(pg|mssql-2pl-ulock|mssql-occ)(?:-\d+)?")
OLTP_ALONE = re.compile(r"hybrid-ol-cross-oltp-(pg|mssql-2pl-ulock|mssql-occ)")
DATABASE = {"pg": "PostgreSQL (SSI)", "mssql-2pl-ulock": "SQL Server (2PL)", "mssql-occ": "SQL Server (OCC)"}
INK = "#333333"  # the frame and the numbers
GRID = "#E6E6E6"
# A line: the result set's ending, the method run there, the line's name, color and marker. Plain and Long-SSI
# keep the colors of the other figures; Long-2PL gets a darker red than the rate figures' (their red is close to
# Plain's orange) and Long-OCC a slate.
LINES = (
    ("pg", "plain", "Plain (pg)", paper.COLOR["plain"], paper.MARKER["plain"]),
    ("pg", "long-ssi", "Long-SSI", paper.COLOR["long-ssi"], paper.MARKER["long-ssi"]),
    ("mssql-2pl-ulock", "long-ssi", "Long-2PL", "#C0392B", "v"),
    ("mssql-occ", "long-ssi", "Long-OCC", "#566573", "X"),
    ("mssql-2pl-ulock-dory", "dory-facts", "dory-facts(2PL)", paper.COLOR["dory-facts"], paper.MARKER["dory-facts"]),
)
# A point: its name, the requests a minute and the OLTP transactions a second asked for.
CROSS = (("A1", 4, 500), ("A2", 4, 700), ("A3", 4, 900), ("T1", 2, 700), ("T3", 6, 700))
A_LINE, T_LINE = ("A1", "A2", "A3"), ("T1", "A2", "T3")
CENTRE = "A2"
STALE_FARE = "payment amount does not add up"  # plain's booking rejects a fare that changed after its search so
PANEL = (8.6, 5.4)  # inches
SIZE = {"axis": 17, "tick": 14, "name": 14, "number": 12}
NAME = "task8-hybrid-ol-cross"
COLUMNS = [
    "baseline", "point", "rep", "agent_offered_per_min", "oltp_offered_tps", "agent_committed_per_min",
    "oltp_committed_tps", "agent_completion_ratio", "agent_timeout_ratio", "agent_p95_s", "agent_p99_s",
    "oltp_p99_ms", "agent_aborts_per_commit", "sql_exec_per_commit", "avg_physical_txn_ms", "agent_backlog_growth",
    "oltp_backlog_growth",
    # What the plan's columns leave out.
    "agent_booked_per_min", "agent_mean_s", "oltp_strictly_committed_tps", "oltp_mean_ms", "oltp_unfinished",
    "stale_fare_rejected", "inconsistent_bookings", "valid", "run_id",
]


# ============================================================
# The runs
# ============================================================

def point_of(line: dict) -> str | None:
    """The cross's point a run line is: by the two rates asked for."""

    block = line["hybrid_ol"]
    if not block["streams"] or not block.get("think"):
        return None
    a_minute, a_second = block["rate"] * 60, block["streams"] / block["think"]
    for name, requests, oltp in CROSS:
        if abs(a_minute - requests) < 1e-6 and abs(a_second - oltp) < 1e-6:
            return name
    return None


def aborts(request: dict) -> int:
    """A request's aborts: the failures that made a transaction run again; Dory: validates that met a conflict."""

    if "dory" in request:
        return request["dory"].get("conflicts", 0)
    return (request.get("serialization_failures") or {}).get("total", 0)


def row_of(name: str, repetition: int, line: dict, requests: list[dict]) -> dict:
    """A run's row of the table: the run line's measured time, and its requests that arrived in it."""

    window = line["measured"]
    block, of_requests, oltp = line["hybrid_ol"], window["requests"], window.get("oltp") or {}
    arrived = [r for r in requests if window["begin"] <= r["arrival"] < window["end"]]
    completed = sum(1 for r in arrived if r["outcome"] in ("booked", "rejected"))
    seconds = window["end"] - window["begin"]

    def each(total: float) -> float | None:
        return round(total / completed, 3) if completed else None

    return {
        "baseline": name,
        "point": point_of(line),
        "rep": repetition,
        "agent_offered_per_min": round(block["rate"] * 60, 6),
        "oltp_offered_tps": round(block["streams"] / block["think"], 6),
        "agent_committed_per_min": of_requests["completed_per_minute"],
        "oltp_committed_tps": oltp.get("done_per_second"),
        "agent_completion_ratio": of_requests["completion"],
        "agent_timeout_ratio": of_requests["timed_out_share"],
        "agent_p95_s": of_requests["latency_s"]["p95"],
        "agent_p99_s": of_requests["latency_s"]["p99"],
        "oltp_p99_ms": (oltp.get("latency_ms") or {}).get("p99"),
        "agent_aborts_per_commit": each(sum(aborts(r) for r in arrived)),
        "sql_exec_per_commit": each(sum(
            count for r in arrived for tool, count in r["tool_attempts"].items() if tool != "attempt"
        )),
        "avg_physical_txn_ms": ((window.get("transactions") or {}).get("open_ms") or {}).get("mean"),
        "agent_backlog_growth": of_requests["backlog"]["growth_per_second"],
        "oltp_backlog_growth": (oltp.get("backlog") or {}).get("growth_per_second"),
        "agent_booked_per_min": of_requests["booked_per_minute"],
        "agent_mean_s": of_requests["latency_s"]["mean"],
        "oltp_strictly_committed_tps": round(oltp["committed"] / seconds, 3) if oltp else None,
        "oltp_mean_ms": (oltp.get("latency_ms") or {}).get("mean"),
        "oltp_unfinished": oltp.get("unfinished"),
        "stale_fare_rejected": sum(
            1 for r in arrived if r["outcome"] == "rejected" and STALE_FARE in str(r.get("detail") or "")
        ),
        "inconsistent_bookings": line.get("inconsistent"),
        "valid": line["valid"],
        "run_id": line["run_id"],
    }


def directories(results: Path) -> list[tuple[Path, int, str]]:
    """The directories that hold runs: each with its repetition and its set's ending."""

    found = []
    for directory in sorted(results.iterdir()):
        of_cross = DIRECTORY.fullmatch(directory.name)
        if of_cross and (directory / "runs.jsonl").exists():
            found.append((directory, int(of_cross[1]), of_cross[2]))
    return found


def read(results: Path) -> list[dict]:
    """A row for the last run of each line, point and repetition in the directories that have one."""

    rows: dict[tuple, dict] = {}
    for directory, repetition, ending in directories(results):
        requests: dict[str, list[dict]] = {}
        for text in (directory / "requests.jsonl").read_text().splitlines():
            request = json.loads(text)
            requests.setdefault(request["run_id"], []).append(request)
        for text in (directory / "runs.jsonl").read_text().splitlines():
            line = json.loads(text)
            if not line.get("measured") or point_of(line) is None:
                continue
            for of_set, method, name, _, _ in LINES:
                if (of_set, method) == (ending, line["method"]):
                    rows[(name, point_of(line), repetition)] = row_of(name, repetition, line, requests[line["run_id"]])
    order = {name: number for number, (_, _, name, _, _) in enumerate(LINES)}
    points = {name: number for number, (name, _, _) in enumerate(CROSS)}
    return sorted(rows.values(), key=lambda row: (order[row["baseline"]], points[row["point"]], row["rep"]))


def means(rows: list[dict]) -> dict[tuple[str, str], dict]:
    """Per line and point: the repetitions' mean, least and most of the two measured rates."""

    grouped: dict[tuple[str, str], list[dict]] = {}
    for row in rows:
        if row["agent_committed_per_min"] is not None and row["oltp_committed_tps"] is not None:
            grouped.setdefault((row["baseline"], row["point"]), []).append(row)
    result = {}
    for key, of in grouped.items():
        requests = [row["agent_committed_per_min"] for row in of]
        oltp = [row["oltp_committed_tps"] for row in of]
        result[key] = {
            "runs": len(of),
            "agent_offered_per_min": of[0]["agent_offered_per_min"], "oltp_offered_tps": of[0]["oltp_offered_tps"],
            "requests": sum(requests) / len(of), "requests_least": min(requests), "requests_most": max(requests),
            "oltp": sum(oltp) / len(of), "oltp_least": min(oltp), "oltp_most": max(oltp),
        }
    return result


ALONE_COLUMNS = [
    "load", "baseline", "offered_rate", "measured_rate", "rate_unit", "completion_ratio", "timeout_ratio",
    "latency_mean", "latency_p95", "latency_p99", "latency_unit", "backlog_growth_per_s", "unfinished", "valid",
    "run_id",
]


def alone(results: Path) -> list[dict]:
    """
    What each load did alone at the cross's rates: a row for the last run of each line and rate of the requests
    (the measured time of a run without OLTP transactions), and of each database and rate of the OLTP
    transactions (the whole run of the `oltp` command).
    """

    requests: dict[tuple, dict] = {}
    oltp: dict[tuple, dict] = {}
    for directory in sorted(results.iterdir()):
        of_requests, of_oltp = AGENTS_ALONE.fullmatch(directory.name), OLTP_ALONE.fullmatch(directory.name)
        if of_requests and (directory / "runs.jsonl").exists():
            for text in (directory / "runs.jsonl").read_text().splitlines():
                line = json.loads(text)
                window = (line.get("measured") or {}).get("requests")
                if not window or line["hybrid_ol"].get("streams"):
                    continue
                for number, (of_set, method, name, _, _) in enumerate(LINES):
                    if (of_set, method) == (of_requests[1], line["method"]):
                        a_minute = round(line["hybrid_ol"]["rate"] * 60, 6)
                        requests[(number, a_minute)] = {
                            "load": "agents", "baseline": name, "offered_rate": a_minute,
                            "measured_rate": window["completed_per_minute"], "rate_unit": "workflows/min",
                            "completion_ratio": window["completion"], "timeout_ratio": window["timed_out_share"],
                            "latency_mean": window["latency_s"]["mean"], "latency_p95": window["latency_s"]["p95"],
                            "latency_p99": window["latency_s"]["p99"], "latency_unit": "s",
                            "backlog_growth_per_s": window["backlog"]["growth_per_second"], "unfinished": None,
                            "valid": line["valid"], "run_id": line["run_id"],
                        }
        if of_oltp and (directory / "oltp_alone.jsonl").exists():
            for text in (directory / "oltp_alone.jsonl").read_text().splitlines():
                line = json.loads(text)
                opened, summary = line.get("oltp_open") or {}, line["b_oltp_summary"]
                if not opened or not line.get("think"):
                    continue
                a_second = round(line["streams"] / line["think"], 6)
                done = summary["tpm"] / 60
                latency, unfinished = opened.get("latency_ms") or {}, opened.get("unfinished")
                oltp[(list(DATABASE).index(of_oltp[1]), a_second)] = {
                    "load": "oltp", "baseline": DATABASE[of_oltp[1]], "offered_rate": a_second,
                    "measured_rate": round(done, 3), "rate_unit": "TPS",
                    "completion_ratio": round(done / a_second, 4), "timeout_ratio": None,
                    "latency_mean": latency.get("mean"), "latency_p95": latency.get("p95"),
                    "latency_p99": latency.get("p99"), "latency_unit": "ms", "backlog_growth_per_s": None,
                    "unfinished": len(unfinished) if isinstance(unfinished, list) else unfinished,
                    "valid": line["valid"], "run_id": line["run_id"],
                }
    return [of[key] for of in (requests, oltp) for key in sorted(of)]


def alone_table(rows: list[dict]) -> None:
    with open(paper.OUT / f"{NAME}-alone.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=ALONE_COLUMNS)
        writer.writeheader()
        writer.writerows({k: "" if v is None else v for k, v in row.items()} for row in rows)
    print(f"wrote figures/{NAME}-alone.csv")


def tables(rows: list[dict], averaged: dict[tuple[str, str], dict]) -> None:
    with open(paper.OUT / f"{NAME}.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows({k: "" if v is None else v for k, v in row.items()} for row in rows)
    print(f"wrote figures/{NAME}.csv")
    with open(paper.OUT / f"{NAME}-mean.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["baseline", "point", "runs", "agent_offered_per_min", "oltp_offered_tps",
                         "agent_committed_per_min", "agent_committed_per_min_least", "agent_committed_per_min_most",
                         "oltp_committed_tps", "oltp_committed_tps_least", "oltp_committed_tps_most"])
        for (name, point), of in averaged.items():
            writer.writerow([name, point, of["runs"], f"{of['agent_offered_per_min']:g}",
                             f"{of['oltp_offered_tps']:g}", f"{of['requests']:.3f}", f"{of['requests_least']:.3f}",
                             f"{of['requests_most']:.3f}", f"{of['oltp']:.2f}", f"{of['oltp_least']:.2f}",
                             f"{of['oltp_most']:.2f}"])
    print(f"wrote figures/{NAME}-mean.csv")


# ============================================================
# The figures
# ============================================================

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


def names_above(ax, shown: list[tuple]) -> float:
    """
    The lines' names above the panel, each beside its marker: one row for up to four lines, two rows of three
    columns for more. Returns how far above the panel the figure's heading starts (titled's `above`).
    """

    columns, rows = (4, 1) if len(shown) <= 4 else (3, -(-len(shown) // 3))
    handles = [
        matplotlib.lines.Line2D([], [], color=color, marker=marker, markersize=7.5, linewidth=1.8,
                                markerfacecolor="white", markeredgewidth=1.6, label=name)
        for _, _, name, color, marker in shown
    ]
    ax.legend(handles=handles, fontsize=SIZE["name"], bbox_to_anchor=(0.5, 1.0), loc="lower center", ncol=columns,
              borderaxespad=0.3, frameon=False, columnspacing=1.2, handletextpad=0.4, handlelength=1.6)
    return 1.13 + 0.075 * (rows - 1)


def titled(ax, title: str, under: str, above: float) -> None:
    """The figure's title and the line under it, as the plan words them, `above` the panel (in panel heights)."""

    ax.text(0, above + 0.085, title, transform=ax.transAxes, fontsize=SIZE["axis"] - 1, fontweight="bold", color=INK,
            ha="left", va="bottom")
    ax.text(0, above, under, transform=ax.transAxes, fontsize=SIZE["name"], color=INK, ha="left", va="bottom")


def design(name: str) -> None:
    """Figure 0: the cross's five points as asked for; the A-line solid, the T-line dashed."""

    place = {point: (oltp, requests) for point, requests, oltp in CROSS}
    fig, ax = plt.subplots(figsize=PANEL)
    ax.plot(*zip(*(place[p] for p in A_LINE)), color=INK, linewidth=1.8, zorder=2)
    ax.plot(*zip(*(place[p] for p in T_LINE)), color=INK, linewidth=1.8, linestyle=(0, (4, 3)), zorder=2)
    for point, (x, y) in place.items():
        ax.plot([x], [y], marker="o", markersize=9, color=INK, markerfacecolor=INK if point == CENTRE else "white",
                markeredgewidth=1.6, linestyle="none", zorder=3)
        ax.annotate("A2 / T2" if point == CENTRE else point, (x, y), xytext=(10, 9), textcoords="offset points",
                    fontsize=SIZE["name"], color=INK)
    handles = [
        matplotlib.lines.Line2D([], [], color=INK, linewidth=1.8, label="A-line: Fixed agent arrival = 4/min"),
        matplotlib.lines.Line2D([], [], color=INK, linewidth=1.8, linestyle=(0, (4, 3)),
                                label="T-line: Fixed OLTP arrival = 700 TPS"),
    ]
    ax.legend(handles=handles, fontsize=SIZE["name"], bbox_to_anchor=(0, 1.0), loc="lower left", ncol=1,
              borderaxespad=0.3, frameon=False, handlelength=2.4)
    ax.set_xlim(400, 1000)
    ax.set_ylim(1, 7)
    ax.set_xticks([500, 700, 900])
    ax.set_yticks([2, 4, 6])
    axes(ax, "OLTP offered rate (TPS)", "Agent offered rate (workflows/min)")
    titled(ax, "Figure 0. Five-Point Workload Sampling Design", "", 1.12)
    paper.save(fig, name)


def whiskers(ax, x: float, y: float, of: dict, color: str, across: str | None, up: str | None) -> None:
    """
    The least and the most of a point's repetitions, when there are several: of the measured rate drawn across
    and of the one drawn up (requests or oltp; None: the axis shows a rate asked for).
    """

    if of["runs"] < 2:
        return

    def bar(rate: str | None, at: float) -> list[list[float]] | None:
        return None if rate is None else [[at - of[f"{rate}_least"]], [of[f"{rate}_most"] - at]]

    ax.errorbar([x], [y], xerr=bar(across, x), yerr=bar(up, y), color=color, linewidth=1.4, capsize=3.5,
                capthick=1.4, zorder=2, fmt="none")


def covered(ax, drawn: list[tuple[list[float], list[float], str]], xs: list[float], ys: list[float],
            within: float) -> None:
    """
    Where the line just drawn lies on one drawn before it (the same values at two points in a row), the one
    before is drawn again on top in dashes, so that the stretch shows both colors.
    """

    for before_xs, before_ys, color in drawn:
        before = dict(zip(before_xs, before_ys))
        for (x1, y1), (x2, y2) in zip(zip(xs, ys), zip(xs[1:], ys[1:])):
            if all(x in before and abs(before[x] - y) <= within for x, y in ((x1, y1), (x2, y2))) \
                    and before_xs.index(x2) - before_xs.index(x1) == 1:
                ax.plot([x1, x2], [y1, y2], color=color, linewidth=1.8, linestyle=(0, (5, 5)), zorder=2.5,
                        clip_on=False)


def rate_line(averaged: dict, points: tuple[str, ...], across: str, up: str, xlabel: str, ylabel: str,
              name: str, title: tuple[str, str], top: float) -> None:
    """
    A measured rate (`up`: requests or oltp) at the line's points, against the rate asked for (`across`). The
    axis goes to `top`, the rate at which the measured load arrives, and a little above it.
    """

    shown = [line for line in LINES if any((line[2], point) in averaged for point in points)]
    ordered = sorted({of[across] for (_, point), of in averaged.items() if point in points})
    if not shown or len(ordered) < 2:  # nothing was run, or one point only: no line to draw
        return
    fig, ax = plt.subplots(figsize=PANEL)
    axes(ax, xlabel, ylabel)
    at = {rate: rate for rate in ordered}
    step = ordered[1] - ordered[0] if len(ordered) > 1 else ordered[0] / 2
    ax.set_xlim(ordered[0] - step / 2, ordered[-1] + step / 2)
    ax.set_xticks(ordered)
    drawn: list[tuple[list[float], list[float], str]] = []
    for _, _, label, color, marker in shown:
        have = [averaged[(label, point)] for point in points if (label, point) in averaged]
        xs, ys = [at[of[across]] for of in have], [of[up] for of in have]
        ax.plot(xs, ys, color=color, linewidth=1.8, zorder=2, clip_on=False)
        ax.plot(xs, ys, color=color, marker=marker, markersize=7.5, linestyle="none", markerfacecolor="white",
                markeredgewidth=1.6, zorder=3, clip_on=False)
        for of, x, y in zip(have, xs, ys):
            whiskers(ax, x, y, of, color, None, up)
        covered(ax, drawn, xs, ys, top / 200)
        drawn.append((xs, ys, color))
    ax.set_ylim(0, top * 1.12)
    titled(ax, title[0], title[1], names_above(ax, shown))
    paper.save(fig, name)


def plane(ax, averaged: dict, line: tuple) -> bool:
    """A line's five points of the cross by what was measured; the A-line solid, the T-line dashed, the centre filled."""

    _, _, label, color, marker = line
    drawn = False
    for points, dashes in ((A_LINE, "-"), (T_LINE, (0, (4, 3)))):
        have = [averaged[(label, point)] for point in points if (label, point) in averaged]
        if len(have) > 1:
            ax.plot([of["oltp"] for of in have], [of["requests"] for of in have], color=color, linewidth=1.8,
                    linestyle=dashes, zorder=2)
    for point, _, _ in CROSS:
        of = averaged.get((label, point))
        if of is None:
            continue
        drawn = True
        ax.plot([of["oltp"]], [of["requests"]], color=color, marker=marker, markersize=8.5, linestyle="none",
                markerfacecolor=color if point == CENTRE else "white", markeredgewidth=1.6, zorder=3, clip_on=False)
        whiskers(ax, of["oltp"], of["requests"], of, color, "oltp", "requests")
    return drawn


def limits(averaged: dict) -> tuple[float, float]:
    """The planes' axes: to the largest rates asked for, or measured if that is more."""

    of_cross = [of for (_, point), of in averaged.items() if point in {name for name, _, _ in CROSS}]
    right = max([900.0] + [of["oltp_most"] for of in of_cross]) * 1.06
    asked = 6.0 if t_line_run(averaged) else 4.0  # the most requests a minute the points that were run ask for
    top = max([asked] + [of["requests_most"] for of in of_cross]) * 1.08
    return right, top


def t_line_run(averaged: dict) -> bool:
    """Whether a point of the T-line beside the centre was run: sets may hold the A-line only."""

    return any(point in T_LINE and point != CENTRE for _, point in averaged)


def of_plane(averaged: dict) -> str:
    """The line under the planes' title: the points that were run."""

    return (OF_PLANE if t_line_run(averaged) else "Three operating points · A-line (A1, A2, A3) · filled: A2") + OF_MIX


OF_SHARE = ""  # what a figure's heading says of the share on the one date, when the sets are named (of_sets)
OF_MIX = ""  # and of the OLTP mix, when the sets are another mix's
OF_PLANE = "Five operating points · solid: A-line (A1, A2, A3) · dashed: T-line (T1, A2, T3) · filled: A2/T2"


def one_plane(averaged: dict, name: str) -> None:
    """Figure 4: every line's five points in one plane."""

    shown = [line for line in LINES if any((line[2], point) in averaged for point, _, _ in CROSS)]
    if not shown:
        return
    fig, ax = plt.subplots(figsize=PANEL)
    for line in shown:
        plane(ax, averaged, line)
    right, top = limits(averaged)
    ax.set_xlim(0, right)
    ax.set_ylim(0, top)
    axes(ax, "OLTP committed goodput (TPS)", "Agent committed goodput (workflows/min)")
    titled(ax, "Figure 4. Joint throughput comparison" + OF_SHARE, of_plane(averaged), names_above(ax, shown))
    paper.save(fig, name)


def planes(averaged: dict, name: str) -> None:
    """Figure 3: a panel a line, its five points."""

    shown = [line for line in LINES if any((line[2], point) in averaged for point, _, _ in CROSS)]
    if not shown:
        return
    right, top = limits(averaged)
    fig, panels = plt.subplots(1, len(shown), figsize=(4.3 * len(shown), 4.2), sharey=True, squeeze=False)
    for ax, line in zip(panels[0], shown):
        plane(ax, averaged, line)
        ax.set_xlim(0, right)
        ax.set_ylim(0, top)
        axes(ax, "", "Agent committed goodput (workflows/min)" if ax is panels[0][0] else "")
        ax.set_title(line[2], fontsize=SIZE["name"], color=INK)
    fig.subplots_adjust(wspace=0.08)
    fig.supxlabel("OLTP committed goodput (TPS)", fontsize=SIZE["axis"], y=-0.04)  # one for the panels: they share it
    titled(panels[0][0], "Figure 3. Hybrid throughput plane" + OF_SHARE, of_plane(averaged), 1.13)
    paper.save(fig, name)


def of_sets(share: str | None, mix: str | None) -> None:
    """Read the sets of another share on the one date (hybrid-ol-cross-h<share>-...), of another OLTP mix
    (hybrid-ol-cross-m<weights>-..., the weights of seat_hold, price_change and ops_retime) or of both
    (h<share>-m<weights>-), name the files after them and say them in the headings of the figures of results
    (a mix by its price changes: the weight of price_change, of 100)."""
    global DIRECTORY, AGENTS_ALONE, OLTP_ALONE, NAME, OF_SHARE, OF_MIX
    parts = ([f"h{share}"] if share else []) + ([f"m{mix}"] if mix else [])
    sets, tag = "(pg|mssql-2pl-ulock|mssql-occ)", re.escape("-".join(parts))
    DIRECTORY = re.compile(rf"hybrid-ol-cross-{tag}-r(\d+)-(pg|mssql-2pl-ulock|mssql-occ|mssql-2pl-ulock-dory)")
    AGENTS_ALONE = re.compile(rf"hybrid-ol-cross-{tag}-agents-{sets}(?:-\d+)?")
    OLTP_ALONE = re.compile(rf"hybrid-ol-cross-{tag}-oltp-{sets}")
    NAME = "-".join(["task8-hybrid-ol-cross", *parts])
    OF_SHARE = f" · skewness h = {share or '0.8'}"  # another mix's figures say the stage's share too
    price = mix.split("-")[1] if mix else None
    OF_MIX = "" if price is None else " · no price change" if float(price) == 0 else f" · price change {price}%"


def main() -> None:
    parser = argparse.ArgumentParser(description="hybrid-ol: the hybrid at fixed rates, a cross of five points")
    parser.add_argument("--results", type=Path, default=paper.RESULTS,
                        help="the directory that holds the result sets (default: tau-bench/results)")
    parser.add_argument("--hotspot", metavar="SHARE",
                        help="the sets of another share of the requests on the one date, e.g. 0.5 (default: the "
                        "stage's 0.8, whose sets have no share in their names)")
    parser.add_argument("--mix", metavar="WEIGHTS",
                        help="the sets of another OLTP mix, by the weights of seat_hold, price_change and ops_retime "
                        "as their names have them, e.g. 50-0-50 (default: the sets with b_oltp's mix, which have "
                        "none in their names)")
    args = parser.parse_args()
    if args.mix and not re.fullmatch(r"[\d.]+-[\d.]+-[\d.]+", args.mix):
        parser.error(f"--mix {args.mix}: three weights, e.g. 50-0-50")
    if args.hotspot or args.mix:
        of_sets(args.hotspot, args.mix)
    paper.OUT.mkdir(parents=True, exist_ok=True)
    each_alone = alone(args.results)
    for row in each_alone:
        print(f"  alone: {row['load']:<6} {row['baseline']:<18} {row['offered_rate']:g} asked, {row['measured_rate']:g}"
              f" {row['rate_unit']} measured" + ("" if row["valid"] else " INVALID"))
    if each_alone:
        alone_table(each_alone)
    rows = read(args.results)
    if not rows:
        print(f"no run of the cross in {args.results}")
        return
    for row in rows:
        print(f"  {row['baseline']:<24} {row['point']} r{row['rep']}"
              + ("" if row["valid"] else " INVALID")
              + f": requests {row['agent_committed_per_min']:g}/min of {row['agent_offered_per_min']:g}"
              f" (booked {row['agent_booked_per_min']:g}), OLTP {row['oltp_committed_tps']:g}/s of"
              f" {row['oltp_offered_tps']:g}; completed {row['agent_completion_ratio']}, timed out"
              f" {row['agent_timeout_ratio']}, P95 {row['agent_p95_s']} s, OLTP P99 {row['oltp_p99_ms']} ms")
    averaged = means(rows)
    tables(rows, averaged)
    if t_line_run(averaged):  # the design shows the five points: not for sets that hold the A-line only
        design(f"{NAME}-design")
    rate_line(averaged, A_LINE, "oltp_offered_tps", "requests", "OLTP offered arrival rate (TPS)",
              "Agent committed goodput (workflows/min)", f"{NAME}-a-line",
              ("Figure 1. Agent progress under increasing OLTP pressure",
               "Fixed Agent arrival = 4 workflows/min" + OF_SHARE + OF_MIX), 4)
    rate_line(averaged, T_LINE, "agent_offered_per_min", "oltp", "Agent offered arrival rate (workflows/min)",
              "OLTP committed goodput (TPS)", f"{NAME}-t-line",
              ("Figure 2. OLTP throughput under increasing agent pressure",
               "Fixed OLTP arrival = 700 TPS" + OF_SHARE + OF_MIX), 700)
    planes(averaged, f"{NAME}-planes")
    one_plane(averaged, f"{NAME}-plane")


if __name__ == "__main__":
    main()
