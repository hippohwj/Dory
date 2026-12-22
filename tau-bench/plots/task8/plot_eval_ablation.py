#!/usr/bin/env python3
"""Figure 8 of the Section 7 rerun (E7): Dory's optimizations stacked one at a time.

One panel, a group of four bars at each a, the model calls after the search:
the mean latency of a task, timed-out tasks included with the time they took,
over the runs of a point, with a line from the lowest run's mean to the
highest's. The size and fonts are plot_task8_evaluation.py's (its helpers are
imported, the file is unchanged). The bars are cumulative, so their colors are
one ramp that ends in the blue Dory has in the other figures.

The data are sweep.csv of a set that premise_bench.
task8_openai_agents_ablation_compare wrote (results/eval-ablation-pg), in
which every model call was answered by the LLM replay: a scripted answer held
to a latency drawn from real gpt-4o calls. The controls (prefix repair, the
runs without conflicts) are not drawn; summary.md has them.

Run from the AoDAgents root:

    python tau-bench/plots/task8/plot_eval_ablation.py [--runs DIR] [--out-dir DIR]

Writes <out-dir>/ablation.pdf, .png and .csv (default
tau-bench/plots/task8/figures/eval-section7/). Runs no benchmark and calls no
model.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import plot_task8_evaluation as ev  # noqa: E402
import plot_task8_paper as paper  # noqa: E402
from plot_eval_section7 import percentile  # noqa: E402

ROOT = HERE.parents[2]
RUNS = ROOT / "tau-bench" / "results" / "eval-ablation-pg"
OUT = HERE / "figures" / "eval-section7"
CONDITION = "w16-h0.9-d0-r1-k45-pf"  # task8_openai_agents_ablation_compare.SWEEP

# (line, name, color): each bar is the one before it and one optimization more.
BARS = [
    ("base", "Base", "#e4e7ea"),
    ("pushdown", "+ Predicate pushdown", "#cde1f1"),
    ("early", "+ Early repair", "#93bfe1"),
    ("full", "+ Variable binding (Dory)", paper.COLOR["dory-facts"]),
]
POSITIONS = [2, 4, 6, 8]
COLUMNS = ["position", "line", "seeds", "requests", "latency_mean_s", "latency_run_min_s", "latency_run_max_s",
           "latency_all_p95_s", "latency_all_p99_s", "booked_per_min", "success_rate", "reasoning_per_request",
           "booked", "timed_out", "stalled_runs"]


def points(directory: Path) -> dict[tuple[int, str], dict[str, str]]:
    """sweep.csv's rows of the figure, by a and line; an error names what is missing."""

    with (directory / "sweep.csv").open(newline="") as stream:
        rows = {(int(r["position"]), r["line"]): r for r in csv.DictReader(stream) if r["condition"] == CONDITION}
    missing = [f"{line} at a = {a}" for a in POSITIONS for line, _, _ in BARS if (a, line) not in rows]
    if missing:
        raise SystemExit(f"{directory}: no run of {', '.join(missing)}")
    # What sweep.csv does not have: P99 (of every request, timed-out ones too, as its P95), the bookings a minute of
    # a batch, and the share of the requests that booked.
    latencies: dict[str, list[float]] = {}
    with (directory / "requests.jsonl").open(encoding="utf-8") as stream:
        for text in stream:
            request = json.loads(text)
            latencies.setdefault(request["config"], []).append(request["latency"])
    for (a, line), row in rows.items():
        of = next((v for k, v in latencies.items() if k.startswith(f"{CONDITION}-a{a}-{line}-")), [])
        if len(of) != int(row["requests"]):
            raise SystemExit(f"{directory}: {len(of)} requests of {line} at a = {a}, sweep.csv has {row['requests']}")
        if abs(percentile(of, .95) - float(row["latency_all_p95_s"])) >= .01:
            raise SystemExit(f"{directory}: requests.jsonl does not give sweep.csv's P95 of {line} at a = {a}")
        row["latency_all_p99_s"] = f"{percentile(of, .99):.2f}"
        row["booked_per_min"] = f"{60 * int(row['booked']) / (int(row['runs']) * float(row['batch_s'])):.2f}"
        row["success_rate"] = f"{int(row['booked']) / int(row['requests']):.4f}"
    return rows


def draw(rows: dict[tuple[int, str], dict[str, str]]) -> plt.Figure:
    plt.rcParams.update({"font.size": 8, "axes.labelsize": 8.3, "axes.linewidth": .55,
                         "xtick.labelsize": 7.3, "ytick.labelsize": 7.3, "legend.fontsize": 7.3,
                         "pdf.fonttype": 42})
    fig, ax = plt.subplots(figsize=(3.36, 1.95))
    fig.subplots_adjust(left=.125, right=.99, bottom=.19, top=.80)
    top = 0.0
    for i, (line, _, color) in enumerate(BARS):
        for a in POSITIONS:
            row = rows[(a, line)]
            mean, low, high = (float(row[k]) for k in ("latency_mean_s", "latency_run_min_s", "latency_run_max_s"))
            top = max(top, high)
            x = a + (i - 1.5) * .42
            ax.bar(x, mean, width=.38, color=color, edgecolor="#161616", linewidth=.45)
            if high > low:
                ax.errorbar(x, mean, yerr=[[mean - low], [high - mean]], fmt="none", ecolor="#161616",
                            elinewidth=.6, capsize=1.6, capthick=.6)
    step = 50 if top > 120 else 20
    ceiling = step * math.ceil(top * 1.02 / step)
    ax.set_ylim(0, ceiling)
    ev.labels(ax, "y", list(range(0, ceiling + 1, step)))
    ev.labels(ax, "x", POSITIONS)
    ev.setup(ax, "Model calls after the flight search $a$", "Mean latency (s)")
    handles = [Patch(facecolor=color, edgecolor="#161616", linewidth=.45, label=name) for _, name, color in BARS]
    # Matplotlib fills columns first: this order reads across each row in the bars' order.
    fig.legend(handles=handles[::2] + handles[1::2], loc="upper center", ncol=2, frameon=False,
               columnspacing=1.4, handlelength=1.15, labelspacing=.28, bbox_to_anchor=(.55, 1.02))
    return fig


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=Path, default=RUNS, help="the set's directory")
    parser.add_argument("--out-dir", type=Path, default=OUT)
    args = parser.parse_args()
    rows = points(args.runs)
    fig = draw(rows)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.out_dir / "ablation.pdf", metadata={"CreationDate": None})
    fig.savefig(args.out_dir / "ablation.png", dpi=300)
    plt.close(fig)
    with (args.out_dir / "ablation.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows[(a, line)] for a in POSITIONS for line, _, _ in BARS)
    print(f"wrote ablation.pdf, .png and .csv to {args.out_dir}")


if __name__ == "__main__":
    main()
