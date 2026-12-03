"""
hybrid-ol's runner: the four methods on the hybrid Task 8 with both loads
open loop, sent at a fixed rate (task8_hybrid_ol), built on task8_compare's
functions. For each
seed and configuration one manifest (task8_common.make_manifest, task
8's own) serves every method; each method runs in a process of its own
through task8_hybrid_ol_method (which installs the family, the agents'
arrival rate from TASK8_HYBRID_OL_RATE, and runs the method's unchanged
module), in the order task8_compare would run it. No task 8 file changes,
and task8_compare's b_oltp stages (the closed loop) run as before.

A configuration is (workers, policy, d, rate):

    --workers, --requests-per-worker   the manifest: workers x requests per worker
                                       requests (at most 48, since every request
                                       may be in flight); no worker runs them
    --arrival-rate R[,R...]            the requests arrive at a fixed rate, R a
                                       second: one every 1 / R seconds
    --oltp-streams T                   the OLTP arrival streams (default: as many
                                       as --workers), which send in turn, each
    --oltp-think S                     one transaction every S seconds (default
                                       15): a fixed T / S transactions a second,
                                       one every S / T seconds, with b_oltp's
                                       default mix
    --policies, --reasoning-seconds, --seeds, --methods, --deadline, --llm,
    --llm-model, --llm-base-url, --resume     as task8_compare's

The stages carry the hybrid's settings (3 requests per worker, d 5 s, a
300 s deadline counted from a request's arrival, think 15 s, seed 0) and
a rate of workers / 20 s, the time a request takes without conflicts at
d 5 s, so that without conflicts about `workers` requests are in flight:

    hybrid-ol-smoke   8 x 3 requests, private, 0.4 requests/s (one every
                      2.5 s), 8 streams (32 transactions a minute)
    hybrid-ol-skew    16 x 3 requests, 0.8 requests/s (one every 1.25 s),
                      16 streams (64 transactions a minute),
                      hotspot:0, 0.25, 0.5, 0.75, 0.9 and 1

A real model takes about 7 s a request (gpt-4o), so its runs give the
rate themselves (--llm real --reasoning-seconds 0 --arrival-rate 2.3).
From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m premise_bench.task8_hybrid_ol_compare run --stage hybrid-ol-skew \\
        --output results/task8-hybrid-ol-skew

    python -m premise_bench.task8_hybrid_ol_compare summarize DIRECTORY... --output OUT

The output directory is task8_compare's: config.json, manifests/, runs/
(each run's output and, as <name>.b_oltp_events.jsonl.gz, every OLTP
arrival's event), logs/, runs.jsonl, requests.jsonl, model_calls.jsonl,
summary.md and sweep.csv. Keys are task8_compare's with the rate, the
streams and the think time, before the model's suffix:
w16-h0.9-d5-a0.8-t16-k15 (w16: the manifest of 16 workers). A run line is
task8_compare's line of a run with b_oltp, with hybrid_ol (rate, streams,
think, the most requests in flight, the last arrival, how late requests
started) and oltp_open (the OLTP summary's `open`: offered, unfinished,
latency, queues, lag); a request line also has arrival and arrival_rate,
and its latency counts from the arrival. A run is valid as a run with
b_oltp is (a timed-out request does not make it invalid, b_oltp_check
must pass), and when it ran open loop at the rate, streams and think
asked for. --resume keeps the complete runs and runs the rest.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import datetime as dt
import json
from pathlib import Path
from typing import Any, Iterator

from premise_bench import task8_common as common
from premise_bench import task8_compare as compare
from premise_bench import task8_hybrid_ol as hybrid_ol
from premise_bench.task8_b_oltp import DEFAULT_MIX

# method -> (module, its command-line arguments): every method through the launcher.
METHODS: dict[str, tuple[str, list[str]]] = {
    "plain": ("premise_bench.task8_hybrid_ol_method", ["--method", "plain"]),
    "long-ssi": ("premise_bench.task8_hybrid_ol_method", ["--method", "long-ssi"]),
    "dory": ("premise_bench.task8_hybrid_ol_method", ["--method", "dory", "--variant", "dory"]),
    "dory-facts": ("premise_bench.task8_hybrid_ol_method", ["--method", "dory-facts", "--variant", "dory-facts"]),
}

# What the stages share with the hybrid's closed-loop stages (task8_compare.B_OLTP_FIXED) and its think time.
FIXED = {"reasoning_seconds": [5.0], "seeds": [0], "requests_per_worker": 3, "deadline": 300.0, "oltp_think": 15.0}
STAGES: dict[str, dict[str, Any]] = {
    "hybrid-ol-smoke": {
        "workers": [8], "policies": ["private"], "arrival_rates": [0.4], "oltp_streams": 8, **FIXED,
    },
    "hybrid-ol-skew": {
        "workers": [16],
        "policies": ["hotspot:0", "hotspot:0.25", "hotspot:0.5", "hotspot:0.75", "hotspot:0.9", "hotspot:1"],
        "arrival_rates": [0.8], "oltp_streams": 16, **FIXED,
    },
}
DEFAULT_THINK = 15.0


def config_key(workers: int, policy: str, d: float, rate: float, streams: int, think: float, backend: str) -> str:
    """task8_compare's key with the rate, the streams and the think time before the model's suffix."""

    key = f"{compare.config_key(workers, policy, d)}-a{rate:g}-t{streams}-k{think:g}"
    return key if backend == "scripted" else f"{key}-{backend}"


@contextlib.contextmanager
def launcher_methods() -> Iterator[None]:
    """task8_compare.run_method starting the methods through task8_hybrid_ol_method, in this process only."""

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

    rates = args.arrival_rate
    if rates is None and "arrival_rates" in stage:
        rates = ",".join(str(r) for r in stage["arrival_rates"])
    return argparse.Namespace(
        stage=None,
        workers=joined("workers"),
        policies=joined("policies"),
        reasoning_seconds=joined("reasoning_seconds"),
        seeds=joined("seeds"),
        requests_per_worker=args.requests_per_worker or stage.get("requests_per_worker", 3),
        methods=args.methods,
        calls=4,
        llm=args.llm,
        llm_model=args.llm_model,
        llm_base_url=args.llm_base_url,
        b_oltp_ratio=None,
        b_oltp_think=None,
        arrival_rates=rates,
        oltp_streams=args.oltp_streams if args.oltp_streams is not None else stage.get("oltp_streams"),
        oltp_think=args.oltp_think if args.oltp_think is not None else stage.get("oltp_think", DEFAULT_THINK),
        deadline=args.deadline if args.deadline is not None else stage.get("deadline", common.DEADLINE_SECONDS),
    )


def matrix(args: argparse.Namespace) -> dict[str, Any]:
    """task8_compare's matrix with the arrival rates and the OLTP streams (None: as many as workers)."""

    with launcher_methods():  # the methods' names are checked against this family's
        chosen = compare.matrix(args)
    if not args.arrival_rates:
        raise SystemExit("give --stage or --arrival-rate: the requests' arrival rate, requests a second")
    try:
        rates = [hybrid_ol.check_rate(r) for r in str(args.arrival_rates).split(",")]
    except ValueError as e:
        raise SystemExit(f"--arrival-rate: {e}")
    for workers in chosen["workers"]:
        count = workers * chosen["requests_per_worker"]
        if count > common.MAX_WORKERS:
            raise SystemExit(
                f"{workers} workers x {chosen['requests_per_worker']} requests: an open-loop run has at most "
                f"{common.MAX_WORKERS} requests, which the pools are sized for"
            )
    streams, think = args.oltp_streams, args.oltp_think
    if streams is not None and streams < 1:
        raise SystemExit(f"--oltp-streams {streams}: 1 or more")
    if think is None or think <= 0:
        raise SystemExit(f"--oltp-think {think}: a positive time between a stream's transactions, s")
    return {
        **chosen,
        "arrival_rates": rates,
        "oltp": {"streams": streams, "think": float(think), "mix": dict(DEFAULT_MIX)},
    }


def streams_of(oltp: dict[str, Any], workers: int) -> int:
    return oltp["streams"] if oltp["streams"] is not None else workers


def oltp_spec(oltp: dict[str, Any], workers: int) -> dict[str, Any]:
    """The method process's --b-oltp: the streams as threads, the think time and the mix."""

    return {"threads": streams_of(oltp, workers), "think": oltp["think"], "mix": oltp["mix"]}


# ============================================================
# Lines
# ============================================================

def run_line(
    method: str,
    run_id: str,
    workers: int,
    policy: str,
    d: float,
    seed: int,
    manifest: dict[str, Any],
    ran: dict[str, Any],
    llm: dict[str, Any] | None,
    key: str,
    rate: float,
    spec: dict[str, Any],
) -> dict[str, Any]:
    """task8_compare's line of a run with b_oltp, with this configuration's key, hybrid_ol, oltp_open and the family's checks."""

    line = compare.run_line(
        method, run_id, workers, policy, d, seed, manifest, ran, 4, llm,
        {"ratio": spec["threads"] / workers, **spec},
    )
    problems = list(line["problems"])
    block: dict[str, Any] = {"rate": rate, "streams": spec["threads"], "think": spec["think"]}
    opened = None
    result = ran["result"]
    if result is not None:
        ran_open = result.get("hybrid_ol")
        if ran_open is None:
            problems.append("the run's requests did not arrive open loop")
        else:
            if ran_open["rate"] != rate:
                problems.append(f"the run's arrival rate ({ran_open['rate']:g}) is not the one asked for ({rate:g})")
            block.update({k: v for k, v in ran_open.items() if k != "rate"})
        opened = (result.get("b_oltp") or {}).get("open")
        if opened is None:
            problems.append("the run's OLTP transactions did not arrive open loop")
    ordered: dict[str, Any] = {}
    for name, value in line.items():
        ordered[name] = value
        if name == "reasoning_seconds":
            ordered["hybrid_ol"] = block
        if name == "b_oltp_check":
            ordered["oltp_open"] = opened
    ordered["config"] = key
    ordered["problems"] = problems
    ordered["valid"] = not problems
    return ordered


def request_lines(line: dict[str, Any], result: dict[str, Any]) -> list[dict[str, Any]]:
    return [{**l, "arrival_rate": line["hybrid_ol"]["rate"]} for l in compare.request_lines(line, result)]


def done_key(line: dict[str, Any]) -> tuple:
    block = line["hybrid_ol"]
    return (line["method"], line["workers"], line["policy"], line["reasoning_seconds"], line["seed"],
            block["rate"], block["streams"], block["think"])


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
        for name in ("requests_per_worker", "llm", "oltp"):
            if config.get(name) != chosen.get(name):
                raise SystemExit(f"{output} was run with {name} {config.get(name)}, not {chosen.get(name)}")
    llm = chosen.get("llm")
    backend = llm["backend"] if llm else "scripted"
    oltp = chosen["oltp"]
    deadline = given.deadline
    llm_env = compare.llm_environment(given)
    for sub in ("manifests", "runs", "logs"):
        (output / sub).mkdir(parents=True, exist_ok=True)

    built = common.build_template()
    print(f"{common.TASK8_TEMPLATE}: {'built' if built else 'kept'}", flush=True)
    server = common.server_settings()
    # Every request may be in flight, and every requested row has a connection of its own.
    most = max(chosen["workers"]) * chosen["requests_per_worker"]
    needed = common.required_connections(most) + most
    if int(server["max_connections"]) < needed:
        raise SystemExit(f"max_connections {server['max_connections']} < {needed}")

    keys = [
        (workers, policy, d, rate)
        for workers in chosen["workers"]
        for policy in chosen["policies"]
        for d in chosen["reasoning_seconds"]
        for rate in chosen["arrival_rates"]
    ]

    def key_of(workers: int, policy: str, d: float, rate: float) -> str:
        return config_key(workers, policy, d, rate, streams_of(oltp, workers), oltp["think"], backend)

    orders = {
        f"{key_of(*key)}-s{seed}": compare.method_order(chosen["methods"], key_of(*key), seed)
        for seed in chosen["seeds"]
        for key in keys
    }
    config.update({
        **chosen,
        "stage": args.stage,
        "deadline_seconds": deadline,
        "orders": {**config.get("orders", {}), **orders},
        "server": server,
        "versions": common.versions(),
        "pool_size": common.POOL_SIZE,
    })
    config_path.write_text(json.dumps(config, indent=2))

    kept = compare.kept_runs(output) if args.resume else []
    done = {done_key(l) for l in kept}
    # Start the three files again from the kept runs.
    files = {name: open(output / name, "w") for name in ("runs.jsonl", "requests.jsonl", "model_calls.jsonl")}
    try:
        for line in kept:
            files["runs.jsonl"].write(json.dumps(line) + "\n")
            result = compare.load_result(output, line)
            for l in request_lines(line, result):
                files["requests.jsonl"].write(json.dumps(l) + "\n")
            for l in compare.model_call_lines(line, result):
                files["model_calls.jsonl"].write(json.dumps(l) + "\n")
        for f in files.values():
            f.flush()

        lines = list(kept)
        for seed in chosen["seeds"]:
            for workers, policy, d, rate in keys:
                key = key_of(workers, policy, d, rate)
                spec = oltp_spec(oltp, workers)
                manifest = common.make_manifest(workers, policy, seed, chosen["requests_per_worker"])
                manifest_path = output / "manifests" / f"{key}-s{seed}.json"
                manifest_path.write_text(json.dumps(manifest, indent=2))
                env = {**llm_env, hybrid_ol.RATE_ENV: repr(rate)}
                # A run lasts until its last arrival's request ends.
                timeout = max(hybrid_ol.arrivals(manifest, rate).values()) + 4 * deadline + 600
                for method in orders[f"{key}-s{seed}"]:
                    if (method, workers, policy, d, seed, rate, spec["threads"], spec["think"]) in done:
                        continue
                    run_id = compare.new_run_id(key, seed)
                    print(f"{method} {key} seed {seed} ({run_id})", flush=True)
                    with launcher_methods():
                        ran = compare.run_method(
                            method, manifest_path, run_id, d, output, timeout, deadline, 4, env, spec
                        )
                    line = run_line(method, run_id, workers, policy, d, seed, manifest, ran, llm, key, rate, spec)
                    files["runs.jsonl"].write(json.dumps(line) + "\n")
                    if ran["result"] is not None:
                        for l in request_lines(line, ran["result"]):
                            files["requests.jsonl"].write(json.dumps(l) + "\n")
                        for l in compare.model_call_lines(line, ran["result"]):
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
    report = compare.run_report(line)
    opened, block = line.get("oltp_open"), line["hybrid_ol"]
    if not opened or "max_in_flight" not in block:
        return report
    return (
        f"{report}; in flight at most {block['max_in_flight']}, OLTP offered {opened['offered_tpm']:.0f} tpm, "
        f"unfinished {opened['unfinished']}, latency mean {opened['latency_ms']['mean']} ms"
    )


# ============================================================
# Summaries
# ============================================================

def read_requests(directories: list[Path]) -> list[dict[str, Any]]:
    """Each directory's requests.jsonl; where it is left out, the same lines rebuilt from runs.jsonl and runs/."""

    requests = []
    for directory in directories:
        path = directory / "requests.jsonl"
        if path.exists():
            requests += [json.loads(text) for text in path.read_text().splitlines()]
            continue
        for text in (directory / "runs.jsonl").read_text().splitlines():
            line = json.loads(text)
            if (directory / "runs" / f"{line['method']}-{line['run_id']}.json.gz").exists():
                requests += request_lines(line, compare.load_result(directory, line))
    return requests


COLUMNS = [
    ("method", "method"), ("requests_per_run", "requests"), ("policy", "policy"), ("reasoning_seconds", "d"),
    ("llm_label", "llm"), ("arrival_rate", "rate /s"), ("valid_runs", "valid / runs"), ("booked", "booked"),
    ("not_booked", "not booked"), ("timed_out", "timed out"), ("agent_error", "agent errors"),
    ("batch_s", "batch s"), ("max_in_flight", "in flight max"), ("latency_all_mean_s", "latency avg s"),
    ("latency_all_p95_s", "p95 s"), ("reasoning_per_request", "reasoning / req"),
    ("db_step_executions_per_request", "db steps / req"), ("serialization_failures", "40001s"),
    ("consistent_share", "consistent"),
]
OLTP_COLUMNS = [
    ("method", "method"), ("policy", "policy"), ("arrival_rate", "rate /s"), ("oltp_streams", "streams"),
    ("b_oltp_think", "think"), ("oltp_offered_tpm", "offered tpm"), ("b_oltp_tpm", "done tpm"),
    ("oltp_unfinished", "unfinished"), ("oltp_latency_mean_ms", "latency avg ms"),
    ("oltp_latency_p95_ms", "p95 ms"), ("oltp_queue_mean_ms", "queue avg ms"), ("oltp_queue_max", "queue max"),
    ("b_oltp_failed", "failed"), ("b_oltp_skipped", "skipped"), ("stale_fare", "stale fare"),
    ("hot_lambda_d", "hot λd"), ("oltp_lag_max_ms", "lag max ms"),
]
DORY_COLUMNS = [
    ("method", "method"), ("policy", "policy"), ("arrival_rate", "rate /s"),
    ("dory_validates_per_request", "validates / req"), ("dory_conflicts_per_request", "conflicts / req"),
    ("dory_conflicts_unchanged_per_request", "unchanged"), ("dory_deviations_per_request", "deviations / req"),
    ("dory_repairs_per_request", "repairs / req"), ("dory_reasoning_reused_per_request", "reused / req"),
    ("dory_max_step_executions", "max step executions"),
]


def metrics(runs: list[dict[str, Any]], requests: list[dict[str, Any]]) -> dict[str, Any]:
    """task8_compare's metrics of one method at one configuration, and the open loop's."""

    row = compare.metrics(runs, requests)
    first = runs[0]["hybrid_ol"]
    row["arrival_rate"] = first["rate"]
    row["oltp_streams"] = first["streams"]
    row["requests_per_run"] = row["requests"] // len(runs) if row["requests"] % len(runs) == 0 else None
    row["max_in_flight"] = max((r["hybrid_ol"]["max_in_flight"] for r in runs if "max_in_flight" in r["hybrid_ol"]),
                               default=None)
    # Every request, also one that timed out (which then ran for its deadline) or failed.
    latencies = [r["latency"] for r in requests]
    row["latency_all_mean_s"] = compare.rounded(compare.mean(latencies))
    row["latency_all_p95_s"] = compare.rounded(compare.quantile(latencies, 0.95))
    row["start_lag_max_s"] = compare.rounded(max(
        (r["hybrid_ol"]["start_lag_seconds"]["max"] for r in runs if "start_lag_seconds" in r["hybrid_ol"]),
        default=None,
    ), 3)
    opened = [r["oltp_open"] for r in runs if r.get("oltp_open")]

    def over_runs(*path: str) -> float | None:
        values = []
        for block in opened:
            value: Any = block
            for name in path:
                value = value[name]
            if value is not None:
                values.append(value)
        return compare.mean(values)

    row["oltp_offered"] = sum(o["offered"] for o in opened)
    row["oltp_offered_tpm"] = compare.rounded(over_runs("offered_tpm"), 1)
    row["oltp_unfinished"] = sum(o["unfinished"] for o in opened)
    row["oltp_latency_mean_ms"] = compare.rounded(over_runs("latency_ms", "mean"), 1)
    row["oltp_latency_p95_ms"] = compare.rounded(over_runs("latency_ms", "p95"), 1)
    row["oltp_queue_mean_ms"] = compare.rounded(over_runs("queue_ms", "mean"), 1)
    row["oltp_queue_p95_ms"] = compare.rounded(over_runs("queue_ms", "p95"), 1)
    row["oltp_queue_max"] = max((o["queue_max"] for o in opened), default=None)
    row["oltp_lag_max_ms"] = compare.rounded(max(
        (o["lag_ms"]["max"] for o in opened if o["lag_ms"]["max"] is not None), default=None
    ), 1)
    return row


def write_summary(runs: list[dict[str, Any]], requests: list[dict[str, Any]], output: Path) -> str:
    """summary.md and sweep.csv: per configuration and method, the requests' table, the OLTP table and Dory's."""

    groups: dict[tuple, list[dict[str, Any]]] = {}
    for run in runs:
        block = run["hybrid_ol"]
        groups.setdefault(
            (run["workers"], run["policy"], run["reasoning_seconds"], compare.llm_label(run),
             block["rate"], block["streams"], block["think"], run["method"]), []
        ).append(run)
    order = {m: i for i, m in enumerate(METHODS)}
    rows = []
    for key in sorted(groups, key=lambda k: (*k[:-1], order.get(k[-1], 99))):
        ids = {r["run_id"] for r in groups[key]}
        row = metrics(groups[key], [r for r in requests if r["run_id"] in ids and r["method"] == key[-1]])
        row["llm_label"] = compare.llm_label(row)
        rows.append(row)
    if not rows:
        return "no runs"

    fields = list(dict.fromkeys(k for row in rows for k in row if k != "llm_label"))
    with open(output / "sweep.csv", "w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    # The llm and agent-error columns appear only when a run with a model is summarized.
    llm_shown = any("llm" in row for row in rows)
    columns = [c for c in COLUMNS if llm_shown or c[0] not in ("llm_label", "agent_error")]

    def cell(row: dict[str, Any], key: str) -> str:
        if key == "valid_runs":
            return f"{row['valid_runs']} / {row['runs']}"
        value = row.get(key)
        return "" if value is None else str(value)

    def table(shown: list[tuple[str, str]], of: list[dict[str, Any]]) -> list[str]:
        return [
            "| " + " | ".join(title for _, title in shown) + " |",
            "|" + "---|" * len(shown),
            *("| " + " | ".join(cell(row, key) for key, _ in shown) + " |" for row in of),
            "",
        ]

    lines = table(columns, rows) + table(OLTP_COLUMNS, rows)
    dory_rows = [r for r in rows if "dory_validates_per_request" in r]
    if dory_rows:
        lines += table(DORY_COLUMNS, dory_rows)
    invalid = [r for r in runs if not r["valid"]]
    if invalid:
        lines += ["Invalid runs:", ""]
        lines += [f"- {r['method']} {r['run_id']}: {'; '.join(r['problems'])}" for r in invalid]
        lines.append("")
    lines += [
        "Both loads are open loop, sent at a fixed rate. requests: the requests of a run, which arrive "
        "rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running; in flight "
        "max: the most that ran at once. booked, not booked (rejected, agent errors, failed, timed out) "
        "and timed out count requests; a timed-out request does not make a run invalid. batch s: the "
        "release to the last request's end, the arrivals' time included. latency: every request, from "
        "its arrival to its end, retries and waits included; a timed-out one ran for its deadline, "
        "which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is "
        "not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the "
        "share of booked requests whose search saw the inventory and the price their booking changed.",
        "",
        "OLTP: streams arrival streams that send in turn, each one transaction every think seconds, so one "
        "arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: "
        "transactions that arrived per minute; done tpm: "
        "those that ran, per minute; unfinished: those still queued behind their row's transaction "
        "when the last request ended (not executed). latency: every arrival, from its planned arrival "
        "to its end, the queue, lock waits and retries included; an unfinished one counts with the "
        "time it had waited. queue: the time from arrival to the transaction's begin; queue max: the "
        "most transactions of one row in the system when another arrived. failed: still failing after "
        "their retries; skipped: holds that found no two seats; stale fare: requests plain's booking "
        "rejected because the price changed after its search. hot λd: committed OLTP writes per second "
        "on the hottest row times d. lag max ms: the latest a transaction was handed to its row after "
        "its planned arrival (inside its latency).",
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


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="hybrid-ol: the four methods on the hybrid Task 8 with both loads open loop")
    commands = parser.add_subparsers(dest="command", required=True)

    run_parser = commands.add_parser("run", help="run a stage or a matrix")
    run_parser.add_argument("--stage", choices=sorted(STAGES))
    run_parser.add_argument("--workers", help="comma-separated; with --requests-per-worker, the manifest's size")
    run_parser.add_argument("--policies", help="comma-separated, e.g. hotspot:0,hotspot:1")
    run_parser.add_argument("--reasoning-seconds", help="comma-separated d values (real: 0, the model's time)")
    run_parser.add_argument("--seeds", help="comma-separated")
    run_parser.add_argument("--requests-per-worker", type=int,
                            help="requests per worker in the manifest (default 3); workers x this is at most "
                                 f"{common.MAX_WORKERS}")
    run_parser.add_argument("--arrival-rate", metavar="R[,R...]",
                            help="the requests' fixed arrival rate, requests a second (one every 1 / R "
                                 "seconds), comma-separated")
    run_parser.add_argument("--oltp-streams", type=int, metavar="T",
                            help="OLTP arrival streams (default: the stage's, else as many as workers)")
    run_parser.add_argument("--oltp-think", type=float, metavar="SECONDS",
                            help=f"time between a stream's transactions (default {DEFAULT_THINK:g}); the "
                                 "streams send in turn, streams / SECONDS transactions a second")
    run_parser.add_argument("--llm", choices=common.LLM_BACKENDS,
                            help="the model behind the reasoning calls: scripted (the default, or "
                                 "TASK8_LLM), fake (dory.FakeLLMServer) or real")
    run_parser.add_argument("--llm-model", help="the model's name (TASK8_LLM_MODEL)")
    run_parser.add_argument("--llm-base-url", help="a real model's API base URL (TASK8_LLM_BASE_URL)")
    run_parser.add_argument("--methods", default=",".join(METHODS))
    run_parser.add_argument("--deadline", type=float,
                            help="each request's deadline in seconds, from its arrival "
                                 f"(default {common.DEADLINE_SECONDS:g}, or the stage's)")
    run_parser.add_argument(
        "--output",
        type=Path,
        default=Path("results") / f"task8-hybrid-ol-{dt.datetime.now(dt.timezone.utc):%Y%m%dT%H%M%SZ}",
    )
    run_parser.add_argument("--resume", action="store_true", help="keep the complete runs already in --output")

    summarize_parser = commands.add_parser("summarize", help="summarize earlier runs")
    summarize_parser.add_argument("directories", type=Path, nargs="+")
    summarize_parser.add_argument("--output", type=Path, required=True)
    return parser


def main() -> None:
    args = make_parser().parse_args()
    {"run": run, "summarize": summarize}[args.command](args)


if __name__ == "__main__":
    main()
