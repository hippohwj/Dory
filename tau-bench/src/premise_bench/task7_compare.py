"""
Runs the task 7 versions one after another, unchanged, and compares them:
task7_isos (one transaction per tool call), task7_dbos_cc (one SERIALIZABLE
transaction around the workflow), and Dory on DBOS (task7_dory) and on
LangGraph (task7_langgraph).

Each version runs in its own process as `python -u -m premise_bench.<name>`
and resets the database itself. The runner reads its output as it comes:
when each workflow started and ended (the START, SUCCESS and FAILED lines),
the interference's BEGIN/COMMIT/ABORT/GIVE UP and ALL WORKERS FINISHED
lines and the final JSON.

summary.md first reports what the baseline reports (README, "Experiment
Output"): the successful and failed workflows, the database serialization
failures, and the interference statistics, one line per run in the format
of interference_results*.txt; workflows.csv lists the workflow IDs and
reservation IDs. Then what goes beyond it: after each run the runner reads
both reservations of every candidate,

    complete   both upgraded to business and cancelled
    none       both still economy and not cancelled
    partial    anything else: some of the workflow's writes stayed

and it times each workflow; the Dory versions add what Dory did.

From tau-bench/, with the official dbos and LangGraph installed and
dory-dbos, dory-langgraph, dory-core and toolspec next to tau-bench (only
the Dory versions get them on their path):

    PYTHONPATH=src:external/tau2-bench/src \\
        python -m premise_bench.task7_compare --runs 3 --output task7-compare

--summarize DIR ... writes the summary of earlier runs again, from their
runs.jsonl and logs, into --output.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from premise_bench.db_connect import connect_db


TAU_BENCH = Path(__file__).resolve().parents[2]

METHODS = {
    "isos": "premise_bench.task7_isos",
    "dbos_cc": "premise_bench.task7_dbos_cc",
    "dory": "premise_bench.task7_dory",
    "langgraph": "premise_bench.task7_langgraph",
}

# What each Dory version adds to PYTHONPATH, from --dory-root.
DORY_PATHS = {
    "dory": ("dory-dbos", "dory-core"),
    "langgraph": ("dory-langgraph", "dory-core", "toolspec"),
}

DORY_COUNTS = (
    "validates",
    "commits",
    "conflicts",
    "deviations",
    "repairs",
    "attempts",
    "reasoning_runs",
    "reasoning_reused",
)

# Threads print at once, so several of these can share a line, with no
# space between them ("SUCCESS user=chen_lee_6825SUCCESS user=..."): a
# user ID ends with its digits.
USER_ID = r"([A-Za-z]+(?:_[A-Za-z]+)*_\d+)"
START = re.compile(r"START user=" + USER_ID)
END = re.compile(r"(SUCCESS|FAILED) user=" + USER_ID)
TRANSACTION = re.compile(
    r"\[concurrent transaction\] (BEGIN|COMMIT|ABORT|GIVE UP) "
)
FINISHED = re.compile(
    r"\[interference\] ALL WORKERS FINISHED concurrency=(\d+), "
    r"reasoning_delay=([^,]+), elapsed=([\d.]+)s"
)
OUTPUT = '{\n  "candidate_count"'
SERIALIZATION_FAILURE = re.compile(r"\b(40001|40P01)\b")

# The interference's counters, as task7_interference keeps them.
COUNTERS = {
    "BEGIN": "attempts",
    "ABORT": "aborts",
    "COMMIT": "commits",
    "GIVE UP": "giveups",
}


def parse_log(text: str) -> dict[str, Any]:
    """The interference statistics and the final JSON of one run's output."""

    interference: dict[str, Any] = {
        "concurrency": None,
        "reasoning_delay": None,
        "elapsed": None,
        **{counter: 0 for counter in COUNTERS.values()},
    }
    for match in TRANSACTION.finditer(text):
        interference[COUNTERS[match.group(1)]] += 1
    finished = FINISHED.search(text)
    if finished:
        interference["concurrency"] = int(finished.group(1))
        interference["reasoning_delay"] = finished.group(2)
        interference["elapsed"] = float(finished.group(3))

    # The final JSON, printed with one write; what follows it is ignored.
    at = text.rfind(OUTPUT)
    output = (
        json.JSONDecoder().raw_decode(text, at)[0]
        if at >= 0
        else None
    )
    return {"interference": interference, "output": output}


def interference_result(stats: dict[str, Any]) -> str:
    """One run's interference, as interference_results*.txt has it."""

    elapsed = stats["elapsed"]
    return (
        f"concurrency={stats['concurrency']} "
        f"reasoning_delay={stats['reasoning_delay']} "
        f"elapsed={elapsed if elapsed is None else f'{elapsed:.3f}'} "
        f"attempts={stats['attempts']} "
        f"aborts={stats['aborts']} "
        f"commits={stats['commits']} "
        f"giveups={stats['giveups']}"
    )


def run_method(
    method: str,
    log_path: Path,
    dory_root: Path,
    module: str | None = None,
    module_args: list[str] | None = None,
) -> dict[str, Any]:
    """Run a version (by default its own main) and read its output."""

    env = dict(os.environ)
    if method in DORY_PATHS:
        env["PYTHONPATH"] = os.pathsep.join(
            [
                *([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []),
                *(str(dory_root / name) for name in DORY_PATHS[method]),
            ]
        )

    started: dict[str, float] = {}
    ended: dict[str, float] = {}
    lines: list[str] = []

    began = time.monotonic()
    with open(log_path, "w") as log, subprocess.Popen(
        [sys.executable, "-u", "-m", module or METHODS[method], *(module_args or [])],
        cwd=TAU_BENCH,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    ) as process:
        assert process.stdout is not None
        for line in process.stdout:
            now = time.monotonic() - began
            log.write(line)
            lines.append(line)
            for match in START.finditer(line):
                started[match.group(1)] = now
            for match in END.finditer(line):
                ended[match.group(2)] = now

    return {
        "exit_code": process.returncode,
        "process_seconds": time.monotonic() - began,
        "started": started,
        "ended": ended,
        **parse_log("".join(lines)),
    }


def reservation_state(
    reservation_ids: list[str],
) -> dict[str, dict[str, Any]]:
    conn = connect_db()
    cursor = conn.cursor(dictionary=True)
    try:
        states = {}
        for reservation_id in reservation_ids:
            cursor.execute(
                """
                SELECT cabin, status
                FROM reservations
                WHERE reservation_id = %s
                """,
                (reservation_id,),
            )
            row = cursor.fetchone()
            states[reservation_id] = {
                "cabin": row["cabin"],
                "status": row["status"],
            }
        conn.commit()
        return states
    finally:
        cursor.close()
        conn.close()


def outcome(
    states: dict[str, dict[str, Any]],
) -> str:
    done = [
        state["cabin"] == "business"
        and state["status"] == "cancelled"
        for state in states.values()
    ]
    untouched = [
        state["cabin"] == "economy"
        and state["status"] is None
        for state in states.values()
    ]
    if all(done):
        return "complete"
    if all(untouched):
        return "none"
    return "partial"


def workflows_of(
    run: dict[str, Any],
) -> list[dict[str, Any]]:
    output = run["output"] or {}
    workflows = []
    for execution in [
        *output.get("results", []),
        *output.get("failures", []),
    ]:
        user_id = execution["user_id"]
        states = reservation_state(execution["reservation_ids"])
        start = run["started"].get(user_id)
        end = run["ended"].get(user_id)
        workflows.append(
            {
                "workflow_id": execution["workflow_id"],
                "user_id": user_id,
                "reservation_ids": execution["reservation_ids"],
                "status": execution["status"],
                "error_type": execution.get("error_type"),
                "error": execution.get("error"),
                "started_at": start,
                "ended_at": end,
                "seconds": (
                    end - start
                    if start is not None and end is not None
                    else None
                ),
                "outcome": outcome(states),
                "reservations": states,
                "dory": execution.get("dory"),
                "reasoning_calls": execution.get("reasoning_calls"),
            }
        )
    return sorted(workflows, key=lambda w: w["user_id"])


def failed_on_serialization(workflow: dict[str, Any]) -> bool:
    return workflow["status"] == "FAILED" and bool(
        SERIALIZATION_FAILURE.search(workflow["error"] or "")
    )


def serialization_failures(workflow: dict[str, Any]) -> int:
    """
    The 40001/40P01 errors of the workflow's own transactions:
    one that failed the workflow (isos and dbos_cc have no retry),
    and those Dory's validate met and survived by validating again.
    """

    dory = workflow.get("dory") or {}
    return int(failed_on_serialization(workflow)) + dory.get("conflicts", 0)


def summarize(
    records: list[dict[str, Any]],
    methods: list[str],
) -> str:
    baseline = [
        "## As the baseline reports it",
        "",
        "| version | runs | workflows | successful | failed "
        "| serialization failures | workflows failed by them "
        "| interference attempts | aborts | commits | giveups |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    interference_lines = []
    beyond = [
        "## Beyond the baseline",
        "",
        "| version | complete | partial | none "
        "| mean s (success) | max s (success) |",
        "|---|---|---|---|---|---|",
    ]
    dory_rows = []

    for method in methods:
        runs = [r for r in records if r["method"] == method]
        workflows = [w for r in runs for w in r["workflows"]]
        totals = {
            counter: sum(r["interference"][counter] for r in runs)
            for counter in COUNTERS.values()
        }
        baseline.append(
            f"| {method} | {len(runs)} | {len(workflows)} "
            f"| {sum(1 for w in workflows if w['status'] == 'SUCCESS')} "
            f"| {sum(1 for w in workflows if w['status'] == 'FAILED')} "
            f"| {sum(serialization_failures(w) for w in workflows)} "
            f"| {sum(1 for w in workflows if failed_on_serialization(w))} "
            f"| {totals['attempts']} | {totals['aborts']} "
            f"| {totals['commits']} | {totals['giveups']} |"
        )
        interference_lines += [
            f"{method} run {r['run']}: {interference_result(r['interference'])}"
            for r in runs
        ]

        seconds = [
            w["seconds"]
            for w in workflows
            if w["status"] == "SUCCESS" and w["seconds"] is not None
        ]
        count = {
            key: sum(1 for w in workflows if w["outcome"] == key)
            for key in ("complete", "partial", "none")
        }
        beyond.append(
            f"| {method} "
            f"| {count['complete']} | {count['partial']} | {count['none']} "
            f"| {statistics.mean(seconds) if seconds else float('nan'):.1f} "
            f"| {max(seconds) if seconds else float('nan'):.1f} |"
        )
        if method in DORY_PATHS:
            counts = [w["dory"] for w in workflows if w["dory"]]
            dory_rows.append(
                f"| {method} | "
                + " | ".join(
                    str(sum(row.get(key, 0) for row in counts))
                    for key in DORY_COUNTS
                )
                + " |"
            )

    lines = [
        *baseline,
        "",
        "Serialization failures: the 40001/40P01 errors of the workflows' "
        "own transactions. Without a retry, each fails its workflow in "
        "isos and dbos_cc; Dory validates again.",
        "",
        "Interference, one line per run, as in interference_results*.txt:",
        "",
        "```text",
        *interference_lines,
        "```",
        "",
        "Workflow IDs and reservation IDs: workflows.csv.",
        "",
        *beyond,
    ]
    if dory_rows:
        lines += [
            "",
            "Dory, summed over each version's workflows:",
            "",
            "| version | " + " | ".join(DORY_COUNTS) + " |",
            "|---|" + "---|" * len(DORY_COUNTS),
            *dory_rows,
        ]
    return "\n".join(lines) + "\n"


def write_workflows(
    records: list[dict[str, Any]],
    path: Path,
) -> None:
    with open(path, "w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow([
            "version", "run", "workflow_id", "user_id",
            "reservation_id_1", "reservation_id_2", "status",
            "error_type", "serialization_failures", "outcome", "seconds",
        ])
        for record in records:
            for w in record["workflows"]:
                writer.writerow([
                    record["method"], record["run"], w["workflow_id"],
                    w["user_id"], *w["reservation_ids"], w["status"],
                    w["error_type"] or "", serialization_failures(w),
                    w["outcome"],
                    "" if w["seconds"] is None else f"{w['seconds']:.3f}",
                ])


def write_summary(
    records: list[dict[str, Any]],
    methods: list[str],
    output: Path,
) -> str:
    summary = summarize(records, methods)
    (output / "summary.md").write_text(summary)
    write_workflows(records, output / "workflows.csv")
    return summary


def earlier_runs(directory: Path) -> list[dict[str, Any]]:
    """The records of an earlier run, with the interference statistics and
    workflow IDs taken from its logs again."""

    records = []
    for line in open(directory / "runs.jsonl"):
        record = json.loads(line)
        log = directory / f"{record['method']}-{record['run']}.log"
        parsed = parse_log(log.read_text())
        record["interference"] = parsed["interference"]
        ids = {
            execution["user_id"]: execution["workflow_id"]
            for key in ("results", "failures")
            for execution in (parsed["output"] or {}).get(key, [])
        }
        for workflow in record["workflows"]:
            workflow.setdefault("workflow_id", ids.get(workflow["user_id"]))
        records.append(record)
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument(
        "--methods",
        default=",".join(METHODS),
        help="comma-separated, from: " + ", ".join(METHODS),
    )
    parser.add_argument("--output", type=Path, default=Path("task7-compare"))
    parser.add_argument(
        "--dory-root",
        type=Path,
        default=TAU_BENCH.parent,
        help="the directory with dory-dbos, dory-langgraph, dory-core and toolspec",
    )
    parser.add_argument(
        "--summarize",
        type=Path,
        nargs="+",
        metavar="DIR",
        help="summarize these earlier runs instead of running",
    )
    args = parser.parse_args()
    methods = [m for m in args.methods.split(",") if m]
    unknown = set(methods) - set(METHODS)
    if unknown:
        parser.error(f"unknown versions: {', '.join(sorted(unknown))}")

    args.output.mkdir(parents=True, exist_ok=True)

    if args.summarize:
        records = [r for d in args.summarize for r in earlier_runs(d)]
        present = {r["method"] for r in records}
        print(write_summary(records, [m for m in methods if m in present], args.output))
        return

    records = []
    with open(args.output / "runs.jsonl", "w") as runs_file:
        for index in range(args.runs):
            for method in methods:
                print(f"run {index + 1}/{args.runs}: {method}", flush=True)
                run = run_method(
                    method,
                    args.output / f"{method}-{index + 1}.log",
                    args.dory_root,
                )
                record = {
                    "method": method,
                    "run": index + 1,
                    "exit_code": run["exit_code"],
                    "process_seconds": run["process_seconds"],
                    "interference": run["interference"],
                    "workflows": workflows_of(run),
                }
                records.append(record)
                runs_file.write(json.dumps(record, default=str) + "\n")
                runs_file.flush()
                print(
                    "  "
                    + ", ".join(
                        f"{w['user_id']} {w['status']} {w['outcome']}"
                        for w in record["workflows"]
                    ),
                    flush=True,
                )
                print(
                    f"  interference: {interference_result(run['interference'])}",
                    flush=True,
                )

    print(write_summary(records, methods, args.output))


if __name__ == "__main__":
    main()
