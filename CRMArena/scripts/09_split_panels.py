#!/usr/bin/env python3
"""Split a cc_live run's 4-panel figure into 4 standalone PNGs (one metric each),
for reassembly as LaTeX/Overleaf subfigures.

Reads <run>/summary.csv (the default average-over-rounds aggregation) and writes
goodput.png, latency.png, tokens.png, abort.png - each a self-contained single
panel (3 lines: Saga / PCC / OCC vs concurrency). Legend is shown only on
goodput.png (top-left), so the others share it. Goodput is reported in completed
tasks/minute; tokens y-ticks are formatted as "20K".

Usage:
    ./scripts/09_split_panels.py --run results/cc_live/run_XXX --out results/cc_live/run_XXX/panels
    # --legend {goodput,all,none}   which panels get a legend (default: goodput)
    # --fontscale 1.1               scale all font sizes (default: 1.0)
"""
import argparse
import csv
import pathlib

MODES = ["saga", "pcc", "occ"]
COLORS = {"saga": "#2ca02c", "pcc": "#1f77b4", "occ": "#d62728"}
LABELS = {"saga": "Saga", "pcc": "Long-txn PCC", "occ": "Long-txn OCC"}

# (csv column, title, y-axis label, output filename)
PANELS = [
    ("goodput_per_s",        "Goodput",                "completed tasks / min",   "goodput.png"),
    ("avg_latency_s",        "Avg end-to-end latency", "seconds",                 "latency.png"),
    ("avg_tokens_committed", "Avg tokens per task",    "tokens",                  "tokens.png"),
    ("abort_rate",           "Abort rate",             "failed / total attempts", "abort.png"),
]

# Base font sizes (slightly reduced from the previous 22/20/18/18). Scaled by
# --fontscale.
TITLE_FS, LABEL_FS, TICK_FS, LEGEND_FS = 19, 17, 15, 15


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", required=True, help="source cc_live run dir")
    p.add_argument("--out", required=True, help="output dir for the 4 panel PNGs")
    p.add_argument("--legend", choices=["goodput", "all", "none"], default="goodput",
                   help="which panels show a legend (default: goodput only)")
    p.add_argument("--fontscale", type=float, default=1.0,
                   help="scale all font sizes (default 1.0)")
    p.add_argument("--dpi", type=int, default=200)
    args = p.parse_args()

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter

    s = args.fontscale
    tfs, lfs, kfs, gfs = (TITLE_FS * s, LABEL_FS * s, TICK_FS * s, LEGEND_FS * s)

    rows = list(csv.DictReader(open(pathlib.Path(args.run) / "summary.csv")))
    ns = sorted({int(r["N"]) for r in rows})
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    for key, title, ylabel, fname in PANELS:
        # goodput: convert completed-txns/s -> tasks/min
        scale = 60.0 if key == "goodput_per_s" else 1.0
        fig, ax = plt.subplots(figsize=(5, 4))
        for m in MODES:
            bym = {int(r["N"]): float(r[key]) * scale for r in rows if r["mode"] == m}
            ax.plot(ns, [bym.get(n, 0.0) for n in ns], marker="o",
                    color=COLORS[m], label=LABELS[m], linewidth=2.5, markersize=8)
        ax.set_title(title, fontsize=tfs)
        ax.set_xlabel("Concurrency", fontsize=lfs)
        ax.set_ylabel(ylabel, fontsize=lfs)
        ax.set_xticks(ns)
        ax.tick_params(labelsize=kfs)
        ax.grid(True, alpha=0.3)
        # tokens: format y ticks as "20K"
        if key == "avg_tokens_committed":
            ax.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x/1000:.0f}K"))
        show_leg = (args.legend == "all") or \
                   (args.legend == "goodput" and fname == "goodput.png")
        if show_leg:
            ax.legend(fontsize=gfs, loc="upper left")
        fig.tight_layout()
        fig.savefig(out / fname, dpi=args.dpi, bbox_inches="tight")
        plt.close(fig)
        print(f"wrote {out / fname}{'  (legend)' if show_leg else ''}")


if __name__ == "__main__":
    main()
