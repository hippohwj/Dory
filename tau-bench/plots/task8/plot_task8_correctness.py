#!/usr/bin/env python3
"""
The correctness experiment's figures and table for the Dory paper, in
plot_task8_paper.py's style, whose sizes, names, colors, markers and helpers
it imports unchanged. One 10 x 8 in panel per file, no title:

    task8-correctness-correct    correct bookings (%) vs the overlap fraction o (lines; Plain's
                                 whiskers: the fewest and the most wrong bookings of its 5 runs)
    task8-correctness-llm-calls  LLM calls per task vs o (grouped bars)
    task8-correctness.csv        the numbers behind them, with the latency, per method and o
    task8-correctness-table.tex  the table at o = 1

The experiment is task 8 with a $400 budget (two passengers at a fare of
$191 or less, the customer alone at $209 or more), a booking tool that
charges the fare at the time of booking, and seat holds, fare changes and
retimings committed at positions drawn in advance. 16 workers run 10 rounds
of one task each: the tasks run up to their search, the 16 searches and 0-3
of those updates then run one at a time in a random order, then each task
confirms and books. o is the share of a round's 16 tasks that book the same
date; 5 runs of 160 tasks at each o; scripted model, 1 s per LLM call;
PostgreSQL, every transaction SERIALIZABLE. An invariant violation (Inv.) is
a booking whose charge differs from the amount the customer confirmed,
exceeds the budget, or whose passenger count breaks the rule.

Every number comes from results/task8-correctness-w16-d1/runs.jsonl (a line
a run, with its tasks). From tau-bench/ (needs numpy and matplotlib):

    python plots/task8/plot_task8_correctness.py
"""

from __future__ import annotations

import csv
import json
import os
import sys
from collections import defaultdict

import matplotlib.pyplot as plt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plot_task8_paper as paper  # noqa: E402

XLABEL = "Overlap Fraction (o)"
RUNS = paper.RESULTS / "task8-correctness-w16-d1" / "runs.jsonl"
CONFIGS = {0: "o0", 0.25: "o0.25", 0.5: "o0.5", 0.75: "o0.75", 1: "main"}  # o: its runs' configuration
OVERLAPS = list(CONFIGS)
METHODS = ["plain", "long-ssi", "dory-facts"]  # dory-facts: the paper's Dory (label, blue, square)
MODES = {"plain": "plain", "long-ssi": "long-ssi", "dory-facts": "dory"}  # a method's name in RUNS
# Long-SSI and Dory are both at 100%: each is moved this far in o to its side, so both show.
DODGE = {"plain": 0.0, "long-ssi": -0.018, "dory-facts": 0.018}


def quantile(values: list[float], q: float) -> float:
    """As the experiment's summary has it: linear between the two nearest ranks."""

    ordered = sorted(values)
    at = (len(ordered) - 1) * q
    low = int(at)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (at - low)


def rows() -> list[dict]:
    """A row a method and o, over all the tasks of its runs."""

    runs = defaultdict(list)
    with open(RUNS) as f:
        for line in f:
            run = json.loads(line)
            assert run["valid"], run["run_id"]
            runs[run["config"], run["mode"]].append(run)
    out = []
    for m in METHODS:
        for o, config in CONFIGS.items():
            mine = runs[config, MODES[m]]
            tasks = [t for r in mine for t in r["tasks_detail"]]
            wrong = [sum(bool(t["violation"]) for t in r["tasks_detail"]) for r in mine]
            assert (len(mine), len(tasks)) == (5, 800) and all(t["outcome"] == "booked" for t in tasks)
            latency = [t["latency"] for t in tasks]
            out.append({
                "method": m, "o": o, "inv_per_run": sum(wrong) / len(mine), "inv_min": min(wrong),
                "inv_max": max(wrong), "correct_pct": 100 * (1 - sum(wrong) / len(tasks)),
                "correct_pct_min": 100 * (1 - max(wrong) / mine[0]["tasks"]),
                "correct_pct_max": 100 * (1 - min(wrong) / mine[0]["tasks"]),
                "rounds": sum(r["rounds"] for r in mine),
                "cycle_rounds": sum(r["rounds"] - r["serializable_rounds"] for r in mine),
                "llm_calls_per_task": sum(t["reasoning_calls"] for t in tasks) / len(tasks),
                "latency_mean_s": sum(latency) / len(latency), "latency_p95_s": quantile(latency, 0.95),
            })
    return out


def correct_figure(data: list[dict], name: str) -> None:
    fig, ax = plt.subplots(figsize=(10, 8))
    for m in METHODS:
        mine = [r for r in data if r["method"] == m]
        xs = [r["o"] + DODGE[m] for r in mine]
        ys = [r["correct_pct"] for r in mine]
        ax.plot(xs, ys, color=paper.COLOR[m], marker=paper.MARKER[m], markersize=paper.ms,
                linewidth=paper.line_width, markeredgecolor="black", markeredgewidth=0.8,
                label=paper.LABEL[m], zorder=3)
        if m == "plain":
            low = [r["correct_pct"] - r["correct_pct_min"] for r in mine]
            high = [r["correct_pct_max"] - r["correct_pct"] for r in mine]
            ax.errorbar(xs, ys, yerr=[low, high], fmt="none", ecolor="black", elinewidth=1.5,
                        capsize=6, capthick=1.5, zorder=2)
    ax.set_xticks(OVERLAPS)
    ax.set_xticklabels([f"{o:g}" for o in OVERLAPS])
    ax.set_xlim(-0.06, 1.06)
    ax.set_ylim(50, 102)
    ax.set_yticks([50, 60, 70, 80, 90, 100])
    paper.finish(ax, XLABEL, "Correct Bookings (%)")
    paper.legend_above(ax, ncol=3)
    paper.save(fig, name)


def write_csv(data: list[dict], name: str) -> None:
    digits = {"inv_per_run": 1, "correct_pct": 2, "llm_calls_per_task": 2, "latency_mean_s": 1, "latency_p95_s": 1}
    fields = ["method", "o", "inv_per_run", "inv_min", "inv_max", "correct_pct", "rounds", "cycle_rounds",
              "llm_calls_per_task", "latency_mean_s", "latency_p95_s"]
    with open(paper.OUT / f"{name}.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(fields)
        for r in sorted(data, key=lambda r: (r["o"], METHODS.index(r["method"]))):
            writer.writerow([paper.LABEL[r["method"]] if k == "method" else
                             f"{r[k]:.{digits[k]}f}" if k in digits else r[k] for k in fields])
    print(f"wrote figures/{name}.csv")


def write_table(data: list[dict], name: str) -> None:
    """The paper's table at o = 1. Its text calls Plain NoCC; \\sys is its macro for Dory."""

    at = {r["method"]: r for r in data if r["o"] == 1}
    [rounds] = {r["rounds"] for r in at.values()}
    bound = 100 * (1 - 0.025 ** (1 / rounds))  # Clopper-Pearson, 95%, none of `rounds`

    def row(label: str, show) -> str:
        return f"    {label} & " + " & ".join(show(at[m]) for m in METHODS) + r" \\"

    lines = [
        r"\begin{table}[t]",
        r"  \evalblue",
        r"  \caption{\textbf{Booking correctness under concurrent updates.}",
        rf"  \normalfont{{{rounds} rounds of 16 agents booking for the same date ({rounds * 16} bookings per method). "
        r"Each LLM call takes 1\,s.",
        rf"  $^\dagger$The 95\% Clopper--Pearson interval for the per-round probability is [0, {bound:.1f}\%].}}}}",
        r"  \label{tab:evalb:correct}",
        r"  \centering\footnotesize",
        r"  \setlength{\tabcolsep}{4pt}",
        r"  \begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}lrrr@{}}",
        r"    \toprule",
        r"    Metric & NoCC & Long-SSI & \sys \\",
        r"    \midrule",
        row(r"Correct bookings (\%)", lambda r: f"{r['correct_pct']:.0f}"),
        row("Invariant violations per run", lambda r: f"{r['inv_per_run']:.1f}"),
        row("Rounds with a conflict cycle",
            lambda r: f"{r['cycle_rounds']}/{rounds}" + ("" if r["cycle_rounds"] else r"$^\dagger$")),
        row("Latency, mean / P95 (s)", lambda r: f"{r['latency_mean_s']:.1f} / {r['latency_p95_s']:.1f}"),
        r"    \bottomrule",
        r"  \end{tabular*}",
        r"\end{table}",
    ]
    (paper.OUT / f"{name}.tex").write_text("\n".join(lines) + "\n")
    print(f"wrote figures/{name}.tex")


def main() -> None:
    paper.OUT.mkdir(parents=True, exist_ok=True)
    data = rows()
    correct_figure(data, "task8-correctness-correct")
    paper.bar_figure(data, OVERLAPS, lambda r: r["o"], lambda r: r["llm_calls_per_task"],
                     "task8-correctness-llm-calls", XLABEL, "LLM Calls per Task", methods=METHODS,
                     legend_columns=3)
    write_csv(data, "task8-correctness")
    write_table(data, "task8-correctness-table")


if __name__ == "__main__":
    main()
