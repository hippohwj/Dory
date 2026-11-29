#!/usr/bin/env python3
"""
The correctness experiment's figures for the Dory paper (F11), in
plot_task8_paper.py's style, whose sizes, names, colors, markers and helpers
it imports unchanged. One 10 x 8 in panel per file, no title:

    task8-correctness-correct    correct bookings (%) vs the overlap fraction o (lines; Plain's
                                 whiskers: the fewest and the most wrong bookings of its 5 runs)
    task8-correctness-llm-calls  LLM calls per task vs o (grouped bars)
    task8-correctness.csv        the numbers behind them, with the latency, per method and o

The experiment is the design "Task8_correctness" (Claude Doc
https://claude.ai/artifact/2t9W1sEKxaSaFUUridqksG): task 8 with a $400
budget (two passengers at a fare of $191 or less, the customer alone at $209
or more), a booking tool that charges the fare at the time of booking, and
b_oltp's seat_hold, price_change and ops_retime committed at positions drawn
in advance. 16 workers run 10 rounds of one task each: the tasks run up to
their search, the 16 searches and 0-3 b_oltp transactions then run one at a
time in a random order, then each task confirms and books. o is the share of
a round's 16 tasks that book the same date; 5 runs of 160 tasks at each o;
scripted model, 1 s per LLM call; PostgreSQL, every transaction SERIALIZABLE.
An invariant violation (Inv.) is a booking whose charge differs from the
amount the customer confirmed, exceeds the budget, or whose passenger count
breaks the rule.

The runs are not in tau-bench/results/, so the numbers are transcribed from
the design (like F7 and F8's from the b_oltp results tab): Inv./run and the
latency from its table 2, the o = 1 LLM calls from its table 1, and what
neither table gives, the LLM calls at o = 0-0.75 and Plain's run-to-run
range, read off the vector drawing of its figure, whose o = 1 points match
table 1 (29.14, 4.45, 4.00). Plain's range ends on whole counts of wrong
bookings (0-3 ... 19-59 of 160), so its whiskers are the 5 runs' least and
most. From tau-bench/ (needs numpy and matplotlib):

    python plots/task8/plot_task8_correctness.py
"""

from __future__ import annotations

import csv
import os
import sys

import matplotlib.pyplot as plt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plot_task8_paper as paper  # noqa: E402

XLABEL = "Overlap Fraction (o)"
OVERLAPS = [0, 0.25, 0.5, 0.75, 1]
TASKS_PER_RUN = 160  # 16 workers x 10 rounds
METHODS = ["plain", "long-ssi", "dory-facts"]  # dory-facts: the paper's Dory (label, blue, square)

# Per method, one value per o in OVERLAPS.
INV_PER_RUN = {"plain": [1.2, 5.6, 10.8, 24.6, 35.6], "long-ssi": [0.0] * 5, "dory-facts": [0.0] * 5}
PLAIN_INV_RANGE = [(0, 3), (4, 7), (7, 16), (12, 34), (19, 59)]  # least and most of the 5 runs
LLM_CALLS = {
    "plain": [4.00] * 5,
    "long-ssi": [4.27, 5.60, 10.31, 17.94, 29.14],
    "dory-facts": [4.01, 4.07, 4.13, 4.31, 4.45],
}
LATENCY = {  # (average, p95) per task, seconds
    "plain": [(5.4, 5.6), (5.4, 5.7), (5.4, 5.6), (5.3, 5.7), (5.8, 6.8)],
    "long-ssi": [(4.9, 7.5), (6.5, 16.5), (12.7, 32.8), (22.8, 49.2), (38.0, 69.6)],
    "dory-facts": [(6.2, 6.6), (6.4, 7.4), (6.9, 10.0), (9.0, 15.1), (13.1, 20.6)],
}
# Long-SSI and Dory are both at 100%: each is moved this far in o to its side, so both show.
DODGE = {"plain": 0.0, "long-ssi": -0.018, "dory-facts": 0.018}


def correct_pct(inv: float) -> float:
    return 100.0 * (1.0 - inv / TASKS_PER_RUN)


def correct_figure(name: str) -> None:
    fig, ax = plt.subplots(figsize=(10, 8))
    for m in METHODS:
        xs = [o + DODGE[m] for o in OVERLAPS]
        ys = [correct_pct(v) for v in INV_PER_RUN[m]]
        ax.plot(xs, ys, color=paper.COLOR[m], marker=paper.MARKER[m], markersize=paper.ms,
                linewidth=paper.line_width, markeredgecolor="black", markeredgewidth=0.8,
                label=paper.LABEL[m], zorder=3)
        if m == "plain":
            low = [y - correct_pct(most) for y, (_, most) in zip(ys, PLAIN_INV_RANGE)]
            high = [correct_pct(least) - y for y, (least, _) in zip(ys, PLAIN_INV_RANGE)]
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


def rows() -> list[dict]:
    out = []
    for m in METHODS:
        for i, o in enumerate(OVERLAPS):
            least, most = PLAIN_INV_RANGE[i] if m == "plain" else (0, 0)
            out.append({
                "method": m, "o": o, "inv_per_run": INV_PER_RUN[m][i], "inv_min": least, "inv_max": most,
                "correct_pct": round(correct_pct(INV_PER_RUN[m][i]), 2), "llm_calls_per_task": LLM_CALLS[m][i],
                "latency_mean_s": LATENCY[m][i][0], "latency_p95_s": LATENCY[m][i][1],
            })
    return out


def table(data: list[dict], name: str) -> None:
    fields = ["method", "o", "inv_per_run", "inv_min", "inv_max", "correct_pct", "llm_calls_per_task",
              "latency_mean_s", "latency_p95_s"]
    with open(paper.OUT / f"{name}.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(fields)
        for r in sorted(data, key=lambda r: (r["o"], METHODS.index(r["method"]))):
            writer.writerow([paper.LABEL[r["method"]] if k == "method" else r[k] for k in fields])
    print(f"wrote figures/{name}.csv")


def main() -> None:
    paper.OUT.mkdir(parents=True, exist_ok=True)
    data = rows()
    correct_figure("task8-correctness-correct")
    paper.bar_figure(data, OVERLAPS, lambda r: r["o"], lambda r: r["llm_calls_per_task"],
                     "task8-correctness-llm-calls", XLABEL, "LLM Calls per Task", methods=METHODS,
                     legend_columns=3)
    table(data, "task8-correctness")


if __name__ == "__main__":
    main()
