#!/usr/bin/env python3
"""Render a BEST-ROUND view of a cc_live run.

Instead of aggregating over the 3 rounds per (mode, N) datapoint (the default
`goodput = sum committed / sum round-walls`), this picks the single round with
the HIGHEST throughput (committed / round-wall) and reports that round's
metrics. It's a best-case / noise-reduced view - it discards the 2 slower rounds
- NOT the average.

Reads <run>/raw.json. Records are appended round-by-round with exactly N per
round, so round r = records[r*N:(r+1)*N]; a round is a concurrent burst that
ends when its slowest worker finishes, so round-wall ~ max per-workflow latency
in the round (validated: this reconstruction reproduces the default aggregate
goodput to ~0.1%). Writes summary.csv, config.json, figure.png to <out>.

Usage:
    ./scripts/09_best_round_render.py --run results/cc_live/run_XXX --out results/cc_live_bestround/run_XXX
"""
import argparse
import csv
import json
import pathlib

MODES = ["saga", "pcc", "occ"]


def p90(xs):
    if not xs:
        return 0.0
    xs = sorted(xs)
    i = max(int(len(xs) * 0.9 + 0.999) - 1, 0)
    return xs[min(i, len(xs) - 1)]


def _round_metrics(mode, N, seg, r):
    """Full metrics for one round's N records."""
    committed = [x for x in seg if x["committed"]]
    wall = max((x["latency_s"] for x in seg), default=0.0)   # round wall ~ slowest worker
    lat = [x["latency_s"] for x in committed]
    tot_att = sum(x["attempts"] for x in seg)
    fail = sum(x["retries"] for x in seg)
    tot_tok = sum(x["total_tokens"] for x in seg)
    return {
        "mode": mode, "N": N, "round_index": r + 1, "round_wall_s": wall,
        "committed_count": len(committed),
        "goodput_per_s": (len(committed) / wall) if wall > 0 else 0.0,
        "avg_latency_s": (sum(lat) / len(lat)) if lat else 0.0,
        "p90_latency_s": p90(lat),
        "avg_tokens_committed": (tot_tok / len(committed)) if committed else 0.0,
        "total_tokens": tot_tok,
        "avg_retries": (fail / N) if N else 0.0,
        "abort_rate": (fail / tot_att) if tot_att else 0.0,
    }


def select_round_row(mode, N, records, select="throughput"):
    """Pick one of the 3 rounds by the given criterion and return its metrics.

    - throughput: the round with the highest goodput (best-case throughput).
    - abort:      the round with the LOWEST abort rate; ties broken by highest
                  throughput (so a mode with all-zero-abort rounds still picks
                  its fastest clean round).
    """
    rounds = len(records) // N
    cands = [_round_metrics(mode, N, records[r * N:(r + 1) * N], r)
             for r in range(rounds)]
    if select == "abort":
        return min(cands, key=lambda c: (c["abort_rate"], -c["goodput_per_s"]))
    return max(cands, key=lambda c: c["goodput_per_s"])


def render(rows, out_path, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    modes = sorted({r["mode"] for r in rows},
                   key=lambda m: MODES.index(m) if m in MODES else 99)
    ns = sorted({r["N"] for r in rows})
    colors = {"saga": "#2ca02c", "pcc": "#1f77b4", "occ": "#d62728"}
    labels = {"saga": "Saga", "pcc": "Long-txn PCC", "occ": "Long-txn OCC"}

    def series(m, k):
        bym = {r["N"]: r[k] for r in rows if r["mode"] == m}
        return [bym.get(n, 0.0) for n in ns]

    fig, ax = plt.subplots(2, 2, figsize=(12, 9))
    panels = [
        ("goodput_per_s", "Goodput (completed txns / s)", ax[0][0]),
        ("avg_latency_s", "Avg end-to-end latency (s)", ax[0][1]),
        ("avg_tokens_committed", "Avg tokens / completed txn (incl. retry waste)", ax[1][0]),
        ("abort_rate", "Abort rate (failed/total attempts)", ax[1][1]),
    ]
    for key, ptitle, a in panels:
        for m in modes:
            a.plot(ns, series(m, key), marker="o", color=colors.get(m),
                   label=labels.get(m, m))
        a.set_title(ptitle)
        a.set_xlabel("Concurrency N")
        a.set_xticks(ns)
        a.grid(True, alpha=0.3)
        a.legend()
    fig.suptitle(title, fontsize=12)
    fig.tight_layout(rect=[0, 0, 1, 0.97])
    fig.savefig(out_path, dpi=130)
    plt.close(fig)


COLS = ["mode", "N", "round_index", "round_wall_s", "committed_count",
        "goodput_per_s", "avg_latency_s", "p90_latency_s",
        "avg_tokens_committed", "total_tokens", "avg_retries", "abort_rate"]


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", required=True, help="source cc_live run dir")
    p.add_argument("--out", required=True, help="output dir for the selected-round view")
    p.add_argument("--select", choices=["throughput", "abort"], default="throughput",
                   help="throughput: highest-goodput round (best-case); "
                        "abort: lowest-abort round (ties broken by throughput)")
    args = p.parse_args()

    raw = json.loads((pathlib.Path(args.run) / "raw.json").read_text())
    rows = []
    for key, agg in raw.items():
        recs = agg["raw_records"]
        N = agg["N"]
        if not N or len(recs) % N:
            continue
        rows.append(select_round_row(agg["mode"], N, recs, args.select))
    rows.sort(key=lambda r: (MODES.index(r["mode"]) if r["mode"] in MODES else 99, r["N"]))

    sel_desc = ("lowest-abort round (ties -> highest throughput)"
                if args.select == "abort" else "highest-throughput round")
    title = (f"Live-LLM CC baselines - {sel_desc} of 3 "
             f"on wrong_stage_rectification_update (TiDB)")

    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "summary.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in COLS})
    (out / "config.json").write_text(json.dumps({
        "source_run": str(args.run),
        "aggregation": f"select_round:{args.select}",
        "selection": sel_desc,
        "note": "per (mode,N), one of the 3 rounds is selected by the criterion "
                "above and reported; NOT the average.",
    }, indent=2))
    render(rows, out / "figure.png", title)
    print(f"wrote {sel_desc} view to {out}")
    for r in rows:
        print(f"  {r['mode']:4s} N={r['N']:<2d} round#{r['round_index']} "
              f"goodput={r['goodput_per_s']:.3f} lat={r['avg_latency_s']:.1f}s "
              f"tok={r['avg_tokens_committed']:.0f} abort={r['abort_rate']:.2f}")


if __name__ == "__main__":
    main()
