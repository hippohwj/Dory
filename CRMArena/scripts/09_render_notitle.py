#!/usr/bin/env python3
"""Render the cleaned, title-less cc_live 4-panel figure (as figure.png).

A cleaned replacement for scripts/09_cc_live_experiment.py:render_figure (the
default average-over-rounds 2x2 panel: goodput / latency / tokens / abort, one
line per mode): no top suptitle, short (a)-(d) panel titles with units on the
y-axis (metric definitions belong in the caption), a single legend in the first
panel (top-left), 'k' token ticks, thick lines and large fonts. Reads
<run>/raw.json and writes <run>/figure.png by default (override with --out).

Usage:
  ./scripts/09_render_notitle.py [--run results/cc_live/run_20260729_134318]
"""
import argparse
import json
import pathlib

MODES = ["saga", "pcc", "occ"]
COLORS = {"saga": "#2ca02c", "pcc": "#1f77b4", "occ": "#d62728"}
LABELS = {"saga": "Saga", "pcc": "Long-txn PCC", "occ": "Long-txn OCC"}
# Redundant (non-color) encoding for colorblind readers: saga(green) and
# occ(red) are the pair that collapses under deuteranopia (CIE Lab dE
# 120 -> 26), so they get the most distinct shapes: circle vs triangle.
# All lines stay solid.
MARKERS = {"saga": "o", "pcc": "s", "occ": "^"}

# (data key, concise title, y-axis label)
PANELS = [
    ("goodput_per_s",        "Goodput",        "completed txn / s"),
    ("avg_latency_s",        "Latency",        "seconds"),
    ("avg_tokens_committed", "Tokens per txn", "tokens"),
    ("abort_rate",           "Abort rate",     "Abort rate"),
]

# Enlarged fonts + thick lines for slides / print.
TITLE_FS, LABEL_FS, TICK_FS, LEGEND_FS = 24, 22, 19, 17
LINE_W, MARKER_SZ, SPINE_W, LEGEND_LW = 3.0, 11, 2.4, 2.2


def render(rows, out_path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter

    modes = sorted({r["mode"] for r in rows},
                   key=lambda m: MODES.index(m) if m in MODES else 99)
    ns = sorted({r["N"] for r in rows})

    def series(mode, key):
        bym = {r["N"]: r[key] for r in rows if r["mode"] == mode}
        return [bym.get(n, 0.0) for n in ns]

    fig, ax = plt.subplots(2, 2, figsize=(12, 9))
    axes = [ax[0][0], ax[0][1], ax[1][0], ax[1][1]]
    for idx, ((key, title, ylabel), a) in enumerate(zip(PANELS, axes)):
        for m in modes:
            a.plot(ns, series(m, key), color=COLORS.get(m),
                   marker=MARKERS.get(m, "o"),
                   label=LABELS.get(m, m), linewidth=LINE_W, markersize=MARKER_SZ)
        a.set_title(f"({chr(97 + idx)}) {title}", fontsize=TITLE_FS)
        if idx >= 2:                        # x-label on the bottom row only
            a.set_xlabel("Concurrency", fontsize=LABEL_FS)
        a.set_ylabel(ylabel, fontsize=LABEL_FS)
        a.set_xticks(ns)
        a.tick_params(labelsize=TICK_FS)
        a.grid(True, alpha=0.3)
        for sp in a.spines.values():
            sp.set_linewidth(SPINE_W)
        if key == "avg_tokens_committed":   # 20000 -> "20k"
            a.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x/1000:.0f}k"))
        if idx == 0:                        # legend only in the first panel, top-left
            leg = a.legend(fontsize=LEGEND_FS, loc="upper left")
            leg.get_frame().set_linewidth(LEGEND_LW)
            leg.get_frame().set_edgecolor("black")
    # No suptitle.
    fig.tight_layout()
    fig.savefig(out_path, dpi=130, bbox_inches="tight")
    plt.close(fig)
    print(f"wrote {out_path}")


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", default="results/cc_live/run_20260729_134318",
                   help="source cc_live run dir (default: %(default)s)")
    p.add_argument("--out", default=None,
                   help="output path (default: <run>/figure.png)")
    args = p.parse_args()

    run = pathlib.Path(args.run)
    raw = json.loads((run / "raw.json").read_text())
    rows = list(raw.values())
    out = pathlib.Path(args.out) if args.out else run / "figure.png"
    render(rows, out)


if __name__ == "__main__":
    main()
