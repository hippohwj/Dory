"""
Task 8's runner: every method on the same manifests, one process per
(method, configuration, seed), and the summaries.

A configuration is (workers, policy, d): C workers with
--requests-per-worker requests each (4 by default), the requests' groups
drawn by the policy (private, hotspot:h or zipf:theta), d seconds per
reasoning call. run takes a stage's matrix (--stage, the design's stages)
or one of its own (--workers, --policies, --reasoning-seconds, --seeds). For each seed, and each configuration in
it, one manifest (task8_common.make_manifest) serves every method; the
methods run in an order the seed and configuration shuffle, each in a
process of its own through its command line (task8_isos, task8_dbos_cc,
task8_dory), which resets the business database from the template, runs
on a fresh DBOS system database, and checks the result. From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m premise_bench.task8_compare run --stage pilot \\
        --output results/task8-pilot

--calls 3 runs the three-call variant (TASK8_REASONING_CALLS=3: no
final_response call); its configuration keys end in -c3 and its config,
runs and requests record reasoning_calls. The default, 4, records nothing
new.

--llm picks the model behind the reasoning calls (task8_common's
TASK8_LLM): scripted (the default, every result so far), fake (the
prompts over the OpenAI API to dory.FakeLLMServer, which answers the
scripted answers) or real (any OpenAI-compatible model: --llm-model,
--llm-base-url, the key in TASK8_LLM_API_KEY or OPENAI_API_KEY, the other
TASK8_LLM_* settings from the environment). d is then the least time a
call takes: fake takes d, real the model's time or d if that is longer
(--reasoning-seconds defaults to 0 with real). Configuration keys of fake
and real end in -fake and -real; their config, runs and requests record
the model (task8_common.llm_record: no base URL, no key), a run is valid
only when it ran with that model, and model_calls.jsonl adds each call's
model time, tokens, retries and error. Scripted records nothing new.

--resume keeps the runs already complete in --output and runs the rest;
it refuses a --requests-per-worker, --calls or model other than the one
--output was run with. summarize re-aggregates the runs of one or more
output directories; a calls column appears when a three-call run is among
them, and llm, agent error, token and model time columns when a run with
a model is.

An output directory holds:

    config.json        the matrix, the methods' order per seed and
                       configuration, the server settings, versions and
                       DBOS's retry policy
    manifests/         each manifest
    runs/              each method process's whole output (gzipped JSON:
                       its records with their traces)
    logs/              each method process's output
    runs.jsonl         one line per run: configuration, outcome counts,
                       checks, pools, the system database's workflows and
                       whether the run is valid
    requests.jsonl     one line per logical request: its record without
                       the trace (attempts, errors, reasoning executions,
                       tool times, Dory's counts)
    model_calls.jsonl  one line per reasoning execution
    summary.md, sweep.csv
                       per method and configuration, over its seeds

A run is valid when every request has a record and a workflow in the
run's own system database, none failed or timed out, the business check
passes, the protected methods (long-ssi, dory, dory-facts) pass the
consistency check, and pool waits are under 1% of the requests' latency.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import json
import os
import random
import statistics
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from premise_bench import task8_common as common

TAU_BENCH = Path(__file__).resolve().parents[2]

# method -> (module, its command-line arguments)
METHODS: dict[str, tuple[str, list[str]]] = {
    "plain": ("premise_bench.task8_isos", []),
    "long-ssi": ("premise_bench.task8_dbos_cc", []),
    "dory": ("premise_bench.task8_dory", ["--variant", "dory"]),
    "dory-facts": ("premise_bench.task8_dory", ["--variant", "dory-facts"]),
}
PROTECTED = ("long-ssi", "dory", "dory-facts")

# The design's stages. The sensitivity cases are the defaults until the
# stage is run.
STAGES: dict[str, dict[str, list[Any]]] = {
    "pilot": {
        "workers": [10],
        "policies": ["hotspot:0", "hotspot:1"],
        "reasoning_seconds": [1.0],
        "seeds": [0],
    },
    "primary": {
        "workers": [40],
        "policies": ["private", "hotspot:0", "hotspot:0.5", "hotspot:0.9", "hotspot:1"],
        "reasoning_seconds": [1.0],
        "seeds": [0, 1, 2, 3, 4],
    },
    "zipf": {
        "workers": [40],
        "policies": ["zipf:0", "zipf:0.5", "zipf:0.99", "zipf:1.2", "zipf:1.5", "zipf:2.0"],
        "reasoning_seconds": [1.0],
        "seeds": [0, 1, 2, 3, 4],
    },
    "concurrency": {
        "workers": [1, 5, 10, 20, 40],
        "policies": ["hotspot:0.9", "hotspot:0"],
        "reasoning_seconds": [1.0],
        "seeds": [0, 1, 2, 3, 4],
    },
    "sensitivity": {
        "workers": [40],
        "policies": ["hotspot:0", "hotspot:0.9"],
        "reasoning_seconds": [0.0, 1.0, 5.0],
        "seeds": [0, 1, 2, 3, 4],
    },
}

POOL_WAIT_SHARE = 0.01  # valid: pool waits under 1% of the requests' latency


# ============================================================
# Configurations and run IDs
# ============================================================

def config_key(workers: int, policy: str, d: float, calls: int = 4, llm: str = "scripted") -> str:
    """
    w10-h0.9-d1: workers, policy (priv, h<h>, z<theta>) and d; the
    three-call variant adds -c3 (w10-h0.9-d1-c3), a fake or real model
    -fake or -real (w10-h0.9-d0-real).
    """

    kind, value = common.parse_policy(policy)
    slug = "priv" if kind == "private" else f"{kind[0]}{value:g}"
    key = f"w{workers}-{slug}-d{d:g}"
    if calls != 4:
        key = f"{key}-c{calls}"
    return key if llm == "scripted" else f"{key}-{llm}"


def new_run_id(key: str, seed: int) -> str:
    """The configuration, the seed and the UTC start time."""

    now = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{key}-s{seed}-{now}"


def method_order(methods: list[str], key: str, seed: int) -> list[str]:
    order = list(methods)
    random.Random(f"task8-order:{key}:{seed}").shuffle(order)
    return order


# ============================================================
# One run
# ============================================================

def run_method(
    method: str,
    manifest_path: Path,
    run_id: str,
    d: float,
    output: Path,
    timeout: float,
    deadline: float,
    calls: int = 4,
    llm_env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """
    One method on one manifest in a process of its own: its output, or why
    there is none. llm_env (llm_environment) holds the TASK8_LLM_*
    variables it runs with.
    """

    module, extra = METHODS[method]
    name = f"{method}-{run_id}"
    out = output / "runs" / f"{name}.json"
    log = output / "logs" / f"{name}.log"
    env = {
        **{k: v for k, v in os.environ.items() if not k.startswith("TASK8_LLM")},
        **(llm_env or {}),
        "TASK8_REASONING_SECONDS": f"{d:g}",
        "TASK8_REASONING_CALLS": str(calls),
    }
    began = time.monotonic()
    with open(log, "w") as log_file:
        try:
            process = subprocess.run(
                [sys.executable, "-u", "-m", module, "--manifest", str(manifest_path),
                 "--run-id", run_id, "--out", str(out), "--deadline", f"{deadline:g}", *extra],
                cwd=TAU_BENCH,
                env=env,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                timeout=timeout,
            )
            exit_code: int | None = process.returncode
        except subprocess.TimeoutExpired:
            exit_code = None
    seconds = time.monotonic() - began
    repository_relative(log)
    result = None
    if exit_code == 0 and out.exists():
        result = json.loads(out.read_text())
        with gzip.open(out.with_suffix(".json.gz"), "wt") as packed:
            json.dump(result, packed)
        out.unlink()
    return {"exit_code": exit_code, "process_seconds": round(seconds, 3), "result": result}


def repository_relative(log: Path) -> None:
    """A log's paths inside the repository, written relative to it (tau2 logs its data directory)."""

    root = str(TAU_BENCH.parent) + os.sep
    text = log.read_text(errors="replace")
    if root in text:
        log.write_text(text.replace(root, ""))


def named_requests(problems: list[str]) -> set[str]:
    """The requests a business check's problems name ("request_0007: ...")."""

    return {p.split(":", 1)[0] for p in problems if p.startswith("request_")}


def run_line(
    method: str,
    run_id: str,
    workers: int,
    policy: str,
    d: float,
    seed: int,
    manifest: dict[str, Any],
    ran: dict[str, Any],
    calls: int = 4,
    llm: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    runs.jsonl's line for a run: what it did, its checks, and whether it
    is valid. llm is the model's llm_record (None: scripted).
    """

    backend = llm["backend"] if llm else "scripted"
    line: dict[str, Any] = {
        "method": method,
        "run_id": run_id,
        "config": config_key(workers, policy, d, calls, backend),
        "workers": workers,
        "policy": policy,
        "reasoning_seconds": d,
        # Only the three-call variant records its call count.
        **({"reasoning_calls": calls} if calls != 4 else {}),
        # Only a model other than the scripted one is recorded.
        **({"llm": backend, "llm_model": llm["model"]} if llm else {}),
        "seed": seed,
        "requests_per_worker": manifest["requests_per_worker"],
        "manifest_sha256": manifest["sha256"],
        "exit_code": ran["exit_code"],
        "process_seconds": ran["process_seconds"],
    }
    result = ran["result"]
    if result is None:
        return {**line, "complete": False, "valid": False, "problems": ["no output"]}

    records = result["records"]
    outcomes = Counter(r["outcome"] for r in records)
    latency = sum(r["latency"] for r in records)
    pool_wait = sum(r["pool_waits"]["seconds"] for r in records)
    system = result["system_database"]
    problems = []
    if len(records) != len(manifest["requests"]):
        problems.append(f"{len(records)} records for {len(manifest['requests'])} requests")
    if system["missing"] or system["unexpected"] or system["found"] != system["expected"]:
        problems.append(f"system database: {system}")
    if None in result["workflows"].values():
        problems.append("a workflow without a DBOS status")
    for outcome in ("failed", "timed_out"):
        if outcomes[outcome]:
            problems.append(f"{outcomes[outcome]} {outcome}")
    if result["business_check"]:
        problems.append(f"{len(result['business_check'])} business problems")
    if method in PROTECTED and result["consistency_check"]:
        problems.append(f"{len(result['consistency_check'])} inconsistent bookings")
    if latency and pool_wait > POOL_WAIT_SHARE * latency:
        problems.append(f"pool waits {pool_wait:.2f} s of {latency:.2f} s latency")
    if result.get("manifest_sha256") != manifest["sha256"]:
        problems.append("the run's manifest differs")
    if result.get("reasoning_calls", 4) != calls:
        problems.append(f"the run made {result.get('reasoning_calls', 4)} reasoning calls per request, not {calls}")
    if calls == 3 and any(r["reasoning"].get("final_response") for r in records):
        problems.append("a three-call run called final_response")
    if result.get("llm") != llm:
        ran_with = (result.get("llm") or {}).get("backend", "scripted")
        problems.append(f"the run's model ({ran_with}) is not the one asked for ({backend})")
    return {
        **line,
        "complete": len(records) == len(manifest["requests"]),
        "batch_seconds": result["batch_seconds"],
        "outcomes": dict(sorted(outcomes.items())),
        "business_check": result["business_check"],
        "inconsistent": len(result["consistency_check"]),
        "system_database": system,
        "pools": result["pools"],
        "pool_wait_seconds": round(pool_wait, 6),
        "launch": result.get("launch"),
        "valid": not problems,
        "problems": problems,
    }


def request_lines(run: dict[str, Any], result: dict[str, Any]) -> list[dict[str, Any]]:
    keys = {
        k: run[k]
        for k in (
            "method", "run_id", "config", "workers", "policy", "reasoning_seconds", "reasoning_calls",
            "llm", "llm_model", "seed",
        )
        if k in run
    }
    wrong = named_requests(result["business_check"])
    lines = []
    for record in result["records"]:
        line = {**keys, **{k: v for k, v in record.items() if k != "trace"}}
        line["business_correct"] = record["request_id"] not in wrong
        line["workflow_status"] = result["workflows"].get(record["request_id"])
        lines.append(line)
    return lines


MODEL_CALL_FIELDS = ("model_seconds", "prompt_tokens", "completion_tokens", "retries", "error")


def model_call_lines(run: dict[str, Any], result: dict[str, Any]) -> list[dict[str, Any]]:
    """One line per reasoning execution; a model's calls add MODEL_CALL_FIELDS."""

    keys = {k: run[k] for k in ("method", "run_id", "config", "seed")}
    return [
        {**keys, "request_id": record["request_id"], "stage": e["stage"],
         "start": e["start"], "seconds": e["seconds"],
         **{k: e[k] for k in MODEL_CALL_FIELDS if k in e}}
        for record in result["records"]
        for e in record["trace"]
        if e["kind"] == "reason"
    ]


# ============================================================
# The matrix
# ============================================================

def llm_environment(args: argparse.Namespace) -> dict[str, str]:
    """
    The TASK8_LLM_* variables the method processes get: this process's,
    with --llm, --llm-model and --llm-base-url over them. Not recorded
    (the base URL and the key stay out of the output).
    """

    env = {k: v for k, v in os.environ.items() if k.startswith("TASK8_LLM")}
    llm = getattr(args, "llm", None)
    if llm:
        env["TASK8_LLM"] = llm
    if getattr(args, "llm_model", None):
        env["TASK8_LLM_MODEL"] = args.llm_model
    if getattr(args, "llm_base_url", None):
        env["TASK8_LLM_BASE_URL"] = args.llm_base_url
    return env


def matrix(args: argparse.Namespace) -> dict[str, Any]:
    try:
        llm = common.llm_settings(llm_environment(args))
    except ValueError as e:
        raise SystemExit(str(e))
    if args.stage:
        chosen = {k: list(v) for k, v in STAGES[args.stage].items()}
    else:
        # A real model takes its own time; d adds nothing unless given.
        d = 0.0 if llm.backend == "real" else 1.0
        chosen = {"workers": [], "policies": [], "reasoning_seconds": [d], "seeds": [0]}
    if args.workers:
        chosen["workers"] = [int(w) for w in args.workers.split(",")]
    if args.policies:
        chosen["policies"] = args.policies.split(",")
    if args.reasoning_seconds:
        chosen["reasoning_seconds"] = [float(d) for d in args.reasoning_seconds.split(",")]
    if args.seeds:
        chosen["seeds"] = [int(s) for s in args.seeds.split(",")]
    if not chosen["workers"] or not chosen["policies"]:
        raise SystemExit("give --stage, or --workers and --policies")
    per_worker = args.requests_per_worker
    if per_worker < 1:
        raise SystemExit(f"{per_worker} requests per worker")
    for workers in chosen["workers"]:
        if not 1 <= workers <= common.MAX_WORKERS:
            raise SystemExit(f"{workers} workers; the pools are sized for at most {common.MAX_WORKERS}")
        if workers * per_worker > common.REQUEST_FIXTURES:
            raise SystemExit(
                f"{workers} workers x {per_worker} requests; the fixtures hold {common.REQUEST_FIXTURES}"
            )
    for policy in chosen["policies"]:
        common.parse_policy(policy)
    methods = args.methods.split(",")
    for method in methods:
        if method not in METHODS:
            raise SystemExit(f"unknown method {method}")
    calls = getattr(args, "calls", 4)
    if calls not in common.CALL_COUNTS:
        raise SystemExit(f"{calls} reasoning calls per request; task 8 makes 3 or 4")
    return {
        "stage": args.stage, "methods": methods, **chosen, "requests_per_worker": per_worker,
        # Only the three-call variant records its call count.
        **({"reasoning_calls": calls} if calls != 4 else {}),
        # Only a model other than the scripted one is recorded.
        **({"llm": common.llm_record(llm)} if llm.backend != "scripted" else {}),
    }


def kept_runs(output: Path) -> list[dict[str, Any]]:
    """--resume: the complete runs of an earlier invocation whose output is still there."""

    path = output / "runs.jsonl"
    if not path.exists():
        return []
    kept = []
    for text in path.read_text().splitlines():
        line = json.loads(text)
        packed = output / "runs" / f"{line['method']}-{line['run_id']}.json.gz"
        if line["exit_code"] == 0 and line["complete"] and packed.exists():
            kept.append(line)
    return kept


def load_result(output: Path, line: dict[str, Any]) -> dict[str, Any]:
    with gzip.open(output / "runs" / f"{line['method']}-{line['run_id']}.json.gz", "rt") as packed:
        return json.load(packed)


def run(args: argparse.Namespace) -> None:
    chosen = matrix(args)
    output: Path = args.output
    if (output / "runs.jsonl").exists() and not args.resume:
        raise SystemExit(f"{output} holds runs; give --resume or another --output")
    config_path = output / "config.json"
    config = json.loads(config_path.read_text()) if config_path.exists() else {}
    earlier = config.get("requests_per_worker", chosen["requests_per_worker"])
    if args.resume and earlier != chosen["requests_per_worker"]:
        raise SystemExit(
            f"{output} was run with {earlier} requests per worker, not {chosen['requests_per_worker']}"
        )
    calls = chosen.get("reasoning_calls", 4)
    earlier_calls = config.get("reasoning_calls", 4) if config else calls
    if args.resume and earlier_calls != calls:
        raise SystemExit(f"{output} was run with {earlier_calls} reasoning calls per request, not {calls}")
    llm = chosen.get("llm")
    backend = llm["backend"] if llm else "scripted"
    earlier_llm = config.get("llm") if config else llm
    if args.resume and earlier_llm != llm:
        def named(record: dict[str, Any] | None) -> str:
            return "the scripted model" if not record else f"{record['backend']} model {record['model']}"
        raise SystemExit(f"{output} was run with {named(earlier_llm)}, not {named(llm)}")
    llm_env = llm_environment(args)
    for sub in ("manifests", "runs", "logs"):
        (output / sub).mkdir(parents=True, exist_ok=True)

    built = common.build_template()
    print(f"{common.TASK8_TEMPLATE}: {'built' if built else 'kept'}", flush=True)
    server = common.server_settings()
    needed = common.required_connections(max(chosen["workers"]))
    if int(server["max_connections"]) < needed:
        raise SystemExit(f"max_connections {server['max_connections']} < {needed}")

    keys = [
        (workers, policy, d)
        for workers in chosen["workers"]
        for policy in chosen["policies"]
        for d in chosen["reasoning_seconds"]
    ]
    orders = {
        f"{config_key(*key, calls, backend)}-s{seed}": method_order(
            chosen["methods"], config_key(*key, calls, backend), seed
        )
        for seed in chosen["seeds"]
        for key in keys
    }
    config.update({
        **chosen,
        "deadline_seconds": args.deadline,
        "orders": {**config.get("orders", {}), **orders},
        "server": server,
        "versions": common.versions(),
        "pool_size": common.POOL_SIZE,
    })
    config_path.write_text(json.dumps(config, indent=2))

    kept = kept_runs(output) if args.resume else []
    done = {(l["method"], l["workers"], l["policy"], l["reasoning_seconds"], l["seed"]) for l in kept}
    # Start the three files again from the kept runs.
    files = {name: open(output / name, "w") for name in ("runs.jsonl", "requests.jsonl", "model_calls.jsonl")}
    try:
        for line in kept:
            files["runs.jsonl"].write(json.dumps(line) + "\n")
            result = load_result(output, line)
            for l in request_lines(line, result):
                files["requests.jsonl"].write(json.dumps(l) + "\n")
            for l in model_call_lines(line, result):
                files["model_calls.jsonl"].write(json.dumps(l) + "\n")
        for f in files.values():
            f.flush()

        lines = list(kept)
        timeout = 4 * args.deadline + 600
        for seed in chosen["seeds"]:
            for workers, policy, d in keys:
                key = config_key(workers, policy, d, calls, backend)
                manifest = common.make_manifest(workers, policy, seed, chosen["requests_per_worker"])
                manifest_path = output / "manifests" / f"{key}-s{seed}.json"
                manifest_path.write_text(json.dumps(manifest, indent=2))
                for method in orders[f"{key}-s{seed}"]:
                    if (method, workers, policy, d, seed) in done:
                        continue
                    run_id = new_run_id(key, seed)
                    print(f"{method} {key} seed {seed} ({run_id})", flush=True)
                    ran = run_method(
                        method, manifest_path, run_id, d, output, timeout, args.deadline, calls, llm_env
                    )
                    line = run_line(method, run_id, workers, policy, d, seed, manifest, ran, calls, llm)
                    files["runs.jsonl"].write(json.dumps(line) + "\n")
                    if ran["result"] is not None:
                        for l in request_lines(line, ran["result"]):
                            files["requests.jsonl"].write(json.dumps(l) + "\n")
                        for l in model_call_lines(line, ran["result"]):
                            files["model_calls.jsonl"].write(json.dumps(l) + "\n")
                    for f in files.values():
                        f.flush()
                    lines.append(line)
                    print("  " + run_report(line), flush=True)
    finally:
        for f in files.values():
            f.close()
    print(write_summary(lines, read_requests([output]), output))


def run_report(line: dict[str, Any]) -> str:
    if line.get("batch_seconds") is None:
        return f"exit {line['exit_code']}: {'; '.join(line['problems'])}"
    outcomes = ", ".join(f"{o} {n}" for o, n in line["outcomes"].items())
    state = "valid" if line["valid"] else "INVALID: " + "; ".join(line["problems"])
    return (
        f"batch {line['batch_seconds']:.1f} s, {outcomes}, inconsistent "
        f"{line['inconsistent']}, pool waits {line['pool_wait_seconds']:.3f} s; {state}"
    )


# ============================================================
# Summaries
# ============================================================

def read_requests(directories: list[Path]) -> list[dict[str, Any]]:
    return [
        json.loads(text)
        for directory in directories
        for text in (directory / "requests.jsonl").read_text().splitlines()
    ]


def quantile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = q * (len(ordered) - 1)
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def rounded(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(value, digits)


def mean(values: list[float]) -> float | None:
    return statistics.mean(values) if values else None


def metrics(
    runs: list[dict[str, Any]],
    requests: list[dict[str, Any]],
) -> dict[str, Any]:
    """One method at one configuration, over its runs (its seeds)."""

    first = runs[0]
    completed = [r for r in requests if r["outcome"] in ("booked", "rejected")]
    outcomes = Counter(r["outcome"] for r in requests)
    by_run: dict[str, list[dict[str, Any]]] = {}
    for r in requests:
        by_run.setdefault(r["run_id"], []).append(r)
    correct_rates = []
    for run in runs:
        if run.get("batch_seconds"):
            correct = sum(
                1 for r in by_run.get(run["run_id"], [])
                if r["outcome"] in ("booked", "rejected") and r["business_correct"]
            )
            correct_rates.append(correct / run["batch_seconds"])
    latencies = [r["latency"] for r in completed]
    booked = outcomes["booked"]
    failures = [r.get("serialization_failures") for r in requests if r.get("serialization_failures")]
    dory = [r["dory"] for r in requests if r.get("dory")]
    row: dict[str, Any] = {
        "method": first["method"],
        "workers": first["workers"],
        "policy": first["policy"],
        "reasoning_seconds": first["reasoning_seconds"],
        # Only the three-call variant records its call count.
        **({"reasoning_calls": first["reasoning_calls"]} if "reasoning_calls" in first else {}),
        # Only a model other than the scripted one is recorded.
        **({"llm": first["llm"], "llm_model": first["llm_model"]} if "llm" in first else {}),
        "runs": len(runs),
        "valid_runs": sum(1 for r in runs if r["valid"]),
        "requests": len(requests),
        **{o: outcomes[o] for o in ("booked", "rejected", "agent_error", "failed", "timed_out")},
        "batch_s": rounded(mean([r["batch_seconds"] for r in runs if r.get("batch_seconds") is not None])),
        "batch_s_min": rounded(min((r["batch_seconds"] for r in runs if r.get("batch_seconds") is not None), default=None)),
        "batch_s_max": rounded(max((r["batch_seconds"] for r in runs if r.get("batch_seconds") is not None), default=None)),
        "correct_per_s": rounded(mean(correct_rates), 3),
        "latency_median_s": rounded(quantile(latencies, 0.5)),
        "latency_p95_s": rounded(quantile(latencies, 0.95)),
        "latency_mean_s": rounded(mean(latencies)),
        "reasoning_per_request": rounded(mean([sum(r["reasoning"].values()) for r in requests])),
        "db_step_executions_per_request": rounded(mean([
            sum(n for tool, n in r["tool_attempts"].items() if tool in common.TOOLS) for r in requests
        ])),
        "inconsistent": sum(r["inconsistent"] for r in runs if "inconsistent" in r),
        "consistent_share": rounded(
            1 - sum(r["inconsistent"] for r in runs if "inconsistent" in r) / booked if booked else None, 3
        ),
        "serialization_failures": sum(f["total"] for f in failures),
        "unchanged_failures": sum(f["unchanged"] for f in failures),
        "pool_waits": sum(r["pool_waits"]["count"] for r in requests),
        "booking_seconds_mean": rounded(mean([r["tool_seconds"].get("book_reservation", 0.0) for r in requests]), 3),
    }
    if first["method"] == "long-ssi":
        row["attempt_retries_per_request"] = rounded(mean([r["tool_attempts"].get("attempt", 1) - 1 for r in requests]))
    if dory:
        for name in ("validates", "conflicts", "conflicts_unchanged", "deviations", "repairs", "reasoning_reused"):
            row[f"dory_{name}_per_request"] = rounded(mean([x.get(name, 0) for x in dory]))
        row["dory_max_step_executions"] = max((x.get("step_executions") or 0) for x in dory)
    usage = [r["model_usage"] for r in requests if r.get("model_usage")]
    if usage:
        calls = sum(u["calls"] for u in usage)
        row["prompt_tokens_per_request"] = rounded(mean([u["prompt_tokens"] for u in usage]), 1)
        row["completion_tokens_per_request"] = rounded(mean([u["completion_tokens"] for u in usage]), 1)
        row["tokens_per_request"] = rounded(mean([u["prompt_tokens"] + u["completion_tokens"] for u in usage]), 1)
        row["model_seconds_per_call"] = rounded(
            sum(u["model_seconds"] for u in usage) / calls if calls else None, 3
        )
        row["model_retries"] = sum(u["retries"] for u in usage)
        row["model_errors"] = sum(u["errors"] for u in usage)
    return row


def llm_label(row: dict[str, Any]) -> str:
    """The summary's llm column: scripted, fake, or a real model's name."""

    llm = row.get("llm", "scripted")
    return row["llm_model"] if llm == "real" else llm


COLUMNS = [
    ("method", "method"), ("workers", "C"), ("policy", "policy"), ("reasoning_seconds", "d"),
    ("valid_runs", "valid / runs"), ("batch_s", "batch s"), ("correct_per_s", "correct / s"),
    ("latency_median_s", "latency p50 s"), ("latency_p95_s", "p95 s"),
    ("reasoning_per_request", "reasoning / req"), ("db_step_executions_per_request", "db steps / req"),
    ("serialization_failures", "40001s"), ("unchanged_failures", "unchanged"),
    ("consistent_share", "consistent"), ("pool_waits", "pool waits"),
]


def write_summary(
    runs: list[dict[str, Any]],
    requests: list[dict[str, Any]],
    output: Path,
) -> str:
    groups: dict[tuple, list[dict[str, Any]]] = {}
    for run in runs:
        groups.setdefault(
            (run["workers"], run["policy"], run["reasoning_seconds"], run.get("reasoning_calls", 4),
             llm_label(run), run["method"]), []
        ).append(run)
    order = {m: i for i, m in enumerate(METHODS)}
    rows = []
    for key in sorted(groups, key=lambda k: (k[0], k[1], k[2], k[3], k[4], order.get(k[5], 99))):
        ids = {r["run_id"] for r in groups[key]}
        rows.append(metrics(groups[key], [r for r in requests if r["run_id"] in ids]))
    if not rows:
        return "no runs"

    # The calls column appears only when a three-call run is summarized.
    calls_shown = any("reasoning_calls" in row for row in rows)
    if calls_shown:
        for row in rows:
            row.setdefault("reasoning_calls", 4)
    # The llm columns appear only when a run with a model is summarized.
    llm_shown = any("llm" in row for row in rows)
    if llm_shown:
        for row in rows:
            row.setdefault("llm", "scripted")
            row.setdefault("llm_model", None)
            row["llm_label"] = llm_label(row)
    columns = list(COLUMNS)
    if calls_shown:
        columns.insert(columns.index(("reasoning_seconds", "d")) + 1, ("reasoning_calls", "calls"))
    if llm_shown:
        at = columns.index(("reasoning_seconds", "d")) + 1 + calls_shown
        columns.insert(at, ("llm_label", "llm"))
        at = columns.index(("valid_runs", "valid / runs")) + 1
        columns[at:at] = [("agent_error", "agent errors")]
        at = columns.index(("reasoning_per_request", "reasoning / req")) + 1
        columns[at:at] = [("tokens_per_request", "tokens / req"), ("model_seconds_per_call", "model s / call")]

    fields = list(dict.fromkeys(k for row in rows for k in row if k != "llm_label"))
    if calls_shown:
        fields.remove("reasoning_calls")
        fields.insert(fields.index("reasoning_seconds") + 1, "reasoning_calls")
    if llm_shown:
        for name in ("llm_model", "llm"):
            fields.remove(name)
            fields.insert(fields.index("reasoning_seconds") + 1 + calls_shown, name)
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
        "| " + " | ".join(title for _, title in columns) + " |",
        "|" + "---|" * len(columns),
        *("| " + " | ".join(cell(row, key) for key, _ in columns) + " |" for row in rows),
        "",
    ]
    dory_rows = [r for r in rows if "dory_validates_per_request" in r]
    if dory_rows:
        calls_title = " calls |" if calls_shown else ""
        llm_title = " llm |" if llm_shown else ""
        lines += [
            f"| method | C | policy | d |{calls_title}{llm_title} validates / req | conflicts / req | unchanged | "
            "deviations / req | repairs / req | reused / req | max step executions |",
            "|---|---|---|---|" + ("---|" if calls_shown else "") + ("---|" if llm_shown else "")
            + "---|---|---|---|---|---|---|",
            *(
                f"| {r['method']} | {r['workers']} | {r['policy']} | {r['reasoning_seconds']} "
                + (f"| {r['reasoning_calls']} " if calls_shown else "")
                + (f"| {r['llm_label']} " if llm_shown else "")
                + f"| {r['dory_validates_per_request']} | {r['dory_conflicts_per_request']} "
                f"| {r['dory_conflicts_unchanged_per_request']} | {r['dory_deviations_per_request']} "
                f"| {r['dory_repairs_per_request']} | {r['dory_reasoning_reused_per_request']} "
                f"| {r['dory_max_step_executions']} |"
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
        "batch s: the barrier's release to the last request's end, mean over the "
        "runs. correct / s: booked or rejected requests the business check finds "
        "no problem with, per second of the batch. Latency: booked and rejected "
        "requests, start to end, retries and waits included. reasoning / req: "
        "reasoning executions (a call Dory reused is not one). db steps / req: "
        "tool executions (plain: each DBOS rerun; long-ssi: each attempt; Dory: "
        "prepare, repair, re-executions inside later db steps and validate's "
        "replays). 40001s: serialization failures (plain: tool transactions, "
        "long-ssi: whole attempts); unchanged: those whose retry returned the "
        "same results. consistent: the share of booked requests whose search saw "
        "the inventory their booking changed. Dory's unchanged: validate "
        "conflicts after which the next validate found no deviation.",
    ]
    if llm_shown:
        lines += [
            "",
            "llm: the model behind the reasoning calls (scripted: no model; fake: "
            "dory.FakeLLMServer answering the scripted answers; else a real model's "
            "name). agent errors: requests ended because a reasoning call's answer "
            "disagreed with the scripted one. tokens / req: prompt and completion "
            "tokens of the request's model calls. model s / call: the model's time "
            "per call, retries included; d is the least time of a call.",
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
    print(write_summary(runs, read_requests(args.directories), args.output))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    commands = parser.add_subparsers(dest="command", required=True)

    run_parser = commands.add_parser("run", help="run a stage or a matrix")
    run_parser.add_argument("--stage", choices=sorted(STAGES))
    run_parser.add_argument("--workers", help="comma-separated, e.g. 10,40")
    run_parser.add_argument("--policies", help="comma-separated, e.g. hotspot:0,hotspot:1")
    run_parser.add_argument("--reasoning-seconds", help="comma-separated d values")
    run_parser.add_argument("--seeds", help="comma-separated")
    run_parser.add_argument("--requests-per-worker", type=int, default=4,
                            help="requests each worker runs in sequence (default 4)")
    run_parser.add_argument("--calls", type=int, choices=common.CALL_COUNTS, default=4,
                            help="reasoning calls per request: 4 (task 8, the default) or 3 "
                                 "(the three-call variant, without final_response)")
    run_parser.add_argument("--llm", choices=common.LLM_BACKENDS,
                            help="the model behind the reasoning calls: scripted (the default, or "
                                 "TASK8_LLM), fake (dory.FakeLLMServer) or real")
    run_parser.add_argument("--llm-model", help="the model's name (TASK8_LLM_MODEL)")
    run_parser.add_argument("--llm-base-url", help="a real model's API base URL (TASK8_LLM_BASE_URL)")
    run_parser.add_argument("--methods", default=",".join(METHODS))
    run_parser.add_argument("--deadline", type=float, default=common.DEADLINE_SECONDS)
    run_parser.add_argument(
        "--output",
        type=Path,
        default=Path("results") / f"task8-{dt.datetime.now(dt.timezone.utc):%Y%m%dT%H%M%SZ}",
    )
    run_parser.add_argument("--resume", action="store_true", help="keep the complete runs already in --output")

    summarize_parser = commands.add_parser("summarize", help="summarize earlier runs")
    summarize_parser.add_argument("directories", type=Path, nargs="+")
    summarize_parser.add_argument("--output", type=Path, required=True)

    args = parser.parse_args()
    {"run": run, "summarize": summarize}[args.command](args)


if __name__ == "__main__":
    main()
