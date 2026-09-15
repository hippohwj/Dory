#!/usr/bin/env python3
"""Render the per-attempt DB-latency figure from an 08b concurrency run.

For each instance, average total_db_seconds over its N concurrent candidate
trials (== SUM / N, the typical per-attempt latency), then average across
instances. This MEAN aggregation is exactly consistent with
figure_ops_breakdown_linear.png: the bar height equals the sum of that figure's
five per-op bars (both are means over trials).

Grouped-bar style matching figure.png (Doltgres vs TiDB, 2 bars per N group).
Reads <run>/raw.json; writes figure_latency_mean.png. Does NOT overwrite the
SUM-based figure.png (which sums the N trials and over-counts the parallel
overlap).

instance_value() also supports 'max' (end-to-end makespan) and 'winner'
(committing attempt, trial_idx == 0) if a different aggregation is ever needed;
only 'mean' is rendered by default - it is the one consistent with the per-op
breakdown.

Usage:
  ./scripts/08c_latency_metric_figures.py [--run results/concurrency/run_20260603_003327]
"""
import argparse
import collections
import json
import pathlib

BACKENDS = ["doltgres", "tidb", "cockroach"]
COLORS = {"doltgres": "tab:blue", "tidb": "tab:green", "cockroach": "tab:orange"}
LABELS = {"doltgres": "Doltgres", "tidb": "TiDB", "cockroach": "CockroachDB"}

# (aggregation key, y-axis label, title, output filename)
# Only the MEAN figure is rendered - it is the aggregation consistent with
# figure_ops_breakdown_linear.png. instance_value() still supports 'max'/'winner'.
METRICS = [
    ("mean",   "Avg DB Latency (s)",
     "Per-attempt DB latency under contention (mean over N)",
     "figure_latency_mean.png"),
]

# Style (matches figure.png / the ops-breakdown figures).
TITLE_FS, LABEL_FS, TICK_FS, LEGEND_FS = 25, 24, 22, 21


def instance_value(trials_by_inst, key):
    """trials_by_inst: {inst_idx: {trial_idx: total_db_seconds}} -> {inst_idx: value}."""
    out = {}
    for i, tr in trials_by_inst.items():
        vals = list(tr.values())
        if not vals:
            continue
        if key == "max":
            out[i] = max(vals)
        elif key == "mean":
            out[i] = sum(vals) / len(vals)
        elif key == "winner":
            out[i] = tr.get(0, 0.0)   # trial_idx == 0 is the designated winner
    return out


def datapoint_value(raw, backend, n, key):
    """Mean over instances of the per-instance aggregation."""
    rt = raw[backend][str(n)]["raw_trials"]
    byi = collections.defaultdict(dict)
    for t in rt:
        byi[t["inst_idx"]][t["trial_idx"]] = t["total_db_seconds"]
    pi = instance_value(byi, key)
    return (sum(pi.values()) / len(pi)) if pi else 0.0


def render(raw, backends, n_values, parallel, key, ylabel, title, out_path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    # Bold every text element; restored after save.
    _prev_rc = {k: plt.rcParams[k] for k in
                ("font.weight", "axes.titleweight", "axes.labelweight")}
    plt.rcParams.update({"font.weight": "bold", "axes.titleweight": "bold",
                         "axes.labelweight": "bold"})

    x = np.arange(len(n_values))
    width = 0.8 / len(backends)
    fig, ax = plt.subplots(figsize=(11, 6.5))

    for i, backend in enumerate(backends):
        ys = [datapoint_value(raw, backend, n, key) for n in n_values]
        offset = (i - (len(backends) - 1) / 2) * width
        ax.bar(x + offset, ys, width,
               label=LABELS.get(backend, backend),
               color=COLORS.get(backend, "gray"),
               edgecolor="black", linewidth=2.4)

    ax.set_xticks(x)
    ax.set_xticklabels([f"{n * parallel}\n(N={n})" for n in n_values],
                       fontsize=TICK_FS)
    ax.set_ylabel(ylabel, fontsize=LABEL_FS)
    ax.tick_params(axis="y", labelsize=TICK_FS)
    leg = ax.legend(fontsize=LEGEND_FS)
    leg.get_frame().set_linewidth(2.8)
    leg.get_frame().set_edgecolor("black")
    ax.grid(axis="y", alpha=0.3)
    for spine in ax.spines.values():
        spine.set_linewidth(2.8)

    plt.tight_layout()
    plt.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close()
    plt.rcParams.update(_prev_rc)
    print(f"wrote {out_path}")


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", default="results/concurrency/run_20260603_003327",
                   help="source 08b concurrency run dir (default: %(default)s)")
    args = p.parse_args()

    run = pathlib.Path(args.run)
    raw = json.loads((run / "raw.json").read_text())
    backends = [b for b in BACKENDS if b in raw]
    n_values = sorted({int(n) for b in backends for n in raw[b]})
    parallel = raw[backends[0]][str(n_values[0])]["parallel"]

    for key, ylabel, title, fname in METRICS:
        render(raw, backends, n_values, parallel, key, ylabel, title, run / fname)


if __name__ == "__main__":
    main()
