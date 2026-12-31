"""comparison.md for a run of the task-7 workload: the Dory methods
reported in the style of the earlier AoD report (branch hack-result,
tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z/comparison.md):
its metrics, tables and figures. It reads only the run's JSON files, so
`python -m dory_tau2.task7 report DIR` rebuilds it without running anything.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from statistics import mean
from typing import Any, Optional

from .workload import FOREGROUND, TYPES

# dory-dbos: only in the runs of 2026-10-26 (results/).
LABELS = {"dory-tau2": "dory-tau2", "dory-dbos": "dory-dbos", "dory-langgraph": "dory-langgraph"}
COLORS = {"dory-tau2": "#DD8452", "dory-dbos": "#55A868", "dory-langgraph": "#8172B3"}
HOW = {
    "dory-tau2": "Foreground: τ²'s orchestrator on the dory_tau2 adapter (generate() a Reason call, each "
                 "tool call a Data call). Background: the dory package called directly.",
    "dory-dbos": "An ordinary DBOS application with Dory on: @DBOS.workflow(dory=True), model calls in "
                 "@DBOS.step(dory=True) through the OpenAI client, SQL in @ds.transaction().",
    "dory-langgraph": "Ordinary LangGraph graphs wrapped by dory_langgraph: ChatOpenAI wrapped by "
                      "dory_langgraph.model(), SQL nodes marked @db_step; one invoke, one workflow.",
}


# --- reading -----------------------------------------------------------------------


def load(directory: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    manifest = json.loads((directory / "manifest.json").read_text())
    runs = [json.loads((directory / f"{m}.json").read_text())
            for m in manifest["methods"] if m in LABELS and (directory / f"{m}.json").exists()]
    return manifest, runs


def of(run: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    return [r for r in run["records"] if r["task_type"] == kind]


def aborted(r: dict[str, Any]) -> float:
    return sum(t["seconds"] for t in r["transactions"] if t["outcome"] != "commit")


def in_tx(r: dict[str, Any]) -> float:
    return sum(t["seconds"] for t in r["transactions"])


def aborts(r: dict[str, Any]) -> int:
    return sum(1 for t in r["transactions"] if t["outcome"] != "commit")


def calls(r: dict[str, Any]) -> int:
    return r["new_agent_calls"] + r["new_user_calls"] + r["new_background_calls"]


def nominal(r: dict[str, Any], p: dict[str, Any]) -> float:
    return (r["new_agent_calls"] + r["new_user_calls"]) * p["scripted_delay"] + r["new_background_calls"] * p["reasoning_delay"]


def other(r: dict[str, Any]) -> float:
    """Time of a workflow outside its measured phases."""
    return r["elapsed_seconds"] - (r["preparation_seconds"] or 0) - in_tx(r) - (r["repair_seconds"] or 0) - (r["backoff_seconds"] or 0)


# --- formatting ----------------------------------------------------------------------


def num(x: Optional[float], digits: int = 3) -> str:
    return "N/A" if x is None else f"{x:.{digits}f}"


def rate(part: int, whole: int) -> str:
    return "N/A" if whole == 0 else f"{part}/{whole} ({100 * part / whole:.2f}%)"


def avg(xs: list[float]) -> Optional[float]:
    return mean(xs) if xs else None


def spread(xs: list[float]) -> str:
    return "N/A" if not xs else f"{mean(xs):.3f} / {min(xs):.3f} / {max(xs):.3f}"


def table(header: list[str], rows: list[list[Any]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return lines + [""]


# --- figures -------------------------------------------------------------------------


def figures(runs: list[dict[str, Any]], p: dict[str, Any], out: Path) -> list[dict[str, Any]]:
    """The reference report's four figures, drawn the same way, and the raw
    data: the values they plot (task_type_metrics.csv, the reference's
    columns), one row per task (task_metrics.csv) and one per validation
    transaction (transactions.csv)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    from matplotlib.ticker import FuncFormatter, MaxNLocator

    out.mkdir(exist_ok=True)
    values = []
    for run in runs:
        window = run["window_seconds"]
        for kind in TYPES:
            rs = of(run, kind)
            elapsed = [r["elapsed_seconds"] for r in rs]
            done = sum(r["outcome"] == "committed" for r in rs)
            values.append({
                "method": run["method"], "task_type": kind, "submitted": len(rs), "committed": done,
                "giveups": len(rs) - done, "e2e_seconds_mean": mean(elapsed), "e2e_seconds_min": min(elapsed),
                "e2e_seconds_max": max(elapsed), "whole_experiment_window_seconds": window,
                "whole_experiment_goodput_tasks_per_second": done / window,
                "aborted_transaction_seconds_mean": mean(aborted(r) for r in rs),
                "new_model_calls_mean": mean(calls(r) for r in rs),
            })
    ordered = [(run, r) for run in runs for r in sorted(run["records"], key=_order)]
    _csv(out / "task_type_metrics.csv", values)
    _csv(out / "task_metrics.csv", [{
        "method": run["method"], "workflow_id": r["workflow_id"], "task_type": r["task_type"],
        "outcome": r["outcome"], "error": r["error"] or "", "arrival_seconds": r["arrival_seconds"],
        "e2e_seconds": r["elapsed_seconds"], "finished_at_seconds": r["finished_at_seconds"],
        "attempts": r["attempts"], "db_conflicts": r["db_conflicts"],
        "deviation_rollbacks": r["deviation_rollbacks"], "other_aborts": r["other_aborts"],
        "repairs": r["repairs"], "memo_reuses": r["reuses"], "validation_transaction_seconds": in_tx(r),
        "aborted_transaction_seconds": aborted(r), "preparation_seconds": r["preparation_seconds"] or 0,
        "repair_seconds": r["repair_seconds"] or 0, "backoff_seconds": r["backoff_seconds"] or 0,
        "other_overhead_seconds": other(r), "new_agent_calls": r["new_agent_calls"],
        "new_user_calls": r["new_user_calls"], "new_background_calls": r["new_background_calls"],
        "new_model_calls": calls(r), "call_seconds": r["call_seconds"], "nominal_call_seconds": nominal(r, p),
    } for run, r in ordered])
    _csv(out / "transactions.csv", [
        {"method": run["method"], "workflow_id": r["workflow_id"], "validation": i, "seconds": t["seconds"],
         "outcome": t["outcome"]}
        for run, r in ordered for i, t in enumerate(r["transactions"], 1)])

    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 11, "axes.labelsize": 12, "axes.labelcolor": "#253347",
        "xtick.color": "#253347", "ytick.color": "#253347", "axes.edgecolor": "#b8c1cc",
        "axes.spines.top": False, "axes.spines.right": False, "axes.axisbelow": True, "pdf.fonttype": 42,
        "savefig.facecolor": "white",
    })
    methods = [run["method"] for run in runs]
    data = {(v["method"], v["task_type"]): v for v in values}
    width = 0.8 / len(methods)
    counts = "; ".join(kind.lower() + " " + ", ".join(
        f"{data[m, kind]['committed']}/{data[m, kind]['submitted']}" for m in methods) for kind in TYPES)
    windows = "; ".join(f"{LABELS[run['method']]} {run['window_seconds']:.3f}s" for run in runs)
    specs = [
        ("01_e2e_latency", "e2e_seconds_mean", "End-to-end time per task",
         "Mean time to commit or give up, including all failed validations and repairs. Lower is better.",
         "Mean end-to-end time (s)",
         "Bars show means over all submitted tasks, including giveups. Completion counts are shown below.",
         lambda v: f"{v:.2f}"),
        ("02_goodput", "whole_experiment_goodput_tasks_per_second", "Successful-task goodput",
         "Committed tasks of each type / whole-experiment duration. Higher is better.",
         "Committed tasks per second",
         f"Shared release to last task finish: {windows}. Finite-batch rates, including giveup time.",
         lambda v: f"{v:.5f}"),
        ("03_aborted_transaction_time", "aborted_transaction_seconds_mean", "Time spent in aborted transactions",
         "Mean cumulative duration of validation transactions that rolled back, per submitted task. "
         "Lower is better.",
         "Mean accumulated duration (s)",
         "Starts at zero; zero means no aborted validation. Speculation, repair and backoff are not included.",
         lambda v: "0" if v == 0 else f"{v:.3f}"),
        ("04_model_calls", "new_model_calls_mean", "New model calls per task",
         "Mean newly executed calls, including calls from failed validations and repairs. Lower is better.",
         "Mean new calls per submitted task",
         "Foreground = agent + simulated-user calls; background = reasoning calls. Outputs taken from "
         "Dory's trace are excluded.",
         lambda v: f"{v:g}"),
    ]
    for name, key, title, subtitle, ylabel, footer, fmt in specs:
        fig, ax = plt.subplots(figsize=(12, 6.8))
        fig.subplots_adjust(left=0.09, right=0.975, bottom=0.235, top=0.765)
        for j, m in enumerate(methods):
            xs = [i + (j - (len(methods) - 1) / 2) * width for i in range(len(TYPES))]
            ys = [data[m, kind][key] for kind in TYPES]
            ax.bar(xs, ys, width * 0.88, color=COLORS[m], zorder=2)
            for x, y in zip(xs, ys):
                ax.annotate(fmt(y), (x, y), xytext=(0, 7), textcoords="offset points", ha="center",
                            fontsize=10, weight="bold", color="#16263b", zorder=6,
                            bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.92, "pad": 1})
        ax.set_ylim(0, max(v[key] for v in values) * 1.19)
        ax.set_xlim(-0.6, len(TYPES) - 0.4)
        ax.set_xticks(range(len(TYPES)))
        ax.set_xticklabels([f"{kind}\n(n={data[methods[0], kind]['submitted']} per method)" for kind in TYPES])
        ax.tick_params(axis="x", length=0, pad=10)
        ax.set_ylabel(ylabel, labelpad=10)
        if key == "whole_experiment_goodput_tasks_per_second":
            ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.2f}"))
        else:
            ax.yaxis.set_major_locator(MaxNLocator(nbins=6, integer=key != "aborted_transaction_seconds_mean"))
        ax.grid(axis="y", color="#dce2e8", linewidth=0.8)
        fig.text(0.09, 0.955, title, fontsize=20, weight="bold", color="#16263b", va="top")
        fig.text(0.09, 0.897, subtitle, fontsize=11, color="#566579", va="top")
        fig.legend(handles=[Patch(facecolor=COLORS[m], label=LABELS[m]) for m in methods], loc="upper left",
                   bbox_to_anchor=(0.083, 0.858), ncol=4, frameon=False, handlelength=1.4, columnspacing=1.8)
        fig.text(0.09, 0.117, footer, fontsize=10, color="#43536a", va="top")
        fig.text(0.09, 0.078, f"Committed / submitted ({', '.join(LABELS[m] for m in methods)}): {counts}",
                 fontsize=9.5, color="#43536a", va="top")
        fig.text(0.09, 0.041, f"PostgreSQL SERIALIZABLE | simulated foreground calls {p['scripted_delay']:g}s / "
                 f"background calls {p['reasoning_delay']:g}s | seed {p['seed']}, one run per method; "
                 "no confidence intervals", fontsize=9, color="#68768a", va="top")
        for extension in ("png", "pdf"):
            fig.savefig(out / f"{name}.{extension}", dpi=180)
        plt.close(fig)
    return values


def _csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


# --- the report ------------------------------------------------------------------------


def write(directory: Path) -> Path:
    manifest, runs = load(directory)
    p = manifest["params"]
    figures(runs, p, directory / "figures")
    L: list[str] = []
    add = L.append
    order = ", ".join(LABELS[r["method"]] for r in runs)
    add("# Task 7 fixed-concurrency comparison: three Dory implementations")
    add("")
    add("This report is generated from the saved run files of this directory "
        f"({', '.join(r['method'] + '.json' for r in runs)}) and the [manifest](manifest.json); "
        "`python -m dory_tau2.task7 report <this directory>` rebuilds it, figures included, without running "
        "anything. It follows the metrics, tables and figures of the earlier AoD report (branch hack-result, "
        "tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z/comparison.md). Metric definitions and "
        "aggregation rules are at the end.")
    add("")
    db = runs[0]["database"] if runs else "N/A"
    add(f"Run settings: {db}; SERIALIZABLE; scripted responses; `scripted_delay={p['scripted_delay']:g} s`; "
        f"`reasoning_delay={p['reasoning_delay']:g} s`; seed {p['seed']}; {p['workers']} background workers plus "
        f"one foreground worker; arrival jitter 0–{p['arrival_jitter'] * 1000:g} ms; {_dory_limits(p)}; "
        f"workflow deadline {p['deadline']:g} s. The methods ran one after another in this order: {order}, "
        "each against a fresh copy of the airline tables.")
    add("")
    add("Each worker receives one logical task and stops after committing or giving up; validations and "
        "repairs belong to that task. These are single finite-batch observations with scripted model calls, "
        "not live-model or sustained-throughput measurements. The background reasoning inputs do not change "
        "under the counter updates, so their outputs can be reused. No confidence intervals are estimated.")
    add("")
    L += table(["Method", "How it runs the workload"], [[LABELS[r["method"]], HOW[r["method"]]] for r in runs])
    w = p["workers"]
    L += table(["Task type", "Submitted per method", "Workflow IDs", "Work"], [
        ["Foreground", 1, f"`{FOREGROUND}`", "Airline conversation: retrieve details, confirm, upgrade XEHM4B, "
         "cancel XEHM4B and 59XX6W, and refund (8 agent and 3 user model calls when nothing is repeated)."],
        ["Price update", (w + 1) // 2, "`background-" + ", ".join(str(i) for i in range(0, w, 2)) + "`",
         "Two reasoning stages, then increment HAT005 / 2024-05-20 business price by $1."],
        ["Baggage update", w // 2, "`background-" + ", ".join(str(i) for i in range(1, w, 2)) + "`",
         "Two reasoning stages, then increment 59XX6W.total_baggages by one."],
    ])

    add("The four figures summarize the run before the detailed tables, one color per method throughout. "
        "The raw data is kept as CSV: [plotted values](figures/task_type_metrics.csv) (the reference's "
        "columns), [one row per task](figures/task_metrics.csv) and [one row per validation "
        "transaction](figures/transactions.csv).")
    add("")
    for title, name, text in [
        ("Figure 1: End-to-end time per task type.", "01_e2e_latency",
         "Mean time to commit or give up over all submitted tasks, including failed validations and repairs; "
         "committed/submitted counts under each value."),
        ("Figure 2: Successful-task goodput per task type.", "02_goodput",
         "Committed tasks of the type divided by the method's whole-experiment window ("
         + "; ".join(f"{LABELS[r['method']]} {r['window_seconds']:.3f} s" for r in runs)
         + "). Finite-batch rates."),
        ("Figure 3: Accumulated aborted-transaction time per task type.", "03_aborted_transaction_time",
         "Sum of each task's validation transactions that did not commit, averaged over all submitted tasks. "
         "This is time spent inside transactions that rolled back, not the time to roll back."),
        ("Figure 4: New model calls per task type.", "04_model_calls",
         "Mean calls actually made per submitted task, including failed validations and repairs, excluding "
         "reused outputs. Foreground counts combine agent and simulated-user calls."),
    ]:
        add(f"**{title}** {text} [PDF](figures/{name}.pdf).")
        add("")
        add(f"![{title}](figures/{name}.png)")
        add("")
    add("All durations below are seconds. Rates use unrounded counts and times. `N/A` denotes an undefined "
        "value (a zero denominator), never an assumed zero. Unless a column explicitly selects committed or "
        "failed tasks, averages include every submitted task of that type. The foreground has one sample, so "
        "its mean, minimum and maximum coincide.")
    add("")

    add("**Task outcomes and E2E latency are reported separately for each type.** All-task E2E is time until "
        "commit or giveup. Successful-task E2E still includes every earlier failed validation and repair.")
    add("")
    rows, lat = [], []
    for run in runs:
        for kind in TYPES:
            rs = of(run, kind)
            done = [r["elapsed_seconds"] for r in rs if r["outcome"] == "committed"]
            failed = [r["elapsed_seconds"] for r in rs if r["outcome"] != "committed"]
            rows.append([LABELS[run["method"]], kind, len(rs), len(done), len(failed), rate(len(failed), len(rs))])
            lat.append([LABELS[run["method"]], kind, spread([r["elapsed_seconds"] for r in rs]), spread(done),
                        num(avg(failed))])
    L += table(["Method", "Task type", "Submitted", "Committed", "Failed", "Task failure rate"], rows)
    L += table(["Method", "Task type", "All-task E2E mean / min / max (s)",
                "Successful-task E2E mean / min / max (s)", "Mean time to giveup (s)"], lat)

    add("**Goodput uses two explicit observation windows.** Whole-experiment goodput is the primary measure: "
        "all three types share the same denominator within a method, so their goodputs add up. Type-batch "
        "goodput describes each type until its own last worker finishes. Both windows include workers that "
        "give up.")
    add("")
    rows = []
    for run in runs:
        for kind in TYPES:
            rs = of(run, kind)
            done = sum(r["outcome"] == "committed" for r in rs)
            whole = run["window_seconds"]
            typed = max(r["finished_at_seconds"] for r in rs)
            rows.append([LABELS[run["method"]], kind, f"{whole:.6f}", f"{done / whole:.6f}", f"{typed:.6f}",
                         f"{done / typed:.6f}"])
    L += table(["Method", "Task type", "Whole-experiment window (s)", "Whole-experiment goodput (tasks/s)",
                "Type-batch window (s)", "Type-batch goodput (tasks/s)"], rows)

    add("**Abort rates count validation transactions, while failure rates count logical tasks.** An attempt is "
        "one validation transaction V; speculation and repair run outside V and are not attempts. A V ends without "
        "committing on a database conflict, after which Dory validates the same trace again, or on a deviation "
        "(a model's request changed; in runs before 2026-12-24 a replayed step's result), after which Dory "
        "repairs and validates again. The deviation "
        "rollback is Dory's counterpart of the reference's cache-miss rollback.")
    add("")
    rows = []
    for run in runs:
        for kind in TYPES:
            rs = of(run, kind)
            a = sum(r["attempts"] for r in rs)
            rows.append([LABELS[run["method"]], kind, f"{a} / {a / len(rs):.3f}",
                         rate(sum(r["db_conflicts"] for r in rs), a),
                         rate(sum(r["deviation_rollbacks"] for r in rs), a),
                         rate(sum(aborts(r) for r in rs), a)])
    L += table(["Method", "Task type", "Attempts total / mean per task", "Database-conflict abort rate",
                "Deviation rollback rate", "Overall attempt-abort rate"], rows)

    add("**Model-call accounting includes calls from failed validations and repairs.** New calls are the calls "
        "actually made, counted where they are made; outputs Dory takes from its trace are not calls. Actual "
        "call time is the measured duration of those calls; nominal time is the call counts times the "
        "configured delays.")
    add("")
    rows = []
    for run in runs:
        for kind in TYPES:
            rs = of(run, kind)
            rows.append([LABELS[run["method"]], kind] + [
                f"{mean(r[k] for r in rs):.3f}" for k in ("new_agent_calls", "new_user_calls", "new_background_calls")
            ] + [f"{mean(calls(r) for r in rs):.3f}", f"{mean(r['call_seconds'] for r in rs):.3f}",
                 f"{mean(nominal(r, p) for r in rs):.3f}"])
    L += table(["Method", "Task type", "Mean new agent calls/task", "Mean new user calls/task",
                "Mean new background calls/task", "Mean all new calls/task", "Mean actual call time/task (s)",
                "Mean nominal simulated-call time/task (s)"], rows)

    add("**The aborted-transaction duration comparison reports the cost of rolled-back transactions.** It "
        "includes every validation transaction that did not commit, whether the task eventually commits or "
        "gives up, and averages over all submitted tasks. It excludes the committed transaction, speculation and "
        "repair outside transactions, and backoff.")
    add("")
    L += table(["Task type"] + [f"{LABELS[r['method']]} mean accumulated aborted transactions (s/task)" for r in runs],
               [[kind] + [f"{mean(aborted(r) for r in of(run, kind)):.6f}" for run in runs] for kind in TYPES])

    add("**Timing and reuse summaries use all submitted tasks of each type.** Every component is measured "
        "from the times of Dory's events: preparation is the first run of the workflow function outside V, "
        "validation the sum of all V (committed or not), repair the runs of the function in repair, backoff "
        "Dory's waits before validating again after a conflict; other overhead is the rest of the task's E2E.")
    add("")
    rows, reuse = [], []
    for run in runs:
        for kind in TYPES:
            rs = of(run, kind)
            rows.append([LABELS[run["method"]], kind, f"{mean(r['preparation_seconds'] or 0 for r in rs):.6f}",
                         f"{mean(in_tx(r) for r in rs):.6f}", f"{mean(r['repair_seconds'] or 0 for r in rs):.6f}",
                         f"{mean(r['backoff_seconds'] or 0 for r in rs):.6f}", f"{mean(other(r) for r in rs):.6f}"])
            a = sum(r["attempts"] for r in rs)
            reuse.append([LABELS[run["method"]], kind,
                          f"{sum(r['repairs'] for r in rs)} / {mean(r['repairs'] for r in rs):.3f}",
                          f"{sum(r['reuses'] for r in rs)} / {mean(r['reuses'] for r in rs):.3f}",
                          rate(sum(r["deviation_rollbacks"] for r in rs), a)])
    L += table(["Method", "Task type", "Mean preparation (s)", "Mean accumulated validation transactions (s)",
                "Mean accumulated repair (s)", "Mean retry backoff (s)", "Mean other overhead (s)"], rows)
    L += table(["Method", "Task type", "Repairs total / mean per task", "Memo reuses total / mean per task",
                "Deviation rollback rate"], reuse)

    for run in runs:
        label = LABELS[run["method"]]
        add(f"**The following {label} tables retain individual-task outcomes, costs and timing components.** "
            "A committed task's E2E includes its failed validations; for a failed task, E2E is its time to giveup.")
        add("")
        ordered = sorted(run["records"], key=_order)
        L += table(["Task", "Type", "Outcome", "E2E (s)", "Attempts", "DB-conflict aborts", "Deviation rollbacks",
                    "Overall attempt-abort rate", "New calls: agent / user / background", "All new calls",
                    "Actual call time (s)", "Nominal simulated-call time (s)"],
                   [[r["workflow_id"], r["task_type"], r["outcome"].capitalize(), f"{r['elapsed_seconds']:.3f}",
                     r["attempts"], r["db_conflicts"], r["deviation_rollbacks"], rate(aborts(r), r["attempts"]),
                     f"{r['new_agent_calls']} / {r['new_user_calls']} / {r['new_background_calls']}", calls(r),
                     f"{r['call_seconds']:.3f}", f"{nominal(r, p):.3f}"] for r in ordered])
        L += table(["Task", "Preparation (s)", "Accumulated validation transactions (s)", "Accumulated repair (s)",
                    "Retry backoff (s)", "Other overhead (s)", "Repairs", "Memo reuses", "Deviation rollback rate"],
                   [[r["workflow_id"], f"{r['preparation_seconds'] or 0:.6f}", f"{in_tx(r):.6f}",
                     f"{r['repair_seconds'] or 0:.6f}", f"{r['backoff_seconds'] or 0:.6f}", f"{other(r):.6f}",
                     r["repairs"], r["reuses"], rate(r["deviation_rollbacks"], r["attempts"])] for r in ordered])
        errors = [r for r in run["records"] if r["error"]]
        if errors:
            add(f"{label} giveups: " + "; ".join(f"{r['workflow_id']}: {r['error'][:160]}" for r in errors) + ".")
            add("")

    add("**Correctness is checked independently of performance and task failure rates.** Giveups do not "
        "invalidate correctly applied committed increments; they remain visible in the task outcomes above.")
    add("")
    yes = {True: "Pass", False: "Fail"}
    L += table(["Method", "Receipts match commits", "No lost counter updates", "Independent tool replay matches",
                "Tool calls replayed", "Combined concurrency checks", "Foreground DB goals"],
               [[LABELS[run["method"]], yes[e["receipts_match"]], yes[e["no_lost_updates"]],
                 yes[e["tool_replay_matches"]], e["tool_replay_count"], yes[e["concurrency_checks_pass"]],
                 yes[e["foreground_database_goals"]]] for run in runs for e in [run["evaluation"]]])
    L += table(["Method", "Business price expected / actual", "Baggage count expected / actual"],
               [[LABELS[run["method"]], f"{e['expected_price']} / {e['actual_price']}",
                 f"{e['expected_baggages']} / {e['actual_baggages']}"] for run in runs for e in [run["evaluation"]]])
    add("These database checks do not score τ²'s policy or communication reward; `tau2_reward` remains "
        "unscored (`null`), as in the reference: its gold answers assume a database this workload changes.")
    add("")
    L += definitions(p)
    path = directory / "comparison.md"
    path.write_text("\n".join(L).rstrip() + "\n")
    return path


def _dory_limits(p: dict[str, Any]) -> str:
    """How Dory decided to stop validating in this run: K, since 2026-12-24.
    Runs before that went on while others committed, and the earliest ones
    capped validates at max_attempts and counted deviations: with Dory's old
    default of 3 (no max_step_deviations in the params) or as many as attempts."""
    if "K" in p:
        return f"Dory: at most {p['K']} attempts to commit a workflow (`K={p['K']}`), within the deadline"
    if "dory_max_validations" not in p:
        deviations = 3 if "max_step_deviations" not in p else p["max_step_deviations"] or p["max_attempts"]
        note = ", Dory's default then" if "max_step_deviations" not in p else ""
        return (f"Dory: {p['max_attempts']} validates maximum per task, and a step that returns another "
                f"result for the same input {deviations} times fails the workflow "
                f"(`max_step_deviations={deviations}`{note})")
    validations = p["dory_max_validations"]
    deviations = p.get("max_step_deviations")
    return ("Dory validates again as long as others commit on the database, fails a step whose result "
            "changed though nothing was committed, and stops after 30 s without any commit"
            + (f", at most {validations} validates per task" if validations else "")
            + (f", at most {deviations} deviations of a step" if deviations else ""))


def _order(r: dict[str, Any]) -> tuple[int, int]:
    if r["workflow_id"] == FOREGROUND:
        return (0, 0)
    i = int(r["workflow_id"].rsplit("-", 1)[1])
    return (1 + i % 2, i)


def definitions(p: dict[str, Any]) -> list[str]:
    L = ["**Metric definitions and aggregation rules follow.** They apply to the summaries and individual-task "
         "tables above. For a method and task type k, let N_k be submitted logical tasks, C_k committed tasks, "
         "F_k failed tasks and A_k the sum of validation transactions; t0 is the shared release time, f_i each "
         "task's finish time and L_i its E2E.", ""]
    rows = [
        ["Task type / task ID / method", "Foreground is task7; even background IDs update the price, odd IDs "
         "the baggage count. Each method runs all workflows of its run."],
        ["Submitted tasks", "N_k: logical workflows of the type. Validations and repairs do not create new tasks."],
        ["Committed tasks / Committed outcome", "C_k: tasks whose workflow committed atomically with its "
         "receipt, its dory_meta.completion row in state SUCCESS (dory_meta.workflow_status in runs before 2026-12-24)."],
        ["Failed tasks / Giveup outcome", "F_k: tasks that ended without committing, with the Dory error "
         "listed under the method's tables."],
        ["Task failure rate", "F_k / N_k."],
        ["Individual-task E2E", "L_i: from the call of the method's workflow (after the arrival jitter) until "
         "it returns or raises. Includes speculation, all validations, repairs, model waits and backoff; excludes "
         "table setup and evaluation."],
        ["All-task / successful-task E2E, mean time to giveup", "Mean, minimum and maximum of L_i over all "
         "N_k tasks; the same over the C_k committed tasks; the mean over the F_k failed tasks. N/A when the "
         "set is empty."],
        ["Whole-experiment window / goodput", "T = max(f_i − t0) over all workflows of the method's run; "
         "goodput C_k / T. The three types' goodputs add up to the run's."],
        ["Type-batch window / goodput", "T_k = max(f_i − t0) over the type's tasks, giveups included; goodput "
         "C_k / T_k. Not additive across types."],
        ["Transaction attempts", "Validation transactions V, within the limits of the run settings; speculation "
         "and repair are not attempts. A_k is their sum."],
        ["Database-conflict aborts / rate", "V ended by a serialization failure or deadlock, logged as "
         "\"validate again\". Rate = conflicts / A_k."],
        ["Deviation rollback rate", "V rolled back because a model's request is not the recorded one, logged "
         "as \"deviation at call N: roll back V\"; Dory then repairs. / A_k. In runs before 2026-12-24 a replayed "
         "step's changed result counted; the reference's AoD counted cache-miss rollbacks."],
        ["Overall attempt-abort rate", "Attempts that did not commit, for any cause, / A_k."],
        ["STALLED (runs before 2026-12-24)", "A workflow whose validates kept failing while nothing at all was committed on the "
         "database for 30 s; it does not occur while others keep committing."],
        ["New agent / user / background calls", "Model calls actually made, counted where they are made: the "
         "scripted model server for the foreground, the reasoning function for the background. They include "
         "calls of failed validations and repairs and exclude outputs taken from Dory's trace."],
        ["Actual / nominal call time", "The measured duration of those calls (each waits its configured "
         f"delay); nominal = (agent + user calls) × {p['scripted_delay']:g} s + background calls × "
         f"{p['reasoning_delay']:g} s."],
        ["Preparation", "Dory's speculation: from the first \"SPECULATE run the function\" event to the end of "
         "that run, the function outside V, its SQL in transactions that are rolled back, its model calls."],
        ["Accumulated validation transactions", "Sum of every V: from \"begin V\" to the committed outcome, "
         "the rollback after deviations, or the conflict."],
        ["Accumulated repair", "Sum of the runs of the function in repair, outside V."],
        ["Retry backoff", "Dory's waits before validating again after a conflict."],
        ["Other overhead", "E2E minus preparation, validation transactions, repair and backoff: taking the "
         "workflow, the host's own bookkeeping, and time between phases."],
        ["Repairs", "Runs of the function in repair after deviations."],
        ["Memo reuses", "Model calls that returned a recorded output instead of calling the model: taken in "
         "V, or claimed or reused in repair. More validations mean more reuses; they are events, not "
         "distinct calls."],
        ["Accumulated aborted-transaction time", "Sum of the durations of a task's validation transactions "
         "that did not commit, averaged over N_k. Excludes the committed transaction, speculation, repair and "
         "backoff."],
        ["Receipts match commits", "The SUCCESS rows of the run's tenant equal the set of workflows reported "
         "committed."],
        ["No lost counter updates", "Final price and baggage counters equal the initial ones plus the "
         "committed increments and any change of the foreground's own tool calls."],
        ["Independent tool replay matches / tool calls replayed", "Each tool call of the foreground's "
         "committed V, replayed on τ²'s in-memory AirlineTools from the rows it read there, gives the "
         "committed reply and the same rows after; count = tool calls checked."],
        ["Combined concurrency checks", "Receipts, no lost updates and tool replay all pass."],
        ["Foreground DB goals", "The foreground committed; XEHM4B and 59XX6W are cancelled with zero net "
         "payment; XEHM4B is in business."],
    ]
    L += table(["Metric or field", "Definition and denominator"], rows)
    L.append("Timing reconciliation per task: E2E = preparation + validation transactions + repair + backoff + "
             "other overhead. Model-call time is inside preparation and repair and must not be added again. "
             "Rates are calculated from summed counts, not averages of per-task percentages.")
    L.append("")
    return L
