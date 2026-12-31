"""
Figure 8's ablation on the OpenAI Agents SDK (E7 of the Section 7 runs): its
runner, on the functions of task8_compare, which does not change. A run is one line
(task8_openai_agents_ablation.LINES: ssi, base, repair, reduction, full;
OTHERS with --lines) at one a (2, 4, 6 or 8 model calls after the search) in a process
of its own, on PostgreSQL. Every model call is answered by the LLM replay:
the scripted answer, held to a latency drawn from real gpt-4o calls of its
class (--sampled-latency FILE, results/eval-calibration-gpt-4o/
history-from-task8.json).

Stages:

    eval-ablation        60 runs: 16 workers x 2 tasks, hotspot:0.9, no OLTP
                         transactions beside them, a 300 s deadline; every
                         line at every a with seeds 0-2
    eval-ablation-smoke  the five lines at a = 2 and 8, 4 workers x 1 task
                         (10 runs), to check a machine

With --arrivals-per-min R the same tasks arrive one by one, R a minute, whatever
else is running, in place of 16 workers that begin at once: beside those a
commit makes every other task on the date begin its search again at the same
moment, so that the next commit always finds them at their last calls.

--lines runs other lines: Figure 8 has ssi,base,repair,pushdown,early. Order: seed by seed, a by a;
the lines of one seed and a run one after the other on one manifest, backward
on an odd seed.

A run is valid when task8_compare's checks pass (a task timed out is an
outcome, not a reason) and it ran as asked: K = 7, the line's settings and
instructions, Dory's own record of repair_mode and early_validation, the
calibration, the relaxed durability, every booking's seats and fare what the
agent read, and the reply's amount the charge. A valid run in which one of
the commit probe's transactions took more than STALL_SECONDS is stalled: the
database's commits stood still for a while, whatever the line. It is made
again, up to MAX_TRIES in all, and its data stay; the summary uses a
configuration's first run that is not stalled, else the one whose slowest
probe commit was the shortest, and lists every run with the reason it is not
used. A run without output stops the series.

Output, in --output: config.json, manifests/, runs/ and logs/ (a run's whole
output), runs.jsonl, requests.jsonl and model_calls.jsonl (every run made,
appended), then summary.md, sweep.csv (a row per condition, a and line: what
the figure draws), runs.csv (a row per run) and pairs.csv (each step of the
stack over the seeds both lines ran). --resume keeps the runs already there
and makes the missing ones, those without a valid run included. plan prints
what a stage would run, without a database. From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m premise_bench.task8_openai_agents_ablation_compare run --stage eval-ablation \\
        --sampled-latency results/eval-calibration-gpt-4o/history-from-task8.json \\
        --output results/eval-ablation-pg
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import dataclasses
import gzip
import json
import os
import re
import statistics
from collections import Counter
from pathlib import Path
from typing import Any, Iterator, Sequence

from premise_bench import sampled_model
from premise_bench import task8_common as common
from premise_bench import task8_compare as compare
from premise_bench import task8_history as history
from premise_bench import task8_openai_agents_ablation as ablation
from premise_bench.task8_b_oltp import DEFAULT_MIX

LAUNCHER = "premise_bench.task8_openai_agents_ablation_method"
METHODS: dict[str, tuple[str, list[str]]] = {
    name: (LAUNCHER, ["--variant", line.variant]) for name, line in ablation.ALL_LINES.items()
}
ORDER = tuple(ablation.ALL_LINES)  # the figure's five bars, then pushdown, early, prefix

DEADLINE = 300.0  # seconds a task
MAX_TRIES = 3  # valid runs of one configuration at most: the first and two more when it stalled

MODEL_CALL_FIELDS = (*compare.MODEL_CALL_FIELDS, "cached_tokens", "rate_limited", "retry_wait_seconds")


@dataclasses.dataclass(frozen=True)
class Condition:
    """What every run of a stage shares: the agents' workers, policy and tasks, and b_oltp."""

    workers: int
    policy: str
    requests_per_worker: int = 2
    b_oltp_ratio: float = 0.0
    think: float | None = None
    price: str = "ladder"

    def b_oltp(self) -> dict[str, Any] | None:
        """task8_compare's run-line b_oltp settings (ratio, threads, think, mix; price in fine mode)."""

        if not self.b_oltp_ratio:
            return None
        return {
            "ratio": self.b_oltp_ratio,
            "threads": round(self.b_oltp_ratio * self.workers),
            "think": self.think,
            "mix": dict(DEFAULT_MIX),
            **({"price": "fine"} if self.price == "fine" else {}),
        }

    def key(self, d: float) -> str:
        """task8_compare's key without the model, then -pf for the fine grid: w16-h0.9-d0-r1-k28-pf."""

        key = compare.config_key(self.workers, self.policy, d, 4, "scripted", self.b_oltp_ratio, self.think)
        return f"{key}-pf" if self.b_oltp_ratio and self.price == "fine" else key


@dataclasses.dataclass(frozen=True)
class Run:
    """One run of a stage: a line at an a with a seed, under a condition."""

    line: str
    position: int
    seed: int
    condition: Condition

    def key(self, backend: str = "fake") -> str:
        """task8_compare's key of the condition, then a and the line: w16-h0.9-d0-a8-full-fake."""

        return f"{self.condition.key(0.0)}-a{self.position}-{self.line}-{backend}"

    def configuration(self) -> ablation.Configuration:
        return ablation.Configuration(self.position, self.line, arrivals_of(self.condition))


@dataclasses.dataclass(frozen=True)
class Arriving(Condition):
    """A condition whose tasks arrive at a rate: workers x requests_per_worker of them, one every 60 / rate seconds."""

    arrivals_per_min: float = 4.0

    def key(self, d: float) -> str:
        return f"{super().key(d)}-o{self.arrivals_per_min:g}"


def arrivals_of(condition: Condition) -> float | None:
    return getattr(condition, "arrivals_per_min", None)


SWEEP = Condition(16, "hotspot:0.9", 2)  # the agents only, no OLTP transactions beside them
SMOKE = Condition(4, "hotspot:0.9", 1)
SEEDS = (0, 1, 2)


def planned(stage: str, lines: Sequence[str] = tuple(ablation.LINES)) -> list[Run]:
    """A stage's runs in their order."""

    if stage == "eval-ablation-smoke":
        return [Run(line, a, 0, SMOKE) for a in (2, 8) for line in lines]
    return [
        Run(line, a, seed, SWEEP)
        for seed in SEEDS for a in ablation.POSITIONS for line in (reversed(lines) if seed % 2 else lines)
    ]


STAGES = ("eval-ablation", "eval-ablation-smoke")


def listed(text: str | None, kind: type, name: str, allowed: tuple[Any, ...] | None = None) -> tuple[Any, ...] | None:
    if text is None:
        return None
    try:
        values = tuple(kind(v) for v in text.split(","))
    except ValueError:
        raise SystemExit(f"--{name} {text!r}: comma-separated values")
    for value in values:
        if allowed is not None and value not in allowed:
            raise SystemExit(f"--{name}: {value!r} is not one of {', '.join(map(str, allowed))}")
    return values


def chosen_runs(args: argparse.Namespace) -> list[Run]:
    """The stage's runs, narrowed by --lines, --positions and --seeds, at --arrivals-per-min when given."""

    lines = listed(args.lines, str, "lines", ORDER)
    positions = listed(args.positions, int, "positions", ablation.POSITIONS)
    seeds = listed(args.seeds, int, "seeds")
    chosen = [
        run for run in planned(args.stage, lines or tuple(ablation.LINES))
        if (positions is None or run.position in positions)
        and (seeds is None or run.seed in seeds)
    ]
    if not chosen:
        raise SystemExit(f"nothing of {args.stage} is left to run")
    if args.arrivals_per_min is not None:
        chosen = [
            dataclasses.replace(run, condition=Arriving(
                **dataclasses.asdict(run.condition), arrivals_per_min=args.arrivals_per_min
            )) for run in chosen
        ]
    return chosen


# ============================================================
# b_oltp's events and the windows
# ============================================================

def events_path(output: Path, line: dict[str, Any]) -> Path:
    return output / "runs" / f"{line['method']}-{line['run_id']}.b_oltp_events.jsonl.gz"


def read_events(output: Path, line: dict[str, Any]) -> list[dict[str, Any]] | None:
    """A run's b_oltp transactions (None: it ran without b_oltp)."""

    path = events_path(output, line)
    if not line.get("b_oltp") or not path.exists():
        return None
    with gzip.open(path, "rt") as file:
        return [json.loads(text) for text in file]


def fare_changes(events: list[dict[str, Any]], row: str) -> list[dict[str, Any]]:
    """The committed price_change transactions on a row, in the order they committed."""

    changes = [
        e for e in events
        if e["kind"] == "price_change" and e["outcome"] == "committed" and e["row"] == row
    ]
    return sorted(changes, key=lambda e: e["end"])


def hot_row(manifest: dict[str, Any]) -> str:
    """The date most of the manifest's requests want (the hot row at hotspot:h)."""

    return Counter(req["date"] for req in manifest["requests"]).most_common(1)[0][0]


def hot_fare_rate(events: list[dict[str, Any]] | None, manifest: dict[str, Any], seconds: float | None) -> float | None:
    """The hot row's committed fare changes per second while b_oltp ran."""

    if events is None or not seconds:
        return None
    return round(len(fare_changes(events, hot_row(manifest))) / seconds, 6)


def window_fields(record: dict[str, Any], date: str, events: list[dict[str, Any]] | None) -> dict[str, Any]:
    """
    A request's measured exposure window (the record's window, from Dory's
    timeline) with the fare changes and seat holds b_oltp committed on its
    row inside it, and whether the fare came back to the value the search
    saw.
    """

    window = record.get("window")
    fields: dict[str, Any] = {
        "window_seconds": window["seconds"] if window else None,
        "search_missed": window["search_missed"] if window else None,
        "window_fare_changes": None,
        "window_fare_returned": None,
        "window_seat_holds": None,
    }
    if window is None or events is None:
        return fields
    inside = [e for e in fare_changes(events, date) if window["search_at"] < e["end"] <= window["commit_at"]]
    fields["window_fare_changes"] = len(inside)
    fields["window_fare_returned"] = bool(inside) and inside[0]["price_from"] == inside[-1]["price_to"]
    fields["window_seat_holds"] = sum(
        1 for e in events
        if e["kind"] == "seat_hold" and e["outcome"] == "committed" and e["row"] == date
        and window["search_at"] < e["end"] <= window["commit_at"]
    )
    return fields


# ============================================================
# A run and its line
# ============================================================

TIMED_OUT = re.compile(r"\d+ timed_out")
LINE_KEYS = ("stage", "agent", "line", "position", "condition", "injection", "history")

@contextlib.contextmanager
def launcher_methods() -> Iterator[None]:
    """task8_compare.run_method starting the lines through the launcher, in this process only."""

    saved = compare.METHODS
    compare.METHODS = METHODS
    try:
        yield
    finally:
        compare.METHODS = saved


def run_environment(llm_env: dict[str, str], run: Run) -> dict[str, str]:
    rate = arrivals_of(run.condition)
    given = {"position": run.position, "line": run.line, **({} if rate is None else {"arrivals_per_min": rate})}
    return {**llm_env, "TASK8_SDK_ABLATION": json.dumps(given)}


def expected_llm(llm: dict[str, Any]) -> dict[str, Any]:
    """The model record a run must show: this process's, with the family's prompts."""

    return {**llm, "prompt_sha256": history.prompt_sha256(ablation.HISTORY)}


def configuration_problems(run: Run, result: dict[str, Any], calibration: str) -> list[str]:
    """Where a run's own record is not what the run was to be."""

    config = run.configuration()
    problems = []
    if result.get("history") != ablation.HISTORY:
        problems.append(f"the run had history {result.get('history')}, not {ablation.HISTORY}")
    wanted = {**config.to_dict(), "instructions_sha256": ablation.instructions_sha256(config)}
    if result.get("ablation") != wanted:
        problems.append(f"the run's configuration {result.get('ablation')} is not {wanted}")
    limits = (result.get("launch") or {}).get("dory_limits") or {}
    for name, value in config.settings.dory_settings().items():
        if limits.get(name) != value:
            problems.append(f"Dory ran with {name} {limits.get(name)!r}, not {value!r}")
    if (result.get("sampled") or {}).get("sha256") != calibration:
        problems.append("the run's calibration is not the one asked for")
    if result["consistency_check"]:
        problems.append(f"{len(result['consistency_check'])} inconsistent bookings or replies")
    rate = config.arrivals_per_min
    if rate is not None:
        block = result.get("hybrid_ol") or {}
        if abs(60 * block.get("rate", 0.0) - rate) > 1e-6:
            problems.append(f"the tasks arrived at {block.get('rate')} a second, not {rate:g} a minute")
        if block.get("waited"):
            problems.append(f"{block['waited']} tasks waited for a worker")
    probe = result.get("commit_probe") or {}
    if probe.get("error") or not probe.get("commits"):
        problems.append(f"the commit probe: {probe.get('error') or 'no commit'}")
    if not run.condition.b_oltp_ratio and run.condition.policy == "private":
        # Every task has a date of its own and nothing else writes: what a step read cannot change.
        moved = sum(
            (r.get("dory") or {}).get(name, 0) for r in result["records"] for name in ("deviations", "early_misses")
        )
        if moved:
            problems.append(f"{moved} deviations though nothing the tasks read was written")
    return problems


def run_line(
    stage: str,
    run: Run,
    run_id: str,
    manifest: dict[str, Any],
    ran: dict[str, Any],
    llm: dict[str, Any],
    calibration: str,
    output: Path,
) -> dict[str, Any]:
    """task8_compare's run line with the ablation's fields and checks, and whether the run stalled."""

    line = compare.run_line(
        run.line, run_id, run.condition.workers, run.condition.policy, 0.0, run.seed, manifest, ran, 4,
        expected_llm(llm), run.condition.b_oltp(),
    )
    line.update({
        # The names metrics() reads; the agent is a ReAct agent.
        "stage": stage, "agent": "react", "line": run.line, "position": run.position,
        "condition": run.condition.key(0.0), "injection": None, "history": ablation.HISTORY,
        "config": run.key(llm["backend"]),
    })
    problems = [p for p in line["problems"] if not TIMED_OUT.fullmatch(p)]
    result = ran["result"]
    if result is not None:
        # task8_compare counts these for the lines it protects; configuration_problems does for every line here.
        problems = [p for p in problems if not p.endswith("inconsistent bookings")]
        problems += configuration_problems(run, result, calibration)
        events = read_events(output, line)
        line["hot_fare_changes_per_s"] = hot_fare_rate(
            events, manifest, (result.get("b_oltp") or {}).get("seconds")
        )
        line["commit_probe"] = result.get("commit_probe")
        if "hybrid_ol" in result:
            line["hybrid_ol"] = result["hybrid_ol"]
        line["replayed_dollars"] = round(
            sum((r.get("model_cost") or {}).get("dollars", 0.0) for r in result["records"]), 4
        )
    line["stalled"] = bool((line.get("commit_probe") or {}).get("stalled_commits"))
    line["problems"] = problems
    line["valid"] = not problems
    return line


def request_lines(line: dict[str, Any], result: dict[str, Any], output: Path) -> list[dict[str, Any]]:
    """task8_compare's request lines with the cell's fields and each request's window."""

    manifest = json.loads((output / "manifests" / f"{line['condition']}-s{line['seed']}.json").read_text())
    dates = {req["request_id"]: req["date"] for req in manifest["requests"]}
    events = read_events(output, line)
    records = {r["request_id"]: r for r in result["records"]}
    return [
        {**l, **{k: line[k] for k in LINE_KEYS},
         **window_fields(records[l["request_id"]], dates.get(l["request_id"]), events)}
        for l in compare.request_lines(line, result)
    ]


def model_call_lines(line: dict[str, Any], result: dict[str, Any]) -> list[dict[str, Any]]:
    """One line per reasoning execution: task8_compare's fields, cached tokens, 429s and retry waits."""

    keys = {k: line[k] for k in ("method", "run_id", "config", "line", "position", "seed")}
    return [
        {**keys, "request_id": record["request_id"], "stage": e["stage"],
         "start": e["start"], "seconds": e["seconds"],
         **{k: e[k] for k in MODEL_CALL_FIELDS if k in e}}
        for record in result["records"]
        for e in record["trace"]
        if e["kind"] == "reason"
    ]


def tries(lines: list[dict[str, Any]], key: str, seed: int) -> list[dict[str, Any]]:
    """The valid runs made of a configuration, in the order they were made."""

    return [line for line in lines if line["valid"] and (line["config"], line["seed"]) == (key, seed)]


def finished(lines: list[dict[str, Any]], key: str, seed: int) -> bool:
    """Whether a configuration needs no further run: one that did not stall, or MAX_TRIES that did."""

    made = tries(lines, key, seed)
    return any(not line["stalled"] for line in made) or len(made) >= MAX_TRIES


def used_runs(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    One run of each configuration and seed: the first valid one that did not
    stall, else the valid one whose slowest probe commit was the shortest.
    The choice looks at the database's commits only, never at the results.
    """

    used = []
    for key, seed in dict.fromkeys((line["config"], line["seed"]) for line in lines):
        made = tries(lines, key, seed)
        calm = [line for line in made if not line["stalled"]]
        if calm:
            used.append(calm[0])
        elif made:
            used.append(min(made, key=lambda line: line["commit_probe"]["max_seconds"]))
    return used


# ============================================================
# A stage
# ============================================================

RESUMED = ("stage", "llm", "deadline_seconds", "calibration_sha256")


def run(args: argparse.Namespace) -> None:
    chosen = chosen_runs(args)
    if not args.sampled_latency.is_file():
        raise SystemExit(f"--sampled-latency {args.sampled_latency}: no such file")
    try:
        calibration = sampled_model.load(args.sampled_latency)
    except ValueError as e:
        raise SystemExit(str(e))
    missing = set(ablation.stages(8)) - set(calibration.classes)
    if missing:
        raise SystemExit(f"--sampled-latency {args.sampled_latency} has no {', '.join(sorted(missing))}")
    if common.MSSQL:
        raise SystemExit("the ablation runs on PostgreSQL: unset TASK8_DATABASE_URL")
    # Read by every method process beside the variables run_environment gives it.
    os.environ["TASK8_SAMPLED_LATENCY"] = str(args.sampled_latency.resolve())
    llm_env = {"TASK8_LLM": "fake"}
    llm = common.llm_record(common.llm_settings(llm_env))
    output: Path = args.output
    if (output / "runs.jsonl").exists() and not args.resume:
        raise SystemExit(f"{output} holds runs; give --resume or another --output")
    config_path = output / "config.json"
    config = json.loads(config_path.read_text()) if config_path.exists() else {}
    now = {
        "stage": args.stage, "llm": llm, "deadline_seconds": args.deadline,
        "calibration_sha256": calibration.sha256,
    }
    for name in RESUMED if config else ():
        if config.get(name) != now[name]:
            raise SystemExit(f"{output} was run with {name} {config.get(name)}, not {now[name]}")
    for sub in ("manifests", "runs", "logs"):
        (output / sub).mkdir(parents=True, exist_ok=True)

    built = common.build_template()
    print(f"{common.TASK8_TEMPLATE}: {'built' if built else 'kept'}", flush=True)
    server = common.server_settings()
    needed = max(
        common.required_connections(run.condition.workers) + (run.condition.b_oltp() or {}).get("threads", 0) + 1
        for run in chosen
    )
    if int(server["max_connections"]) < needed:
        raise SystemExit(f"max_connections {server['max_connections']} < {needed}")
    config.update({
        **now,
        "calibration": args.sampled_latency.name,
        "conditions": {r.condition.key(0.0): dataclasses.asdict(r.condition) for r in chosen},
        "lines": {name: dataclasses.asdict(line) for name, line in ablation.ALL_LINES.items()},
        "history": ablation.HISTORY,
        "synchronous_commit": "off",
        "commit_probe": {"interval_seconds": ablation.PROBE_INTERVAL, "stall_seconds": ablation.STALL_SECONDS,
                         "max_tries": MAX_TRIES},
        "order": [f"{r.key(llm['backend'])}-s{r.seed}" for r in chosen],
        "server": server,
        "versions": common.versions(),
        "pool_size": common.POOL_SIZE,
    })
    config_path.write_text(json.dumps(config, indent=2))

    lines = read_runs([output]) if (output / "runs.jsonl").exists() else []
    stopped = None
    files = {name: open(output / name, "a") for name in ("runs.jsonl", "requests.jsonl", "model_calls.jsonl")}
    try:
        for i, one in enumerate(chosen, 1):
            key = one.key(llm["backend"])
            while not finished(lines, key, one.seed):
                line = make_run(args, one, llm, llm_env, calibration.sha256, output, files, f"{i}/{len(chosen)}")
                lines.append(line)
                if not line["complete"]:
                    stopped = f"{line['config']} seed {line['seed']}: {'; '.join(line['problems'])}"
                if not line["valid"]:
                    break  # made again by --resume, once the reason is known
            if stopped:
                break
    finally:
        for f in files.values():
            f.close()
    print(write_summary(lines, read_requests([output]), read_calls([output]), output))
    if stopped:
        raise SystemExit(f"stopped: {stopped}")
    left = [f"{r.key(llm['backend'])}-s{r.seed}" for r in chosen if not tries(lines, r.key(llm["backend"]), r.seed)]
    if left:
        raise SystemExit(f"{len(left)} configurations without a valid run (see the problems above): {', '.join(left)}")


def make_run(
    args: argparse.Namespace,
    one: Run,
    llm: dict[str, Any],
    llm_env: dict[str, str],
    calibration: str,
    output: Path,
    files: dict[str, Any],
    count: str,
) -> dict[str, Any]:
    """One run in a process of its own, written to the output's files: its line."""

    condition = one.condition
    path = output / "manifests" / f"{condition.key(0.0)}-s{one.seed}.json"
    manifest = history.make_manifest(
        ablation.HISTORY, condition.workers, condition.policy, one.seed, condition.requests_per_worker
    )
    path.write_text(json.dumps(manifest, indent=2))
    run_id = compare.new_run_id(one.key(llm["backend"]), one.seed)
    print(f"{count} {run_id}", flush=True)
    b_oltp = condition.b_oltp()
    spec = {k: v for k, v in b_oltp.items() if k != "ratio"} if b_oltp else None
    timeout = (condition.requests_per_worker + 1) * args.deadline + 600
    with launcher_methods():
        ran = compare.run_method(
            one.line, path, run_id, 0.0, output, timeout, args.deadline, 4, run_environment(llm_env, one), spec
        )
    line = run_line(args.stage, one, run_id, manifest, ran, llm, calibration, output)
    write_run(files, line, ran["result"], output)
    probe = line.get("commit_probe") or {}
    print(f"  {compare.run_report(line)}; slowest commit {probe.get('max_seconds')} s"
          f"{', STALLED' if line['stalled'] else ''}", flush=True)
    return line


def write_run(files: dict[str, Any], line: dict[str, Any], result: dict[str, Any] | None, output: Path) -> None:
    files["runs.jsonl"].write(json.dumps(line) + "\n")
    if result is not None:
        for l in request_lines(line, result, output):
            files["requests.jsonl"].write(json.dumps(l) + "\n")
        for l in model_call_lines(line, result):
            files["model_calls.jsonl"].write(json.dumps(l) + "\n")
    for f in files.values():
        f.flush()


# ============================================================
# Summaries
# ============================================================

def read_runs(directories: list[Path]) -> list[dict[str, Any]]:
    return [
        json.loads(text)
        for directory in directories
        for text in (directory / "runs.jsonl").read_text().splitlines()
    ]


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
                requests += request_lines(line, compare.load_result(directory, line), directory)
    return requests


def read_calls(directories: list[Path]) -> list[dict[str, Any]]:
    return [
        json.loads(text)
        for directory in directories
        if (directory / "model_calls.jsonl").exists()
        for text in (directory / "model_calls.jsonl").read_text().splitlines()
    ]


def injection_slug(run: dict[str, Any]) -> str:
    injection = run.get("injection")
    return f"{injection['point']}/{injection['write']}" if injection else ""


def per_request(requests: list[dict[str, Any]], name: str) -> float | None:
    return compare.rounded(compare.mean([(r.get("dory") or {}).get(name, 0) for r in requests]))


def latency_fields(requests: list[dict[str, Any]]) -> dict[str, Any]:
    """y over all tasks (a timed-out task counts as its latency, about the deadline) and over booked tasks."""

    every = [r["latency"] for r in requests]
    booked = [r["latency"] for r in requests if r["outcome"] == "booked"]
    by_task = {
        n: [r["latency"] for r in requests if r.get("task_number") == n]
        for n in sorted({r.get("task_number") for r in requests if r.get("task_number") is not None})
    }
    return {
        "latency_all_mean_s": compare.rounded(compare.mean(every)),
        "latency_all_p95_s": compare.rounded(compare.quantile(every, 0.95)),
        "latency_all_max_s": compare.rounded(max(every, default=None)),
        "latency_booked_mean_s": compare.rounded(compare.mean(booked)),
        # task_number counts from 0: task 1 is each worker's first.
        **{f"latency_task{n + 1}_mean_s": compare.rounded(compare.mean(v)) for n, v in by_task.items()},
    }


def metrics(runs: list[dict[str, Any]], requests: list[dict[str, Any]], calls: list[dict[str, Any]]) -> dict[str, Any]:
    """One cell of a condition over its runs: task8_compare's metrics and the ablation's."""

    first = runs[0]
    row: dict[str, Any] = {
        "condition": first["condition"],
        "injection": injection_slug(first),
        "agent": first["agent"],
        "line": first["line"],
        "position": first["position"],
        "seeds": ",".join(str(s) for s in sorted({r["seed"] for r in runs})),
        **compare.metrics(runs, requests),
        **latency_fields(requests),
    }
    for name in ("reasoning_first_runs", "reasoning_reruns", "reasoning_reused", "reasoning_claimed",
                 "validates", "repairs", "deviations", "early_checks", "early_misses", "early_repairs",
                 "db_outside_v"):
        row[f"{name}_per_request"] = per_request(requests, name)
    row["rate_limited"] = sum(c.get("rate_limited", 0) for c in calls)
    row["retry_wait_s"] = compare.rounded(sum(c.get("retry_wait_seconds", 0.0) for c in calls), 3)
    reported = [c for c in calls if "cached_tokens" in c]
    prompt = sum(c.get("prompt_tokens", 0) for c in reported)
    row["cached_prompt_share"] = compare.rounded(sum(c["cached_tokens"] for c in reported) / prompt if prompt else None, 3)
    windows = [r for r in requests if r.get("window_seconds") is not None and r["outcome"] in ("booked", "rejected")]
    changes = [r["window_fare_changes"] for r in windows if r.get("window_fare_changes") is not None]
    row["window_s"] = compare.rounded(compare.mean([r["window_seconds"] for r in windows]))
    row["window_fare_changes"] = compare.rounded(compare.mean(changes), 3)
    row["window_fare_changed_share"] = compare.rounded(
        sum(1 for n in changes if n) / len(changes) if changes else None, 3
    )
    row["window_fare_returned"] = sum(1 for r in windows if r.get("window_fare_returned"))
    row["window_seat_holds"] = compare.rounded(compare.mean(
        [r["window_seat_holds"] for r in windows if r.get("window_seat_holds") is not None]
    ), 3)
    row["search_missed_commits"] = sum(1 for r in windows if r.get("search_missed"))
    rates = [r["hot_fare_changes_per_s"] for r in runs if r.get("hot_fare_changes_per_s") is not None]
    rate = compare.mean(rates)
    # A call's whole time (d included, with a scripted or fake model), as a window measures it.
    seconds = compare.mean([c["seconds"] for c in calls])
    row["call_seconds"] = compare.rounded(seconds, 3)
    row["hot_fare_changes_per_s"] = compare.rounded(rate, 4)
    row["x_planned"] = compare.rounded(rate * first["position"] * seconds if rate is not None and seconds else None, 2)
    return row


def run_row(line: dict[str, Any], requests: list[dict[str, Any]], used: bool) -> dict[str, Any]:
    """runs.csv's row: one run by itself."""

    latencies = [r["latency"] for r in requests]
    probe = line.get("commit_probe") or {}
    return {
        "condition": line["condition"],
        "position": line["position"],
        "line": line["line"],
        "seed": line["seed"],
        "run_id": line["run_id"],
        "used": used,
        "valid": line["valid"],
        "stalled": line["stalled"],
        "tasks": len(requests),
        "latency_mean_s": compare.rounded(compare.mean(latencies)),
        "latency_p95_s": compare.rounded(compare.quantile(latencies, 0.95)),
        "llm_calls_per_task": compare.rounded(compare.mean([sum(r["reasoning"].values()) for r in requests])),
        "booked": sum(r["outcome"] == "booked" for r in requests),
        "rejected": sum(r["outcome"] == "rejected" for r in requests),
        "timed_out": sum(r["outcome"] == "timed_out" for r in requests),
        "batch_s": compare.rounded(line.get("batch_seconds")),
        "hot_fare_changes_per_s": compare.rounded(line.get("hot_fare_changes_per_s"), 4),
        "commit_median_s": probe.get("median_seconds"),
        "commit_max_s": probe.get("max_seconds"),
        "stalled_commits": probe.get("stalled_commits"),
        "replayed_dollars": line.get("replayed_dollars"),
        "problems": "; ".join(line["problems"]),
    }


STEPS = (("ssi", "base"), ("base", "repair"), ("base", "reduction"), ("reduction", "full"), ("base", "full"),
         ("base", "pushdown"), ("pushdown", "early"), ("early", "full"), ("prefix", "base"))


def pair_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per condition, a and step of the stack, over the seeds both lines ran: the difference, second minus first."""

    by_cell: dict[tuple[Any, ...], dict[int, dict[str, Any]]] = {}
    for row in rows:
        if row["used"]:
            by_cell.setdefault((row["condition"], row["position"], row["line"]), {})[row["seed"]] = row
    pairs = []
    for condition, position in dict.fromkeys(key[:2] for key in by_cell):
        for first, second in STEPS:
            a, b = (by_cell.get((condition, position, line), {}) for line in (first, second))
            seeds = sorted(set(a) & set(b))
            for metric in ("latency_mean_s", "llm_calls_per_task") if seeds else ():
                differences = [b[s][metric] - a[s][metric] for s in seeds]
                pairs.append({
                    "condition": condition, "position": position, "step": f"{first} -> {second}",
                    "metric": metric, "seeds": ",".join(map(str, seeds)),
                    "mean_first": compare.rounded(compare.mean([a[s][metric] for s in seeds])),
                    "mean_second": compare.rounded(compare.mean([b[s][metric] for s in seeds])),
                    "mean_difference": compare.rounded(compare.mean(differences)),
                    "sd_difference": compare.rounded(statistics.stdev(differences) if len(differences) > 1 else None),
                    "min_difference": compare.rounded(min(differences)),
                    "max_difference": compare.rounded(max(differences)),
                })
    return pairs


COLUMNS = [
    ("condition", "condition"), ("position", "a"), ("line", "line"), ("seeds", "seeds"), ("requests", "tasks"),
    ("latency_mean_s", "mean s"), ("latency_run_min_s", "min run"), ("latency_run_max_s", "max run"),
    ("latency_all_p95_s", "P95 s"), ("reasoning_per_request", "LLM calls"), ("booked", "booked"),
    ("rejected", "rejected"), ("timed_out", "timed out"), ("deviations_per_request", "deviations"),
    ("early_repairs_per_request", "early repairs"), ("repairs_per_request", "repairs"),
    ("dory_conflicts_per_request", "40001s"), ("db_outside_v_per_request", "db steps outside V"),
    ("window_s", "window s"),
]
RUN_COLUMNS = [
    ("run_id", "run"), ("used", "used"), ("latency_mean_s", "mean s"), ("latency_p95_s", "P95 s"),
    ("llm_calls_per_task", "LLM calls"), ("timed_out", "timed out"), ("hot_fare_changes_per_s", "hot fare changes / s"),
    ("commit_max_s", "slowest commit s"), ("stalled", "stalled"), ("problems", "problems"),
]
PAIR_COLUMNS = [
    ("condition", "condition"), ("position", "a"), ("step", "step"), ("seeds", "seeds"), ("mean_first", "first"),
    ("mean_second", "second"), ("mean_difference", "difference"), ("sd_difference", "sd"),
    ("min_difference", "min"), ("max_difference", "max"),
]

GLOSSARY = (
    "a: the model calls after the search. Lines: ssi (Long-SSI, with base's tools), base (Dory's protocol), repair "
    "(base and early repair), reduction (base and observation reduction), full (both, the whole of Dory). Beside them, when run: pushdown (base and predicate pushdown), early (pushdown "
    "and early repair), prefix (base with prefix repair). Every model call is an LLM "
    "replay: a scripted answer held to a latency drawn from real gpt-4o calls of its class. Latency is a task's, "
    "from its start to its end, a timed-out task with the time it took; mean is over the runs' means, min run and "
    "max run the lowest and the highest of them, P95 over all tasks. LLM calls: calls made a task, the profile's "
    "included (11 without a repeat). Deviations, repairs, 40001s (V's), db steps outside V: Dory's events a task. "
    "Window: from the search's last read before the commit to the commit. A stalled run had a probe commit slower "
    f"than {ablation.STALL_SECONDS:g} s."
)


def table(columns: list[tuple[str, str]], rows: list[dict[str, Any]]) -> list[str]:
    def cell(value: Any) -> str:
        return "" if value is None else ("yes" if value else "no") if isinstance(value, bool) else str(value)

    return [
        "| " + " | ".join(name for _, name in columns) + " |",
        "|" + "---|" * len(columns),
        *("| " + " | ".join(cell(row.get(key)) for key, _ in columns) + " |" for row in rows),
        "",
    ]


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with open(path, "w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        writer.writerows(rows)


def write_summary(
    lines: list[dict[str, Any]],
    requests: list[dict[str, Any]],
    calls: list[dict[str, Any]],
    output: Path,
) -> str:
    """summary.md, sweep.csv, runs.csv and pairs.csv over the runs given."""

    if not lines:
        return "no runs"
    of_run: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in requests:
        of_run.setdefault((r["method"], r["run_id"]), []).append(r)
    calls_of: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for c in calls:
        calls_of.setdefault((c["method"], c["run_id"]), []).append(c)
    used = {(line["method"], line["run_id"]) for line in used_runs(lines)}

    def place(line: dict[str, Any]) -> tuple[Any, ...]:
        return (line["condition"] != SWEEP.key(0.0), line["condition"], line["position"], ORDER.index(line["line"]))

    ordered = sorted(lines, key=lambda line: (*place(line), line["seed"]))
    runs = [
        run_row(line, of_run.get((line["method"], line["run_id"]), []), (line["method"], line["run_id"]) in used)
        for line in ordered
    ]
    cells: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for line in ordered:
        if (line["method"], line["run_id"]) in used:
            cells.setdefault(place(line), []).append(line)
    rows = []
    for group in cells.values():
        ids = [(line["method"], line["run_id"]) for line in group]
        means = [compare.mean([r["latency"] for r in of_run[i]]) for i in ids]
        rows.append({
            **metrics(group, [r for i in ids for r in of_run[i]],
                                   [c for i in ids for c in calls_of.get(i, [])]),
            "latency_mean_s": compare.rounded(compare.mean(means)),
            "latency_run_min_s": compare.rounded(min(means)),
            "latency_run_max_s": compare.rounded(max(means)),
            "stalled_runs": sum(line["stalled"] for line in group),
        })
    pairs = pair_rows(runs)
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "runs.csv", runs)
    if rows:
        write_csv(output / "sweep.csv", rows)
    if pairs:
        write_csv(output / "pairs.csv", pairs)
    dollars = sum(row["replayed_dollars"] or 0.0 for row in runs)
    text = "\n".join([
        "The lines at each a:", "", *table(COLUMNS, rows),
        "The steps of the stack (mean latency in s, over the seeds both lines ran; difference: second - first):", "",
        *table(PAIR_COLUMNS, [p for p in pairs if p["metric"] == "latency_mean_s"]),
        "Every run made:", "", *table(RUN_COLUMNS, runs),
        f"No real model was called. The calls replayed would have cost about ${dollars:.0f} at the calibration's "
        "model's list price.", "",
        GLOSSARY,
    ]) + "\n"
    (output / "summary.md").write_text(text)
    return text


def summarize(args: argparse.Namespace) -> None:
    print(write_summary(
        read_runs(args.directories), read_requests(args.directories),
        read_calls(args.directories), args.output,
    ))


def plan(args: argparse.Namespace) -> None:
    chosen = chosen_runs(args)
    for i, one in enumerate(chosen, 1):
        print(f"{i:3} {one.key()}-s{one.seed}")
    tasks = sum(r.condition.workers * r.condition.requests_per_worker for r in chosen)
    print(f"{len(chosen)} runs, {tasks} tasks; a stalled run is made again, up to {MAX_TRIES} in all")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="run a stage")
    plan_parser = commands.add_parser("plan", help="print what a stage would run, without a database")
    for one in (run_parser, plan_parser):
        one.add_argument("--stage", choices=STAGES, required=True)
        one.add_argument("--lines", help=f"comma-separated: {', '.join(ORDER)}")
        one.add_argument("--positions", help="comma-separated a values: 2, 4, 6, 8")
        one.add_argument("--seeds", help="comma-separated; the stage's seeds that are also given run")
        one.add_argument("--arrivals-per-min", type=float, metavar="R",
                         help="the tasks arrive one by one, R a minute (default: every worker begins at once)")
    run_parser.add_argument("--sampled-latency", type=Path, required=True, metavar="FILE",
                            help="the calibration of the family the calls' latencies are drawn from")
    run_parser.add_argument("--deadline", type=float, default=DEADLINE, help=f"seconds a task (default {DEADLINE:g})")
    run_parser.add_argument("--output", type=Path, required=True)
    run_parser.add_argument("--resume", action="store_true", help="keep the runs in --output, make the missing ones")
    summarize_parser = commands.add_parser("summarize", help="summarize runs made before")
    summarize_parser.add_argument("directories", type=Path, nargs="+")
    summarize_parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    {"run": run, "plan": plan, "summarize": summarize}[args.command](args)


if __name__ == "__main__":
    main()
