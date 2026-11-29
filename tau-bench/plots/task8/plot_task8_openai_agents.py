#!/usr/bin/env python3
"""
Task 8 on the OpenAI Agents SDK: the two sweeps' figures, in the style of
the Dory paper's task 8 figures. The style, the methods' names, colors and
markers, and the figure helpers are plot_task8_paper.py's, imported
unchanged; the methods are the benchmark's three (plain, long-ssi, dory:
no dory-facts there), so rows of another method in a result directory are
left out:

    task8-agents-concurrency-latency  average latency per task, h = 0.9, d = 5 s,
                                      1-48 workers (grouped bars, like F1)
    task8-agents-skew-latency         average latency per task, 30 workers, d = 5 s,
                                      by h (lines, like F2)
    task8-agents.csv                  the numbers behind them, per sweep, point and method

The data are the two result directories' sweep.csv (task8_openai_agents_compare's
summary): task8-agents-d5-concurrency and task8-agents-d5-skew. A point is
drawn only when all three methods have a row for it, so a sweep that is still
running is drawn as far as it has got. From tau-bench/ (needs numpy and
matplotlib):

    python plots/task8/plot_task8_openai_agents.py [--results DIR] [--out DIR]

--results is the directory that holds the two result directories (default
tau-bench/results), --out where the figures go (default plots/task8/figures).
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plot_task8_paper as paper  # noqa: E402

CONCURRENCY = "task8-agents-d5-concurrency"
SKEW = "task8-agents-d5-skew"
METHODS = ["plain", "long-ssi", "dory"]
STYLE = dict(methods=METHODS, legend_columns=3)


def complete(rows: list[dict], x) -> list[dict]:
    """The three methods' rows of the points every one of them has."""

    rows = [r for r in rows if r["method"] in METHODS]
    methods_at: dict[float, set[str]] = {}
    for r in rows:
        methods_at.setdefault(x(r), set()).add(r["method"])
    return [r for r in rows if methods_at[x(r)] >= set(METHODS)]


def table(sets: list[tuple[str, str, list[dict], object]], name: str) -> None:
    fields = ["sweep", "point", "method", "avg_latency_s", "p95_latency_s", "llm_calls_per_task",
              "batch_s", "consistent_share"]
    with open(paper.OUT / f"{name}.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(fields)
        for sweep, _, rows, x in sets:
            for point in sorted({x(r) for r in rows}):
                for m in METHODS:
                    r = next(r for r in rows if x(r) == point and r["method"] == m)
                    writer.writerow([sweep, f"{point:g}", paper.LABEL[m], r["latency_mean_s"], r["latency_p95_s"],
                                     r["reasoning_per_request"], r["batch_s"], r["consistent_share"]])
    print(f"wrote figures/{name}.csv")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--results", type=Path, default=paper.RESULTS)
    parser.add_argument("--out", type=Path, default=paper.OUT)
    args = parser.parse_args()
    paper.RESULTS, paper.OUT = args.results, args.out
    paper.OUT.mkdir(parents=True, exist_ok=True)

    wx = lambda r: int(r["workers"])  # noqa: E731
    conc = complete(paper.sweep(CONCURRENCY), wx)
    workers = sorted({wx(r) for r in conc})
    paper.bar_figure(conc, workers, wx, paper.latency, "task8-agents-concurrency-latency",
                     "Number of Workers", "Avg Latency (s)", **STYLE)

    skew = complete(paper.sweep(SKEW), paper.h_of)
    hs = sorted({paper.h_of(r) for r in skew})
    paper.line_figure(skew, paper.h_of, paper.latency, "task8-agents-skew-latency", "Skewness (h)",
                      "Avg Latency (s)", xticks=hs, **STYLE)

    table([("concurrency", "workers", conc, wx), ("skew", "h", skew, paper.h_of)], "task8-agents")


if __name__ == "__main__":
    main()
