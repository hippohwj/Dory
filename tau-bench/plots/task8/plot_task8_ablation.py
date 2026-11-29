#!/usr/bin/env python3
"""
The ablation of Dory's optimizations on task 8 (the Claude Doc "Dory
Optimizations and Ablation Design"): its main figure, in
plot_task8_paper.py's style, whose sizes and helpers it imports
unchanged. One 10 x 8 in panel per file, no title:

    task8-ablation-react-latency        ReAct agent: average latency per task vs a, C0 to C3 (log y)
    task8-ablation-workflow-latency     workflow agent: the same
    task8-ablation-react-llm-calls      ReAct agent: LLM executions per task vs a (log y)
    task8-ablation-workflow-llm-calls   workflow agent: the same
    task8-ablation.csv                  the numbers behind them, per agent, line and a

a is the number of LLM calls after the shared search (2: the search
last, 8: first). The data are a summary's sweep.csv
(task8_ablation_compare summarize of the sweep and its repeats into one
directory), at the sweep's condition (w16-h0.9-d0-r1-k28-pf: h = 0.9,
16 workers, b_oltp at ratio 1 and think 28 s, the fine fare grid),
without injected writes. Latency is the average over every task, a
timed-out one with its latency (about the deadline, 300 s); the CSV
gives the timed-out tasks. Every line is drawn where it ran (the design's
sweep left out ReAct C1 at a = 6 and 8; step 13 runs it there).

Each agent keeps the paper's hue: ReAct teal (the paper's
Dory-Full-History), the workflow agent blue (its Dory). The lines are
opaque shades of that hue from light (C0) to dark (C3), each with a
marker of its own (the user's choice, 2026-11-23: depth of colour, not
transparency or pastel tints). From tau-bench/ (needs numpy and
matplotlib):

    python plots/task8/plot_task8_ablation.py --results task8-ablation [--out DIR]

--results is a directory under tau-bench/results/ (or a path); the
figures go to plots/task8/figures/ unless --out says where.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plot_task8_paper as paper  # noqa: E402

plt = paper.plt

AGENTS = ["react", "workflow"]
LINES = ["C0", "C1", "C2", "C3"]
POSITIONS = [2, 4, 6, 8]
CONDITION = "w16-h0.9-d0-r1-k28-pf"
LABEL = {"C0": "C0 base", "C1": "C1 +lineage", "C2": "C2 +predicate", "C3": "C3 +early check"}
MARKER = {"C0": "o", "C1": "^", "C2": "D", "C3": "s"}
# Per agent, C0 to C3: opaque shades of one hue, light to dark, each step about 0.13 of OKLab lightness.
COLORS = {
    "react": {"C0": "#6dcdb8", "C1": "#2fa58c", "C2": "#17786a", "C3": "#0b4a42"},     # teal
    "workflow": {"C0": "#6baed6", "C1": "#3182bd", "C2": "#08519c", "C3": "#08306b"},  # blue
}
XLABEL = "LLM Calls after the Search (a)"


def resolved(name: str) -> Path:
    path = Path(name)
    return path if path.exists() else paper.RESULTS / name


def rows_of(directory: Path, condition: str) -> list[dict]:
    """The sweep.csv rows at a condition, without injected writes, C0 to C3 (C2-observe is a diagnostic)."""

    with open(directory / "sweep.csv") as f:
        rows = [
            r for r in csv.DictReader(f)
            if r["condition"] == condition and not r["injection"] and r["line"] in LINES
        ]
    if not rows:
        raise SystemExit(f"{directory / 'sweep.csv'} has no row at {condition}")
    return rows


def drawn(rows: list[dict], agent: str, line: str, y) -> tuple[list[int], list[float]]:
    """One line's points by a."""

    points = sorted(
        (int(r["position"]), y(r)) for r in rows
        if r["agent"] == agent and r["line"] == line and y(r) is not None
    )
    return [a for a, _ in points], [v for _, v in points]


def number(name: str):
    def y(r: dict) -> float | None:
        return float(r[name]) if r.get(name) not in (None, "") else None
    return y


latency = number("latency_all_mean_s")
calls = number("reasoning_per_request")


def figure(rows: list[dict], agent: str, y, name: str, ylabel: str) -> None:
    fig, ax = plt.subplots(figsize=(10, 8))
    for line in LINES:
        xs, ys = drawn(rows, agent, line, y)
        if xs:
            ax.plot(xs, ys, color=COLORS[agent][line], marker=MARKER[line], markersize=paper.ms,
                    linewidth=paper.line_width, markeredgecolor="black", markeredgewidth=0.8, label=LABEL[line])
    ax.set_yscale("log")
    low, high = ax.get_ylim()
    ax.set_ylim(low * 0.8, high * 1.1)
    paper.log_ticks(ax)
    ax.set_xticks(POSITIONS)
    ax.set_xticklabels([str(a) for a in POSITIONS])
    ax.set_xlim(POSITIONS[0] - 0.4, POSITIONS[-1] + 0.4)
    paper.finish(ax, XLABEL, ylabel)
    paper.legend_above(ax, ncol=2)
    paper.save(fig, name)


FIELDS = [
    ("agent", "agent"), ("line", "line"), ("a", "position"), ("runs", "runs"), ("valid_runs", "valid_runs"),
    ("seeds", "seeds"), ("tasks", "requests"), ("booked", "booked"), ("timed_out", "timed_out"),
    ("agent_errors", "agent_error"), ("latency_all_mean_s", "latency_all_mean_s"),
    ("latency_all_p95_s", "latency_all_p95_s"), ("latency_all_max_s", "latency_all_max_s"),
    ("latency_booked_mean_s", "latency_booked_mean_s"), ("llm_executions_per_task", "reasoning_per_request"),
    ("reused_per_task", "reasoning_reused_per_request"), ("validates_per_task", "validates_per_request"),
    ("early_repairs_per_task", "early_repairs_per_request"),
]


def table(rows: list[dict], name: str) -> None:
    """The numbers behind the figures, drawn points only, as CSV and as a markdown table."""

    shown = list(rows)
    shown.sort(key=lambda r: (AGENTS.index(r["agent"]), LINES.index(r["line"]), int(r["position"])))
    with open(paper.OUT / f"{name}.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([k for k, _ in FIELDS])
        for r in shown:
            writer.writerow([r.get(field, "") for _, field in FIELDS])
    print(f"wrote {name}.csv")
    print("| " + " | ".join(k for k, _ in FIELDS) + " |")
    print("|" + "---|" * len(FIELDS))
    for r in shown:
        print("| " + " | ".join(str(r.get(field, "")) for _, field in FIELDS) + " |")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--results", required=True, help="the summary directory whose sweep.csv to draw")
    parser.add_argument("--condition", default=CONDITION, help=f"the condition to draw (default {CONDITION})")
    parser.add_argument("--out", type=Path, help="where the figures go (default plots/task8/figures)")
    args = parser.parse_args(argv)
    if args.out is not None:
        paper.OUT = args.out
    paper.OUT.mkdir(parents=True, exist_ok=True)
    rows = rows_of(resolved(args.results), args.condition)
    for agent in AGENTS:
        figure(rows, agent, latency, f"task8-ablation-{agent}-latency", "Avg Latency (s)")
        figure(rows, agent, calls, f"task8-ablation-{agent}-llm-calls", "LLM Calls per Task")
    table(rows, "task8-ablation")


if __name__ == "__main__":
    main()
