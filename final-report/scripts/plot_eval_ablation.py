#!/usr/bin/env python3
"""Figure 8 of the Section 7 rerun (E7): what Dory's protocol and each of its optimizations bring.

Two figures of one panel each, a group of five bars at each point: task 8 at
each a, the model calls after the search, and TPC-C at each skewness. The bars
are Long-SSI, Dory's protocol with the same tools, the protocol with each
optimization alone, and with both. A bar is the mean latency of a request,
timed-out requests included with the time they took, over the runs of a point,
with a line from the lowest run's mean to the highest's. The size and fonts are
plot_task8_evaluation.py's (its helpers are imported, the file is unchanged);
Long-SSI and Dory have the colors of the other figures.

Task 8's data are sweep.csv of the set eval-ablation-pg, which premise_bench.
task8_openai_agents_ablation_compare wrote, TPC-C's the lines of the sets
eval-ablation-tpcc-s<skewness>-pg-r<repetition> and, with the 300 s deadline,
eval-ablation-tpcc-dl300-s<...>. The runs of the first have a 100 s deadline
that no request reached. TPC-C's Long-SSI is Figure 6's, the same point of its
panels (c) and (d): one run a skewness. Every model call was answered by the LLM
replay: a scripted answer held to a real gpt-4o call's latency in task 8, a real
gpt-4o call's answer and latency in TPC-C. Task 8's 32 tasks arrive one every
15 s, without an OLTP load, and its observation reduction is the paper's: the model sees the fare, and
of the seats only whether they are enough (the runner's lines pushdown and
early, the tools of dory-c2a). TPC-C's has views and handles (dory-c2).

    python final-report/scripts/plot_eval_ablation.py [--data DIR] [--out-dir DIR] [task8] [tpcc]

Writes <out-dir>/ablation.pdf, .png and .csv, and ablation-tpcc.* (default final-report/figures/). Runs no
benchmark and calls no model.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "tau-bench" / "plots" / "task8")]  # the paper's plotting code
import plot_task8_evaluation as ev  # noqa: E402
import plot_task8_paper as paper  # noqa: E402
from plot_eval_section7 import percentile  # noqa: E402

DATA = HERE.parent / "data"
OUT = HERE.parent / "figures"
CONDITION = "w16-h0.9-d0-o4"  # 32 tasks, one every 15 s (4 a minute), h = 0.9, no OLTP transactions

# (line, name, color), in the figure's order.
BARS = [
    ("ssi", "Long-SSI", "#9853aa"),
    ("base", "Dory-Base", "#e4e7ea"),
    ("repair", "Base + early repair", "#f0d9a8"),
    ("reduction", "Base + observation reduction", "#b5d3ea"),
    ("full", "Dory (both)", paper.COLOR["dory-facts"]),
]
POSITIONS = [2, 4, 6, 8]
# Task 8's: the runner's line behind a bar, where its name is another.
TASK8 = {"reduction": "pushdown", "full": "early"}
# TPC-C's: the runner's method and early validation behind each bar.
TPCC = {"ssi": ("postgres", None), "base": ("dory", "off"), "repair": ("dory", "repair"), "reduction": ("dory-c2", "off"), "full": ("dory-c2", "repair")}
SKEWNESS = [1, 1.5, 2, 2.5]
SEEDS = [42, 43, 44]
FIGURE6 = "eval-e3-dl300-w8-s{:g}-pg-r1"  # Long-SSI's runs, seed 42
TPCC_COLUMNS = ["skewness", "line", "runs", "requests", "latency_mean_s", "latency_run_min_s", "latency_run_max_s",
                "latency_run_p95_mean_s", "latency_run_p99_mean_s", "completed_per_min", "success_rate",
                "reasoning_per_request", "succeeded", "timed_out", "early_repairs", "repairs", "deviations",
                "conflicts"]
COLUMNS = ["position", "line", "seeds", "requests", "latency_mean_s", "latency_run_min_s", "latency_run_max_s",
           "latency_all_p95_s", "latency_all_p99_s", "booked_per_min", "success_rate", "reasoning_per_request",
           "booked", "timed_out", "stalled_runs"]


def points(directory: Path) -> dict[tuple[int, str], dict[str, str]]:
    """sweep.csv's rows of the figure, by a and line; an error names what is missing."""

    with (directory / "sweep.csv").open(newline="") as stream:
        found = {(int(r["position"]), r["line"]): r for r in csv.DictReader(stream) if r["condition"] == CONDITION}
    rows = {(a, line): found[a, TASK8.get(line, line)] | {"line": line}
            for a in POSITIONS for line, _, _ in BARS if (a, TASK8.get(line, line)) in found}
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
        of = next((v for k, v in latencies.items() if k.startswith(f"{CONDITION}-a{a}-{TASK8.get(line, line)}-")), [])
        if len(of) != int(row["requests"]):
            raise SystemExit(f"{directory}: {len(of)} requests of {line} at a = {a}, sweep.csv has {row['requests']}")
        if abs(percentile(of, .95) - float(row["latency_all_p95_s"])) >= .01:
            raise SystemExit(f"{directory}: requests.jsonl does not give sweep.csv's P95 of {line} at a = {a}")
        row["latency_all_p99_s"] = f"{percentile(of, .99):.2f}"
        row["booked_per_min"] = f"{60 * int(row['booked']) / (int(row['runs']) * float(row['batch_s'])):.2f}"
        row["success_rate"] = f"{int(row['booked']) / int(row['requests']):.4f}"
    return rows


def tpcc_points(data: Path) -> dict[tuple[float, str], dict[str, str]]:
    """TPC-C's points: a run counts once a skewness, bar and seed; an error names what is missing or unlike the rest."""

    runs: dict[tuple[float, str, int], dict] = {}
    figure6 = [data / FIGURE6.format(s) / "agents.jsonl" for s in SKEWNESS]
    for path in [*sorted(data.glob("eval-ablation-tpcc-*s*-pg-r*/agents.jsonl")), *figure6]:
        for text in path.read_text(encoding="utf-8").splitlines():
            run = json.loads(text)
            line = next((k for k, v in TPCC.items() if v == (run["method"], run.get("early_validation"))), None)
            if (line == "ssi") != (path in figure6):
                continue
            key = (run["skewness"], line, run["seed"])
            if line is None or key in runs:
                raise SystemExit(f"{path}: {run['run']} is no bar of the figure or there twice")
            if (run["warehouses"], round(run["offered_per_min"]), run["submitted"]) != (8, 64, run["planned"]):
                raise SystemExit(f"{path}: {run['run']} did not run with the figure's settings")
            # A run whose requests all ended within 100 s is the same with either deadline.
            if run["deadline_s"] != 300.0 and (run["deadline_s"] != 100.0 or run["timed_out"]):
                raise SystemExit(f"{path}: {run['run']} has requests timed out at {run['deadline_s']:g} s, not 300")
            runs[key] = run
    seeds = {line: SEEDS[:1] if line == "ssi" else SEEDS for line in TPCC}
    missing = [f"{line} at s = {s:g}, seed {seed}" for s in SKEWNESS for line in TPCC for seed in seeds[line]
               if (s, line, seed) not in runs]
    if missing:
        raise SystemExit(f"{data}: no run of {', '.join(missing)}")
    rows = {}
    for s in SKEWNESS:
        for line in TPCC:
            of = [runs[s, line, seed] for seed in seeds[line]]
            requests = sum(r["submitted"] for r in of)
            # latency_capped_s: every request, a timed-out one with its deadline.
            means = [r["latency_capped_s"]["avg"] for r in of]
            dory = {k: sum((r["dory"] or {}).get(k) or 0 for r in of)
                    for k in ("early_repairs", "repairs", "deviations", "conflicts")}
            rows[s, line] = {k: str(v) for k, v in {
                "skewness": f"{s:g}", "line": line, "runs": len(of), "requests": requests,
                "latency_mean_s": f"{statistics.mean(means):.2f}", "latency_run_min_s": min(means),
                "latency_run_max_s": max(means),
                "latency_run_p95_mean_s": f"{statistics.mean(r['latency_capped_s']['p95'] for r in of):.2f}",
                "latency_run_p99_mean_s": f"{statistics.mean(r['latency_capped_s']['p99'] for r in of):.2f}",
                "completed_per_min": f"{statistics.mean(r['completed_per_min'] for r in of):.2f}",
                "success_rate": f"{sum(r['succeeded'] for r in of) / requests:.4f}",
                "reasoning_per_request": f"{sum(r['model_calls_per_request'] * r['submitted'] for r in of) / requests:.2f}",
                "succeeded": sum(r["succeeded"] for r in of), "timed_out": sum(r["timed_out"] for r in of),
                **dory}.items()}
    return rows


def draw(rows: dict[tuple[float, str], dict[str, str]], groups: list[float], xlabel: str) -> plt.Figure:
    plt.rcParams.update({"font.size": 8, "axes.labelsize": 8.3, "axes.linewidth": .55,
                         "xtick.labelsize": 7.3, "ytick.labelsize": 7.3, "legend.fontsize": 7.3,
                         "pdf.fonttype": 42})
    fig, ax = plt.subplots(figsize=(3.36, 2.1))
    fig.subplots_adjust(left=.125, right=.99, bottom=.18, top=.8)
    top = 0.0
    for i, (line, _, color) in enumerate(BARS):
        for at, group in enumerate(groups):
            row = rows[(group, line)]
            mean, low, high = (float(row[k]) for k in ("latency_mean_s", "latency_run_min_s", "latency_run_max_s"))
            top = max(top, high)
            x = at + (i - (len(BARS) - 1) / 2) * .17
            ax.bar(x, mean, width=.155, color=color, edgecolor="#161616", linewidth=.45)
            if high > low:
                ax.errorbar(x, mean, yerr=[[mean - low], [high - mean]], fmt="none", ecolor="#161616",
                            elinewidth=.6, capsize=1.3, capthick=.6)
    step = 50 if top > 120 else 20
    ceiling = step * math.ceil(top * 1.02 / step)
    ax.set_ylim(0, ceiling)
    ev.labels(ax, "y", list(range(0, ceiling + 1, step)))
    ax.set_xticks(range(len(groups)), [f"{group:g}" for group in groups])
    ax.set_xlim(-.55, len(groups) - .45)
    ev.setup(ax, xlabel, "Mean latency (s)")
    handles = [Patch(facecolor=color, edgecolor="#161616", linewidth=.45, label=name) for _, name, color in BARS]
    # Two rows, in the bars' order: three names, then two.
    for some, y in ((handles[:3], 1.02), (handles[3:], .945)):
        fig.legend(handles=some, loc="upper center", ncol=len(some), frameon=False, fontsize=7, columnspacing=.9,
                   handlelength=1.1, handletextpad=.45, bbox_to_anchor=(.525, y))
    return fig


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("figures", nargs="*", metavar="FIGURE", help="task8, tpcc; both without one")
    parser.add_argument("--data", type=Path, default=DATA, help="the directory of the result sets")
    parser.add_argument("--out-dir", type=Path, default=OUT)
    args = parser.parse_args()
    if unknown := set(args.figures) - {"task8", "tpcc"}:
        parser.error(f"no figure {', '.join(sorted(unknown))}: task8, tpcc")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for figure in args.figures or ["task8", "tpcc"]:
        if figure == "task8":
            name, groups, columns = "ablation", POSITIONS, COLUMNS
            rows, xlabel = points(args.data / "eval-ablation-pg"), "Model calls after the flight search $a$"
        else:
            name, groups, columns = "ablation-tpcc", SKEWNESS, TPCC_COLUMNS
            rows, xlabel = tpcc_points(args.data), "Skewness $s$"
        fig = draw(rows, groups, xlabel)
        fig.savefig(args.out_dir / f"{name}.pdf", metadata={"CreationDate": None})
        fig.savefig(args.out_dir / f"{name}.png", dpi=300)
        plt.close(fig)
        with (args.out_dir / f"{name}.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows[(group, line)] for group in groups for line, _, _ in BARS)
        print(f"wrote {name}.pdf, .png and .csv to {args.out_dir}")


if __name__ == "__main__":
    main()
