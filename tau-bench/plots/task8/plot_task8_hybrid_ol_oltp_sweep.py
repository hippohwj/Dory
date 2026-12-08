#!/usr/bin/env python3
"""
hybrid-ol, the hybrid at fixed rates with the OLTP rate swept: the booking
requests at 4 a minute beside OLTP transactions at one rate after another,
from none to more than the database server does (the stage
hybrid-ol-cross's point A2 run with results/hybrid-ol-cross-run.sh's
OLTP=<rate>, and here with MIX=seat_hold:50,ops_retime:50 and
MODEL_SECONDS=3: no price change, model calls of 3 s, so a request takes
12 s without conflicts; hotspot:0.8, a 100 s deadline, commits that do not
wait for the log's flush, the database server at one processor, 5 minutes
of arrivals, all of them measured). The table and the figures go up to
an OLTP rate of 1200 a second (HIGHEST); a run at a higher rate is not
read.

It reads the runs.jsonl and requests.jsonl of the directories
results/hybrid-ol-cross-m<weights>-d<seconds>-o<rate>-r<repetition>-<set>,
a line for each method and set, as plot_task8_hybrid_ol_cross.py has them
(Plain and Long-SSI on PostgreSQL, Long-2PL, Long-OCC and dory(2PL) on
SQL Server), and the sets of the long transaction with a prompt cache and
dory-facts' facts (the run script's FACTS=1, the method long-ssi-facts;
...-<set>-facts), which give the lines Long-SSI-prompt-cache,
Long-2PL-prompt-cache and Long-OCC-prompt-cache: each in its long
transaction's color and marker shape, drawn dashed with filled markers.
The five lines have their figures, and where the directories hold runs of
the prompt-cache lines all eight lines have figures of their own too
(...-prompt-cache-agents and so on); the table has every line.
A set may be run with the database server on more processors
(...-d<seconds>-cpu<N>-o<rate>-...): its runs are points of their line like
any other, and the table's cpus column says on how many processors a run
was. A set whose OLTP transactions ran as natively compiled procedures
(...-d<seconds>-proc-cpu<N>-o<rate>-..., the run script's PROCEDURES=1)
takes the place of its line's other runs at that rate, in the table and in
the figures; the table's oltp_procedures column says so. Otherwise, where a
line has runs on several numbers of processors at a rate and repetition,
the run on the most processors is kept.

Everything is what the run line's `measured` has for the 5 minutes of
arrivals, the one time in which every line has both loads: a run goes on
until its last request ends, so what its OLTP transactions do afterwards
differs from line to line (task8_hybrid_ol.measured). The OLTP latency is
that of the transactions done in the measured time (done_latency_ms). At
a point where the transactions done a second are more than 5% below the
arrivals the backlog grows for as long as the run lasts and a latency is
no steady value: the table marks the point (oltp_backlog) and the latency
figures leave it out. The LLM calls per succeeded task are the model
calls of the requests that ended in the measured time, over those of
them that were booked (a request that timed out brings its calls and no
success); a point where none was booked has no such number and that
figure leaves it out.

It writes

    task8-hybrid-ol-oltp-sweep-<sets>.csv      a row a run: the line, the OLTP transactions a second
                                               asked for, the repetition, the requests completed a
                                               minute, the share that timed out, the requests' mean
                                               and P95 latency, the OLTP transactions done a second,
                                               the backlog's growth a second and whether it counts as
                                               growing, the mean and P95 latency of the transactions
                                               done in the measured time, the bookings whose search saw
                                               another fare or inventory, the requests booked in the
                                               measured time, the LLM calls of the requests that ended
                                               in it and the calls per succeeded task, and the run
    task8-hybrid-ol-oltp-sweep-<sets>-agents   the requests completed a minute against the OLTP rate
    task8-hybrid-ol-oltp-sweep-<sets>-oltp     the OLTP transactions done a second against the rate
                                               they arrive at, from 100 a second on
    task8-hybrid-ol-oltp-sweep-<sets>-latency  the mean latency of the OLTP transactions done, and
    task8-hybrid-ol-oltp-sweep-<sets>-latency-p95  their P95
    task8-hybrid-ol-oltp-sweep-<sets>-llm-calls    the LLM calls per succeeded task against the OLTP rate
    task8-hybrid-ol-oltp-sweep-<sets>-prompt-cache-...  the same five figures with the prompt-cache lines too

(<sets>: the mix and the model call's seconds, m50-0-50-d3). The rates
below 10 a second stand one beside the other at the left of the OLTP
axis, the others to scale at their right, with a break between the two.
Where lines lie on each other, the stretch shows their colors in turn and
their markers stand side by side. A point is the mean of its repetitions.
A figure draws what the directories have.

From tau-bench/ (needs numpy and matplotlib):

    python plots/task8/plot_task8_hybrid_ol_oltp_sweep.py [--results DIRECTORY] [--mix WEIGHTS] [--model-seconds S]
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Callable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matplotlib.lines  # noqa: E402
import matplotlib.transforms  # noqa: E402
import plot_task8_hybrid_ol_cross as cross  # noqa: E402
import plot_task8_paper as paper  # noqa: E402
from plot_task8_paper import plt  # noqa: E402

# The long transaction with a prompt cache and dory-facts' facts: its long transaction's color and marker shape,
# drawn dashed with filled markers (CACHED), each line right after its long transaction's.
PLAIN, LONG_SSI, LONG_2PL, LONG_OCC, DORY = cross.LINES
CACHED = {line[2] for line in cross.CACHED_LINES}
LINES = (PLAIN, LONG_SSI, cross.CACHED_LINES[0], LONG_2PL, cross.CACHED_LINES[1], LONG_OCC, cross.CACHED_LINES[2],
         DORY)
INK, SIZE, PANEL = cross.INK, cross.SIZE, cross.PANEL
BACKLOG_GROWS = 0.05  # of the arrival rate, as task8_hybrid_ol.PASS_BACKLOG_GROWTH judges the requests' backlog
REQUESTS_A_MINUTE = 4
SMALL = 10.0  # rates below it stand side by side, left of the break
HIGHEST = 1200.0  # the highest OLTP rate the table and the figures have
COLUMNS = [
    "baseline", "cpus", "oltp_procedures", "oltp_offered_tps", "rep", "agent_committed_per_min", "agent_timeout_ratio", "agent_mean_s",
    "agent_p95_s", "oltp_committed_tps", "oltp_backlog_growth", "oltp_backlog", "oltp_done_mean_ms",
    "oltp_done_p95_ms", "inconsistent_bookings", "agent_succeeded", "llm_calls", "llm_calls_per_succeeded_task",
    "valid", "run_id",
]


# ============================================================
# The runs
# ============================================================

def directory_pattern(mix: str, seconds: str) -> re.Pattern:
    of_d = "" if float(seconds) == 5 else f"d{seconds}-"  # the stage's own 5 s are in no set's name
    return re.compile(
        rf"hybrid-ol-cross-m{re.escape(mix)}-{re.escape(of_d)}(proc-)?(?:cpu(\d+)-)?o([0-9.]+)-r(\d+)-"
        r"(" + "|".join(re.escape(line[0]) for line in LINES) + ")"
    )


def row_of(name: str, cpus: int, rate: float, repetition: int, line: dict, records: list[dict],
           procedures: bool = False) -> dict:
    """
    A run's row of the table, from the run line's measured time and the run's request records; procedures: its
    set ran the OLTP transactions as natively compiled procedures.
    """

    window = line["measured"]
    requests, oltp = window["requests"], window.get("oltp") or {}
    growth = (oltp.get("backlog") or {}).get("growth_per_second")
    done = oltp.get("done_latency_ms") or {}
    ended = [record for record in records if window["begin"] <= record["end"] < window["end"]]
    succeeded = sum(record["outcome"] == "booked" for record in ended)
    calls = sum(sum((record.get("reasoning") or {}).values()) for record in ended)
    return {
        "baseline": name,
        "cpus": cpus,
        "oltp_procedures": procedures,
        "oltp_offered_tps": rate,
        "rep": repetition,
        "agent_committed_per_min": requests["completed_per_minute"],
        "agent_timeout_ratio": requests["timed_out_share"],
        "agent_mean_s": requests["latency_s"]["mean"],
        "agent_p95_s": requests["latency_s"]["p95"],
        "oltp_committed_tps": oltp.get("done_per_second"),
        "oltp_backlog_growth": growth,
        "oltp_backlog": None if growth is None else growth > BACKLOG_GROWS * oltp["arrived_per_second"],
        "oltp_done_mean_ms": done.get("mean"),
        "oltp_done_p95_ms": done.get("p95"),
        "inconsistent_bookings": line.get("inconsistent"),
        "agent_succeeded": succeeded,
        "llm_calls": calls,
        "llm_calls_per_succeeded_task": round(calls / succeeded, 3) if succeeded else None,
        "valid": line["valid"],
        "run_id": line["run_id"],
    }


def lines_of(rows: list[dict]) -> list[tuple]:
    """The lines the rows have, in LINES' order."""

    names = {row["baseline"] for row in rows}
    return [line for line in LINES if line[2] in names]


def read(results: Path, pattern: re.Pattern) -> list[dict]:
    """
    A row for the last run of each line, rate and repetition in the directories that have one; where a line has a
    run with procedures at a rate, that rate's other runs of the line are left out, and of runs on several numbers
    of processors the one on the most is kept.
    """

    rows: dict[tuple, dict] = {}
    for directory in sorted(results.iterdir()):
        of_sweep = pattern.fullmatch(directory.name)
        if not of_sweep or not (directory / "runs.jsonl").exists():
            continue
        procedures, cpus = bool(of_sweep[1]), int(of_sweep[2] or 1)
        rate, repetition, ending = float(of_sweep[3]), int(of_sweep[4]), of_sweep[5]
        if rate > HIGHEST:
            continue
        records: dict[tuple, list[dict]] = {}
        for text in (directory / "requests.jsonl").read_text().splitlines():
            record = json.loads(text)
            records.setdefault((record["method"], record["run_id"]), []).append(record)
        for text in (directory / "runs.jsonl").read_text().splitlines():
            line = json.loads(text)
            if not line.get("measured") or abs(line["hybrid_ol"]["rate"] * 60 - REQUESTS_A_MINUTE) > 1e-6:
                continue
            for own in LINES:
                if (own[0], own[1]) == (ending, line["method"]):
                    row = row_of(own[2], cpus, rate, repetition, line,
                                 records.get((line["method"], line["run_id"]), []), procedures)
                    before = rows.get((own[2], rate, repetition))
                    if before is None or (row["oltp_procedures"], cpus) >= (before["oltp_procedures"], before["cpus"]):
                        rows[(own[2], rate, repetition)] = row
    # A line's runs with procedures take the place of its other runs at their rate (whatever the processors).
    replaced = {(row["baseline"], row["oltp_offered_tps"]) for row in rows.values() if row["oltp_procedures"]}
    kept = [
        row for row in rows.values()
        if row["oltp_procedures"] or (row["baseline"], row["oltp_offered_tps"]) not in replaced
    ]
    order = {line[2]: number for number, line in enumerate(LINES)}
    return sorted(kept, key=lambda row: (order[row["baseline"]], row["oltp_offered_tps"], row["rep"]))


def averaged(rows: list[dict], column: str, keep: Callable[[dict], bool] = lambda row: True) -> dict[str, dict]:
    """Per line: the rate -> the repetitions' mean of a column, over the rows to keep that have it."""

    values: dict[str, dict[float, list[float]]] = {}
    for row in rows:
        if row[column] is not None and keep(row):
            values.setdefault(row["baseline"], {}).setdefault(row["oltp_offered_tps"], []).append(row[column])
    return {name: {rate: sum(of) / len(of) for rate, of in sorted(by_rate.items())} for name, by_rate in values.items()}


def table(rows: list[dict], name: str) -> None:
    with open(paper.OUT / f"{name}.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows({k: "" if v is None else v for k, v in row.items()} for row in rows)
    print(f"wrote figures/{name}.csv")


# ============================================================
# The figures
# ============================================================

def places(rates: list[float]) -> dict[float, float]:
    """
    Where each rate stands on the OLTP axis: the small ones (below SMALL) one unit apart from the left, the
    others to scale at their right, over three times the small ones' width, after a gap of one unit.
    """

    small, large = [r for r in rates if r < SMALL], [r for r in rates if r >= SMALL]
    at = {rate: float(number) for number, rate in enumerate(small)}
    if not large:
        return at
    begin = len(small) + (0.0 if not small else 0.6)
    across = max(3.0 * max(len(small), 1), 1.0)
    low, high = (0.0 if not small else large[0]), large[-1]
    for rate in large:
        at[rate] = begin + (across * (rate - low) / (high - low) if high > low else 0.0)
    return at


def oltp_axis(ax, fig, rates: list[float], at: dict[float, float]) -> None:
    """The OLTP axis's ticks at the rates run (a label left out where it would touch the one before it)."""

    small, large = [r for r in rates if r < SMALL], [r for r in rates if r >= SMALL]
    ordered = sorted(at.values())
    ax.set_xlim(ordered[0] - 0.5, ordered[-1] + 0.5)
    # A unit of the axis in inches, and a label's width there: about 0.62 of the font's size a digit.
    unit = ax.get_position().width * fig.get_figwidth() / (ordered[-1] - ordered[0] + 1.0)
    digit = 0.62 * SIZE["tick"] / 72

    def width(rate: float) -> float:
        return sum(digit * (0.5 if character == "." else 1.0) for character in f"{rate:g}")

    labelled: list[float] = []
    for rate in rates:
        if not labelled or (at[rate] - at[labelled[-1]]) * unit >= (width(rate) + width(labelled[-1])) / 2 + 0.07:
            labelled.append(rate)
    ax.set_xticks([at[rate] for rate in labelled])
    ax.set_xticklabels([f"{rate:g}" for rate in labelled])
    ax.set_xticks([at[rate] for rate in rates if rate not in labelled], minor=True)
    if small and large:  # the break: where the axis stops standing the rates side by side
        middle = (at[small[-1]] + at[large[0]]) / 2
        for height in (0.0, 1.0):
            ax.text(middle, height, "//", transform=ax.get_xaxis_transform(), ha="center", va="center",
                    fontsize=SIZE["tick"], color=INK, zorder=6, clip_on=False,
                    bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.6})


def lines_and_markers(ax, fig, series: list[tuple[tuple, list[float], list[float]]],
                      same: Callable[[float, float], bool]) -> None:
    """
    Each line through its points (line, places, values). A stretch that several lines share (the same values at
    both of its ends) shows their colors in turn, in dashes; markers that fall on each other stand side by side.
    """

    stretches: dict[tuple[float, float], list[list[tuple]]] = {}
    for line, xs, ys in series:
        for (x1, y1), (x2, y2) in zip(zip(xs, ys), zip(xs[1:], ys[1:])):
            groups = stretches.setdefault((x1, x2), [])
            for group in groups:
                if same(group[0][1], y1) and same(group[0][2], y2):
                    group.append((line, y1, y2))
                    break
            else:
                groups.append([(line, y1, y2)])
    dash = 3.2  # in line widths
    for (x1, x2), groups in stretches.items():
        for group in groups:
            for number, (line, y1, y2) in enumerate(group):
                alone = (0, (4.0, 2.2)) if line[2] in CACHED else "-"  # a prompt-cache line dashed
                style = alone if len(group) == 1 else (number * dash, (dash, (len(group) - 1) * dash))
                ax.plot([x1, x2], [y1, y2], color=line[3], linewidth=1.8, linestyle=style, zorder=2,
                        solid_capstyle="butt", dash_capstyle="butt", clip_on=False)
    points: dict[float, list[list[tuple]]] = {}
    for line, xs, ys in series:
        for x, y in zip(xs, ys):
            groups = points.setdefault(x, [])
            for group in groups:
                if same(group[0][1], y):
                    group.append((line, y))
                    break
            else:
                groups.append([(line, y)])
    for x, groups in points.items():
        for group in groups:
            for number, (line, y) in enumerate(group):
                aside = (number - (len(group) - 1) / 2) * 7.0  # points
                moved = matplotlib.transforms.offset_copy(ax.transData, fig=fig, x=aside, y=0.0, units="points")
                ax.plot([x], [y], color=line[3], marker=line[4], markersize=6.5, linestyle="none",
                        markerfacecolor=line[3] if line[2] in CACHED else "white", markeredgewidth=1.5, zorder=3,
                        clip_on=False, transform=moved)


def of_sweep(mix: str, seconds: str) -> list[str]:
    """The lines under a figure's title: what the sweep holds fixed."""

    price = float(mix.split("-")[1])
    return [
        f"Fixed Agent arrival = {REQUESTS_A_MINUTE} workflows/min · model call {float(seconds):g} s",
        "skewness h = 0.8" + (" · no price change" if price == 0 else f" · price change {price:g}%"),
    ]


def names_above(ax, shown: list[tuple]) -> float:
    """
    The lines' names above the panel, each beside a sample of its line and marker: one row for up to four lines,
    else two rows. matplotlib fills a column before the next, so with all eight lines a long transaction stands
    above its prompt-cache line and Plain above dory(2PL) in the last column. Returns how far above the panel
    the figure's heading starts (titled's `above`).
    """

    order = [line for line in shown if line[2] not in (PLAIN[2], DORY[2])]
    order += [line for line in shown if line[2] in (PLAIN[2], DORY[2])]
    rows = 1 if len(order) <= 4 else 2
    columns = -(-len(order) // rows)
    handles = [
        matplotlib.lines.Line2D([], [], color=color, marker=marker, markersize=6.5, linewidth=1.8,
                                linestyle=(0, (4.0, 2.2)) if name in CACHED else "-",
                                markerfacecolor=color if name in CACHED else "white", markeredgewidth=1.5,
                                label=name)
        for _, _, name, color, marker in order
    ]
    ax.legend(handles=handles, fontsize=SIZE["name"], bbox_to_anchor=(0.5, 1.0), loc="lower center", ncol=columns,
              borderaxespad=0.3, frameon=False, columnspacing=0.8, handletextpad=0.4, handlelength=2.2)
    return 1.13 + 0.075 * (rows - 1)


def titled(ax, title: str, under: list[str], above: float) -> None:
    """The figure's title and the lines under it, `above` the panel (in panel heights), as the cross's figures."""

    for number, text in enumerate(reversed(under)):
        ax.text(0, above + 0.078 * number, text, transform=ax.transAxes, fontsize=SIZE["name"], color=INK,
                ha="left", va="bottom")
    ax.text(0, above + 0.078 * len(under) + 0.007, title, transform=ax.transAxes, fontsize=SIZE["axis"] - 1,
            fontweight="bold", color=INK, ha="left", va="bottom")


def against_rate(values: dict[str, dict], lines: list[tuple], name: str, ylabel: str, title: str, under: list[str],
                 top: float | None = None, log: bool = False, arrivals: bool = False) -> None:
    """
    A figure of a value against the OLTP rate asked for, a line a method. top: the axis goes to it and a little
    above (else to the values); log: a logarithmic axis; arrivals: the rates from SMALL on only, to scale, with
    the line of everything that arrives.
    """

    shown = [line for line in lines if values.get(line[2])]
    rates = sorted({rate for line in shown for rate in values[line[2]] if not arrivals or rate >= SMALL})
    if not shown or len(rates) < 2:
        return
    at = {rate: rate for rate in rates} if arrivals else places(rates)
    fig, ax = plt.subplots(figsize=PANEL)
    cross.axes(ax, "OLTP offered arrival rate (TPS)", ylabel)
    if arrivals:
        ax.set_xlim(0, rates[-1] * 1.06)
        ax.plot([0, rates[-1]], [0, rates[-1]], color=INK, linewidth=1.2, linestyle=(0, (1.5, 2.5)), zorder=1.5)
    else:
        oltp_axis(ax, fig, rates, at)
    series = []
    for line in shown:
        mine = [(at[rate], value) for rate, value in values[line[2]].items() if rate in at]
        series.append((line, [x for x, _ in mine], [y for _, y in mine]))
    most = max(y for _, _, ys in series for y in ys)
    least = min(y for _, _, ys in series for y in ys)
    if log:
        ax.set_yscale("log")
        ax.set_ylim(10 ** math.floor(math.log10(least)), 10 ** math.ceil(math.log10(most * 1.05)))
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda value, _: f"{value:g}"))
        same = lambda a, b: abs(math.log10(a) - math.log10(b)) <= 0.02  # noqa: E731
    else:
        ceiling = (top if top is not None else most) * 1.12
        ax.set_ylim(0, ceiling)
        if arrivals:  # the diagonal's name where it ends, or where it leaves the panel
            end = min(rates[-1], ceiling * 0.97)
            ax.annotate("all that arrive", (end, end), xytext=(-8, 8 if end == rates[-1] else -4),
                        textcoords="offset points", ha="right", va="bottom" if end == rates[-1] else "top",
                        fontsize=SIZE["number"], color=INK)
        same = lambda a, b: abs(a - b) <= ceiling / 220  # noqa: E731
    lines_and_markers(ax, fig, series, same)
    titled(ax, title, under, names_above(ax, shown))
    paper.save(fig, name)


def main() -> None:
    parser = argparse.ArgumentParser(description="hybrid-ol: the hybrid at fixed rates, the OLTP rate swept")
    parser.add_argument("--results", type=Path, default=paper.RESULTS,
                        help="the directory that holds the result sets (default: tau-bench/results)")
    parser.add_argument("--mix", metavar="WEIGHTS", default="50-0-50",
                        help="the sets' OLTP mix, the weights of seat_hold, price_change and ops_retime as their "
                        "names have them (default 50-0-50)")
    parser.add_argument("--model-seconds", metavar="S", default="3",
                        help="the seconds a model call takes in the sets, as their names have them (default 3)")
    args = parser.parse_args()
    if not re.fullmatch(r"[\d.]+-[\d.]+-[\d.]+", args.mix):
        parser.error(f"--mix {args.mix}: three weights, e.g. 50-0-50")
    if not re.fullmatch(r"\d+(\.\d+)?", args.model_seconds):
        parser.error(f"--model-seconds {args.model_seconds}: a number of seconds, e.g. 3")
    paper.OUT.mkdir(parents=True, exist_ok=True)
    rows = read(args.results, directory_pattern(args.mix, args.model_seconds))
    if not rows:
        print(f"no run of the sweep in {args.results}")
        return
    for row in rows:
        per = row["llm_calls_per_succeeded_task"]
        print(f"  {row['baseline']:<17} OLTP {row['oltp_offered_tps']:>6g}/s r{row['rep']}"
              + ("" if row["valid"] else " INVALID")
              + f": requests {row['agent_committed_per_min']:g}/min, timed out {row['agent_timeout_ratio']},"
              f" LLM calls per succeeded task {'none succeeded' if per is None else f'{per:g}'},"
              f" OLTP done {row['oltp_committed_tps']}/s"
              + (", backlog grows" if row["oltp_backlog"] else
                 f", latency of the done mean {row['oltp_done_mean_ms']} ms, P95 {row['oltp_done_p95_ms']} ms"))
    name = f"task8-hybrid-ol-oltp-sweep-m{args.mix}-d{args.model_seconds}"
    under = of_sweep(args.mix, args.model_seconds)
    lines = lines_of(rows)
    table(rows, name)
    figures(rows, [line for line in lines if line[2] not in CACHED], name, under)
    if any(line[2] in CACHED for line in lines):
        figures(rows, lines, f"{name}-prompt-cache", under)


def figures(rows: list[dict], lines: list[tuple], name: str, under: list[str]) -> None:
    """The sweep's five figures for these lines."""

    against_rate(averaged(rows, "agent_committed_per_min"), lines, f"{name}-agents",
                 "Agent committed goodput (workflows/min)", "Agent progress under increasing OLTP pressure", under,
                 top=REQUESTS_A_MINUTE)
    against_rate(averaged(rows, "oltp_committed_tps"), lines, f"{name}-oltp", "OLTP committed goodput (TPS)",
                 "OLTP throughput beside the agents", under, arrivals=True)
    steady = lambda row: row["oltp_backlog"] is False  # noqa: E731
    for column, ending, word in (("oltp_done_mean_ms", "latency", "mean"), ("oltp_done_p95_ms", "latency-p95", "P95")):
        against_rate(averaged(rows, column, steady), lines, f"{name}-{ending}", f"OLTP latency, {word} (ms)",
                     f"OLTP latency beside the agents ({word})",
                     [*under[:-1], under[-1] + " · left out: points where the backlog grows"], log=True)
    against_rate(averaged(rows, "llm_calls_per_succeeded_task"), lines, f"{name}-llm-calls",
                 "LLM calls per succeeded task", "LLM calls per succeeded task",
                 [*under[:-1], under[-1] + " · left out: points where no task succeeded"], log=True)


if __name__ == "__main__":
    main()
