"""
Experiment 2(c)'s runner: the four methods on task8_history's family, K
= 1, 3, 5, 7 reservations (N = K + 3 reasoning calls per task), built on
task8_compare's functions. For each K, seed and configuration one
manifest (task8_history.make_manifest) serves every method; each method
runs in a process of its own through task8_history_method (which
installs the family, K from TASK8_HISTORY, and runs the method's
unchanged module), in the order task8_compare would run it. No task 8
file changes.

The complexity stage is the design's: gpt-4o (--llm real, the base URL and
key in TASK8_LLM_BASE_URL and TASK8_LLM_API_KEY), d 0 (the model's own
time), 16 workers, hotspot:0.9, 3 tasks per worker, seed 0, deadline
5,400 s. --histories, --workers, --policies, --reasoning-seconds, --seeds,
--requests-per-worker, --llm and --llm-model override it (the tests run a
small matrix with the fake model). From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m premise_bench.task8_history_compare run --stage complexity \\
        --output results/task8-real-complexity-w16-h0.9-gpt-4o

The output directory is task8_compare's: config.json (also the K values
and each K's prompt digest), manifests/, runs/, logs/, runs.jsonl,
requests.jsonl, model_calls.jsonl, summary.md and sweep.csv. Keys end in
-k<K> before the model's suffix (w16-h0.9-d0-k7-real); every line records
history (K) and calls_per_task (N), and model_calls.jsonl also each
call's cached_tokens when the API reported them. A run is valid when
task8_compare's checks pass and also: it ran with K reservations and the
family's prompts, no request ended as agent_error, and every completed
request of plain and dory-facts made exactly K + 3 reasoning calls.
--resume keeps the complete runs and runs the rest; summarize
re-aggregates one or more output directories, by K and method.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import datetime as dt
import json
from collections import Counter
from pathlib import Path
from typing import Any, Iterator

from premise_bench import task8_common as common
from premise_bench import task8_compare as compare
from premise_bench import task8_history

# method -> (module, its command-line arguments): every method through the launcher.
METHODS: dict[str, tuple[str, list[str]]] = {
    "plain": ("premise_bench.task8_history_method", ["--method", "plain"]),
    "long-ssi": ("premise_bench.task8_history_method", ["--method", "long-ssi"]),
    "dory": ("premise_bench.task8_history_method", ["--method", "dory", "--variant", "dory"]),
    "dory-facts": ("premise_bench.task8_history_method", ["--method", "dory-facts", "--variant", "dory-facts"]),
}

STAGES: dict[str, dict[str, Any]] = {
    "complexity": {
        "histories": [1, 3, 5, 7],
        "workers": [16],
        "policies": ["hotspot:0.9"],
        "reasoning_seconds": [0.0],
        "seeds": [0],
        "requests_per_worker": 3,
        "deadline": 5400.0,
        "llm": "real",
        "llm_model": "gpt-4o",
    },
}

# The methods that never call a model again: their completed requests make exactly K + CALLS_BEYOND_K calls.
EXACT_CALLS = ("plain", "dory-facts")
# A task's reasoning calls beyond its K reviews of reservations: N = K + 3.
CALLS_BEYOND_K = 3
# Model calls a task makes that N does not count (task8_openai_agents_history's runner: the first call,
# which only asks for the profile).
UNCOUNTED_STAGES: tuple[str, ...] = ()

MODEL_CALL_FIELDS = (*compare.MODEL_CALL_FIELDS, "cached_tokens")


def config_key(history: int, workers: int, policy: str, d: float, backend: str) -> str:
    """task8_compare's key with -k<K> before the model's suffix: w16-h0.9-d0-k7-real."""

    key = f"{compare.config_key(workers, policy, d)}-k{history}"
    return key if backend == "scripted" else f"{key}-{backend}"


@contextlib.contextmanager
def launcher_methods() -> Iterator[None]:
    """task8_compare.run_method starting the methods through task8_history_method, in this process only."""

    saved = compare.METHODS
    compare.METHODS = METHODS
    try:
        yield
    finally:
        compare.METHODS = saved


# ============================================================
# The matrix
# ============================================================

def resolved(args: argparse.Namespace) -> argparse.Namespace:
    """task8_compare's arguments for the stage, with the command line's over it."""

    stage = STAGES[args.stage] if args.stage else {}

    def joined(name: str) -> str | None:
        given = getattr(args, name)
        if given is not None:
            return given
        return ",".join(str(v) for v in stage[name]) if name in stage else None

    return argparse.Namespace(
        stage=None,
        workers=joined("workers"),
        policies=joined("policies"),
        reasoning_seconds=joined("reasoning_seconds"),
        seeds=joined("seeds"),
        requests_per_worker=args.requests_per_worker or stage.get("requests_per_worker", 3),
        methods=args.methods,
        calls=4,
        llm=args.llm or stage.get("llm"),
        llm_model=args.llm_model or stage.get("llm_model"),
        llm_base_url=args.llm_base_url,
        b_oltp_ratio=None,
        b_oltp_think=None,
        histories=joined("histories") or "1",
        deadline=args.deadline if args.deadline is not None else stage.get("deadline", common.DEADLINE_SECONDS),
    )


def matrix(args: argparse.Namespace) -> dict[str, Any]:
    chosen = compare.matrix(args)
    try:
        histories = [int(k) for k in args.histories.split(",")]
        for history in histories:
            task8_history.check_history(history)
    except ValueError as e:
        raise SystemExit(f"--histories {args.histories!r}: {e}")
    return {**chosen, "histories": histories}


def expected_llm(chosen: dict[str, Any], history: int) -> dict[str, Any] | None:
    """The model record a run of this K must show: the matrix's, with the family's prompts when K > 1."""

    llm = chosen.get("llm")
    return None if llm is None else {**llm, "prompt_sha256": task8_history.prompt_sha256(history)}


# ============================================================
# Lines
# ============================================================

def run_line(
    method: str,
    run_id: str,
    history: int,
    workers: int,
    policy: str,
    d: float,
    seed: int,
    manifest: dict[str, Any],
    ran: dict[str, Any],
    llm: dict[str, Any] | None,
    key: str,
) -> dict[str, Any]:
    """task8_compare's run line with this K's key, history and calls_per_task, and the family's checks."""

    line = compare.run_line(method, run_id, workers, policy, d, seed, manifest, ran, 4, llm, None)
    problems = list(line["problems"])
    result = ran["result"]
    if result is not None:
        if result.get("history") != history:
            problems.append(f"the run had history {result.get('history')}, not {history}")
        records = result["records"]
        errors = sum(1 for r in records if r["outcome"] == "agent_error")
        if errors:
            problems.append(f"{errors} agent errors")
        if method in EXACT_CALLS:
            off = [
                r["request_id"] for r in records
                if r["outcome"] in ("booked", "rejected")
                and sum(n for stage, n in r["reasoning"].items() if stage not in UNCOUNTED_STAGES)
                != history + CALLS_BEYOND_K
            ]
            if off:
                problems.append(f"{len(off)} requests did not make {history + CALLS_BEYOND_K} reasoning calls")
    ordered: dict[str, Any] = {}
    for name, value in line.items():
        ordered[name] = value
        if name == "reasoning_seconds":
            ordered["history"] = history
            ordered["calls_per_task"] = history + CALLS_BEYOND_K
    ordered["config"] = key
    ordered["problems"] = problems
    ordered["valid"] = not problems
    return ordered


def request_lines(line: dict[str, Any], result: dict[str, Any]) -> list[dict[str, Any]]:
    return [{**l, "history": line["history"]} for l in compare.request_lines(line, result)]


def model_call_lines(line: dict[str, Any], result: dict[str, Any]) -> list[dict[str, Any]]:
    """One line per reasoning execution: task8_compare's fields, and cached_tokens when reported."""

    keys = {k: line[k] for k in ("method", "run_id", "config", "history", "seed")}
    return [
        {**keys, "request_id": record["request_id"], "stage": e["stage"],
         "start": e["start"], "seconds": e["seconds"],
         **{k: e[k] for k in MODEL_CALL_FIELDS if k in e}}
        for record in result["records"]
        for e in record["trace"]
        if e["kind"] == "reason"
    ]


# ============================================================
# A run of the matrix
# ============================================================

def run(args: argparse.Namespace) -> None:
    given = resolved(args)
    chosen = matrix(given)
    output: Path = args.output
    if (output / "runs.jsonl").exists() and not args.resume:
        raise SystemExit(f"{output} holds runs; give --resume or another --output")
    config_path = output / "config.json"
    config = json.loads(config_path.read_text()) if config_path.exists() else {}
    if args.resume and config:
        for name in ("requests_per_worker", "llm"):
            if config.get(name) != chosen.get(name):
                raise SystemExit(f"{output} was run with {name} {config.get(name)}, not {chosen.get(name)}")
    llm = chosen.get("llm")
    backend = llm["backend"] if llm else "scripted"
    deadline = given.deadline
    llm_env = compare.llm_environment(given)
    for sub in ("manifests", "runs", "logs"):
        (output / sub).mkdir(parents=True, exist_ok=True)

    built = common.build_template()
    print(f"{common.TASK8_TEMPLATE}: {'built' if built else 'kept'}", flush=True)
    server = common.server_settings()
    needed = common.required_connections(max(chosen["workers"]))
    if int(server["max_connections"]) < needed:
        raise SystemExit(f"max_connections {server['max_connections']} < {needed}")

    keys = [
        (history, workers, policy, d)
        for history in chosen["histories"]
        for workers in chosen["workers"]
        for policy in chosen["policies"]
        for d in chosen["reasoning_seconds"]
    ]

    def key_of(history: int, workers: int, policy: str, d: float) -> str:
        return config_key(history, workers, policy, d, backend)

    orders = {
        f"{key_of(*key)}-s{seed}": compare.method_order(chosen["methods"], key_of(*key), seed)
        for seed in chosen["seeds"]
        for key in keys
    }
    config.update({
        **chosen,
        "stage": args.stage,
        "deadline_seconds": deadline,
        "prompt_sha256": {str(k): task8_history.prompt_sha256(k) for k in chosen["histories"]},
        "orders": {**config.get("orders", {}), **orders},
        "server": server,
        "versions": common.versions(),
        "pool_size": common.POOL_SIZE,
    })
    config_path.write_text(json.dumps(config, indent=2))

    kept = compare.kept_runs(output) if args.resume else []
    done = {
        (l["method"], l["history"], l["workers"], l["policy"], l["reasoning_seconds"], l["seed"])
        for l in kept
    }
    files = {name: open(output / name, "w") for name in ("runs.jsonl", "requests.jsonl", "model_calls.jsonl")}
    try:
        for line in kept:
            files["runs.jsonl"].write(json.dumps(line) + "\n")
            result = compare.load_result(output, line)
            for l in request_lines(line, result):
                files["requests.jsonl"].write(json.dumps(l) + "\n")
            for l in model_call_lines(line, result):
                files["model_calls.jsonl"].write(json.dumps(l) + "\n")
        for f in files.values():
            f.flush()

        lines = list(kept)
        timeout = 4 * deadline + 600
        for seed in chosen["seeds"]:
            for history, workers, policy, d in keys:
                key = key_of(history, workers, policy, d)
                manifest = task8_history.make_manifest(
                    history, workers, policy, seed, chosen["requests_per_worker"]
                )
                manifest_path = output / "manifests" / f"{key}-s{seed}.json"
                manifest_path.write_text(json.dumps(manifest, indent=2))
                env = {**llm_env, "TASK8_HISTORY": str(history)}
                for method in orders[f"{key}-s{seed}"]:
                    if (method, history, workers, policy, d, seed) in done:
                        continue
                    run_id = compare.new_run_id(key, seed)
                    print(f"{method} {key} seed {seed} ({run_id})", flush=True)
                    with launcher_methods():
                        ran = compare.run_method(
                            method, manifest_path, run_id, d, output, timeout, deadline, 4, env, None
                        )
                    line = run_line(
                        method, run_id, history, workers, policy, d, seed, manifest, ran,
                        expected_llm(chosen, history), key,
                    )
                    files["runs.jsonl"].write(json.dumps(line) + "\n")
                    if ran["result"] is not None:
                        for l in request_lines(line, ran["result"]):
                            files["requests.jsonl"].write(json.dumps(l) + "\n")
                        for l in model_call_lines(line, ran["result"]):
                            files["model_calls.jsonl"].write(json.dumps(l) + "\n")
                    for f in files.values():
                        f.flush()
                    lines.append(line)
                    print("  " + compare.run_report(line), flush=True)
    finally:
        for f in files.values():
            f.close()
    print(write_summary(lines, compare.read_requests([output]), read_calls([output]), output))


# ============================================================
# Summaries
# ============================================================

def read_calls(directories: list[Path]) -> list[dict[str, Any]]:
    return [
        json.loads(text)
        for directory in directories
        if (directory / "model_calls.jsonl").exists()
        for text in (directory / "model_calls.jsonl").read_text().splitlines()
    ]


COLUMNS = [
    ("method", "method"), ("history", "K"), ("calls_per_task", "N"), ("workers", "C"), ("policy", "policy"),
    ("llm_label", "llm"), ("valid_runs", "valid / runs"), ("agent_error", "agent errors"),
    ("batch_s", "batch s"), ("latency_mean_s", "latency mean s"), ("latency_median_s", "p50 s"),
    ("latency_p95_s", "p95 s"), ("reasoning_per_request", "LLM calls / task"),
    ("tokens_per_request", "tokens / task"), ("cached_prompt_share", "cached prompt share"),
    ("model_seconds_per_call", "model s / call"), ("db_step_executions_per_request", "db steps / task"),
    ("serialization_failures", "40001s"), ("unchanged_failures", "unchanged"), ("consistent_share", "consistent"),
]


def write_summary(
    runs: list[dict[str, Any]],
    requests: list[dict[str, Any]],
    calls: list[dict[str, Any]],
    output: Path,
) -> str:
    """summary.md and sweep.csv: task8_compare's metrics per K, configuration and method."""

    groups: dict[tuple, list[dict[str, Any]]] = {}
    for run in runs:
        groups.setdefault(
            (run["history"], run["workers"], run["policy"], run["reasoning_seconds"],
             compare.llm_label(run), run["method"]), []
        ).append(run)
    order = {m: i for i, m in enumerate(METHODS)}
    rows = []
    for key in sorted(groups, key=lambda k: (*k[:-1], order.get(k[-1], 99))):
        ids = {r["run_id"] for r in groups[key]}
        row = {
            "history": key[0],
            "calls_per_task": key[0] + CALLS_BEYOND_K,
            **compare.metrics(groups[key], [r for r in requests if r["run_id"] in ids]),
        }
        reported = [c for c in calls if c["run_id"] in ids and "cached_tokens" in c]
        prompt = sum(c.get("prompt_tokens", 0) for c in reported)
        row["cached_prompt_share"] = compare.rounded(
            sum(c["cached_tokens"] for c in reported) / prompt if prompt else None, 3
        )
        row["llm_label"] = compare.llm_label(row)
        rows.append(row)
    if not rows:
        return "no runs"

    fields = list(dict.fromkeys(k for row in rows for k in row if k != "llm_label"))
    with open(output / "sweep.csv", "w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    def cell(row: dict[str, Any], key: str) -> str:
        if key == "valid_runs":
            return f"{row['valid_runs']} / {row['runs']}"
        value = row.get(key)
        return "" if value is None else str(value)

    lines = [
        "| " + " | ".join(title for _, title in COLUMNS) + " |",
        "|" + "---|" * len(COLUMNS),
        *("| " + " | ".join(cell(row, key) for key, _ in COLUMNS) + " |" for row in rows),
        "",
    ]
    dory_rows = [r for r in rows if "dory_validates_per_request" in r]
    if dory_rows:
        lines += [
            "| method | K | N | validates / task | conflicts / task | unchanged | deviations / task "
            "| repairs / task | reused / task | max step executions |",
            "|---|---|---|---|---|---|---|---|---|---|",
            *(
                f"| {r['method']} | {r['history']} | {r['calls_per_task']} | {r['dory_validates_per_request']} "
                f"| {r['dory_conflicts_per_request']} | {r['dory_conflicts_unchanged_per_request']} "
                f"| {r['dory_deviations_per_request']} | {r['dory_repairs_per_request']} "
                f"| {r['dory_reasoning_reused_per_request']} "
                f"| {'' if r['dory_max_step_executions'] is None else r['dory_max_step_executions']} |"
                for r in dory_rows
            ),
            "",
        ]
    invalid = [r for r in runs if not r["valid"]]
    if invalid:
        lines += ["Invalid runs:", ""]
        lines += [f"- {r['method']} {r['run_id']}: {'; '.join(r['problems'])}" for r in invalid]
        lines.append("")
    lines += [
        f"K: the earlier reservations each customer holds, all opened; N = K + {CALLS_BEYOND_K} LLM calls "
        "a task needs. batch s: the barrier's release to the last task's end. Latency: booked and rejected "
        "tasks, start to end, retries, repairs and waits included. LLM calls / task: reasoning "
        "executions (a call Dory reused is not one). tokens / task: prompt and completion tokens of "
        "the task's model calls; cached prompt share: the prompt tokens the API served from its "
        "prompt cache, over the calls that reported it. model s / call: the model's time per call. "
        "db steps / task: tool executions (Dory: prepare, repair, re-executions inside later db "
        "steps and validate's replays). 40001s: serialization failures; unchanged: those whose "
        "retry returned the same results. consistent: the share of booked tasks whose search saw "
        "the inventory their booking changed. agent errors: tasks ended because an answer "
        "disagreed with the scripted one (any makes the run invalid).",
    ]
    summary = "\n".join(lines) + "\n"
    (output / "summary.md").write_text(summary)
    return summary


def summarize(args: argparse.Namespace) -> None:
    runs = [
        json.loads(text)
        for directory in args.directories
        for text in (directory / "runs.jsonl").read_text().splitlines()
    ]
    args.output.mkdir(parents=True, exist_ok=True)
    print(write_summary(runs, compare.read_requests(args.directories), read_calls(args.directories), args.output))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    commands = parser.add_subparsers(dest="command", required=True)

    run_parser = commands.add_parser("run", help="run the complexity stage or a matrix")
    run_parser.add_argument("--stage", choices=sorted(STAGES))
    run_parser.add_argument("--histories", help="comma-separated K values, e.g. 1,3,5,7")
    run_parser.add_argument("--workers", help="comma-separated, e.g. 16")
    run_parser.add_argument("--policies", help="comma-separated, e.g. hotspot:0.9")
    run_parser.add_argument("--reasoning-seconds", help="comma-separated d values (real: 0, the model's time)")
    run_parser.add_argument("--seeds", help="comma-separated")
    run_parser.add_argument("--requests-per-worker", type=int, help="tasks each worker runs in sequence (default 3)")
    run_parser.add_argument("--llm", choices=common.LLM_BACKENDS, help="scripted, fake or real (the stage: real)")
    run_parser.add_argument("--llm-model", help="the model's name (the stage: gpt-4o)")
    run_parser.add_argument("--llm-base-url", help="a real model's API base URL (TASK8_LLM_BASE_URL)")
    run_parser.add_argument("--methods", default=",".join(METHODS))
    run_parser.add_argument("--deadline", type=float, help="each task's deadline in seconds (the stage: 5400)")
    run_parser.add_argument(
        "--output",
        type=Path,
        default=Path("results") / f"task8-history-{dt.datetime.now(dt.timezone.utc):%Y%m%dT%H%M%SZ}",
    )
    run_parser.add_argument("--resume", action="store_true", help="keep the complete runs already in --output")

    summarize_parser = commands.add_parser("summarize", help="summarize earlier runs")
    summarize_parser.add_argument("directories", type=Path, nargs="+")
    summarize_parser.add_argument("--output", type=Path, required=True)

    args = parser.parse_args()
    {"run": run, "summarize": summarize}[args.command](args)


if __name__ == "__main__":
    main()
