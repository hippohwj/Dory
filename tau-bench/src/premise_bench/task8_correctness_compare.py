"""
The Task8_correctness experiment: every mode (task8_correctness_method's
plain, long-ssi, dory, on the OpenAI Agents SDK) on the same manifests,
checked by task8_correctness.analyze.

A configuration fixes the threads, the regime, which hybrid transactions
the rounds get and how many tasks a run is; its run i is the manifest of
seed i. The main configuration is 16 threads on forced-overlap rounds, 800
tasks as five runs of 160 (ten rounds of 16; the fixtures hold 160
customers, and the database is reset between runs). The modes run at the same time, each in a business database of
its own (<TASK8_CORRECTNESS_DATABASES, default tau2_task8_cx>_<mode>, with
its template, built when missing), so within a mode no more than the
configuration's threads ever run tasks; --one-at-a-time runs the modes one
after another instead. A task is five model calls, answered by the scripted
model (dory.FakeLLMServer in the mode's process): the first only looks the
customer up and is not held to d, the four others take d seconds each (1 by
default: the conflicts are placed by the round's order, so d changes how
long a run takes, not what it finds). The three modes call the same tools,
and Dory runs with early validation (mode_environment), as in the final
report's experiments.

run writes, under --output: manifests/, runs/ (each mode's output,
gzipped), logs/, analysis/ (analyze's verdicts per run), runs.jsonl (one
line per run: its totals, rounds and tasks) and summary.md. analyze makes
the checks again from manifests/ and runs/ alone (every run in runs.jsonl:
its line, its file in analysis/, then the summary); summarize writes
summary.md again from runs.jsonl. From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m premise_bench.task8_correctness_compare run \\
        --config main --runs 1 --output results/task8-correctness-test
    ... python -m premise_bench.task8_correctness_compare analyze \\
        --output results/task8-correctness-test
    ... python -m premise_bench.task8_correctness_compare summarize \\
        --output results/task8-correctness-test
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from premise_bench import task8_correctness as correctness
from premise_bench.task8_correctness_method import MODES

TAU_BENCH = Path(__file__).resolve().parents[2]

# name -> threads, regime, hybrid (None: the regime's default), the runs the design gives it
# and, where a run is not task8_correctness.RUN_TASKS tasks, its tasks
CONFIGS: dict[str, dict[str, Any]] = {
    # 800 tasks: five runs of 160 (the fixtures hold 160 customers), ten rounds of 16 each
    "main": {"threads": 16, "regime": "forced-overlap", "hybrid": None, "runs": 5, "tasks": 160},
    "n2": {"threads": 2, "regime": "forced-overlap", "hybrid": None, "runs": 3},
    "n4": {"threads": 4, "regime": "forced-overlap", "hybrid": None, "runs": 10},
    "n8": {"threads": 8, "regime": "forced-overlap", "hybrid": None, "runs": 3},
    # the overlap fraction: the share of a round's 16 tasks on the round's date (1 is main)
    "o0": {"threads": 16, "regime": "overlap:0", "hybrid": None, "runs": 5, "tasks": 160},
    "o0.25": {"threads": 16, "regime": "overlap:0.25", "hybrid": None, "runs": 5, "tasks": 160},
    "o0.5": {"threads": 16, "regime": "overlap:0.5", "hybrid": None, "runs": 5, "tasks": 160},
    "o0.75": {"threads": 16, "regime": "overlap:0.75", "hybrid": None, "runs": 5, "tasks": 160},
    # no conflict at all: every task its own date, no hybrid transaction
    "disjoint": {"threads": 16, "regime": "disjoint", "hybrid": None, "runs": 1, "tasks": 160},
    # controls: one source of conflicts each, or none
    "serial": {"threads": 1, "regime": "disjoint", "hybrid": None, "runs": 1},
    "agents-only": {"threads": 16, "regime": "forced-overlap", "hybrid": "none", "runs": 1, "tasks": 160},
    "retime-only": {"threads": 16, "regime": "disjoint", "hybrid": "ops_retime", "runs": 1, "tasks": 160},
}

DATABASES = os.environ.get("TASK8_CORRECTNESS_DATABASES", "tau2_task8_cx")
MODE_LABELS = {"plain": "Plain", "long-ssi": "Long-SSI", "dory": "Dory"}
# The final report's: the tools with views and handles in every mode, and Dory's early validation.
SETTINGS = {"TASK8_OBSERVING": "c2", "TASK8_EARLY_VALIDATION": "repair"}


def database_of(mode: str) -> str:
    return f"{DATABASES}_{mode.replace('-', '_')}"


def mode_environment(mode: str, d: float) -> dict[str, str]:
    """The environment a mode's processes run in: its database, the scripted model at d, SETTINGS."""

    unset = ("TASK8_LLM", "TASK8_SAMPLED_LATENCY", "TASK8_LOOKUP_SECONDS")
    return {
        **{k: v for k, v in os.environ.items() if not k.startswith(unset)},
        **SETTINGS,
        "TASK8_DATABASE": database_of(mode),
        "TASK8_REASONING_SECONDS": f"{d:g}",
        "TASK8_REASONING_CALLS": "4",
    }


def ensure_database(mode: str, d: float, log: Path) -> None:
    """The mode's template (built when missing or of another fixture version) and its database, reset from it."""

    code = (
        "from premise_bench import task8_common as c; "
        "print(c.TASK8_TEMPLATE, 'built' if c.build_template() else 'kept'); "
        "c.reset_business_database()"
    )
    with open(log, "w") as log_file:
        subprocess.run(
            [sys.executable, "-u", "-c", code], cwd=TAU_BENCH, env=mode_environment(mode, d),
            stdout=log_file, stderr=subprocess.STDOUT, check=True,
        )


def run_mode(
    mode: str,
    manifest_path: Path,
    run_id: str,
    output: Path,
    d: float,
    deadline: float,
    timeout: float,
) -> dict[str, Any]:
    """One mode on one manifest in a process of its own: its output, or why there is none."""

    name = f"{mode}-{run_id}"
    out = output / "runs" / f"{name}.json"
    log = output / "logs" / f"{name}.log"
    began = time.monotonic()
    with open(log, "w") as log_file:
        try:
            process = subprocess.run(
                [sys.executable, "-u", "-m", "premise_bench.task8_correctness_method", "--mode", mode,
                 "--manifest", str(manifest_path), "--run-id", run_id, "--out", str(out),
                 "--deadline", f"{deadline:g}"],
                cwd=TAU_BENCH, env=mode_environment(mode, d),
                stdout=log_file, stderr=subprocess.STDOUT, timeout=timeout,
            )
            exit_code: int | None = process.returncode
        except subprocess.TimeoutExpired:
            exit_code = None
    seconds = time.monotonic() - began
    root = str(TAU_BENCH.parent) + os.sep
    text = log.read_text(errors="replace")
    if root in text:
        log.write_text(text.replace(root, ""))
    result = None
    if exit_code == 0 and out.exists():
        result = json.loads(out.read_text())
        with gzip.open(out.with_suffix(".json.gz"), "wt") as packed:
            json.dump(result, packed)
        out.unlink()
    return {"exit_code": exit_code, "process_seconds": round(seconds, 3), "result": result}


def run_line(
    config: str,
    mode: str,
    seed: int,
    run_id: str,
    manifest: dict[str, Any],
    ran: dict[str, Any],
    output: Path,
) -> dict[str, Any]:
    """A run's line of runs.jsonl: what ran, whether it is valid and why not, analyze's totals, rounds and tasks."""

    spec = manifest["correctness"]
    line: dict[str, Any] = {
        "config": config,
        "mode": mode,
        "seed": seed,
        "run_id": run_id,
        "threads": manifest["workers"],
        "regime": spec["regime"],
        "hybrid": spec["hybrid"],
        "manifest_sha256": manifest["sha256"],
        "exit_code": ran["exit_code"],
        "process_seconds": ran["process_seconds"],
    }
    result = ran["result"]
    if result is None:
        return {**line, "valid": False, "why": ["the mode's process gave no output"]}
    analysis = correctness.analyze(result, manifest)
    (output / "analysis" / f"{mode}-{run_id}.json").write_text(json.dumps(analysis, indent=1))
    why = list(analysis["problems"])
    why += [f"business check: {problem}" for problem in result["business_check"]]
    if result["manifest_sha256"] != manifest["sha256"]:
        why.append("the run's manifest is another one")
    if analysis["totals"]["rejected"]:
        why.append(f"{analysis['totals']['rejected']} tasks rejected, though the agent books what the inventory allows")
    return {
        **line,
        "reasoning_seconds": result["reasoning_seconds"],
        "deadline_seconds": result["deadline_seconds"],
        "valid": not why,
        "why": why,
        **analysis["totals"],
        "inconsistent": len(result["consistency_check"]),
        "rounds_detail": analysis["rounds"],
        "tasks_detail": [
            {k: task[k] for k in ("round", "outcome", "on_cycle", "violation",
                                  "fare_changed_after_search", "reasoning_calls", "latency")}
            for task in analysis["tasks"]
        ],
    }


def new_run_id(config: str, mode: str, seed: int) -> str:
    """The configuration, the mode, the seed and the UTC start time."""

    now = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"cx-{config}-{mode}-s{seed}-{now}"


def run(args: argparse.Namespace) -> None:
    output: Path = args.output
    for name in ("manifests", "runs", "logs", "analysis"):
        (output / name).mkdir(parents=True, exist_ok=True)
    modes = args.modes.split(",")
    unknown = [m for m in modes if m not in MODES]
    if unknown:
        raise SystemExit(f"unknown modes: {', '.join(unknown)}")
    configs = args.config.split(",")
    unknown = [c for c in configs if c not in CONFIGS]
    if unknown:
        raise SystemExit(f"unknown configurations: {', '.join(unknown)}")

    plan = []
    for config in configs:
        chosen = CONFIGS[config]
        runs = chosen["runs"] if args.runs is None else args.runs
        for seed in range(args.first_seed, args.first_seed + runs):
            manifest = correctness.make_manifest(
                chosen["threads"], chosen["regime"], seed, chosen["hybrid"],
                tasks=chosen.get("tasks", correctness.RUN_TASKS),
            )
            path = output / "manifests" / f"{config}-s{seed}.json"
            path.write_text(json.dumps(manifest, indent=1))
            plan.append((config, seed, manifest, path))
    (output / "config.json").write_text(json.dumps({
        "configs": {c: CONFIGS[c] for c in configs}, "modes": modes, "runs": args.runs,
        "first_seed": args.first_seed, "reasoning_seconds": args.reasoning_seconds,
        "deadline": args.deadline, "one_at_a_time": args.one_at_a_time,
        "tasks": correctness.RUN_TASKS, "budget": correctness.BUDGET,
        "framework": "openai-agents", "methods": {m: MODES[m] for m in modes}, "settings": SETTINGS,
    }, indent=1))

    lock = threading.Lock()

    def of_mode(mode: str) -> None:
        ensure_database(mode, args.reasoning_seconds, output / "logs" / f"database-{mode}.log")
        for config, seed, manifest, path in plan:
            run_id = new_run_id(config, mode, seed)
            ran = run_mode(mode, path, run_id, output, args.reasoning_seconds, args.deadline, args.timeout)
            try:
                line = run_line(config, mode, seed, run_id, manifest, ran, output)
            except Exception as e:  # the checks themselves failed: keep the run, say why
                line = {"config": config, "mode": mode, "seed": seed, "run_id": run_id, "valid": False,
                        "why": [f"analysis failed: {type(e).__name__}: {e}"], "exit_code": ran["exit_code"]}
            with lock:
                with open(output / "runs.jsonl", "a") as file:
                    file.write(json.dumps(line) + "\n")
                print(run_report(line), flush=True)

    if args.one_at_a_time:
        for mode in modes:
            of_mode(mode)
    else:
        with ThreadPoolExecutor(max_workers=len(modes)) as pool:
            for future in [pool.submit(of_mode, mode) for mode in modes]:
                future.result()
    write_summary(output)


def analyze(output: Path) -> None:
    """Every run of runs.jsonl checked again from its manifest and its output: runs.jsonl, analysis/ and the summary anew."""

    (output / "analysis").mkdir(exist_ok=True)
    lines = []
    for line in read_lines(output):
        manifest = json.loads((output / "manifests" / f"{line['config']}-s{line['seed']}.json").read_text())
        packed = output / "runs" / f"{line['mode']}-{line['run_id']}.json.gz"
        result = None
        if packed.exists():
            with gzip.open(packed, "rt") as file:
                result = json.load(file)
        ran = {"exit_code": line.get("exit_code"), "process_seconds": line.get("process_seconds"), "result": result}
        lines.append(run_line(line["config"], line["mode"], line["seed"], line["run_id"], manifest, ran, output))
        print(run_report(lines[-1]), flush=True)
    (output / "runs.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
    write_summary(output)


def run_report(line: dict[str, Any]) -> str:
    head = f"{line['config']} s{line['seed']} {line['mode']:11}"
    if "inv" not in line:
        return f"{head} no result: {'; '.join(line['why'])}"
    return (
        f"{head} {'valid' if line['valid'] else 'INVALID'}: Inv. {line['inv']}, "
        f"on a conflict cycle {line['cycle_tasks']}, clean rounds {line['clean_rounds']}/{line['rounds']}, "
        f"completed {line['completed']}/{line['tasks']}, calls/task {line['reasoning_calls'] / line['tasks']:.2f}, "
        f"run {line['run_seconds']:.0f} s"
        + ("" if line["valid"] else f" ({'; '.join(line['why'][:3])})")
    )


# ============================================================
# Summary
# ============================================================

def read_lines(output: Path) -> list[dict[str, Any]]:
    path = output / "runs.jsonl"
    if not path.exists():
        return []
    return [json.loads(text) for text in path.read_text().splitlines() if text.strip()]


def share(k: int, n: int) -> str:
    """k of n as a percentage with its 95% Clopper-Pearson interval."""

    if n == 0:
        return "-"
    low, high = correctness.clopper_pearson(k, n)
    return f"{100 * k / n:.0f}% ({k}/{n}; {100 * low:.1f}-{100 * high:.1f})"


def mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def shown(value: float | None, digits: int = 1) -> str:
    return "-" if value is None else f"{value:.{digits}f}"


def summary_rows(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per configuration and mode, over its valid runs: the per-run means and the shares over rounds."""

    rows = []
    keys = sorted({(l["config"], l["mode"]) for l in lines}, key=lambda k: (list(CONFIGS).index(k[0]), list(MODES).index(k[1])))
    for config, mode in keys:
        mine = [l for l in lines if (l["config"], l["mode"]) == (config, mode)]
        valid = [l for l in mine if l["valid"]]
        rounds = sum(l["rounds"] for l in valid)
        tasks = sum(l["tasks"] for l in valid)
        latencies = [t["latency"] for l in valid for t in l["tasks_detail"]]
        rows.append({
            "config": config,
            "mode": mode,
            "runs": len(mine),
            "valid": len(valid),
            "tasks_per_run": valid[0]["tasks"] if valid else None,
            "rounds": rounds,
            "tasks": tasks,
            "inv": sum(l["inv"] for l in valid),
            "cycle_tasks": sum(l["cycle_tasks"] for l in valid),
            "inv_per_run": mean([l["inv"] for l in valid]),
            "cycle_tasks_per_run": mean([l["cycle_tasks"] for l in valid]),
            "serializable_rounds": (sum(l["serializable_rounds"] for l in valid), rounds),
            "invariant_rounds": (sum(l["invariant_rounds"] for l in valid), rounds),
            "clean_rounds": (sum(l["clean_rounds"] for l in valid), rounds),
            "completed": (sum(l["completed"] for l in valid), tasks),
            "calls_per_task": sum(l["reasoning_calls"] for l in valid) / tasks if tasks else None,
            "latency_mean": mean(latencies),
            "latency_p95": correctness.quantile(latencies, 0.95),
            "run_seconds": mean([l["run_seconds"] for l in valid]),
        })
    return rows


def write_summary(output: Path) -> None:
    lines = read_lines(output)
    rows = summary_rows(lines)
    text = ["# Task8_correctness", ""]
    for config in [c for c in CONFIGS if any(r["config"] == c for r in rows)]:
        chosen = CONFIGS[config]
        mine = [r for r in rows if r["config"] == config]
        text += [
            f"## {config}: {chosen['threads']} threads, {chosen['regime']}"
            + (f", hybrid {chosen['hybrid']}" if chosen["hybrid"] else ""),
            "",
            f"A run is {mine[0]['tasks_per_run']} tasks; per-run numbers are means over the valid runs, "
            "with the total of all their tasks in brackets; shares are over the valid runs' rounds with "
            "the 95% Clopper-Pearson interval.",
            "",
            "| Mode | Runs (valid) | Serializable rounds | Tasks on a conflict cycle / run | Inv./run | "
            "Invariant-preserving rounds | Completed | LLM calls / task | "
            "Latency mean / P95 (s) | Run time (s) | Run-clean rate (rounds) |",
            "|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for r in mine:
            text.append(
                f"| {MODE_LABELS[r['mode']]} | {r['runs']} ({r['valid']}) | {share(*r['serializable_rounds'])} | "
                f"{shown(r['cycle_tasks_per_run'])} ({r['cycle_tasks']}/{r['tasks']}) | "
                f"{shown(r['inv_per_run'])} ({r['inv']}/{r['tasks']}) | {share(*r['invariant_rounds'])} | "
                f"{r['completed'][0]}/{r['completed'][1]} | "
                f"{shown(r['calls_per_task'], 2)} | {shown(r['latency_mean'])} / {shown(r['latency_p95'])} | "
                f"{shown(r['run_seconds'], 0)} | {share(*r['clean_rounds'])} |"
            )
        text.append("")
    invalid = [l for l in lines if not l["valid"]]
    if invalid:
        text += ["## Runs that are not valid", ""]
        text += [f"- {l['config']} s{l['seed']} {l['mode']}: {'; '.join(l['why'][:5])}" for l in invalid]
        text.append("")
    (output / "summary.md").write_text("\n".join(text))
    (output / "summary.json").write_text(json.dumps(rows, indent=1))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="run configurations in every mode and summarize")
    run_parser.add_argument("--config", default="main", help=f"comma-separated: {', '.join(CONFIGS)}")
    run_parser.add_argument("--runs", type=int, help="runs per configuration (default: the design's)")
    run_parser.add_argument("--first-seed", type=int, default=0)
    run_parser.add_argument("--modes", default=",".join(MODES), help=f"comma-separated: {', '.join(MODES)}")
    run_parser.add_argument("--reasoning-seconds", type=float, default=1.0, help="d, a reasoning call's time")
    run_parser.add_argument("--deadline", type=float, default=300.0, help="a task's deadline in seconds")
    run_parser.add_argument("--timeout", type=float, default=7200.0, help="a mode's process, in seconds")
    run_parser.add_argument("--one-at-a-time", action="store_true", help="the modes one after another")
    run_parser.add_argument("--output", type=Path, required=True)
    analyze_parser = commands.add_parser("analyze", help="check every run again from manifests/ and runs/")
    analyze_parser.add_argument("--output", type=Path, required=True)
    summarize_parser = commands.add_parser("summarize", help="write summary.md again from runs.jsonl")
    summarize_parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "run":
        run(args)
    elif args.command == "analyze":
        analyze(args.output)
    else:
        write_summary(args.output)


if __name__ == "__main__":
    main()
