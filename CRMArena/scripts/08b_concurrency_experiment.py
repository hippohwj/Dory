#!/usr/bin/env python3
"""Stage B of the Phase 5d concurrency experiment.

Replays captured trajectories (from Stage A / 08a) against two branching
backends and measures cumulative DB-op latency per task instance:
  - Doltgres branching:   explicit physical branches per trial
  - CockroachDB OCC+MVCC: implicit branches via SERIALIZABLE txn

For each (backend, N) datapoint:
  1. Sample 20 trajectories (fixed seed=42) from the corpus
  2. Spawn 20*N concurrent trial workers via ThreadPoolExecutor
  3. Global Barrier releases all trials simultaneously
  4. Each trial: create_branch + connect_branch + replay queries
  5. Per-instance Barrier syncs trials before commit/rollback
  6. Trial 0 of each instance merges; trials 1..N-1 discard
  7. delete_branch cleans up
  8. Aggregate per-instance cumulative latency, average across 20 instances

Output: results/concurrency/run_<timestamp>/{raw.json, summary.csv,
        figure.png, config.json}

Usage:
    ./scripts/08b_concurrency_experiment.py                  # defaults
    ./scripts/08b_concurrency_experiment.py --n-values 2,10  # smaller sweep
    ./scripts/08b_concurrency_experiment.py --backends doltgres  # one backend
    ./scripts/08b_concurrency_experiment.py --parallel 10    # fewer instances
"""
import argparse
import csv
import datetime
import json
import pathlib
import random
import secrets
import subprocess
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from statistics import mean, stdev

# Self-bootstrap project root
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from crm_sandbox.env.trial_workspace import (  # noqa: E402
    DoltgresTrialWorkspace,
    CockroachTrialWorkspace,
    TiDBTrialWorkspace,
)


_print_lock = threading.Lock()

# Per-backend plotting identity, shared across all figure renderers.
# Labels reflect what each backend actually does for concurrent writes
# (empirically established by the probes): CockroachDB takes write intents
# at execution time (pessimistic for writes), while TiDB-optimistic buffers
# writes and defers conflict detection to commit (true OCC).
BACKEND_COLORS = {
    "doltgres":  "tab:blue",
    "cockroach": "tab:orange",
    "tidb":      "tab:green",
}
BACKEND_LABELS = {
    "doltgres":  "Doltgres (explicit branching)",
    "cockroach": "CockroachDB (MVCC + write intents)",
    "tidb":      "TiDB (MVCC + optimistic OCC)",
}


def safe_print(*args, **kwargs):
    with _print_lock:
        print(*args, **kwargs, flush=True)


def load_trajectories(trajectories_dir):
    files = sorted(pathlib.Path(trajectories_dir).glob("*.json"))
    return [json.loads(f.read_text()) for f in files]


def make_workspace(backend, org_db, run_id, inst_idx, trial_idx):
    if backend == "doltgres":
        branch = f"sc_{run_id}_i{inst_idx}_t{trial_idx}"
        return DoltgresTrialWorkspace(org_db=org_db, branch_name=branch)
    elif backend == "cockroach":
        return CockroachTrialWorkspace(org_db=org_db)
    elif backend == "tidb":
        return TiDBTrialWorkspace(org_db=org_db)
    else:
        raise ValueError(f"Unknown backend: {backend}")


def replay_trial(traj, backend, org_db, run_id, inst_idx, trial_idx,
                 is_winner, global_barrier, inst_barrier):
    """One trial worker: create branch, replay queries with LLM-pacing,
    merge if winner, delete branch.

    Returns: timing dict + metadata.
    """
    ws = make_workspace(backend, org_db, run_id, inst_idx, trial_idx)

    # All trials start the timed region simultaneously
    global_barrier.wait()

    try:
        ws.create_branch()
        ws.connect_branch()

        for q in traj["queries"]:
            gap = q.get("gap_before_s", 0.0)
            if gap > 0:
                time.sleep(gap)
            ws.run_query(q["sql"])

        # Synchronize all N trials within this instance before commit/rollback.
        # Without this, the first trial done would commit alone and others
        # might conflict at their own commits.
        inst_barrier.wait()

        if is_winner:
            ws.merge_branch()
    finally:
        ws.delete_branch()

    return {
        "inst_idx":          inst_idx,
        "trial_idx":         trial_idx,
        "is_winner":         is_winner,
        "merged":            ws.merged,
        "errors":            ws.errors,
        "task_id":           traj["task_id"],
        "num_queries":       traj["num_queries"],
        **ws.timings,
        "total_db_seconds":  ws.total_db_seconds,
    }


def run_datapoint(backend, trajs, N, run_id, org_db):
    total_trials = len(trajs) * N
    global_barrier = threading.Barrier(total_trials)
    inst_barriers = {i: threading.Barrier(N) for i in range(len(trajs))}

    safe_print(f"  Spawning {total_trials} trial workers (parallel={len(trajs)} x N={N})...")
    t_start = time.perf_counter()

    results = []
    with ThreadPoolExecutor(max_workers=total_trials) as pool:
        futures = {}
        for inst_idx, traj in enumerate(trajs):
            for trial_idx in range(N):
                fut = pool.submit(
                    replay_trial,
                    traj, backend, org_db, run_id,
                    inst_idx, trial_idx,
                    trial_idx == 0,  # is_winner
                    global_barrier, inst_barriers[inst_idx],
                )
                futures[fut] = (inst_idx, trial_idx)
        for fut in as_completed(futures):
            inst_idx, trial_idx = futures[fut]
            try:
                results.append(fut.result())
            except Exception as e:
                safe_print(f"    inst={inst_idx} trial={trial_idx} crashed: {type(e).__name__}: {e}")
                traceback.print_exc()
                # Record as a failed trial with 0 timing
                results.append({
                    "inst_idx": inst_idx, "trial_idx": trial_idx,
                    "is_winner": trial_idx == 0,
                    "merged": False, "errors": 1,
                    "t_create_branch": 0, "t_connect_branch": 0,
                    "t_queries": 0, "t_merge_branch": 0, "t_delete_branch": 0,
                    "total_db_seconds": 0,
                    "crash": f"{type(e).__name__}: {e}",
                })

    wall_time = time.perf_counter() - t_start
    return results, wall_time


def aggregate(trial_results, N, backend, parallel):
    """Per-instance cumulative latency = sum across that instance's N trials.
    Y-axis value = mean across the `parallel` instances."""
    by_inst = {}
    for r in trial_results:
        by_inst.setdefault(r["inst_idx"], []).append(r["total_db_seconds"])
    per_inst_cum = {i: sum(ts) for i, ts in by_inst.items()}

    component_avg = {}
    for comp in ["t_create_branch", "t_connect_branch", "t_queries",
                 "t_merge_branch", "t_delete_branch"]:
        component_avg[comp] = mean(r[comp] for r in trial_results)

    err_count = sum(r.get("errors", 0) for r in trial_results)
    merged_count = sum(1 for r in trial_results if r.get("merged"))
    crashed_count = sum(1 for r in trial_results if r.get("crash"))

    values = list(per_inst_cum.values())
    return {
        "backend":                backend,
        "N":                      N,
        "parallel":               parallel,
        "concurrent_trial_count": parallel * N,
        "avg_cumulative_latency_s": mean(values) if values else 0.0,
        "std_cumulative_latency_s": stdev(values) if len(values) > 1 else 0.0,
        "min_cumulative_latency_s": min(values) if values else 0.0,
        "max_cumulative_latency_s": max(values) if values else 0.0,
        "per_instance_cumulative": per_inst_cum,
        "component_avg":          component_avg,
        "trial_error_count":      err_count,
        "trial_merged_count":     merged_count,
        "trial_crashed_count":    crashed_count,
        "trial_count":            len(trial_results),
        "raw_trials":             trial_results,
    }


def reset_backend(backend, reset_between=False):
    """Reset DB state between datapoints.

    - cockroach: always reset (drop+create+re-migrate). Trial 0's commit
      persists writes to the canonical state, so subsequent datapoints
      would see drifted state without reset.
    - doltgres / tidb: by default NO reset (on the read-only workload trial
      branches/txns don't change canonical state). When reset_between=True
      (write-workload experiments where trial 0's merge_branch/COMMIT applies
      changes to main), reset same as cockroach.
    """
    if backend == "cockroach":
        safe_print("  resetting CockroachDB (drop+create+re-migrate)...")
        r = subprocess.run(
            ["bash", "scripts/pg-control/reset_cockroach.sh"],
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"reset_cockroach failed:\n{r.stderr}")
    elif backend == "doltgres" and reset_between:
        safe_print("  resetting Doltgres main (drop+create+re-migrate)...")
        r = subprocess.run(
            ["bash", "scripts/pg-control/reset_doltgres.sh"],
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"reset_doltgres failed:\n{r.stderr}")
    elif backend == "tidb" and reset_between:
        safe_print("  resetting TiDB (drop+re-migrate)...")
        r = subprocess.run(
            ["bash", "scripts/pg-control/reset_tidb.sh"],
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"reset_tidb failed:\n{r.stderr}")


def cleanup_orphan_branches(run_id):
    """Defensive sweep: any sc_<run_id>_* branches still alive on Doltgres
    from a previous datapoint."""
    from crm_sandbox.env.doltgres_connector import DoltgresConnector
    try:
        conn = DoltgresConnector(org_type="b2b")
        prefix = f"sc_{run_id}_"
        live = conn.branch_list()
        orphans = [b for b in live if b.startswith(prefix)]
        for b in orphans:
            try:
                conn.branch_destroy(b)
            except Exception:
                pass
        conn.close()
        if orphans:
            safe_print(f"  cleaned up {len(orphans)} orphan branches")
    except Exception as e:
        safe_print(f"  WARN orphan cleanup failed: {e}")


def render_figure(results, output_path, log_y=False):
    """Bar chart: 2 bars per N group (backend totals), error bars from stdev.

    log_y=True produces a log-scaled variant that shows the small-N bars
    next to the large-N tower; useful when the high-N bar dominates the
    linear y-axis.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    # Font sizes (match the ops-breakdown figure).
    TITLE_FS, LABEL_FS, TICK_FS, LEGEND_FS = 21, 20, 18, 17

    backends = sorted(results.keys())
    n_values = sorted({n for b in backends for n in results[b].keys()})
    x = np.arange(len(n_values))
    # Adaptive bar width so grouped bars never overlap the next x-group:
    # total group span = len(backends)*width stays <= 0.8 (leaving a gap).
    width = 0.8 / len(backends)
    fig, ax = plt.subplots(figsize=(11, 6.5))

    colors = BACKEND_COLORS
    # Concise legend (the mechanism lives in the title).
    labels = {"doltgres": "Doltgres", "cockroach": "CockroachDB", "tidb": "TiDB"}
    for i, backend in enumerate(backends):
        ys = [results[backend][n]["avg_cumulative_latency_s"] for n in n_values]
        offset = (i - (len(backends) - 1) / 2) * width
        ax.bar(x + offset, ys, width,
               label=labels.get(backend, backend),
               color=colors.get(backend, "gray"),
               edgecolor="black", linewidth=1.6)   # thicker bar borders

    parallel = results[backends[0]][n_values[0]]["parallel"]
    ax.set_xticks(x)
    ax.set_xticklabels([f"{n * parallel}\n(N={n})" for n in n_values],
                       fontsize=TICK_FS)
    ax.set_xlabel(f"Concurrent trial count (N x parallel={parallel})",
                  fontsize=LABEL_FS)
    if log_y:
        ax.set_yscale("log")
        ax.set_ylabel("Avg Cumulative Latency per Instance (s, log scale)",
                      fontsize=LABEL_FS)
        ax.set_title("SC branching interface: explicit branches vs MVCC+OCC (log scale)",
                     fontsize=TITLE_FS)
    else:
        ax.set_ylabel("Avg Cumulative Latency per Instance (s)", fontsize=LABEL_FS)
        ax.set_title("SC branching interface: explicit branches vs MVCC+OCC",
                     fontsize=TITLE_FS)
    ax.tick_params(axis="y", labelsize=TICK_FS)
    leg = ax.legend(fontsize=LEGEND_FS)
    leg.get_frame().set_linewidth(2.0)          # thicker legend box border
    leg.get_frame().set_edgecolor("black")
    ax.grid(axis="y", alpha=0.3)
    for spine in ax.spines.values():            # thicker box around the plot
        spine.set_linewidth(2.0)

    plt.tight_layout()
    plt.savefig(output_path, dpi=120, bbox_inches="tight")
    plt.close()


def render_component_figure(results, output_path):
    """Stacked-component breakdown: shows where time goes per backend."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    backends = sorted(results.keys())
    n_values = sorted({n for b in backends for n in results[b].keys()})
    components = ["t_create_branch", "t_connect_branch", "t_queries",
                  "t_merge_branch", "t_delete_branch"]
    comp_colors = {
        "t_create_branch":  "#4c72b0",
        "t_connect_branch": "#55a868",
        "t_queries":        "#c44e52",
        "t_merge_branch":   "#8172b3",
        "t_delete_branch":  "#ccb974",
    }

    parallel = results[backends[0]][n_values[0]]["parallel"]
    fig, axes = plt.subplots(1, len(backends), figsize=(6 * len(backends), 6),
                              sharey=True)
    if len(backends) == 1:
        axes = [axes]
    for ax, backend in zip(axes, backends):
        x = np.arange(len(n_values))
        bottoms = np.zeros(len(n_values))
        for comp in components:
            # Component avg is per-trial; multiply by N to get per-instance total.
            ys = [results[backend][n]["component_avg"][comp] * n for n in n_values]
            # Label: strip the "t_" prefix. Use slice [2:] not replace("t_", "")
            # since replace would also remove the "t_" in "connect_branch".
            ax.bar(x, ys, bottom=bottoms, label=comp[2:],
                   color=comp_colors[comp])
            bottoms += np.array(ys)
        ax.set_xticks(x)
        ax.set_xticklabels([f"{n * parallel}\n(N={n})" for n in n_values])
        ax.set_xlabel(f"Concurrent trial count")
        ax.set_title(backend)
        ax.grid(axis="y", alpha=0.3)
    axes[0].set_ylabel("Avg per-instance cumulative DB latency (s)")
    axes[-1].legend(loc="upper left", bbox_to_anchor=(1.02, 1.0))
    plt.suptitle("SC branching cost breakdown")
    plt.tight_layout()
    plt.savefig(output_path, dpi=120, bbox_inches="tight")
    plt.close()


def render_ops_breakdown_figure(results, output_path, log_y=True,
                                secondary_ymax=None, per_panel_scale=False):
    """Per-op breakdown: 5 subplots (one per branching op).

    log_y=True (default): log y-axis (values floored at 0.01ms so zeros show).
    log_y=False: linear y-axis (bars start at 0; identical data and style
    otherwise).
    secondary_ymax (linear only): if set, the FIRST subplot keeps the full
    uniform range while subplots 2..5 are capped at this y-max.
    per_panel_scale (linear only): each subplot gets its OWN y-scale (0..its own
    max) and the max is appended to the title, e.g. "queries\\n(max 5.1 s)", so
    ops of very different magnitude are all readable (overrides secondary_ymax).

    Each subplot shows per-trial avg latency on a log scale, with 2 bars
    per N value (one per backend) and error bars from per-trial stdev.
    This is the most informative view of how each branching op scales
    with concurrency on each backend - reveals e.g. CockroachDB query
    latency growth under load, Doltgres create_branch/delete_branch
    bottleneck, etc.

    Reads raw_trials from `results` (not just component_avg) so it can
    compute stdev for error bars. Generated entirely from saved data;
    can be regenerated via --render-only without re-running the
    experiment.

    Per-trial latency (not per-instance cumulative) - so the y-axis
    directly shows the cost of one branching op. The existing figure.png
    already shows per-instance totals; this complements it with per-op
    detail.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator, MultipleLocator, FuncFormatter
    from statistics import stdev, mean
    import numpy as np

    # Bold every text element (linear paper figure only); restored after save.
    _prev_rc = {k: plt.rcParams[k] for k in
                ("font.weight", "axes.titleweight", "axes.labelweight")}
    if per_panel_scale:
        plt.rcParams.update({"font.weight": "bold", "axes.titleweight": "bold",
                             "axes.labelweight": "bold"})

    backends = sorted(results.keys())
    n_values = sorted({n for b in backends for n in results[b].keys()})
    ops = ["t_create_branch", "t_connect_branch", "t_queries",
           "t_merge_branch", "t_delete_branch"]
    colors = BACKEND_COLORS
    # Concise legend for this figure (the mechanism belongs in the caption).
    labels = {"doltgres": "Doltgres", "cockroach": "CockroachDB", "tidb": "TiDB"}

    parallel = results[backends[0]][n_values[0]]["parallel"]
    # Wider per-subplot so the enlarged x-tick labels don't overlap.
    fig, axes = plt.subplots(1, len(ops), figsize=(5.5 * len(ops), 5.6))

    # Font sizes (enlarged for readability).
    TITLE_FS, YLABEL_FS, TICK_FS, LEGEND_FS, ANNOT_FS = 21, 20, 18, 17, 15

    # Adaptive bar width so grouped bars never overlap the next x-group:
    # total group span = len(backends)*width stays <= 0.8 (leaving a gap).
    width = 0.8 / len(backends)
    x = np.arange(len(n_values))
    # Log y-axis can't render 0 - floor zero values at 0.01ms so they show
    # as the smallest representable bar. Annotated below the bar.
    LOG_FLOOR_MS = 0.01

    def _fmt_max(ms):
        """Human-readable magnitude for a panel title (auto s/ms)."""
        if ms >= 1000:
            v = ms / 1000.0
            return f"{v:.0f} s" if v >= 10 else f"{v:.1f} s"
        return f"{ms:.0f} ms"

    all_ys = []       # every plotted value, for a uniform y-range across subplots
    panel_maxes = []  # per-subplot max, for per_panel_scale independent y-axes
    for ax_idx, (ax, op) in enumerate(zip(axes, ops)):
        panel_ys = []
        for i, backend in enumerate(backends):
            ys = []
            zero_markers = []  # positions where actual value was 0/floored
            for N in n_values:
                trials = results[backend][N].get("raw_trials", [])
                vals_ms = [t.get(op, 0) * 1000 for t in trials]
                avg = mean(vals_ms) if vals_ms else 0.0
                zero_markers.append(avg < LOG_FLOOR_MS)
                ys.append(max(avg, LOG_FLOOR_MS) if log_y else avg)
            all_ys.extend(ys)
            panel_ys.extend(ys)
            offset = (i - (len(backends) - 1) / 2) * width
            ax.bar(x + offset, ys, width,
                   color=colors.get(backend, "gray"),
                   label=labels.get(backend, backend),
                   edgecolor="black", linewidth=1.6)   # thicker bar borders
            # Annotate "0" on bars that were floored to the log min
            for j, is_zero in enumerate(zero_markers):
                if is_zero:
                    ax.annotate("0", xy=(x[j] + offset, LOG_FLOOR_MS if log_y else 0),
                                xytext=(0, 4), textcoords="offset points",
                                ha="center", va="bottom",
                                fontsize=ANNOT_FS, color=colors.get(backend, "gray"),
                                fontweight="bold")

        if log_y:
            ax.set_yscale("log")
        pmax = max(panel_ys) if panel_ys else 0.0
        panel_maxes.append(pmax)
        if per_panel_scale and not log_y:
            ax.set_title(f"({chr(97 + ax_idx)}) {op[2:]}\n(max {_fmt_max(pmax)})",
                         fontsize=TITLE_FS)
        else:
            ax.set_title(op[2:], fontsize=TITLE_FS)
        ax.set_xticks(x)
        ax.set_xticklabels([f"{n * parallel}\n(N={n})" for n in n_values],
                           fontsize=TICK_FS)
        ax.tick_params(axis="y", labelsize=TICK_FS)
        ax.grid(axis="y", alpha=0.3, which="major")
        for spine in ax.spines.values():   # thicker box around each subplot
            spine.set_linewidth(2.0)
        if ax_idx == 0:
            ylab = ("Avg Latency (ms, log scale)" if log_y
                    else "Avg Latency (ms)")
            ax.set_ylabel(ylab, fontsize=YLABEL_FS)
            leg = ax.legend(loc="upper left", fontsize=LEGEND_FS)
            leg.get_frame().set_linewidth(2.0)   # thicker legend box border
            leg.get_frame().set_edgecolor("black")

    # Uniform y-axis min/max range across all 5 subplots (linear: optionally
    # cap subplots 2..5 at secondary_ymax while the first keeps the full range).
    ymin, ymax = min(all_ys), max(all_ys)
    for idx, ax in enumerate(axes):
        if log_y:
            ax.set_ylim(ymin / 2.0, ymax * 2.0)
        elif per_panel_scale:
            pmax = panel_maxes[idx]
            if pmax <= 0:
                ax.set_ylim(0, 1)
                continue
            # Nice tick step, then snap the cap up to a whole tick so the
            # axis ends on a gridline (not mid-gap).
            ticks = MaxNLocator(nbins=6, steps=[1, 2, 2.5, 5, 10]).tick_values(0, pmax)
            step = (ticks[1] - ticks[0]) if len(ticks) > 1 else pmax
            top = float(np.ceil(pmax / step) * step)
            ax.set_ylim(0, top)
            ax.yaxis.set_major_locator(MultipleLocator(step))
            # "Xk" labels only when the whole panel's ticks are multiples of
            # 1000 (so a panel is all-k or all-numeric, never mixed).
            if step % 1000 == 0:
                ax.yaxis.set_major_formatter(FuncFormatter(
                    lambda v, _: "0" if v == 0 else f"{v/1000:g}k"))
        elif secondary_ymax is not None and idx > 0:
            ax.set_ylim(0, secondary_ymax)
        else:
            ax.set_ylim(0, ymax * 1.05)

    plt.tight_layout()
    plt.savefig(output_path, dpi=120, bbox_inches="tight")
    plt.close()
    plt.rcParams.update(_prev_rc)


def render_stdev_figure(results, output_path):
    """Per-op variability: 5 subplots showing per-trial stdev for each
    branching op. Mirrors figure_ops_breakdown.png's layout but plots
    stdev instead of mean.

    Same log y-axis convention so a glance comparison across mean and
    stdev figures is direct. Stdev=0 (e.g., CockroachDB create_branch
    which is a no-op) is floored at the log axis minimum and annotated.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from statistics import stdev
    import numpy as np

    backends = sorted(results.keys())
    n_values = sorted({n for b in backends for n in results[b].keys()})
    ops = ["t_create_branch", "t_connect_branch", "t_queries",
           "t_merge_branch", "t_delete_branch"]
    colors = BACKEND_COLORS
    labels = BACKEND_LABELS

    parallel = results[backends[0]][n_values[0]]["parallel"]
    fig, axes = plt.subplots(1, len(ops), figsize=(3.5 * len(ops), 5.5))

    # Adaptive bar width so grouped bars never overlap the next x-group:
    # total group span = len(backends)*width stays <= 0.8 (leaving a gap).
    width = 0.8 / len(backends)
    x = np.arange(len(n_values))
    LOG_FLOOR_MS = 0.01

    for ax_idx, (ax, op) in enumerate(zip(axes, ops)):
        for i, backend in enumerate(backends):
            ys = []
            zero_markers = []
            for N in n_values:
                trials = results[backend][N].get("raw_trials", [])
                vals_ms = [t.get(op, 0) * 1000 for t in trials]
                sd = stdev(vals_ms) if len(vals_ms) > 1 else 0.0
                zero_markers.append(sd < LOG_FLOOR_MS)
                ys.append(max(sd, LOG_FLOOR_MS))
            offset = (i - (len(backends) - 1) / 2) * width
            ax.bar(x + offset, ys, width,
                   color=colors.get(backend, "gray"),
                   label=labels.get(backend, backend))
            for j, is_zero in enumerate(zero_markers):
                if is_zero:
                    ax.annotate("0", xy=(x[j] + offset, LOG_FLOOR_MS),
                                xytext=(0, 4), textcoords="offset points",
                                ha="center", va="bottom",
                                fontsize=8, color=colors.get(backend, "gray"),
                                fontweight="bold")

        ax.set_yscale("log")
        ax.set_title(op[2:])
        ax.set_xticks(x)
        ax.set_xticklabels([f"{n * parallel}\n(N={n})" for n in n_values])
        ax.grid(axis="y", alpha=0.3, which="major")
        if ax_idx == 0:
            ax.set_ylabel("per-trial stdev (ms, log scale)")
            ax.legend(loc="upper left", fontsize=8)
        ax.set_xlabel("concurrent count")

    fig.suptitle(f"Per-op stdev across N (parallel={parallel})")
    plt.tight_layout()
    plt.savefig(output_path, dpi=120, bbox_inches="tight")
    plt.close()


def render_pipeline_breakdown_figure(trajectories, output_path):
    """Stage-A pipeline breakdown per task instance (Path X).

    For each trajectory that has Path X's stage_summary_at_capture field,
    plot a stacked bar showing the 5 categories that make up the full
    end-to-end task-instance execution:
      - Branch ops (create + destroy)
      - DB query execution
      - Agent LLM calls (ReAct loop)
      - Evaluator LLM call (parse_answers)
      - Overhead (residual: Python parsing, env.step, JSON I/O, etc.)

    Bars are sorted by total_pipeline_seconds so the figure shows the
    distribution shape (fastest to slowest).

    Gracefully skips if no loaded trajectory has Path X fields - lets
    08b run --render-only against the original read-only corpus (which
    predates Path X) without crashing.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    eligible = [t for t in trajectories if "stage_summary_at_capture" in t
                and "total_pipeline_seconds" in t]
    if not eligible:
        print(f"  WARN: no trajectories carry Path X fields "
              f"(stage_summary_at_capture / total_pipeline_seconds); "
              f"skipping pipeline-breakdown figure {output_path.name}")
        return False

    # Sort ascending by total wall time so the figure reads as a profile
    eligible.sort(key=lambda t: t["total_pipeline_seconds"])

    layers = [
        ("branch_ops_total_s",    "#4c72b0", "Branch ops"),
        ("db_query_total_s",      "#c44e52", "DB queries"),
        ("agent_llm_total_s",     "#55a868", "Agent LLM"),
        ("evaluator_llm_total_s", "#8172b3", "Evaluator LLM"),
        ("overhead_s",            "#bbbbbb", "Overhead"),
    ]

    n_trajs = len(eligible)
    x = np.arange(n_trajs)
    fig, ax = plt.subplots(figsize=(max(8, n_trajs * 0.25), 6))
    bottoms = np.zeros(n_trajs)
    for field, color, label in layers:
        ys = np.array([t["stage_summary_at_capture"].get(field, 0.0)
                       for t in eligible])
        ax.bar(x, ys, bottom=bottoms, color=color, label=label,
               width=0.85, edgecolor="none")
        bottoms += ys

    # X tick labels: task ids of the eligible trajectories (every Nth if
    # too dense to read)
    tick_step = max(1, n_trajs // 25)
    ax.set_xticks(x[::tick_step])
    ax.set_xticklabels([str(eligible[i]["task_id"]) for i in x[::tick_step]],
                       rotation=60, ha="right", fontsize=8)
    ax.set_xlabel(f"Task instance (sorted by total pipeline time; "
                  f"showing {n_trajs} trajectory{'s' if n_trajs != 1 else ''})")
    ax.set_ylabel("Wall-clock seconds (Stage A capture)")
    ax.set_title("End-to-end task instance breakdown (Stage A) - "
                 "where time goes per real agent execution")
    ax.legend(loc="upper left")
    ax.grid(axis="y", alpha=0.3)

    plt.tight_layout()
    plt.savefig(output_path, dpi=120, bbox_inches="tight")
    plt.close()
    return True


def render_pipeline_summary_figure(trajectories, output_path):
    """Aggregate 'where the time goes' summary across all Path X trajectories.

    Companion to render_pipeline_breakdown_figure (which is per-instance and,
    because Agent LLM is ~98% of every bar, renders the DB slice sub-pixel).
    This figure makes the headline message legible: DB operations are a tiny
    fraction of end-to-end latency; the LLM call dominates.

    Two coordinated panels (mean across all eligible trajectories):
      A. Composition: one 100%-stacked horizontal bar (linear 0-100%) showing
         each stage's share of the pipeline. LLM visually fills it; a callout
         lists the sub-1% stages that are invisible at this scale.
      B. Per-stage mean latency on a LOG x-axis, each bar labelled with its
         absolute time and % share. On a log axis a 27 ms DB stage and a
         10.7 s LLM stage are both visible and ~2.6 decades apart, so the
         ~400x gap is shown, not just asserted.

    Skips gracefully if no loaded trajectory carries Path X fields.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    eligible = [t for t in trajectories if "stage_summary_at_capture" in t
                and "total_pipeline_seconds" in t]
    if not eligible:
        print(f"  WARN: no trajectories carry Path X fields; skipping "
              f"pipeline-summary figure {output_path.name}")
        return False

    layers = [
        ("agent_llm_total_s",     "#55a868", "Agent LLM"),
        ("evaluator_llm_total_s", "#8172b3", "Evaluator LLM"),
        ("overhead_s",            "#bbbbbb", "Overhead"),
        ("branch_ops_total_s",    "#4c72b0", "Branch ops"),
        ("db_query_total_s",      "#c44e52", "DB queries"),
    ]
    n = len(eligible)
    means = {field: float(np.mean([t["stage_summary_at_capture"].get(field, 0.0)
                                   for t in eligible]))
             for field, _, _ in layers}
    grand = sum(means.values()) or 1.0
    shares = {f: 100.0 * means[f] / grand for f in means}

    # Keep only stages that actually contribute (drop the ~0 evaluator LLM in
    # db_state_match runs) so the log panel and callout stay clean.
    active = [(f, c, lbl) for (f, c, lbl) in layers if means[f] > 0]

    fig, (axA, axB) = plt.subplots(
        2, 1, figsize=(11, 5.2), gridspec_kw={"height_ratios": [1, 2.4]})

    # ── Panel A: 100%-stacked composition bar ───────────────────────────
    left = 0.0
    for field, color, label in active:
        w = shares[field]
        # Thin dark edge so sub-1% segments still read as a visible sliver.
        axA.barh(0, w, left=left, color=color, edgecolor="#333333",
                 linewidth=0.4, height=0.6, label=label)
        # Only annotate the dominant segment in-bar; small ones go to callout.
        if w >= 5:
            axA.text(left + w / 2, 0, f"{label}\n{w:.1f}%", ha="center",
                     va="center", color="white", fontsize=10, fontweight="bold")
        left += w
    axA.set_xlim(0, 100)
    axA.set_ylim(-1.0, 0.5)
    axA.set_yticks([])
    axA.set_xlabel("Share of end-to-end task-instance latency (%)")
    axA.set_title(f"Where the time goes  (mean of {n} real agent executions, "
                  f"end-to-end {grand:.2f}s)", fontsize=11)
    # Callout listing the sub-5% (visually invisible) stages, placed in the
    # empty band below the bar with a leader line to the bar's tail.
    small = [f"{lbl} {shares[f]:.2f}% ({means[f]*1000:.0f} ms)"
             for f, _, lbl in active if shares[f] < 5]
    if small:
        axA.annotate(
            "invisible at this scale:\n" + "\n".join(small),
            xy=(left, 0), xytext=(left, -0.72),
            ha="right", va="center", fontsize=8, color="#333",
            bbox=dict(boxstyle="round,pad=0.4", fc="#f5f5f5", ec="#cccccc"),
            arrowprops=dict(arrowstyle="-", color="#999999", lw=0.8),
        )

    # ── Panel B: per-stage mean latency, log x ──────────────────────────
    active_sorted = sorted(active, key=lambda x: means[x[0]])   # small -> large
    ypos = np.arange(len(active_sorted))
    vals = [means[f] for f, _, _ in active_sorted]
    colors = [c for _, c, _ in active_sorted]
    labels = [lbl for _, _, lbl in active_sorted]
    axB.barh(ypos, vals, color=colors, edgecolor="none", height=0.6)
    axB.set_yticks(ypos)
    axB.set_yticklabels(labels)
    axB.set_xscale("log")
    axB.set_xlim(0.005, max(vals) * 3)
    axB.set_xlabel("Mean stage latency (seconds, log scale)")
    for y, (field, _, _) in zip(ypos, active_sorted):
        v = means[field]
        txt = f"{v*1000:.0f} ms" if v < 1 else f"{v:.2f} s"
        axB.text(v * 1.15, y, f"{txt}   ({shares[field]:.2f}%)",
                 va="center", ha="left", fontsize=9)
    # Headline ratio annotation: LLM vs DB.
    if means["agent_llm_total_s"] > 0 and means["db_query_total_s"] > 0:
        ratio = means["agent_llm_total_s"] / means["db_query_total_s"]
        axB.set_title(f"Per-stage mean latency - LLM call is ~{ratio:.0f}x the "
                      f"DB time (DB = {shares['db_query_total_s']:.2f}% of "
                      f"end-to-end)", fontsize=11)
    axB.grid(axis="x", which="both", alpha=0.25)

    fig.tight_layout()
    fig.savefig(output_path, dpi=130, bbox_inches="tight")
    plt.close(fig)
    return True


def render_pipeline_3stage_figure(trajectories, output_path):
    """Coarse 3-bucket 'where the time goes' view on a log x-axis.

    Same idea as Panel B of the summary figure, collapsed to three bars for a
    headline slide:
      - LLM        = agent LLM + evaluator LLM   (all model-call time)
      - DB queries = DB query execution + branch ops.  Branch ops are the
                     Doltgres dolt_branch() create+destroy the Stage-A capture
                     harness runs per instance for write isolation; per the
                     request they are folded into the DB bucket and counted as
                     database latency here.
      - Others     = residual framework / Python overhead

    Skips gracefully if no loaded trajectory carries Path X fields.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    eligible = [t for t in trajectories if "stage_summary_at_capture" in t
                and "total_pipeline_seconds" in t]
    if not eligible:
        print(f"  WARN: no trajectories carry Path X fields; skipping "
              f"3-stage figure {output_path.name}")
        return False

    buckets = [
        ("LLM",        ["agent_llm_total_s", "evaluator_llm_total_s"], "#55a868"),
        ("DB queries", ["db_query_total_s", "branch_ops_total_s"],     "#c44e52"),
        ("Others",     ["overhead_s"],                                  "#bbbbbb"),
    ]

    def bucket_mean(fields):
        return float(np.mean([
            sum(t["stage_summary_at_capture"].get(f, 0.0) for f in fields)
            for t in eligible]))

    means = {name: bucket_mean(fields) for name, fields, _ in buckets}
    grand = sum(means.values()) or 1.0
    shares = {name: 100.0 * means[name] / grand for name in means}

    order = sorted(buckets, key=lambda b: means[b[0]])   # small -> large
    ypos = np.arange(len(order))
    vals = [means[b[0]] for b in order]
    colors = [b[2] for b in order]
    labels = [b[0] for b in order]

    fig, ax = plt.subplots(figsize=(9.5, 3.2))
    ax.barh(ypos, vals, color=colors, edgecolor="none", height=0.6)
    ax.set_yticks(ypos)
    ax.set_yticklabels(labels)
    ax.set_xscale("log")
    ax.set_xlim(0.01, max(vals) * 3.0)
    ax.set_xlabel("Mean stage latency (seconds, log scale)")
    for y, b in zip(ypos, order):
        v = means[b[0]]
        txt = f"{v*1000:.0f} ms" if v < 1 else f"{v:.2f} s"
        ax.text(v * 1.15, y, f"{txt}   ({shares[b[0]]:.2f}%)",
                va="center", ha="left", fontsize=10)
    n = len(eligible)
    if means["DB queries"] > 0:
        ratio = means["LLM"] / means["DB queries"]
        ax.set_title(f"Where the end-to-end time goes  (mean of {n} agent runs)"
                     f" - LLM call is ~{ratio:.0f}x the DB time",
                     fontsize=11)
    ax.grid(axis="x", which="both", alpha=0.25)

    fig.tight_layout()
    fig.savefig(output_path, dpi=130, bbox_inches="tight")
    plt.close(fig)
    return True


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--trajectories-dir",
                        default="trajectories/wrong_stage_rectification/b2b",
                        help="Stage A output dir (default: %(default)s)")
    parser.add_argument("--parallel", type=int, default=20,
                        help="Number of task instances per datapoint (default: %(default)s)")
    parser.add_argument("--n-values", default="2,10,20,50",
                        help="Comma-separated N values to sweep (default: %(default)s)")
    parser.add_argument("--backends", default="doltgres,cockroach",
                        help="Comma-separated backends (default: %(default)s)")
    parser.add_argument("--seed", type=int, default=42,
                        help="RNG seed for instance sampling (default: %(default)s)")
    parser.add_argument("--org-db", default="crmarena_b2b",
                        help="Org database name (default: %(default)s)")
    parser.add_argument("--output-dir", default="results/concurrency",
                        help="Output root (default: %(default)s)")
    parser.add_argument("--reset-between-datapoints",
                        "--reset-doltgres-between-datapoints",
                        dest="reset_between_datapoints",
                        action="store_true",
                        help="Reset the backend's canonical state "
                             "(drop+re-migrate) between datapoints. Set this "
                             "for write-workload experiments (e.g., "
                             "wrong_stage_rectification_update) where trial 0's "
                             "merge_branch/COMMIT applies changes. Applies to "
                             "doltgres and tidb (cockroach always resets). "
                             "Skip for read-only workloads. The old "
                             "--reset-doltgres-between-datapoints name is kept "
                             "as an alias.")
    parser.add_argument("--render-only", metavar="RUN_DIR",
                        help="Skip the experiment; just re-render figures from "
                             "an existing run dir's raw.json. Useful after a "
                             "figure-styling change.")
    args = parser.parse_args()

    if args.render_only:
        run_dir = pathlib.Path(args.render_only)
        raw_path = run_dir / "raw.json"
        if not raw_path.exists():
            sys.exit(f"raw.json not found at {raw_path}")
        results = json.loads(raw_path.read_text())
        # JSON keys are strings; convert N back to int
        results = {b: {int(n): v for n, v in by_n.items()}
                   for b, by_n in results.items()}

        # Path X: also load the trajectories for the pipeline breakdown
        # figure. Trajectories dir comes from the saved config.json.
        trajs_for_render = []
        try:
            cfg_path = run_dir / "config.json"
            if cfg_path.exists():
                cfg = json.loads(cfg_path.read_text())
                tdir = cfg.get("trajectories_dir")
                if tdir and pathlib.Path(tdir).exists():
                    trajs_for_render = load_trajectories(tdir)
        except Exception:
            pass

        try:
            render_figure(results, run_dir / "figure.png", log_y=False)
            render_figure(results, run_dir / "figure_log.png", log_y=True)
            render_component_figure(results, run_dir / "figure_components.png")
            render_ops_breakdown_figure(results, run_dir / "figure_ops_breakdown.png")
            render_ops_breakdown_figure(results, run_dir / "figure_ops_breakdown_linear.png", log_y=False, per_panel_scale=True)
            render_stdev_figure(results, run_dir / "figure_stdev.png")
            render_pipeline_breakdown_figure(
                trajs_for_render,
                run_dir / "figure_pipeline_breakdown.png",
            )
            render_pipeline_summary_figure(
                trajs_for_render,
                run_dir / "figure_pipeline_summary.png",
            )
            render_pipeline_3stage_figure(
                trajs_for_render,
                run_dir / "figure_pipeline_3stage.png",
            )
        except Exception as e:
            traceback.print_exc()
            sys.exit(f"render failed: {e}")
        print(f"Re-rendered figures in {run_dir}:")
        print(f"  figure.png")
        print(f"  figure_log.png")
        print(f"  figure_components.png")
        print(f"  figure_ops_breakdown.png")
        print(f"  figure_stdev.png")
        print(f"  figure_pipeline_breakdown.png (Path X; skipped if "
              f"trajectories lack stage_summary_at_capture)")
        print(f"  figure_pipeline_summary.png (Path X; aggregate "
              f"DB-vs-LLM latency view)")
        print(f"  figure_pipeline_3stage.png (Path X; LLM / DB / Others, "
              f"branch ops folded into DB)")
        return

    n_values = [int(n) for n in args.n_values.split(",")]
    backends = args.backends.split(",")

    # Load and sample trajectories
    trajs_all = load_trajectories(args.trajectories_dir)
    if len(trajs_all) < args.parallel:
        sys.exit(f"Not enough trajectories: have {len(trajs_all)}, need >= {args.parallel}")
    rng = random.Random(args.seed)
    trajs = rng.sample(trajs_all, args.parallel)

    # Output dir
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = pathlib.Path(args.output_dir) / f"run_{timestamp}"
    out_dir.mkdir(parents=True, exist_ok=True)

    config = {
        "timestamp":          timestamp,
        "trajectories_dir":   str(args.trajectories_dir),
        "parallel":           args.parallel,
        "n_values":           n_values,
        "backends":           backends,
        "seed":               args.seed,
        "org_db":             args.org_db,
        "selected_trajectory_files": [t["task_id"] for t in trajs],
        "trajectory_corpus_size":    len(trajs_all),
    }
    (out_dir / "config.json").write_text(json.dumps(config, indent=2))

    print(f"=== Phase 5d concurrency experiment ===")
    print(f"  trajectories sampled: {args.parallel} of {len(trajs_all)} (seed={args.seed})")
    print(f"  backends:             {backends}")
    print(f"  N values:             {n_values}")
    print(f"  output:               {out_dir}/")
    print()

    run_id = secrets.token_hex(3)

    results = {}
    t_overall = time.perf_counter()

    for backend in backends:
        results[backend] = {}
        for N in n_values:
            print(f"\n--- {backend} | N={N} | concurrent={args.parallel * N} ---")
            try:
                reset_backend(
                    backend,
                    reset_between=args.reset_between_datapoints,
                )
            except Exception as e:
                print(f"  reset failed: {e}")
                continue

            try:
                trial_results, wall_time = run_datapoint(
                    backend, trajs, N, run_id, args.org_db
                )
                agg = aggregate(trial_results, N, backend, args.parallel)
                agg["wall_time_s"] = wall_time
                results[backend][N] = agg

                print(f"  wall time:                {wall_time:.2f}s")
                print(f"  avg cumulative latency:   {agg['avg_cumulative_latency_s']:.3f}s "
                      f"(stdev {agg['std_cumulative_latency_s']:.3f}s)")
                print(f"  trial errors:             {agg['trial_error_count']}")
                print(f"  trial crashes:            {agg['trial_crashed_count']}")
                print(f"  trial merged (winners):   {agg['trial_merged_count']}")
                print(f"  per-component avg (per trial):")
                for k, v in agg["component_avg"].items():
                    print(f"    {k}: {v*1000:.2f}ms")
            except Exception as e:
                print(f"  ERROR: {type(e).__name__}: {e}")
                traceback.print_exc()
            finally:
                if backend == "doltgres":
                    cleanup_orphan_branches(run_id)

    overall_wall = time.perf_counter() - t_overall

    # ── Save outputs ──
    raw_path = out_dir / "raw.json"
    raw_path.write_text(json.dumps(results, indent=2, default=str))

    summary_path = out_dir / "summary.csv"
    with open(summary_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "backend", "N", "concurrent_trial_count",
            "avg_cumulative_latency_s", "std_cumulative_latency_s",
            "min_s", "max_s",
            "t_create_branch_avg_ms", "t_connect_branch_avg_ms",
            "t_queries_avg_ms", "t_merge_branch_avg_ms",
            "t_delete_branch_avg_ms",
            "trial_error_count", "trial_merged_count", "trial_crashed_count",
            "wall_time_s",
        ])
        for backend, by_n in results.items():
            for N in sorted(by_n.keys()):
                a = by_n[N]
                writer.writerow([
                    backend, N, a["concurrent_trial_count"],
                    f"{a['avg_cumulative_latency_s']:.6f}",
                    f"{a['std_cumulative_latency_s']:.6f}",
                    f"{a['min_cumulative_latency_s']:.6f}",
                    f"{a['max_cumulative_latency_s']:.6f}",
                    f"{a['component_avg']['t_create_branch']*1000:.3f}",
                    f"{a['component_avg']['t_connect_branch']*1000:.3f}",
                    f"{a['component_avg']['t_queries']*1000:.3f}",
                    f"{a['component_avg']['t_merge_branch']*1000:.3f}",
                    f"{a['component_avg']['t_delete_branch']*1000:.3f}",
                    a["trial_error_count"],
                    a["trial_merged_count"],
                    a["trial_crashed_count"],
                    f"{a.get('wall_time_s', 0):.2f}",
                ])

    fig_path = out_dir / "figure.png"
    fig_log_path = out_dir / "figure_log.png"
    component_fig_path = out_dir / "figure_components.png"
    ops_breakdown_path = out_dir / "figure_ops_breakdown.png"
    stdev_path = out_dir / "figure_stdev.png"
    pipeline_breakdown_path = out_dir / "figure_pipeline_breakdown.png"
    try:
        render_figure(results, fig_path, log_y=False)
        render_figure(results, fig_log_path, log_y=True)
        render_component_figure(results, component_fig_path)
        render_ops_breakdown_figure(results, ops_breakdown_path)
        render_ops_breakdown_figure(
            results, out_dir / "figure_ops_breakdown_linear.png", log_y=False,
            per_panel_scale=True)
        render_stdev_figure(results, stdev_path)
        # Path X: pipeline breakdown uses Stage A trajectory data
        # (stage_summary_at_capture, total_pipeline_seconds). Skips
        # gracefully if those fields aren't present (e.g., trajectories
        # captured before Path X was added).
        render_pipeline_breakdown_figure(trajs, pipeline_breakdown_path)
        render_pipeline_summary_figure(
            trajs, out_dir / "figure_pipeline_summary.png")
        render_pipeline_3stage_figure(
            trajs, out_dir / "figure_pipeline_3stage.png")
    except Exception as e:
        print(f"WARN figure rendering failed: {e}")
        traceback.print_exc()

    print()
    print(f"=== Done in {overall_wall:.1f}s ===")
    print(f"  raw.json:                      {raw_path}")
    print(f"  summary.csv:                   {summary_path}")
    print(f"  figure.png:                    {fig_path}")
    print(f"  figure_log.png:                {fig_log_path}")
    print(f"  figure_components.png:         {component_fig_path}")
    print(f"  figure_ops_breakdown.png:      {ops_breakdown_path}")
    print(f"  figure_stdev.png:              {stdev_path}")
    print(f"  figure_pipeline_breakdown.png: {pipeline_breakdown_path} "
          f"(Path X; skipped if trajectories lack Path X fields)")
    print(f"  figure_pipeline_summary.png:   {out_dir / 'figure_pipeline_summary.png'} "
          f"(Path X; aggregate DB-vs-LLM latency view)")
    print(f"  figure_pipeline_3stage.png:    {out_dir / 'figure_pipeline_3stage.png'} "
          f"(Path X; LLM / DB / Others, branch ops folded into DB)")


if __name__ == "__main__":
    main()
