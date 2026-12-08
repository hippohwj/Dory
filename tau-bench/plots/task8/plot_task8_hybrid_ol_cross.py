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
    dory(2PL)   mssql-2pl-ulock-dory
                                 SQL Server as for Long-2PL, the method dory-facts (Dory's
                                 short transactions); drawn at the points that were run

and the long transaction with a prompt cache and dory-facts' facts (the
run script's FACTS=1, the method long-ssi-facts; sets ending in -facts):
Long-SSI-prompt-cache (pg-facts), Long-2PL-prompt-cache
(mssql-2pl-ulock-facts) and Long-OCC-prompt-cache (mssql-occ-facts), each
in its long transaction's color and marker shape, drawn dashed with filled
markers (in Figure 3 a panel of its own under its long transaction's, in
Figure 4 with filled markers at every point). The figures named below have
the five lines; where the directories hold runs of a prompt-cache line,
the same figures with all eight lines come beside them
(task8-hybrid-ol-cross-...-prompt-cache-a-line and so on), with
Long-OCC-prompt-cache's runs also the same figures with the five lines
and that one only (...-occ-prompt-cache-a-line and so on), and the tables
have every line;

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
task8-hybrid-ol-cross-m50-0-50-.... With --model-seconds 3 it reads the
sets run with model calls of 3 s (d3 after the mix), and their A2 also from
the OLTP sweep's sets at 700 a second (...-d3-o700-r<repetition>-<set>, the
same point; a set at another OLTP rate gives no point of the cross). A set
may be run with the database server on more processors (cpu<N> before the
repetition or the rate) or, on memory-optimized tables, with the OLTP
transactions as natively compiled procedures (proc-cpu<N>-): of a line's
runs at a point, one with procedures is kept, else the one on the most
processors (the table's cpus and oltp_procedures columns). Sets that hold
the A-line only give Figures 1, 3 and 4,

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
                                     saw another fare or inventory (the whole run's), the run and
                                     the LLM calls per succeeded task (as in Figure 5)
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
    task8-hybrid-ol-cross-llm-calls  Figure 5: the LLM calls per succeeded task at the A-line's
                                     points (left) and the T-line's (right): the model calls of
                                     the requests that ended in the measured time, those that
                                     timed out included, over those of them booked; a point where
                                     none was booked is left out, and a line with none booked at
                                     any point is named without a marker

The figures carry the titles and the axes' words of the experiment's plan
(agent: a booking request; goodput: what completed in the measured time).
Where two lines lie on each other, the stretch shows both colors in dashes.

A point is the mean of its repetitions, with a bar from the least to the
most of them when there are several. A figure draws what the directories
have: lines and points that were not run are left out, and a figure with
nothing to draw is not written.

From tau-bench/ (needs numpy and matplotlib):

    python plots/task8/plot_task8_hybrid_ol_cross.py [--results DIRECTORY] [--hotspot SHARE] [--mix WEIGHTS]
        [--model-seconds S]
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

# A set of the cross: procedures, processors and an OLTP rate in place of the point's own (a point only when that
# rate is one of the cross's), then the repetition and the set's ending.
SETS = "(pg|mssql-2pl-ulock|mssql-occ|mssql-2pl-ulock-dory|pg-facts|mssql-2pl-ulock-facts|mssql-occ-facts)"
DIRECTORY = re.compile(rf"hybrid-ol-cross-(proc-)?(?:cpu(\d+)-)?(?:o[0-9.]+-)?r(\d+)-{SETS}")
# Each load alone: the requests' directories (one a set, or one a set and rate) and the OLTP transactions'.
AGENTS_ALONE = re.compile(r"hybrid-ol-cross-agents-(pg|mssql-2pl-ulock|mssql-occ)(?:-\d+)?")
OLTP_ALONE = re.compile(r"hybrid-ol-cross-oltp-(pg|mssql-2pl-ulock|mssql-occ)")
DATABASE = {"pg": "PostgreSQL (SSI)", "mssql-2pl-ulock": "SQL Server (2PL)", "mssql-occ": "SQL Server (OCC)"}
INK = "#333333"  # the frame and the numbers
GRID = "#E6E6E6"
# A line: the result set's ending, the method run there, the line's name, color and marker. Plain and Long-SSI
# keep the colors of the other figures; Long-2PL gets a darker red than the rate figures' (their red is close to
# Plain's orange) and Long-OCC a slate, with a diamond: a simple shape, so that its hollow markers and its
# prompt-cache line's filled ones are told apart at a glance (a cross's were not).
LINES = (
    ("pg", "plain", "Plain (pg)", paper.COLOR["plain"], paper.MARKER["plain"]),
    ("pg", "long-ssi", "Long-SSI", paper.COLOR["long-ssi"], paper.MARKER["long-ssi"]),
    ("mssql-2pl-ulock", "long-ssi", "Long-2PL", "#C0392B", "v"),
    ("mssql-occ", "long-ssi", "Long-OCC", "#566573", "D"),
    ("mssql-2pl-ulock-dory", "dory-facts", "dory(2PL)", paper.COLOR["dory-facts"], paper.MARKER["dory-facts"]),
)
# The long transaction with a prompt cache and dory-facts' facts (the run script's FACTS=1, sets ending in -facts):
# its long transaction's color and marker shape (figures draw it dashed with filled markers).
CACHED_LINES = (
    ("pg-facts", "long-ssi-facts", "Long-SSI-prompt-cache", LINES[1][3], LINES[1][4]),
    ("mssql-2pl-ulock-facts", "long-ssi-facts", "Long-2PL-prompt-cache", LINES[2][3], LINES[2][4]),
    ("mssql-occ-facts", "long-ssi-facts", "Long-OCC-prompt-cache", LINES[3][3], LINES[3][4]),
)
CACHED = {line[2] for line in CACHED_LINES}
# All eight, each long transaction followed by its prompt-cache line (the tables' order and the eight-line figures').
ALL_LINES = (LINES[0], LINES[1], CACHED_LINES[0], LINES[2], CACHED_LINES[1], LINES[3], CACHED_LINES[2], LINES[4])
# Only Long-OCC beside its prompt-cache line, the other lines without one (the figures ...-occ-prompt-cache-*).
OCC_LINES = (LINES[0], LINES[1], LINES[2], LINES[3], CACHED_LINES[2], LINES[4])
# Figure 3 with all eight: the long transactions and Plain above, their prompt-cache lines and dory(2PL) below.
PANELS = ((LINES[1], LINES[2], LINES[3], LINES[0]), (*CACHED_LINES, LINES[4]))
# and with Long-OCC's only: the long transactions above, Plain, dory(2PL) and Long-OCC-prompt-cache (under Long-OCC)
# below.
OCC_PANELS = ((LINES[1], LINES[2], LINES[3]), (LINES[0], LINES[4], CACHED_LINES[2]))
# A point: its name, the requests a minute and the OLTP transactions a second asked for.
CROSS = (("A1", 4, 500), ("A2", 4, 700), ("A3", 4, 900), ("T1", 2, 700), ("T3", 6, 700))
A_LINE, T_LINE = ("A1", "A2", "A3"), ("T1", "A2", "T3")
CENTRE = "A2"
STALE_FARE = "payment amount does not add up"  # plain's booking rejects a fare that changed after its search so
PANEL = (8.6, 5.4)  # inches
WIDE = (12.0, 5.4)  # with the prompt-cache lines: their names in four columns fit above the panel
SIZE = {"axis": 17, "tick": 14, "name": 14, "number": 12}
NAME = "task8-hybrid-ol-cross"
COLUMNS = [
    "baseline", "point", "rep", "agent_offered_per_min", "oltp_offered_tps", "agent_committed_per_min",
    "oltp_committed_tps", "agent_completion_ratio", "agent_timeout_ratio", "agent_p95_s", "agent_p99_s",
    "oltp_p99_ms", "agent_aborts_per_commit", "sql_exec_per_commit", "avg_physical_txn_ms", "agent_backlog_growth",
    "oltp_backlog_growth",
    # What the plan's columns leave out.
    "agent_booked_per_min", "agent_mean_s", "oltp_strictly_committed_tps", "oltp_mean_ms", "oltp_unfinished",
    "stale_fare_rejected", "inconsistent_bookings", "valid", "run_id", "cpus", "oltp_procedures",
    "llm_calls_per_succeeded_task",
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


def row_of(name: str, repetition: int, line: dict, requests: list[dict], cpus: int = 1,
           procedures: bool = False) -> dict:
    """
    A run's row of the table: the run line's measured time, and its requests that arrived in it; cpus and
    procedures: what its set's name says.
    """

    window = line["measured"]
    block, of_requests, oltp = line["hybrid_ol"], window["requests"], window.get("oltp") or {}
    arrived = [r for r in requests if window["begin"] <= r["arrival"] < window["end"]]
    completed = sum(1 for r in arrived if r["outcome"] in ("booked", "rejected"))
    seconds = window["end"] - window["begin"]
    ended = [r for r in requests if window["begin"] <= r["end"] < window["end"]]
    booked = sum(1 for r in ended if r["outcome"] == "booked")
    calls = sum(sum((r.get("reasoning") or {}).values()) for r in ended)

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
        "cpus": cpus,
        "oltp_procedures": procedures,
        "llm_calls_per_succeeded_task": round(calls / booked, 3) if booked else None,
    }


def directories(results: Path) -> list[tuple[Path, int, str, int, bool]]:
    """The directories that hold runs: each with its repetition, its set's ending, processors and procedures."""

    found = []
    for directory in sorted(results.iterdir()):
        of_cross = DIRECTORY.fullmatch(directory.name)
        if of_cross and (directory / "runs.jsonl").exists():
            found.append((directory, int(of_cross[3]), of_cross[4], int(of_cross[2] or 1), bool(of_cross[1])))
    return found


def read(results: Path, lines: tuple = LINES) -> list[dict]:
    """
    A row for the last run of each line, point and repetition in the directories that have one: of runs of a line
    at a point, one with procedures is kept, else the one on the most processors.
    """

    rows: dict[tuple, dict] = {}
    for directory, repetition, ending, cpus, procedures in directories(results):
        requests: dict[str, list[dict]] = {}
        for text in (directory / "requests.jsonl").read_text().splitlines():
            request = json.loads(text)
            requests.setdefault(request["run_id"], []).append(request)
        for text in (directory / "runs.jsonl").read_text().splitlines():
            line = json.loads(text)
            if not line.get("measured") or point_of(line) is None:
                continue
            for of_set, method, name, _, _ in lines:
                if (of_set, method) == (ending, line["method"]):
                    key = (name, point_of(line), repetition)
                    before = rows.get(key)
                    if before is None or (procedures, cpus) >= (before["oltp_procedures"], before["cpus"]):
                        rows[key] = row_of(name, repetition, line, requests[line["run_id"]], cpus, procedures)
    order = {name: number for number, (_, _, name, _, _) in enumerate(lines)}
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
        calls = [row["llm_calls_per_succeeded_task"] for row in of if row["llm_calls_per_succeeded_task"] is not None]
        result[key] = {
            "runs": len(of),
            "agent_offered_per_min": of[0]["agent_offered_per_min"], "oltp_offered_tps": of[0]["oltp_offered_tps"],
            "requests": sum(requests) / len(of), "requests_least": min(requests), "requests_most": max(requests),
            "oltp": sum(oltp) / len(of), "oltp_least": min(oltp), "oltp_most": max(oltp),
            "calls": sum(calls) / len(calls) if calls else None,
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


def names_above(ax, shown: list[tuple], line_sample: bool = True, absent: frozenset = frozenset(),
                center: float = 0.5) -> float:
    """
    The lines' names above the panel, each beside its marker: one row for up to four lines, two rows of three
    columns for more; with a prompt-cache line among them two rows of four, filled a column at a time, so that a
    long transaction stands above its prompt-cache line and Plain above dory(2PL). line_sample: the prompt-cache
    lines' sample dashed (False: solid, where dashes say something else). absent: lines named without a marker,
    as having nothing to draw; center: where the names are centred, in the panel's width. Returns how far above
    the panel the figure's heading starts (titled's `above`).
    """

    if any(line[2] in CACHED for line in shown):
        order = [line for line in shown if line[2] not in (LINES[0][2], LINES[4][2])]
        order += [line for line in shown if line[2] in (LINES[0][2], LINES[4][2])]
        rows = 2
        columns = -(-len(order) // rows)
        spacing, length, size = 0.7, 2.2, SIZE["name"] - 1
    else:
        order = shown
        columns, rows = (4, 1) if len(shown) <= 4 else (3, -(-len(shown) // 3))
        spacing, length, size = 1.2, 1.6, SIZE["name"]
    handles = [
        matplotlib.lines.Line2D([], [], linestyle="none", label=f"{name} (none succeeded)") if name in absent else
        matplotlib.lines.Line2D([], [], color=color, marker=marker, markersize=7.5, linewidth=1.8,
                                linestyle=(0, (4.0, 2.2)) if name in CACHED and line_sample else "-",
                                markerfacecolor=color if name in CACHED else "white", markeredgewidth=1.6,
                                label=name)
        for _, _, name, color, marker in order
    ]
    ax.legend(handles=handles, fontsize=size, bbox_to_anchor=(center, 1.0), loc="lower center", ncol=columns,
              borderaxespad=0.3, frameon=False, columnspacing=spacing, handletextpad=0.4, handlelength=length)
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
              name: str, title: tuple[str, str], top: float, lines: tuple = LINES) -> None:
    """
    A measured rate (`up`: requests or oltp) at the line's points, against the rate asked for (`across`). The
    axis goes to `top`, the rate at which the measured load arrives, and a little above it.
    """

    shown = [line for line in lines if any((line[2], point) in averaged for point in points)]
    ordered = sorted({of[across] for (_, point), of in averaged.items() if point in points})
    if not shown or len(ordered) < 2:  # nothing was run, or one point only: no line to draw
        return
    fig, ax = plt.subplots(figsize=WIDE if any(line[2] in CACHED for line in shown) else PANEL)
    axes(ax, xlabel, ylabel)
    at = {rate: rate for rate in ordered}
    step = ordered[1] - ordered[0] if len(ordered) > 1 else ordered[0] / 2
    ax.set_xlim(ordered[0] - step / 2, ordered[-1] + step / 2)
    ax.set_xticks(ordered)
    drawn: list[tuple[list[float], list[float], str]] = []
    for _, _, label, color, marker in shown:
        have = [averaged[(label, point)] for point in points if (label, point) in averaged]
        xs, ys = [at[of[across]] for of in have], [of[up] for of in have]
        cached = label in CACHED
        ax.plot(xs, ys, color=color, linewidth=1.8, zorder=2, clip_on=False,
                linestyle=(0, (4.0, 2.2)) if cached else "-")
        ax.plot(xs, ys, color=color, marker=marker, markersize=7.5, linestyle="none",
                markerfacecolor=color if cached else "white", markeredgewidth=1.6, zorder=3, clip_on=False)
        for of, x, y in zip(have, xs, ys):
            whiskers(ax, x, y, of, color, None, up)
        covered(ax, drawn, xs, ys, top / 200)
        drawn.append((xs, ys, color))
    ax.set_ylim(0, top * 1.12)
    titled(ax, title[0], title[1], names_above(ax, shown))
    paper.save(fig, name)


def plane(ax, averaged: dict, line: tuple, filled: bool = False) -> bool:
    """
    A line's five points of the cross by what was measured; the A-line solid, the T-line dashed, the centre filled
    (filled: every point, for a prompt-cache line among the others).
    """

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
                markerfacecolor=color if point == CENTRE or filled else "white", markeredgewidth=1.6, zorder=3,
                clip_on=False)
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


def of_plane(averaged: dict, cached: bool = False) -> str:
    """The line under the planes' title: the points that were run (cached: and the prompt-cache lines' markers)."""

    of = OF_PLANE if t_line_run(averaged) else "Three operating points · A-line (A1, A2, A3) · filled: A2"
    return of + (" (prompt-cache: all)" if cached else "") + OF_MIX


OF_SHARE = ""  # what a figure's heading says of the share on the one date, when the sets are named (of_sets)
OF_MIX = ""  # and of the OLTP mix, when the sets are another mix's
OF_PLANE = "Five operating points · solid: A-line (A1, A2, A3) · dashed: T-line (T1, A2, T3) · filled: A2/T2"


def one_plane(averaged: dict, name: str, lines: tuple = LINES) -> None:
    """Figure 4: every line's five points in one plane; a prompt-cache line's markers all filled."""

    shown = [line for line in lines if any((line[2], point) in averaged for point, _, _ in CROSS)]
    if not shown:
        return
    cached = any(line[2] in CACHED for line in shown)
    fig, ax = plt.subplots(figsize=WIDE if cached else PANEL)
    for line in shown:
        plane(ax, averaged, line, filled=line[2] in CACHED)
    right, top = limits(averaged)
    ax.set_xlim(0, right)
    ax.set_ylim(0, top)
    axes(ax, "OLTP committed goodput (TPS)", "Agent committed goodput (workflows/min)")
    titled(ax, "Figure 4. Joint throughput comparison" + OF_SHARE, of_plane(averaged, cached),
           names_above(ax, shown, line_sample=False))
    paper.save(fig, name)


def planes(averaged: dict, name: str, lines: tuple = LINES) -> None:
    """
    Figure 3: a panel a line, its five points; with a prompt-cache line among them two rows (PANELS, or
    OCC_PANELS for OCC_LINES), each prompt-cache line under its long transaction, a place whose line was not run
    left empty.
    """

    shown = [line for line in lines if any((line[2], point) in averaged for point, _, _ in CROSS)]
    if not shown:
        return
    right, top = limits(averaged)
    if any(line[2] in CACHED for line in shown):
        names = {line[2] for line in shown}
        grid = [[line if line[2] in names else None for line in row]
                for row in (OCC_PANELS if lines == OCC_LINES else PANELS)]
    else:
        grid = [shown]
    rows, columns = len(grid), len(grid[0])
    fig, panels = plt.subplots(rows, columns, figsize=(4.3 * columns, 4.2 * rows + 0.5 * (rows - 1)), sharey=True,
                               squeeze=False)
    for of_row, row in zip(panels, grid):
        for ax, line in zip(of_row, row):
            if line is None:
                ax.set_axis_off()
                continue
            plane(ax, averaged, line)
            ax.set_xlim(0, right)
            ax.set_ylim(0, top)
            axes(ax, "", "Agent committed goodput (workflows/min)" if ax is panels[0][0] and rows == 1 else "")
            ax.set_title(line[2], fontsize=SIZE["name"], color=INK)
    fig.subplots_adjust(wspace=0.08, hspace=0.32)
    if rows > 1:  # one for the rows: they share it
        fig.supylabel("Agent committed goodput (workflows/min)", fontsize=SIZE["axis"], x=0.08)
    fig.supxlabel("OLTP committed goodput (TPS)", fontsize=SIZE["axis"],  # one for the panels: they share it
                  y=-0.04 if rows == 1 else 0.04)
    titled(panels[0][0], "Figure 3. Hybrid throughput plane" + OF_SHARE, of_plane(averaged), 1.13)
    paper.save(fig, name)


def llm_calls(averaged: dict, name: str, lines: tuple = LINES) -> None:
    """
    Figure 5: the LLM calls per succeeded task, against the rate asked for, at the A-line's points (left panel)
    and the T-line's (right; not when the sets hold the A-line only); a point where no task succeeded is left out
    and a line with no succeeded task anywhere is named without a marker.
    """

    run = [line for line in lines if any((line[2], point) in averaged for point, _, _ in CROSS)]
    shown = [line for line in run if any((averaged.get((line[2], point)) or {}).get("calls") is not None
                                         for point, _, _ in CROSS)]
    if not shown:
        return
    sides = [side for side in (
        (A_LINE, "oltp_offered_tps", "OLTP offered arrival rate (TPS)", "A-line: agent arrival 4 workflows/min"),
        (T_LINE, "agent_offered_per_min", "Agent offered arrival rate (workflows/min)", "T-line: OLTP arrival 700 TPS"),
    ) if len({averaged[(line[2], point)][side[1]] for line in run for point in side[0]
              if (line[2], point) in averaged}) > 1]
    if not sides:
        return
    top = max(of["calls"] for of in averaged.values() if of.get("calls") is not None)
    cached = any(line[2] in CACHED for line in run)
    fig, panels = plt.subplots(1, len(sides), figsize=WIDE if cached or len(sides) > 1 else PANEL, sharey=True,
                               squeeze=False)
    for ax, (points, across, xlabel, heading) in zip(panels[0], sides):
        axes(ax, xlabel, "LLM calls per succeeded task" if ax is panels[0][0] else "")
        ordered = sorted({averaged[(line[2], point)][across] for line in run for point in points
                          if (line[2], point) in averaged})
        step = ordered[1] - ordered[0]
        ax.set_xlim(ordered[0] - step / 2, ordered[-1] + step / 2)
        ax.set_xticks(ordered)
        drawn: list[tuple[list[float], list[float], str]] = []
        for _, _, label, color, marker in shown:
            have = [averaged[(label, point)] for point in points
                    if (averaged.get((label, point)) or {}).get("calls") is not None]
            if not have:
                continue
            xs, ys = [of[across] for of in have], [of["calls"] for of in have]
            dashed = label in CACHED
            ax.plot(xs, ys, color=color, linewidth=1.8, zorder=2, clip_on=False,
                    linestyle=(0, (4.0, 2.2)) if dashed else "-")
            ax.plot(xs, ys, color=color, marker=marker, markersize=7.5, linestyle="none",
                    markerfacecolor=color if dashed else "white", markeredgewidth=1.6, zorder=3, clip_on=False)
            covered(ax, drawn, xs, ys, top / 200)
            drawn.append((xs, ys, color))
        ax.set_ylim(0, top * 1.25)
        ax.text(0.03, 0.96, heading, transform=ax.transAxes, fontsize=SIZE["name"] - 1, color=INK, ha="left",
                va="top")
    fig.subplots_adjust(wspace=0.08)
    absent = frozenset(line[2] for line in run if line not in shown)
    above = names_above(panels[0][0], run, absent=absent, center=0.5 if len(sides) == 1 else 1.04)
    titled(panels[0][0], "Figure 5. LLM calls per succeeded task" + OF_SHARE,
           "Model calls of all tasks that ended / tasks booked" + OF_MIX, above)
    paper.save(fig, name)


def of_sets(share: str | None, mix: str | None, seconds: str | None = None) -> None:
    """Read the sets of another share on the one date (hybrid-ol-cross-h<share>-...), of another OLTP mix
    (hybrid-ol-cross-m<weights>-..., the weights of seat_hold, price_change and ops_retime), of model calls of
    another time (d<seconds>- after the mix) or of several of them (h<share>-m<weights>-d<seconds>-), name the
    files after them and say them in the headings of the figures of results (a mix by its price changes: the
    weight of price_change, of 100)."""
    global DIRECTORY, AGENTS_ALONE, OLTP_ALONE, NAME, OF_SHARE, OF_MIX
    parts = ([f"h{share}"] if share else []) + ([f"m{mix}"] if mix else []) + ([f"d{seconds}"] if seconds else [])
    sets, tag = "(pg|mssql-2pl-ulock|mssql-occ)", re.escape("-".join(parts))
    DIRECTORY = re.compile(rf"hybrid-ol-cross-{tag}-(proc-)?(?:cpu(\d+)-)?(?:o[0-9.]+-)?r(\d+)-{SETS}")
    AGENTS_ALONE = re.compile(rf"hybrid-ol-cross-{tag}-agents-{sets}(?:-\d+)?")
    OLTP_ALONE = re.compile(rf"hybrid-ol-cross-{tag}-oltp-{sets}")
    NAME = "-".join(["task8-hybrid-ol-cross", *parts])
    OF_SHARE = f" · skewness h = {share or '0.8'}"  # another mix's figures say the stage's share too
    price = mix.split("-")[1] if mix else None
    OF_MIX = "" if price is None else " · no price change" if float(price) == 0 else f" · price change {price}%"
    OF_MIX += f" · model call {float(seconds):g} s" if seconds else ""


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
    parser.add_argument("--model-seconds", metavar="S",
                        help="the sets run with model calls of another time, as their names have them, e.g. 3 "
                        "(default: the stage's 5, which no set's name has)")
    args = parser.parse_args()
    if args.mix and not re.fullmatch(r"[\d.]+-[\d.]+-[\d.]+", args.mix):
        parser.error(f"--mix {args.mix}: three weights, e.g. 50-0-50")
    if args.model_seconds and not re.fullmatch(r"\d+(\.\d+)?", args.model_seconds):
        parser.error(f"--model-seconds {args.model_seconds}: a number of seconds, e.g. 3")
    seconds = args.model_seconds if args.model_seconds and float(args.model_seconds) != 5 else None
    if args.hotspot or args.mix or seconds:
        of_sets(args.hotspot, args.mix, seconds)
    paper.OUT.mkdir(parents=True, exist_ok=True)
    each_alone = alone(args.results)
    for row in each_alone:
        print(f"  alone: {row['load']:<6} {row['baseline']:<18} {row['offered_rate']:g} asked, {row['measured_rate']:g}"
              f" {row['rate_unit']} measured" + ("" if row["valid"] else " INVALID"))
    if each_alone:
        alone_table(each_alone)
    rows = read(args.results, ALL_LINES)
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
    figures(averaged, LINES, NAME)
    if any(row["baseline"] in CACHED for row in rows):
        figures(averaged, ALL_LINES, f"{NAME}-prompt-cache")
    if any(row["baseline"] == CACHED_LINES[2][2] for row in rows):
        figures(averaged, OCC_LINES, f"{NAME}-occ-prompt-cache")


def figures(averaged: dict, lines: tuple, name: str) -> None:
    """Figures 1 to 5 for these lines."""

    rate_line(averaged, A_LINE, "oltp_offered_tps", "requests", "OLTP offered arrival rate (TPS)",
              "Agent committed goodput (workflows/min)", f"{name}-a-line",
              ("Figure 1. Agent progress under increasing OLTP pressure",
               "Fixed Agent arrival = 4 workflows/min" + OF_SHARE + OF_MIX), 4, lines)
    rate_line(averaged, T_LINE, "agent_offered_per_min", "oltp", "Agent offered arrival rate (workflows/min)",
              "OLTP committed goodput (TPS)", f"{name}-t-line",
              ("Figure 2. OLTP throughput under increasing agent pressure",
               "Fixed OLTP arrival = 700 TPS" + OF_SHARE + OF_MIX), 700, lines)
    planes(averaged, f"{name}-planes", lines)
    one_plane(averaged, f"{name}-plane", lines)
    llm_calls(averaged, f"{name}-llm-calls", lines)


if __name__ == "__main__":
    main()
