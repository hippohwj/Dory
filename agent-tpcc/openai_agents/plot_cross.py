#!/usr/bin/env python3
"""
The TPC-C cross: the agent's requests and go-tpc's transactions, both open
loop at fixed rates, at seven points (cross.py's `point` lines in
OUT/cross.jsonl):

    A1 (15, 200)  A2 (15, 500)  A3 (15, 800)  A4 (15, 1100)  A5 (15, 1400)
                                T1 (6, 800)   A3 (15, 800)   T3 (30, 800)

(requests a minute, transactions a second). The A-line keeps the requests at
15 a minute (0.25 a second) and raises the OLTP rate; the T-line keeps the
OLTP rate at 800 a second and raises the requests. (Points at other rates in
cross.jsonl, such as the first A-line's 900, 1300 and 1600, are left out.) A point gives what was
measured in its 5 minutes of arrivals (no warm-up): the requests that ended
placed a minute and the OLTP transactions done a second.

Writes into OUT/figures: Figure 0 (the design), 1 (the A-line: requests
placed), 2 (the T-line: OLTP done), 3 (a throughput plane a method) and 5
(model calls per placed request), as PDF and PNG, and cross.csv, a row a run.
The four methods in one plane are not drawn: no four colors stay apart for
every pair, so Figure 3 gives each its own panel on shared axes.

    python openai_agents/plot_cross.py OUT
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

# A method: its name in the figures, color (the default palette's first four slots, in order) and marker.
LINES = (
    ("nocc", "nocc", "#257de0", "^"),
    ("postgres", "postgres", "#f47230", "o"),
    ("dory", "dory", "#00b894", "s"),
    ("dory-c2", "dory-c2", "#f2a600", "D"),
)
# A point: its name, the agent's requests a second and the OLTP transactions a second.
CROSS = (("A1", 0.25, 200), ("A2", 0.25, 500), ("A3", 0.25, 800), ("A4", 0.25, 1100), ("A5", 0.25, 1400),
         ("T1", 0.1, 800), ("T3", 0.5, 800))
A_LINE, T_LINE = ("A1", "A2", "A3", "A4", "A5"), ("T1", "A3", "T3")
CENTRE = "A3"
INK, GRID = "#333333", "#E6E6E6"
PANEL = (8.6, 5.4)
SIZE = {"axis": 17, "tick": 14, "name": 14}
COLUMNS = ["method", "point", "agent_offered_per_min", "oltp_offered_tps", "agent_placed_per_min",
           "agent_completed_per_min", "agent_placed", "agent_submitted", "agent_timed_out", "agent_avg_s",
           "agent_p95_s", "agent_p99_s", "agent_backlog_growth", "model_calls_per_placed", "tool_calls_per_placed",
           "aborts_per_placed", "agent_transactions_per_placed", "agent_txn_avg_ms", "agent_txn_p95_ms",
           "oltp_done_tps", "oltp_committed_tps", "oltp_unfinished", "oltp_avg_ms", "oltp_p95_ms", "oltp_p99_ms",
           "oltp_queue_max", "oltp_backlog_growth", "agent_cores", "go_tpc_cores", "db_cores", "machine_busy"]


def point_of(line: dict) -> str | None:
    for name, agent, oltp in CROSS:
        if abs(line["agent_rate"] - agent) < 1e-9 and abs(line["oltp_rate"] - oltp) < 1e-9:
            return name
    return None


def read(out: Path) -> dict[tuple[str, str], dict]:
    """(method, point) -> the measured values; a point run again keeps its last line."""

    got: dict[tuple[str, str], dict] = {}
    path = out / "cross.jsonl"
    for raw in path.read_text().splitlines() if path.exists() else []:
        line = json.loads(raw)
        point = point_of(line)
        if point is None:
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
            "oltp_done_tps": o["done_per_second"], "oltp_committed_tps": o.get("committed_per_second"),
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
    ax.legend(handles=handles, fontsize=SIZE["name"], bbox_to_anchor=(center, 1.0), loc="lower center", ncol=4,
              borderaxespad=0.3, frameon=False, columnspacing=1.2, handletextpad=0.4, handlelength=1.6)
    return 1.13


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
    """Figure 0: the seven points as asked for; the A-line solid, the T-line dashed, the centre filled."""

    place = {point: (oltp, agent * 60) for point, agent, oltp in CROSS}
    fig, ax = plt.subplots(figsize=PANEL)
    ax.plot(*zip(*(place[p] for p in A_LINE)), color=INK, linewidth=2, zorder=2)
    ax.plot(*zip(*(place[p] for p in T_LINE)), color=INK, linewidth=2, linestyle=(0, (4, 3)), zorder=2)
    for point, (x, y) in place.items():
        ax.plot([x], [y], marker="o", markersize=9, color=INK, markerfacecolor=INK if point == CENTRE else "white",
                markeredgewidth=1.8, linestyle="none", zorder=3)
        ax.annotate("A3 / T2" if point == CENTRE else point, (x, y), xytext=(8, 8), textcoords="offset points",
                    fontsize=SIZE["name"], color=INK)
    handles = [
        matplotlib.lines.Line2D([], [], color=INK, linewidth=2, label="A-line: agent arrival = 15 requests/min"),
        matplotlib.lines.Line2D([], [], color=INK, linewidth=2, linestyle=(0, (4, 3)),
                                label="T-line: OLTP arrival = 800 TPS"),
    ]
    ax.legend(handles=handles, fontsize=SIZE["name"], bbox_to_anchor=(0, 1.0), loc="lower left", ncol=1,
              borderaxespad=0.3, frameon=False, handlelength=2.4)
    ax.set_xlim(0, 1600)
    ax.set_ylim(0, 36)
    ax.set_xticks([200, 500, 800, 1100, 1400])
    ax.set_yticks([6, 15, 30])
    axes(ax, "OLTP offered rate (TPS)", "Agent offered rate (requests/min)")
    titled(ax, "Figure 0. Seven-point workload sampling design", "", 1.2)
    save(fig, figures, "tpcc-cross-design")


def dodge(index: int, count: int, span: float) -> float:
    """How far a method's markers move sideways, so that methods at the same value stay visible side by side."""

    return (index - (count - 1) / 2) * span * 0.018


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
    ax.set_xticks(ordered)
    for index, (method, _, color, marker) in enumerate(shown):
        have = [got[(method, p)] for p in points if (method, p) in got]
        shift = dodge(index, len(shown), span)
        xs, ys = [of[across] + shift for of in have], [of[up] for of in have]
        ax.plot(xs, ys, color=color, linewidth=2, zorder=2, clip_on=False)
        ax.plot(xs, ys, color=color, marker=marker, markersize=8, linestyle="none", markerfacecolor="white",
                markeredgewidth=1.8, zorder=3, clip_on=False)
    ax.set_ylim(0, max([top] + [of[up] for of in got.values() if of.get(up) is not None]) * 1.12)
    titled(ax, title[0], title[1], names_above(ax, shown))
    save(fig, figures, name)


def planes(got: dict, figures: Path) -> None:
    """Figure 3: a panel a method, its points by what was measured; the A-line solid, the T-line dashed."""

    shown = [line for line in LINES if any((line[0], p) in got for p, _, _ in CROSS)]
    if not shown:
        return
    right = max([1400.0] + [of["oltp_done_tps"] for of in got.values()]) * 1.08
    top = max([30.0] + [of["agent_placed_per_min"] for of in got.values()]) * 1.1
    fig, panels = plt.subplots(1, len(shown), figsize=(4.3 * len(shown), 4.4), sharey=True, squeeze=False)
    for ax, (method, label, color, marker) in zip(panels[0], shown):
        for points, dashes in ((A_LINE, "-"), (T_LINE, (0, (4, 3)))):
            have = [got[(method, p)] for p in points if (method, p) in got]
            if len(have) > 1:
                ax.plot([of["oltp_done_tps"] for of in have], [of["agent_placed_per_min"] for of in have],
                        color=color, linewidth=2, linestyle=dashes, zorder=2)
        for point, _, _ in CROSS:
            of = got.get((method, point))
            if of is not None:
                ax.plot([of["oltp_done_tps"]], [of["agent_placed_per_min"]], color=color, marker=marker,
                        markersize=8.5, linestyle="none", markerfacecolor=color if point == CENTRE else "white",
                        markeredgewidth=1.8, zorder=3, clip_on=False)
        ax.set_xlim(0, right)
        ax.set_ylim(0, top)
        axes(ax, "", "Agent requests placed /min" if ax is panels[0][0] else "")
        ax.set_xticks([0, 400, 800, 1200])
        ax.set_title(label, fontsize=SIZE["name"], color=INK)
    fig.subplots_adjust(wspace=0.08)
    fig.supxlabel("OLTP transactions done (TPS)", fontsize=SIZE["axis"], y=-0.04)
    titled(panels[0][0], "Figure 3. Hybrid throughput plane",
           "Seven points · solid: A-line · dashed: T-line · filled: A3/T2", 1.13)
    save(fig, figures, "tpcc-cross-planes")


def llm_calls(got: dict, figures: Path) -> None:
    """Figure 5: model calls per placed request at the A-line's points (left) and the T-line's (right)."""

    shown = [line for line in LINES
             if any((got.get((line[0], p)) or {}).get("model_calls_per_placed") is not None for p, _, _ in CROSS)]
    run = [line for line in LINES if any((line[0], p) in got for p, _, _ in CROSS)]
    if not shown:
        return
    sides = [side for side in (
        (A_LINE, "oltp_offered_tps", "OLTP offered rate (TPS)", "A-line: agent 15 requests/min"),
        (T_LINE, "agent_offered_per_min", "Agent offered rate (requests/min)", "T-line: OLTP 800 TPS"),
    ) if len({got[(m, p)][side[1]] for m, *_ in run for p in side[0] if (m, p) in got}) > 1]
    if not sides:
        return
    top = max(of["model_calls_per_placed"] for of in got.values() if of.get("model_calls_per_placed") is not None)
    fig, panels = plt.subplots(1, len(sides), figsize=(12.0, 5.4) if len(sides) > 1 else PANEL, sharey=True,
                               squeeze=False)
    for ax, (points, across, xlabel, heading) in zip(panels[0], sides):
        axes(ax, xlabel, "Model calls per placed request" if ax is panels[0][0] else "")
        ordered = sorted({got[(m, p)][across] for m, *_ in run for p in points if (m, p) in got})
        span = ordered[-1] - ordered[0]
        ax.set_xlim(ordered[0] - span * 0.08, ordered[-1] + span * 0.08)
        ax.set_xticks(ordered)
        for index, (method, _, color, marker) in enumerate(shown):
            have = [got[(method, p)] for p in points
                    if (got.get((method, p)) or {}).get("model_calls_per_placed") is not None]
            if have:
                shift = dodge(index, len(shown), span)
                xs, ys = [of[across] + shift for of in have], [of["model_calls_per_placed"] for of in have]
                ax.plot(xs, ys, color=color, linewidth=2, zorder=2, clip_on=False)
                ax.plot(xs, ys, color=color, marker=marker, markersize=8, linestyle="none", markerfacecolor="white",
                        markeredgewidth=1.8, zorder=3, clip_on=False)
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
           "Model calls of the requests that ended in the 5 minutes / those placed · log scale", above)
    save(fig, figures, "tpcc-cross-llm-calls")


def main() -> None:
    parser = argparse.ArgumentParser(description="The TPC-C cross's figures and table")
    parser.add_argument("out", type=Path, help="the directory with cross.jsonl")
    args = parser.parse_args()
    got = read(args.out)
    if not got:
        print(f"no point of the cross in {args.out}")
        return
    figures = args.out / "figures"
    figures.mkdir(exist_ok=True)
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
               "Fixed agent arrival = 15 requests/min · skewness 1.5"), 15, figures, "tpcc-cross-a-line")
    rate_line(got, T_LINE, "agent_offered_per_min", "oltp_done_tps", "Agent offered rate (requests/min)",
              "OLTP transactions done (TPS)",
              ("Figure 2. OLTP throughput under increasing agent pressure",
               "Fixed OLTP arrival = 800 TPS · skewness 1.5"), 800, figures, "tpcc-cross-t-line")
    planes(got, figures)
    llm_calls(got, figures)


if __name__ == "__main__":
    main()
