"""
Task 7 at more concurrent workflows: latency, throughput and model calls
per committed task of task7_isos, task7_dbos_cc and task7_dory, as the
number of candidates that start at once grows (--workflows 5,10,20,40).

His two scripts fix the candidates (5), the workers (6) and the
interference (4 workers, 10 s) in their main. This runner leaves both
files unchanged and drives their run_candidate workflows with the main
loop of task7_dory_common.run_experiment instead, every candidate in a
worker of its own; the interference stays at 4 workers and 10 s unless
given. Each point resets the configured database from a template copy
(<database>_template, materialized from db.json the first time) instead
of materializing db.json. The experiment has no model, so each reasoning
pause counts as one model call: his scripts' sleep is wrapped at run
time, and Dory's reasoning step counts its own (a reused one is not
called).

From tau-bench/, set up as for task7_compare:

    PYTHONPATH=src:external/tau2-bench/src \\
        python -m premise_bench.task7_sweep run --workflows 5,10,20,40 \\
        --runs 3 --output task7-sweep

--resume keeps the complete points already in --output and runs the rest.

summary.md and sweep.csv give, per version and number of workflows:

    latency      mean seconds from start to return of the committed workflows
    throughput   committed workflows per minute: committed / (last return -
                 first start), averaged over the runs
    model calls  the pauses all workflows ran, failed ones included,
                 per committed workflow
"""

from __future__ import annotations

import argparse
import csv
import importlib
import json
import os
import statistics
from pathlib import Path
from typing import Any

from premise_bench import task7_compare as compare


METHODS = ("isos", "dbos_cc", "dory")


# ============================================================
# One point: one version at one number of workflows
# ============================================================

def point(args: argparse.Namespace) -> None:
    # Before task7_dory_common reads it: a business connection per
    # workflow, for Dory.
    os.environ["TASK7_DORY_POOL_SIZE"] = str(args.workflows + 5)

    from premise_bench import task7_dory_common as common

    common.reset_from_template(
        f"{common.POSTGRES_ODBC_CONFIG['database']}_template"
    )

    from dbos import DBOS, SetWorkflowID

    if args.method == "dory":
        from premise_bench import task7_dory

        run = task7_dory.run
    else:
        module = importlib.import_module(compare.METHODS[args.method])
        module.sleep = common.counted(module.sleep)

        def run(workflow_id: str, candidate: dict[str, Any]) -> Any:
            with SetWorkflowID(workflow_id):
                return module.run_candidate(**candidate)

    common.run_experiment(
        run,
        launch=DBOS.launch,
        destroy=DBOS.destroy,
        candidate_count=args.workflows,
        workers=args.workflows,
        interference_concurrency=args.interference_concurrency,
        interference_delay=args.interference_delay,
        prepare=None,
    )


# ============================================================
# The sweep
# ============================================================

def sweep(args: argparse.Namespace) -> None:
    methods = [m for m in args.methods.split(",") if m]
    counts = [int(n) for n in args.workflows.split(",") if n]
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "config.json").write_text(json.dumps({
        "methods": methods,
        "workflows": counts,
        "runs": args.runs,
        "interference_concurrency": args.interference_concurrency,
        "interference_delay": args.interference_delay,
        "reasoning_seconds": float(os.environ.get("TASK7_REASONING_SECONDS", "20")),
    }, indent=2))

    records = earlier_points(args.output / "runs.jsonl") if args.resume else []
    done = {(r["method"], r["concurrent"], r["run"]) for r in records}
    with open(args.output / "runs.jsonl", "w") as runs_file:
        for record in records:
            runs_file.write(json.dumps(record, default=str) + "\n")
        runs_file.flush()
        for index in range(args.runs):
            for count in counts:
                for method in methods:
                    if (method, count, index + 1) in done:
                        continue
                    print(f"run {index + 1}/{args.runs}: {method}, {count} workflows", flush=True)
                    run = compare.run_method(
                        method,
                        args.output / f"{method}-{count}-{index + 1}.log",
                        args.dory_root,
                        module="premise_bench.task7_sweep",
                        module_args=[
                            "point",
                            "--method", method,
                            "--workflows", str(count),
                            "--interference-concurrency", str(args.interference_concurrency),
                            "--interference-delay", str(args.interference_delay),
                        ],
                    )
                    record = {
                        "method": method,
                        "concurrent": count,
                        "run": index + 1,
                        "exit_code": run["exit_code"],
                        "process_seconds": run["process_seconds"],
                        "interference": run["interference"],
                        "workflows": compare.workflows_of(run),
                    }
                    records.append(record)
                    runs_file.write(json.dumps(record, default=str) + "\n")
                    runs_file.flush()
                    row = metrics([record], method, count)
                    print(
                        f"  committed {row['committed']}/{row['submitted']}, "
                        f"partial {row['partial']}, latency {row['latency_s']} s, "
                        f"throughput {row['throughput_per_min']}/min, "
                        f"model calls {row['model_calls_per_committed']}",
                        flush=True,
                    )

    print(write_summary(records, methods, counts, args.output))


def earlier_points(path: Path) -> list[dict[str, Any]]:
    """The points of an earlier sweep worth keeping: those whose every
    workflow has its start and end time."""

    if not path.exists():
        return []
    records = [json.loads(line) for line in open(path)]
    return [
        r for r in records
        if r["workflows"]
        and all(
            w["started_at"] is not None and w["ended_at"] is not None
            for w in r["workflows"]
        )
    ]


def metrics(
    records: list[dict[str, Any]],
    method: str,
    count: int,
) -> dict[str, Any]:
    runs = [
        r for r in records
        if r["method"] == method and r["concurrent"] == count
    ]
    workflows = [w for r in runs for w in r["workflows"]]
    committed = [w for w in workflows if w["status"] == "SUCCESS"]
    timed = [w["seconds"] for w in committed if w["seconds"] is not None]
    throughputs = []
    for r in runs:
        times = [w for w in r["workflows"] if w["ended_at"] is not None]
        done = sum(1 for w in times if w["status"] == "SUCCESS")
        if times:
            span = max(w["ended_at"] for w in times) - min(w["started_at"] for w in times)
            throughputs.append(done / span * 60)
    calls = sum(w["reasoning_calls"] or 0 for w in workflows)

    def rounded(value: float | None, digits: int) -> float | None:
        return None if value is None else round(value, digits)

    return {
        "version": method,
        "concurrent": count,
        "runs": len(runs),
        "submitted": len(workflows),
        "committed": len(committed),
        "failed": len(workflows) - len(committed),
        "partial": sum(1 for w in workflows if w["outcome"] == "partial"),
        "serialization_failures": sum(compare.serialization_failures(w) for w in workflows),
        "latency_s": rounded(statistics.mean(timed) if timed else None, 2),
        "throughput_per_min": rounded(
            statistics.mean(throughputs) if throughputs else None, 2
        ),
        "model_calls_per_committed": rounded(
            calls / len(committed) if committed else None, 2
        ),
        "model_calls": calls,
    }


def write_summary(
    records: list[dict[str, Any]],
    methods: list[str],
    counts: list[int],
    output: Path,
) -> str:
    rows = [metrics(records, m, n) for m in methods for n in counts]
    with open(output / "sweep.csv", "w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    lines = [
        "| version | workflows at once | runs | committed / submitted | partial "
        "| serialization failures | latency s | throughput / min | model calls per committed |",
        "|---|---|---|---|---|---|---|---|---|",
        *(
            f"| {r['version']} | {r['concurrent']} | {r['runs']} "
            f"| {r['committed']} / {r['submitted']} | {r['partial']} "
            f"| {r['serialization_failures']} | {r['latency_s']} "
            f"| {r['throughput_per_min']} | {r['model_calls_per_committed']} |"
            for r in rows
        ),
        "",
        "Latency: committed workflows, start to return. Throughput: committed "
        "workflows per minute of the run (first start to last return). Model "
        "calls: the reasoning pauses all workflows ran, failed ones included, "
        "per committed workflow.",
    ]
    summary = "\n".join(lines) + "\n"
    (output / "summary.md").write_text(summary)
    return summary


def summarize(args: argparse.Namespace) -> None:
    records = [
        json.loads(line)
        for directory in args.directories
        for line in open(directory / "runs.jsonl")
    ]
    methods = [m for m in METHODS if any(r["method"] == m for r in records)]
    counts = sorted({r["concurrent"] for r in records})
    args.output.mkdir(parents=True, exist_ok=True)
    print(write_summary(records, methods, counts, args.output))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    commands = parser.add_subparsers(dest="command", required=True)

    run_parser = commands.add_parser("run", help="run the sweep")
    run_parser.add_argument("--methods", default=",".join(METHODS))
    run_parser.add_argument("--workflows", default="5,10,20,40")
    run_parser.add_argument("--runs", type=int, default=1)
    run_parser.add_argument("--output", type=Path, default=Path("task7-sweep"))
    run_parser.add_argument(
        "--resume",
        action="store_true",
        help="keep the complete points already in --output and run the rest",
    )
    run_parser.add_argument(
        "--dory-root",
        type=Path,
        default=compare.TAU_BENCH.parent,
        help="the directory with dory-dbos and dory-core",
    )

    point_parser = commands.add_parser("point", help="one version, one number of workflows")
    point_parser.add_argument("--method", choices=METHODS, required=True)
    point_parser.add_argument("--workflows", type=int, required=True)

    for sub in (run_parser, point_parser):
        sub.add_argument("--interference-concurrency", type=int, default=4)
        sub.add_argument("--interference-delay", type=float, default=10)

    summarize_parser = commands.add_parser("summarize", help="summarize earlier runs")
    summarize_parser.add_argument("directories", type=Path, nargs="+")
    summarize_parser.add_argument("--output", type=Path, default=Path("task7-sweep"))

    args = parser.parse_args()
    {"run": sweep, "point": point, "summarize": summarize}[args.command](args)


if __name__ == "__main__":
    main()
