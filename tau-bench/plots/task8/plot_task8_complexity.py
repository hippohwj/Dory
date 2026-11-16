#!/usr/bin/env python3
"""
Experiment 2(c)'s figures for the Dory paper: the four methods as task 8's
history grows, N = 4, 6, 8, 10 LLM calls per task (K = 1, 3, 5, 7
reservations opened), 16 workers, h = 0.9, gpt-4o, from the committed
results/task8-real-complexity-w16-h0.9-gpt-4o. The style, the methods'
names, colors and markers, and the figure helpers are
plot_task8_paper.py's, imported unchanged:

    task8-complexity-latency            average latency per task vs N (lines, linear y)
    task8-complexity-llm-calls          LLM calls per task vs N, every execution (grouped bars)
    task8-complexity-latency-breakdown  where the time goes at N = 10, like F1b and F3
    task8-complexity.csv                the numbers behind them, per method and N

plot_task8_paper's time_breakdown finds a run's file by the d = 5 s of its
own experiments; this script points it at a run of this one (key
w16-h0.9-d0-k<K>-real), in this process only. From tau-bench/ (needs numpy
and matplotlib):

    python plots/task8/plot_task8_complexity.py
"""

from __future__ import annotations

import csv
import glob
import gzip
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plot_task8_paper as paper  # noqa: E402

DIRECTORY = "task8-real-complexity-w16-h0.9-gpt-4o"
CALLS = [4, 6, 8, 10]  # N = K + 3
XLABEL = "Number of LLM Calls (N)"


def config_of(n: int) -> str:
    return f"w16-h0.9-d0-k{n - 3}-real"


def time_breakdown(directory: str, method: str, config: str) -> dict[str, float]:
    """plot_task8_paper.time_breakdown's three parts, for a run of this experiment (config: its key)."""

    path = glob.glob(str(paper.RESULTS / directory / "runs" / f"{method}-{config}-s0-*.json.gz"))
    assert len(path) == 1, path
    with gzip.open(path[0], "rt") as f:
        records = json.load(f)["records"]
    total = {"llm": 0.0, "wait": 0.0, "rest": 0.0}
    for x in records:
        reasoning = sum(e["seconds"] for e in x["trace"] if e["kind"] == "reason")
        wait = 0.0
        attempts: list[list[dict]] = []
        for e in x["trace"]:
            if e["kind"] == "attempt":
                attempts.append([e])
            elif attempts:
                attempts[-1].append(e)
        for i, attempt in enumerate(attempts):
            error = next((e for e in attempt if e["kind"] == "db_error"), None)
            if error is None:
                continue
            wait += sum(e["seconds"] for e in attempt if e["kind"] == "tool" and e["name"] == "book_reservation")
            if i + 1 < len(attempts):
                wait += attempts[i + 1][0]["t"] - error["t"]
        total["llm"] += reasoning
        total["wait"] += wait
        total["rest"] += x["latency"] - reasoning - wait
    return {k: v / len(records) for k, v in total.items()}


def n_of(row: dict) -> int:
    return int(row["calls_per_task"])


def table(rows: list[dict], name: str) -> None:
    fields = [
        ("method", lambda r: paper.LABEL[r["method"]]), ("K", lambda r: r["history"]), ("N", n_of),
        ("latency_mean_s", lambda r: r["latency_mean_s"]), ("latency_p50_s", lambda r: r["latency_median_s"]),
        ("latency_p95_s", lambda r: r["latency_p95_s"]), ("llm_calls_per_task", lambda r: r["reasoning_per_request"]),
        ("batch_s", lambda r: r["batch_s"]), ("tokens_per_task", lambda r: r["tokens_per_request"]),
        ("cached_prompt_share", lambda r: r["cached_prompt_share"]),
        ("model_s_per_call", lambda r: r["model_seconds_per_call"]),
    ]
    order = {m: i for i, m in enumerate(paper.METHODS)}
    rows = sorted(rows, key=lambda r: (n_of(r), order[r["method"]]))
    with open(paper.OUT / f"{name}.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([k for k, _ in fields])
        for r in rows:
            writer.writerow([get(r) for _, get in fields])
    print(f"wrote figures/{name}.csv")
    print("| " + " | ".join(k for k, _ in fields) + " |")
    print("|" + "---|" * len(fields))
    for r in rows:
        print("| " + " | ".join(str(get(r)) for _, get in fields) + " |")


def main() -> None:
    paper.OUT.mkdir(parents=True, exist_ok=True)
    rows = paper.sweep(DIRECTORY)
    paper.line_figure(rows, n_of, paper.latency, "task8-complexity-latency", XLABEL, "Avg Latency (s)",
                      xticks=CALLS)
    paper.bar_figure(rows, CALLS, n_of, paper.calls, "task8-complexity-llm-calls", XLABEL,
                     "LLM Calls per Task")
    paper.time_breakdown = time_breakdown
    paper.single_breakdown_figure(DIRECTORY, config_of(CALLS[-1]), "task8-complexity-latency-breakdown")
    table(rows, "task8-complexity")


if __name__ == "__main__":
    main()
