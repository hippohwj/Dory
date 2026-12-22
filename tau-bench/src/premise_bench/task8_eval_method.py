"""
One method of the Section 7 runs (task8_eval_compare) in this process:
hybrid-ol's open loop (task8_hybrid_ol.install(), from the TASK8_HYBRID_OL_*
variables, as task8_hybrid_ol_method), then task8_openai_agents' command
line with the arguments that follow (--variant NAME, the manifest, ...).
The program on the OpenAI Agents SDK is not changed: its run calls
task8_common.run_workers, which install() points at the open loop's.
From tau-bench/:

    TASK8_HYBRID_OL_RATE=0.0667 PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m premise_bench.task8_eval_method --variant dory-c2 \\
        --manifest manifest.json --run-id RUN --out results.json

TASK8_CLIENTS=N (1 by default) spreads the requests over N processes like
that one, so that no one Python process (one core) limits a method: client i
runs requests i, i + N, i + 2N... of the manifest's arrival order, each at
the time it has in the one plan, and TASK8_MAX_WORKERS (the requests in
flight, and the pools) is divided between them. This process then resets
the database once, starts the clients, releases them together when all are
ready, and writes one output: the clients' records, transactions and
workflows together, and the checks on the database after the last request.
The requests alone, without OLTP transactions beside them.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import runpy
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from premise_bench import task8_hybrid_ol

MODULE = "premise_bench.task8_openai_agents"
CLIENTS_ENV = "TASK8_CLIENTS"
READY = "[CLIENT READY]"


def clients_from_env(environ: Any = os.environ) -> int:
    text = environ.get(CLIENTS_ENV) or "1"
    if not text.isdigit() or int(text) < 1:
        raise ValueError(f"{CLIENTS_ENV}={text!r}: 1 or more processes")
    return int(text)


def value_of(argv: list[str], name: str) -> str | None:
    for i, arg in enumerate(argv):
        if arg == name and i + 1 < len(argv):
            return argv[i + 1]
        if arg.startswith(name + "="):
            return arg.split("=", 1)[1]
    return None


# ============================================================
# A client of several
# ============================================================

def told_release() -> float:
    """Say this client is ready, then the release (time.monotonic()) the parent answers with."""

    print(READY, flush=True)
    line = sys.stdin.readline()
    release = float(line) if line.strip() else 0.0
    if release <= time.monotonic():
        raise RuntimeError("a client was not told a release in the future")
    threading.Thread(target=end_with_parent, daemon=True).start()
    return release


def end_with_parent() -> None:
    """The parent holds this process's stdin open while it lives: without it the client ends too."""

    sys.stdin.read()
    os._exit(1)


def become_client(part: str) -> None:
    """This process is client I of N (part "I/N"): its share of the requests, on the database the parent reset."""

    from premise_bench import task8_common as common

    number, _, clients = part.partition("/")
    task8_hybrid_ol._client["part"] = (int(number), int(clients), told_release)
    common.prepare_business_database = lambda manifest: None
    method_cli = common.method_cli

    def unchecked(*args: Any, **kwargs: Any) -> None:
        # The parent checks the database once, after the last request of every client.
        common.business_check = lambda *a, **k: []
        common.consistency_check = lambda *a, **k: []
        method_cli(*args, **kwargs)

    common.method_cli = unchecked
    if common.MSSQL:
        from premise_bench import task8_mssql

        task8_mssql.enable_change_tracking = lambda database: []  # the parent's too


# ============================================================
# The parent of several
# ============================================================

def most_in_flight(records: list[dict[str, Any]]) -> int:
    now = most = 0
    for _, step in sorted([(r["start"], 1) for r in records] + [(r["end"], -1) for r in records]):
        now += step
        most = max(most, now)
    return most


def together(outputs: list[dict[str, Any]], manifest: dict[str, Any], cores: list[float]) -> dict[str, Any]:
    """One run's output from its clients': the first one's, with everything a request or a process adds put together."""

    order = {req["request_id"]: i for i, req in enumerate(manifest["requests"])}
    records = sorted((r for out in outputs for r in out["records"]), key=lambda r: order[r["request_id"]])
    late = [r["start"] - r["arrival"] for r in records]
    blocks = [out["hybrid_ol"] for out in outputs]
    ran = {r["request_id"] for r in records}
    return {
        **outputs[0],
        "records": records,
        "batch_seconds": max((r["end"] for r in records), default=0.0),
        "pools": [{"client": i, **pool} for i, out in enumerate(outputs) for pool in out["pools"]],
        "hybrid_ol": {
            **blocks[0],
            "requests": len(records),
            "max_in_flight": most_in_flight(records),
            "in_flight_limit": sum(b["in_flight_limit"] for b in blocks),
            "waited": sum(b["waited"] for b in blocks),
            "start_lag_seconds": {
                "mean": round(sum(late) / len(late), 6) if late else None,
                "max": round(max(late), 6) if late else None,
            },
            "clients": len(outputs),
            "client_cores": cores,
        },
        "transactions": sorted((t for out in outputs for t in out.get("transactions", [])), key=lambda t: t[0]),
        # A client lists its own requests' workflows, and None for the ones the others ran.
        "workflows": {
            request_id: next((out["workflows"].get(request_id) for out in outputs
                              if any(r["request_id"] == request_id for r in out["records"])), None)
            for request_id in order if request_id in ran
        },
    }


def system_database(result: dict[str, Any], run_id: str, variant: str, workflows: set[str] | None) -> dict[str, Any]:
    """The run's workflow records against the ones expected of it (task8_openai_agents.run's block); workflows None:
    a method without Dory, whose requests are their own records."""

    if workflows is None:
        expected = found = {r["request_id"] for r in result["records"]}
    else:
        expected = {
            f"task8-{variant}-{run_id}-{request_id}"
            for request_id, status in result["workflows"].items() if status != "NOT_STARTED"
        }
        found = workflows
    return {
        "expected": len(expected),
        "found": len(found),
        "missing": sorted(expected - found)[:10],
        "unexpected": sorted(found - expected)[:10],
    }


def client_command(part: str, argv: list[str], out: Path) -> list[str]:
    rest, skip = [], False
    for arg in argv:
        if skip:
            skip = False
        elif arg == "--out":
            skip = True
        elif not arg.startswith("--out="):
            rest.append(arg)
    return [sys.executable, "-u", "-m", "premise_bench.task8_eval_method", "--part", part, *rest, "--out", str(out)]


def run_clients(
    clients: int, argv: list[str], workers: int, command: Callable[[str, list[str], Path], list[str]] = client_command,
) -> tuple[list[dict[str, Any]], list[float]]:
    """The clients' outputs and the cores each used; they start together once every one is ready."""

    env = {**os.environ, "TASK8_MAX_WORKERS": str(math.ceil(workers / clients))}
    env.pop(CLIENTS_ENV, None)
    processes: list[subprocess.Popen[str]] = []
    readers: list[threading.Thread] = []
    ready = [threading.Event() for _ in range(clients)]

    def read(number: int, lines: Any) -> None:
        for line in lines:
            if line.strip() == READY:
                ready[number].set()
            else:
                print(f"[client {number}] {line}", end="", flush=True)

    with tempfile.TemporaryDirectory(prefix="task8-clients-") as directory:
        outs = [Path(directory) / f"client-{i}.json" for i in range(clients)]
        try:
            for i in range(clients):
                processes.append(subprocess.Popen(
                    command(f"{i}/{clients}", argv, outs[i]), env=env, stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                ))
                readers.append(threading.Thread(target=read, args=(i, processes[i].stdout), daemon=True))
                readers[i].start()
            until = time.monotonic() + 180
            for i in range(clients):
                while not ready[i].wait(0.2):
                    if processes[i].poll() is not None or time.monotonic() > until:
                        raise SystemExit(f"client {i} did not get ready (exit {processes[i].poll()})")
            release = time.monotonic() + 1.0
            for process in processes:
                process.stdin.write(f"{release!r}\n")
                process.stdin.flush()
            seconds = []
            for i, process in enumerate(processes):
                _, status, usage = os.wait4(process.pid, 0)
                process.returncode = os.waitstatus_to_exitcode(status)
                if process.returncode != 0:
                    raise SystemExit(f"client {i} ended with exit {process.returncode}")
                seconds.append(usage.ru_utime + usage.ru_stime)
            for reader in readers:
                reader.join()
        finally:
            for process in processes:
                if process.returncode is None and process.poll() is None:
                    process.kill()
                    process.wait()
        outputs = [json.loads(out.read_text()) for out in outs]
    took = max((out["batch_seconds"] for out in outputs), default=0.0) or 1.0
    return outputs, [round(s / took, 2) for s in seconds]


def parent(clients: int, argv: list[str]) -> None:
    from premise_bench import task8_common as common
    from premise_bench import task8_openai_agents as agents

    if value_of(argv, "--b-oltp") is not None:
        raise SystemExit(f"{CLIENTS_ENV}: the requests alone, without --b-oltp")
    if os.environ.get(task8_hybrid_ol.DURABILITY_ENV, "full") != "full":
        raise SystemExit(f"{CLIENTS_ENV}: not with relaxed durability")
    if common.LLM.backend == "real":
        raise SystemExit(f"{CLIENTS_ENV}: not with a real model, whose call cap is a process's")
    parser = argparse.ArgumentParser(description="One method of the Section 7 runs, over several client processes")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--deadline", type=float, default=common.DEADLINE_SECONDS)
    parser.add_argument("--variant", default=agents.VARIANTS[0])
    args = parser.parse_args(argv)
    manifest = json.loads(args.manifest.read_text())
    common.prepare_business_database(manifest)
    dory = agents.METHODS[args.variant] == "dory"
    if dory and common.MSSQL:
        from premise_bench import task8_mssql

        task8_mssql.enable_change_tracking(common.TASK8_DATABASE)
    if dory:
        # Dory's own tables, once: clients that make them in the same moment fail each other (CREATE SCHEMA IF NOT
        # EXISTS is not safe against a concurrent one).
        from dory import migrate

        migrate(common.database_url(common.TASK8_DATABASE))
    outputs, cores = run_clients(clients, argv, common.MAX_WORKERS)
    result = together(outputs, manifest, cores)
    result["system_database"] = system_database(
        result, args.run_id, args.variant, set(agents.workflow_budgets()) if dory else None
    )
    result["business_check"] = common.business_check(common.TASK8_DATABASE, manifest, result["records"], held=None)
    result["consistency_check"] = agents.consistency_check(common.TASK8_DATABASE, result["records"])
    args.out.write_text(json.dumps(result, indent=2, default=str))
    outcomes = Counter(r["outcome"] for r in result["records"])
    print(
        f"{args.variant} {args.run_id}: {len(result['records'])} requests over {clients} clients "
        f"({', '.join(f'{o} {n}' for o, n in sorted(outcomes.items()))}), batch {result['batch_seconds']:.2f} s, "
        f"business problems {len(result['business_check'])}, inconsistent {len(result['consistency_check'])}, "
        f"client cores {cores}"
    )


def main() -> None:
    argv = sys.argv[1:]
    part = None
    if argv and argv[0] == "--part":
        part, argv = argv[1], argv[2:]
    try:
        clients = clients_from_env()
        if part is None and clients > 1:
            return parent(clients, argv)
        task8_hybrid_ol.install()
        if part is not None:
            become_client(part)
    except ValueError as e:
        raise SystemExit(str(e))
    sys.argv = [MODULE, *argv]
    runpy.run_module(MODULE, run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
