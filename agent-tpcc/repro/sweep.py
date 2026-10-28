"""The contention experiment (contention.py) at rising concurrency: one run per
number of background workflows and seed, then the trend of conflicts,
latency and throughput per task type.

    TPCC_DATABASE_URL=... DORY_SYSTEM_DATABASE_URL=...
    PYTHONPATH=../../dory-dbos:../../dory-core python sweep.py --workers 0 4 8 16 32 64 --seeds 0 1 2

Each run is contention.py in a process of its own, with the reference's
settings and the given number of background workflows (half of them on
(W1, D1), half on W2/W3); its results go to <out>/w<workers>-s<seed>/.
sweep.csv has a row per run and task type (task_type_metrics.csv's columns,
with workers and seed); summary.md has, per number of background workflows
and task type, the mean over the seeds of the end-to-end time, the
throughput, the validations that rolled back per task (deviations and
conflicts), the time in them and the model calls.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import contention  # noqa: E402


def run_all(args, out: Path) -> list[dict]:
    rows = []
    for workers in args.workers:
        for seed in args.seeds:
            run_dir = out / f"w{workers:03d}-s{seed}"
            done = subprocess.run(
                [sys.executable, str(HERE / "contention.py"), "--workers", str(workers),
                 "--seed", str(seed), "--scripted-delay", str(args.scripted_delay),
                 "--reasoning-delay", str(args.reasoning_delay), "--out", str(run_dir)],
                capture_output=True, text=True,
            )
            run = json.loads((run_dir / "run.json").read_text())
            passed = done.returncode == 0
            for row in contention.type_metrics(run["records"]):
                per_task = {k: row[k] / row["submitted"]
                            for k in ("validations", "conflicts", "deviations", "repairs")}
                rows.append({"workers": workers, "seed": seed, "passed": passed, **row,
                             **{f"{k}_per_task": v for k, v in per_task.items()}})
            print(f"{workers:3d} background, seed {seed}: "
                  f"{'passed' if passed else 'FAILED'}; "
                  + "; ".join(f"{r['task_type']} E2E {r['e2e_seconds_mean']:.1f} s, "
                              f"{r['conflicts_per_task'] + r['deviations_per_task']:.1f} aborted V/task"
                              for r in rows if r["workers"] == workers and r["seed"] == seed),
                  flush=True)
    return rows


def write_summary(path: Path, rows: list[dict], config: dict) -> None:
    out = [
        "# TPC-C agent on Dory: contention at rising concurrency",
        "",
        f"Started {config['started']}, commit {config['commit']}; seeds {config['seeds']}; "
        f"{config['scripted_delay']:g} s per model call, {config['reasoning_delay']:g} s per "
        "reasoning stage; the rest as contention.py. Each cell is the mean over the seeds.",
        "",
        "| Background | Task type | Passed | E2E mean (s) | E2E max (s) | Type goodput (tasks/s) | "
        "Whole goodput (tasks/s) | Deviations/task | Conflicts/task | Aborted V time/task (s) | "
        "Model calls/task |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    mean = statistics.mean
    for workers in config["workers"]:
        for kind in contention.TYPES:
            rs = [r for r in rows if r["workers"] == workers and r["task_type"] == kind]
            if not rs:
                continue
            out.append(
                f"| {workers} | {kind} | {sum(r['passed'] for r in rs)}/{len(rs)} | "
                f"{mean(r['e2e_seconds_mean'] for r in rs):.1f} | "
                f"{mean(r['e2e_seconds_max'] for r in rs):.1f} | "
                f"{mean(r['type_goodput_tasks_per_second'] for r in rs):.3f} | "
                f"{mean(r['whole_experiment_goodput_tasks_per_second'] for r in rs):.3f} | "
                f"{mean(r['deviations_per_task'] for r in rs):.2f} | "
                f"{mean(r['conflicts_per_task'] for r in rs):.2f} | "
                f"{mean(r['aborted_transaction_seconds_mean'] for r in rs):.2f} | "
                f"{mean(r['new_model_calls_mean'] for r in rs):.2f} |")
    path.write_text("\n".join(out) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workers", type=int, nargs="+", default=[0, 4, 8, 16, 32, 64],
                        help="numbers of background workflows")
    parser.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    parser.add_argument("--scripted-delay", type=float, default=10.0)
    parser.add_argument("--reasoning-delay", type=float, default=10.0)
    parser.add_argument("--out", help="results directory (default: results/sweep-<UTC time>)")
    args = parser.parse_args()

    started = datetime.now(timezone.utc)
    out = Path(args.out) if args.out else HERE / "results" / f"sweep-{started:%Y%m%dT%H%M%SZ}"
    out.mkdir(parents=True, exist_ok=True)
    config = {"started": started.strftime("%Y-%m-%d %H:%M:%S UTC"),
              "commit": contention.commit_label(), **vars(args)}
    config.pop("out")
    (out / "config.json").write_text(json.dumps(config, indent=2) + "\n")
    print(f"background workflows {args.workers}, seeds {args.seeds}; results in {out}", flush=True)
    rows = run_all(args, out)
    with open(out / "sweep.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    write_summary(out / "summary.md", rows, config)
    failed = sorted({(r["workers"], r["seed"]) for r in rows if not r["passed"]})
    print(f"summary in {out / 'summary.md'}" + (f"; FAILED runs {failed}" if failed else ""), flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
