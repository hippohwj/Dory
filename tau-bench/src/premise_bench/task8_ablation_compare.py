"""
The ablation of Dory's optimizations on task 8: its runner, built on
task8_compare's functions as task8_history_compare is. A stage lists
cells, each an agent (react: task8_dory --variant dory; workflow:
--variant dory-facts with the declared-input view), a line (C0 to C3, or
the diagnostic C2-observe), a position a (2, 4, 6, 8: the LLM calls after
the search) and its seeds, under one condition (workers, policy, requests
per worker, b_oltp). Every run is one process of
task8_ablation_method with TASK8_HISTORY=7, TASK8_ABLATION (the line's
settings and search) and, in the mechanism stage, TASK8_ABLATION_INJECT.
No task 8 file changes.

The stages (the design's Runs and cost table; all but the mechanism
tests at 16 workers with 2 tasks each, gpt-4o, d 0, deadline 300 s):

- ablation-sweep: both agents, C0 to C3 at a = 2, 4, 6, 8, seed 0 (32
  runs; the design left out ReAct C1 at a = 6 and 8, with C0 standing for
  it, and the user put them back on 2026-11-23). hotspot:0.9, b_oltp at
  ratio 1, think 28 s, the fine price grid.
- ablation-repeats-ev: ReAct C2 and C3 at a = 6 and 8, seeds 1-9; a
  C2-observe run in the pairs of seeds 1-3; workflow C2 and C3, seeds 1-4
  (58 runs). The sweep's condition.
- ablation-repeats-large: both agents, C0, C1 and C2 at a = 4, seeds 1-2
  (12 runs). The sweep's condition.
- ablation-control-private: private dates, no b_oltp. At a = 8 C0 and C1
  seed 0, C2, C2-observe and C3 seeds 0-2; at a = 2 C1 and C2 seed 0; both
  agents (26 runs).
- ablation-control-ladder: b_oltp's 5-step fare ladder, think 28 s; C2
  and C3 at a = 8, ReAct seeds 0-4, workflow seeds 0-2 (16 runs).
- ablation-control-3a: the ladder at think 15 s (experiment 3(a)); ReAct
  C2 and C3 at a = 8, seeds 0-2 (6 runs).
- ablation-mechanism: 1 worker, 1 task, private, no b_oltp, a = 8, one
  write injected; the four pairs of MECHANISM, seeds 0-2 (24 runs).
- ablation-pilot: ReAct C2 and C3 at a = 8, seeds 0-1; C2-observe and
  workflow C1 at a = 8, seed 0 (6 runs). The sweep's condition.

Step 13 as the user decided it after the pilot (2026-11-23; the design
doc's tab "Implementation: plan and effort"): the sweep, its most
expensive run first (ReAct C0 at a = 8) to measure its cost, then the
other 31; and four runs of the private control (C0 and C3 at a = 8, seed
0). The early-check repeats (ReAct C2 and C3 at a = 6 and 8, seeds 1-4,
then 5-9 at a = 6 if needed) are future work; the other stages stay
defined here but are not run.

Runs on one manifest (a seed of a condition) go back to back: each group
of lines of an agent, a position and an injected write, its paired lines
forward on an even seed and backward on an odd one, C2-observe after
them; the seeds one after another. --agents, --lines, --positions and
--seeds narrow a stage; --workers, --requests-per-worker,
--reasoning-seconds, --b-oltp-think, --deadline and the model's options
change its condition (the tests run on the fake model with 2 workers).
From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core:../toolspec \\
        python -m premise_bench.task8_ablation_compare run --stage ablation-sweep \\
        --output results/task8-ablation-sweep

The output directory is task8_compare's: config.json, manifests/,
runs/ (each run's output and b_oltp events), logs/, runs.jsonl,
requests.jsonl, model_calls.jsonl, then summary.md, sweep.csv (one row
per condition, agent, line and position) and pairs.csv (per step of the
stack: both lines' means over the seeds both ran, the paired difference
and its spread). Keys are task 8's, then -pf for the fine grid, -a<a>,
the line and the injected write: w16-h0.9-d0-r1-k28-pf-a8-C2-real. A run
is valid when task8_compare's checks pass (agent errors and timed-out
tasks are outcomes, not reasons) and it ran with K = 7, its line's
settings and its search's prompt digest, its bookings were consistent,
and it injected exactly the write asked for. --resume keeps the complete
runs; summarize re-aggregates directories. --max-calls N stops before any
run that could take the LLM calls made in the output directory (kept runs
included, HTTP retries counted) past N, bounding a task by its deadline
over the shortest call (0.43 s: about 700 calls at 300 s). The runner
also stops when the last 4 runs in the output directory (kept runs
included) have 3 or more agent errors and more than 1 in 2,000 of their
LLM calls (--agent-error-rate; the pilot's, before B7's fix: 8 in 6,761),
and after a run of this invocation that is not valid or had more than 5%
of its LLM calls retried. Where it stops, what ran is summarized and the
exit status is not 0. After an agent-error stop, --resume stops again at
once unless --agent-error-rate is raised.

The deadline is 300 s, not the design's 5,400 s (the user's choice,
2026-11-23): the optimized lines never come near it (the pilot's slowest
task, ReAct C2 at a = 8, took 156 s), and the base lines (C0, and ReAct
C1) at a = 6 and 8 then time out in part, so their latency and calls are
lower bounds, shown with the timed-out share; the design's event model
puts the saving at about 42,000 calls and 2.4 hours.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import dataclasses
import datetime as dt
import gzip
import json
import math
import re
import statistics
from collections import Counter
from pathlib import Path
from typing import Any, Iterator

from premise_bench import task8_ablation as ablation
from premise_bench import task8_common as common
from premise_bench import task8_compare as compare
from premise_bench import task8_history as history
from premise_bench.task8_b_oltp import DEFAULT_MIX

AGENTS = tuple(ablation.AGENTS)  # react, workflow
LINES = ("C0", "C1", "C2", "C2-observe", "C3")
OBSERVE = "C2-observe"

# agent -> (module, its command-line arguments): every run through the launcher.
METHODS: dict[str, tuple[str, list[str]]] = {
    agent: ("premise_bench.task8_ablation_method", ["--method", agent]) for agent in AGENTS
}

DEADLINE = 300.0  # seconds per task, every stage
# --max-calls bounds the next run by its tasks x the calls a task can make
# before its deadline, one call taking at least this long (the pilot's
# shortest of 6,761 gpt-4o calls: 0.429 s). B9: a fixed 100 calls per task,
# the hybrid series' bound at its 100 s deadline, is below what a base-line
# task makes at 300 s (about 160 at a = 8, in the design's event model).
SHORTEST_CALL_SECONDS = 0.43
# The agent errors the runner stops at: at least ERRORS_TO_STOP in the last
# ERROR_WINDOW runs, and more than this share of their LLM calls (per call, not
# per task: a base-line task makes 10 to 16 times the calls of an optimized one;
# a window, not the whole stage, so that the big base-line runs do not dilute
# errors confined to a few lines).
AGENT_ERROR_RATE = 1 / 2000
ERRORS_TO_STOP = 3
ERROR_WINDOW = 4
# A run of this invocation with more than this share of its LLM calls retried
# (429s, 5xx, lost connections) stops the runner, as does an invalid one.
RETRIED_SHARE = 0.05

MODEL_CALL_FIELDS = (*compare.MODEL_CALL_FIELDS, "cached_tokens", "rate_limited", "retry_wait_seconds")

POINT_SLUGS = {"after_search": "s", **{f"after_review_{i}": f"r{i}" for i in range(1, ablation.HISTORY)}}
WRITE_SLUGS = {"price_change": "fare", "seat_hold": "hold"}


def configuration(position: int, line: str) -> ablation.Configuration:
    """A line's configuration at a position: C0 to C3, or C2 with early checks that only log (C2-observe)."""

    if line == OBSERVE:
        return ablation.Configuration.from_dict({"position": position, "line": "C2", "early_validation": "observe"})
    return ablation.Configuration.from_dict({"position": position, "line": line})


# ============================================================
# Conditions, cells and stages
# ============================================================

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
class Cell:
    agent: str
    line: str
    position: int
    seeds: tuple[int, ...]
    injection: tuple[str, str] | None = None  # (point, write)

    def slug(self) -> str:
        """The key's part for the cell: -a<a>-<line>, then -x<point>-<write> for an injected write."""

        slug = f"-a{self.position}-{self.line}"
        if self.injection:
            point, write = self.injection
            slug += f"-x{POINT_SLUGS[point]}-{WRITE_SLUGS[write]}"
        return slug


def cells(
    agents: tuple[str, ...],
    lines: tuple[str, ...],
    positions: tuple[int, ...],
    seeds: tuple[int, ...],
    injection: tuple[str, str] | None = None,
) -> list[Cell]:
    return [
        Cell(agent, line, position, seeds, injection)
        for agent in agents for line in lines for position in positions
    ]


BOTH = AGENTS
REACT = ("react",)
WORKFLOW = ("workflow",)
SWEEP = Condition(16, "hotspot:0.9", 2, 1.0, 28.0, "fine")


def _stages(reviews: int = 6, confirm: int = 1, final: int = 1) -> dict[str, int]:
    return {"pick_history": 1, "review_history": reviews, "search_params": 1,
            "confirm_booking": confirm, "final_response": final}


# The main tab's mechanism tests at a = 8: one task alone, one write
# injected; per line, its reasoning executions per stage and its validates.
MECHANISM: list[dict[str, Any]] = [
    # Selective repair: the fare changes after the search. The reviews do not
    # read it, so the first request that changed is confirm_booking's and both
    # lines call only the two from there on again. Until 2026-12-24 prefix
    # rollback began at the search itself and called all 8 after it again.
    {"case": "selective repair", "agent": "workflow", "injection": ("after_search", "price_change"),
     "lines": {"C0": (_stages(6, 2, 2), 2), "C1": (_stages(6, 2, 2), 2)}},
    # Observation reduction on react: a hold of 2 seats after the search.
    # With seat counts every call after the search runs again; with flags
    # nothing changed.
    {"case": "observation reduction, react", "agent": "react", "injection": ("after_search", "seat_hold"),
     "lines": {"C1": (_stages(12, 2, 2), 2), "C2": (_stages(), 1)}},
    # On the workflow agent only confirm_booking reads the seats; its answer
    # does not change, so final_response is reused.
    {"case": "observation reduction, workflow", "agent": "workflow", "injection": ("after_search", "seat_hold"),
     "lines": {"C1": (_stages(6, 2, 1), 2), "C2": (_stages(), 1)}},
    # Early validation: the fare changes during review 3. Without it V
    # finds the change after the last call; with it the next db step does,
    # and only reviews 1-3 are lost.
    {"case": "early validation", "agent": "react", "injection": ("after_review_3", "price_change"),
     "lines": {"C2": (_stages(12, 2, 2), 2), "C3": (_stages(9), 1)}},
]


def expected_mechanism(
    agent: str, line: str, injection: tuple[str, str] | None, limits: dict[str, Any] | None = None
) -> tuple[str, dict[str, int], int] | None:
    """
    A mechanism run's case, expected reasoning executions per stage and
    validates (None: not a mechanism run). limits: the run's recorded Dory
    settings; a run from before 2026-12-24 has no K among them.
    """

    for case in MECHANISM:
        if case["agent"] == agent and case["injection"] == injection and line in case["lines"]:
            executions, validates = case["lines"][line]
            if limits is not None and "K" not in limits and (case["case"], line) == ("selective repair", "C0"):
                executions = _stages(12, 2, 2)
            return case["case"], executions, validates
    return None


STAGES: dict[str, dict[str, Any]] = {
    "ablation-sweep": {
        "condition": SWEEP,
        "cells": cells(BOTH, ("C0", "C1", "C2", "C3"), ablation.POSITIONS, (0,)),
    },
    "ablation-repeats-ev": {
        "condition": SWEEP,
        "cells": [
            *cells(REACT, ("C2", "C3"), (6, 8), tuple(range(1, 10))),
            *cells(REACT, (OBSERVE,), (6, 8), (1, 2, 3)),
            *cells(WORKFLOW, ("C2", "C3"), (6, 8), (1, 2, 3, 4)),
        ],
    },
    "ablation-repeats-large": {
        "condition": SWEEP,
        "cells": cells(BOTH, ("C0", "C1", "C2"), (4,), (1, 2)),
    },
    "ablation-control-private": {
        "condition": Condition(16, "private"),
        "cells": [
            *cells(BOTH, ("C0", "C1"), (8,), (0,)),
            *cells(BOTH, ("C2", OBSERVE, "C3"), (8,), (0, 1, 2)),
            *cells(BOTH, ("C1", "C2"), (2,), (0,)),
        ],
    },
    "ablation-control-ladder": {
        "condition": Condition(16, "hotspot:0.9", 2, 1.0, 28.0, "ladder"),
        "cells": [
            *cells(REACT, ("C2", "C3"), (8,), (0, 1, 2, 3, 4)),
            *cells(WORKFLOW, ("C2", "C3"), (8,), (0, 1, 2)),
        ],
    },
    "ablation-control-3a": {
        "condition": Condition(16, "hotspot:0.9", 2, 1.0, 15.0, "ladder"),
        "cells": cells(REACT, ("C2", "C3"), (8,), (0, 1, 2)),
    },
    "ablation-mechanism": {
        "condition": Condition(1, "private", 1),
        "cells": [
            Cell(case["agent"], line, 8, (0, 1, 2), case["injection"])
            for case in MECHANISM for line in case["lines"]
        ],
    },
    "ablation-pilot": {
        "condition": SWEEP,
        "cells": [
            *cells(REACT, ("C2", "C3"), (8,), (0, 1)),
            *cells(REACT, (OBSERVE,), (8,), (0,)),
            *cells(WORKFLOW, ("C1",), (8,), (0,)),
        ],
    },
}


def plan(chosen: list[Cell]) -> list[tuple[Cell, int]]:
    """
    Every (cell, seed) in the order the runs go: seed by seed; within a
    seed each group on one manifest (an agent, a position, an injected
    write) back to back, its paired lines forward on an even seed and
    backward on an odd one, C2-observe after them.
    """

    groups: dict[tuple[Any, ...], list[Cell]] = {}
    for cell in chosen:
        groups.setdefault((cell.agent, cell.position, cell.injection), []).append(cell)
    order = []
    for seed in sorted({s for cell in chosen for s in cell.seeds}):
        for group in groups.values():
            here = [cell for cell in group if seed in cell.seeds]
            paired = sorted(
                (cell for cell in here if cell.line != OBSERVE),
                key=lambda cell: LINES.index(cell.line), reverse=seed % 2 == 1,
            )
            order += [(cell, seed) for cell in paired]
            order += [(cell, seed) for cell in here if cell.line == OBSERVE]
    return order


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


def chosen_cells(args: argparse.Namespace) -> list[Cell]:
    """The stage's cells, narrowed by --agents, --lines, --positions and --seeds."""

    agents = listed(args.agents, str, "agents", AGENTS)
    lines = listed(args.lines, str, "lines", LINES)
    positions = listed(args.positions, int, "positions", ablation.POSITIONS)
    seeds = listed(args.seeds, int, "seeds")
    chosen = []
    for cell in STAGES[args.stage]["cells"]:
        if agents and cell.agent not in agents or lines and cell.line not in lines:
            continue
        if positions and cell.position not in positions:
            continue
        kept = tuple(s for s in cell.seeds if seeds is None or s in seeds)
        if kept:
            chosen.append(dataclasses.replace(cell, seeds=kept))
    if not chosen:
        raise SystemExit(f"nothing of {args.stage} is left to run")
    return chosen


def chosen_condition(args: argparse.Namespace) -> Condition:
    condition = STAGES[args.stage]["condition"]
    if args.workers is not None:
        condition = dataclasses.replace(condition, workers=args.workers)
    if args.requests_per_worker is not None:
        condition = dataclasses.replace(condition, requests_per_worker=args.requests_per_worker)
    if args.b_oltp_think is not None:
        if not condition.b_oltp_ratio:
            raise SystemExit(f"{args.stage} runs without b_oltp; --b-oltp-think has nothing to set")
        condition = dataclasses.replace(condition, think=args.b_oltp_think)
    if not 1 <= condition.workers <= common.MAX_WORKERS:
        raise SystemExit(f"{condition.workers} workers; the pools are sized for at most {common.MAX_WORKERS}")
    if condition.requests_per_worker < 1:
        raise SystemExit(f"{condition.requests_per_worker} requests per worker")
    return condition


def run_key(condition: Condition, cell: Cell, d: float, backend: str) -> str:
    key = condition.key(d) + cell.slug()
    return key if backend == "scripted" else f"{key}-{backend}"


def expected_llm(llm: dict[str, Any] | None, search: str) -> dict[str, Any] | None:
    """The model record a run must show: the stage's, with the prompts of its search's variant."""

    return None if llm is None else {**llm, "prompt_sha256": ablation.prompt_sha256(search)}


@contextlib.contextmanager
def launcher_methods() -> Iterator[None]:
    """task8_compare.run_method starting the agents through task8_ablation_method, in this process only."""

    saved = compare.METHODS
    compare.METHODS = METHODS
    try:
        yield
    finally:
        compare.METHODS = saved


def run_environment(llm_env: dict[str, str], cell: Cell) -> dict[str, str]:
    """A run's variables: the model's, K = 7, the line's configuration and the write to inject (none: empty)."""

    config = configuration(cell.position, cell.line)
    settings = {k: v for k, v in config.to_dict().items() if k != "line"}
    point_write = {"point": cell.injection[0], "write": cell.injection[1]} if cell.injection else None
    return {
        **llm_env,
        "TASK8_HISTORY": str(ablation.HISTORY),
        "TASK8_ABLATION": json.dumps(settings),
        "TASK8_ABLATION_INJECT": json.dumps(point_write) if point_write else "",
    }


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
# Lines
# ============================================================

TIMED_OUT = re.compile(r"\d+ timed_out")
LINE_KEYS = ("stage", "agent", "line", "position", "condition", "injection", "history")


def run_line(
    stage: str,
    cell: Cell,
    seed: int,
    key: str,
    condition: Condition,
    d: float,
    run_id: str,
    manifest: dict[str, Any],
    ran: dict[str, Any],
    llm: dict[str, Any] | None,
    output: Path,
) -> dict[str, Any]:
    """task8_compare's run line for an agent's run, with the ablation's fields and checks."""

    config = configuration(cell.position, cell.line)
    b_oltp = condition.b_oltp()
    line = compare.run_line(
        cell.agent, run_id, condition.workers, condition.policy, d, seed, manifest, ran, 4,
        expected_llm(llm, config.search), b_oltp,
    )
    # Timed-out tasks are an outcome here, with or without b_oltp.
    problems = [p for p in line["problems"] if not TIMED_OUT.fullmatch(p)]
    result = ran["result"]
    extra: dict[str, Any] = {}
    if result is not None:
        if result.get("history") != ablation.HISTORY:
            problems.append(f"the run had history {result.get('history')}, not {ablation.HISTORY}")
        wanted = {**config.to_dict(), "prompt_sha256": ablation.prompt_sha256(config.search)}
        if result.get("ablation") != wanted:
            problems.append(f"the run's configuration {result.get('ablation')} is not {wanted}")
        limits = (result.get("launch") or {}).get("dory_limits") or {}
        for name, value in config.dory_settings().items():
            if limits.get(name) != value:
                problems.append(f"Dory ran with {name} {limits.get(name)!r}, not {value!r}")
        if result["consistency_check"]:
            problems.append(f"{len(result['consistency_check'])} inconsistent bookings")
        injected = [(w["point"], w["write"]) for w in result.get("injected", [])]
        if injected != ([cell.injection] if cell.injection else []):
            problems.append(f"injected {injected}, not {[cell.injection] if cell.injection else []}")
        events = read_events(output, line)
        extra["hot_fare_changes_per_s"] = hot_fare_rate(events, manifest, (result.get("b_oltp") or {}).get("seconds"))
        extra["injected"] = result.get("injected", [])
    ordered: dict[str, Any] = {}
    for name, value in line.items():
        ordered[name] = value
        if name == "method":
            ordered.update({
                "stage": stage, "agent": cell.agent, "line": cell.line, "position": cell.position,
                "condition": condition.key(d),
                "injection": {"point": cell.injection[0], "write": cell.injection[1]} if cell.injection else None,
                "history": ablation.HISTORY,
            })
    ordered.update(extra)
    ordered["config"] = key
    ordered["problems"] = problems
    ordered["valid"] = not problems
    return ordered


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


# ============================================================
# A run of a stage
# ============================================================

RESUMED = ("stage", "condition", "reasoning_seconds", "llm", "deadline_seconds")


def run(args: argparse.Namespace) -> None:
    condition = chosen_condition(args)
    chosen = chosen_cells(args)
    if args.llm is None:
        args.llm = "real"
    if args.llm == "real" and args.llm_model is None:
        args.llm_model = "gpt-4o"
    llm_env = compare.llm_environment(args)
    try:
        settings = common.llm_settings(llm_env)
    except ValueError as e:
        raise SystemExit(str(e))
    llm = common.llm_record(settings) if settings.backend != "scripted" else None
    backend = settings.backend
    d = args.reasoning_seconds if args.reasoning_seconds is not None else 0.0
    deadline = args.deadline if args.deadline is not None else DEADLINE
    output: Path = args.output
    if (output / "runs.jsonl").exists() and not args.resume:
        raise SystemExit(f"{output} holds runs; give --resume or another --output")
    config_path = output / "config.json"
    config = json.loads(config_path.read_text()) if config_path.exists() else {}
    now = {
        "stage": args.stage, "condition": dataclasses.asdict(condition), "reasoning_seconds": d,
        "llm": llm, "deadline_seconds": deadline,
    }
    if args.resume and config:
        for name in RESUMED:
            if config.get(name) != now[name]:
                raise SystemExit(f"{output} was run with {name} {config.get(name)}, not {now[name]}")
    for sub in ("manifests", "runs", "logs"):
        (output / sub).mkdir(parents=True, exist_ok=True)

    built = common.build_template()
    print(f"{common.TASK8_TEMPLATE}: {'built' if built else 'kept'}", flush=True)
    server = common.server_settings()
    b_oltp = condition.b_oltp()
    needed = common.required_connections(condition.workers) + (b_oltp["threads"] if b_oltp else 0)
    if int(server["max_connections"]) < needed:
        raise SystemExit(f"max_connections {server['max_connections']} < {needed}")

    order = plan(chosen)
    config.update({
        **now,
        "cells": [dataclasses.asdict(cell) for cell in chosen],
        "order": [f"{cell.agent} {run_key(condition, cell, d, backend)}-s{seed}" for cell, seed in order],
        "history": ablation.HISTORY,
        "prompt_sha256": {search: ablation.prompt_sha256(search) for search in ("raw", "predicate")},
        "server": server,
        "versions": common.versions(),
        "pool_size": common.POOL_SIZE,
    })
    config_path.write_text(json.dumps(config, indent=2))

    kept = compare.kept_runs(output) if args.resume else []
    # A key names the condition and the cell but not the agent, as task 8's keys leave out the method.
    done = {(l["agent"], l["config"], l["seed"]) for l in kept}
    stopped = None
    files = {name: open(output / name, "w") for name in ("runs.jsonl", "requests.jsonl", "model_calls.jsonl")}
    try:
        made = errors = 0
        recent: list[tuple[int, int]] = []  # (agent errors, LLM calls) of each run, in order, kept runs first
        for line in kept:
            result = compare.load_result(output, line)
            made += calls_made(result)
            errors += agent_errors(result)
            recent.append((agent_errors(result), calls_made(result)))
            write_run(files, line, result, output)
        lines = list(kept)
        timeout = (condition.requests_per_worker + 1) * deadline + 600
        manifests: dict[int, tuple[Path, dict[str, Any]]] = {}
        for cell, seed in order:
            key = run_key(condition, cell, d, backend)
            if (cell.agent, key, seed) in done:
                continue
            stopped = capped(made, condition, args.max_calls, deadline) or erring(recent, args.agent_error_rate)
            if stopped:
                break
            if seed not in manifests:
                manifest = history.make_manifest(
                    ablation.HISTORY, condition.workers, condition.policy, seed, condition.requests_per_worker
                )
                path = output / "manifests" / f"{condition.key(d)}-s{seed}.json"
                path.write_text(json.dumps(manifest, indent=2))
                manifests[seed] = (path, manifest)
            path, manifest = manifests[seed]
            run_id = compare.new_run_id(key, seed)
            print(f"{cell.agent} {key} seed {seed} ({run_id})", flush=True)
            spec = {k: v for k, v in b_oltp.items() if k != "ratio"} if b_oltp else None
            with launcher_methods():
                ran = compare.run_method(
                    cell.agent, path, run_id, d, output, timeout, deadline, 4, run_environment(llm_env, cell), spec
                )
            line = run_line(args.stage, cell, seed, key, condition, d, run_id, manifest, ran, llm, output)
            made += calls_made(ran["result"])
            errors += agent_errors(ran["result"])
            recent.append((agent_errors(ran["result"]), calls_made(ran["result"])))
            write_run(files, line, ran["result"], output)
            lines.append(line)
            print("  " + compare.run_report(line), flush=True)
            stopped = broken(line, ran["result"]) or erring(recent, args.agent_error_rate)
            if stopped:
                break
    finally:
        for f in files.values():
            f.close()
    if lines:
        print(write_summary(lines, read_requests([output]), read_calls([output]), output))
    print(f"{made} LLM calls and {errors} agent errors in {output}", flush=True)
    if stopped:
        raise SystemExit(f"stopped: {stopped}")


def calls_made(result: dict[str, Any] | None) -> int:
    """The model requests a run made: every reasoning execution and every HTTP retry of one."""

    if result is None:
        return 0
    return sum(
        1 + e.get("retries", 0)
        for record in result["records"] for e in record["trace"] if e["kind"] == "reason"
    )


def agent_errors(result: dict[str, Any] | None) -> int:
    """The run's tasks that ended as agent_error."""

    if result is None:
        return 0
    return sum(record["outcome"] == "agent_error" for record in result["records"])


def calls_per_task(deadline: float) -> int:
    """The most LLM calls one task can make before its deadline."""

    return math.ceil(deadline / SHORTEST_CALL_SECONDS)


def capped(made: int, condition: Condition, cap: int | None, deadline: float) -> str | None:
    """Why the next run may not start under --max-calls (None: it may): its bound would pass the cap."""

    if cap is None:
        return None
    tasks = condition.workers * condition.requests_per_worker
    per_task = calls_per_task(deadline)
    if made + tasks * per_task > cap:
        return (f"--max-calls {cap}: {made} calls made, and the next run could make {tasks * per_task} "
                f"({tasks} tasks x {per_task}, a {deadline:g} s deadline over {SHORTEST_CALL_SECONDS} s a call)")
    return None


def erring(recent: list[tuple[int, int]], rate: float) -> str | None:
    """
    Why the next run may not start for agent errors (None: it may): in the
    last ERROR_WINDOW runs' (agent errors, LLM calls), ERRORS_TO_STOP or
    more errors, and more than the rate of the calls.
    """

    window = recent[-ERROR_WINDOW:]
    errors, made = sum(e for e, _ in window), sum(c for _, c in window)
    if errors >= ERRORS_TO_STOP and errors > rate * made:
        return (f"{errors} agent errors in {made} LLM calls of the last {len(window)} runs, more than {rate:g} "
                "of them (see the requests' detail; --resume with a higher --agent-error-rate goes on)")
    return None


def retried_share(result: dict[str, Any] | None) -> float:
    """The share of a run's LLM calls (reasoning executions) that needed an HTTP retry."""

    if result is None:
        return 0.0
    calls = [e for record in result["records"] for e in record["trace"] if e["kind"] == "reason"]
    return sum(1 for e in calls if e.get("retries", 0) > 0) / len(calls) if calls else 0.0


def broken(line: dict[str, Any], result: dict[str, Any] | None) -> str | None:
    """Why a run just made stops the runner (None: it does not): it is not valid, or too many calls retried."""

    name = f"{line['agent']} {line['config']} seed {line['seed']}"
    if not line["valid"]:
        return f"{name} is not valid: {'; '.join(line['problems'])}"
    share = retried_share(result)
    if share > RETRIED_SHARE:
        return f"{name} retried {share:.1%} of its LLM calls, more than {RETRIED_SHARE:.0%}"
    return None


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


def group_key(run: dict[str, Any]) -> tuple[Any, ...]:
    return (run["condition"], compare.llm_label(run), injection_slug(run), run["agent"], run["line"], run["position"])


def sort_key(key: tuple[Any, ...]) -> tuple[Any, ...]:
    condition, label, injection, agent, line, position = key
    return (condition, label, injection, AGENTS.index(agent), position, LINES.index(line))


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


# The steps of the stack a pair measures, and C0 -> C2, which stands in for
# C1's two steps where C1 is not run (ReAct C1 at a = 6 and 8 in the design).
STEPS = (("C0", "C1"), ("C1", "C2"), ("C2", "C3"), ("C0", "C2"), ("C2", OBSERVE))
PAIR_METRICS = ("latency_all_mean_s", "latency_booked_mean_s", "llm_executions_per_task")


def run_metrics(requests: list[dict[str, Any]]) -> dict[str, float | None]:
    return {
        "latency_all_mean_s": compare.mean([r["latency"] for r in requests]),
        "latency_booked_mean_s": compare.mean([r["latency"] for r in requests if r["outcome"] == "booked"]),
        "llm_executions_per_task": compare.mean([sum(r["reasoning"].values()) for r in requests]),
    }


def pairs(runs: list[dict[str, Any]], requests: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Per condition, agent, position and step of the stack: the two lines'
    means over the seeds both ran validly, the paired difference (second
    minus first) and its spread over the seeds.
    """

    by_run: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in requests:
        by_run.setdefault((r["method"], r["run_id"]), []).append(r)
    cells: dict[tuple[Any, ...], dict[int, dict[str, float | None]]] = {}
    for run in runs:
        if run["valid"] and not run.get("injection"):
            key = group_key(run)
            cells.setdefault(key, {})[run["seed"]] = run_metrics(by_run.get((run["method"], run["run_id"]), []))
    rows = []
    places = sorted({k[:4] + (k[5],) for k in cells}, key=lambda k: (k[0], k[1], k[2], AGENTS.index(k[3]), k[4]))
    for condition, label, injection, agent, position in places:
        for first, second in STEPS:
            a = cells.get((condition, label, injection, agent, first, position))
            b = cells.get((condition, label, injection, agent, second, position))
            if not a or not b:
                continue
            if (first, second) == ("C0", "C2") and (condition, label, injection, agent, "C1", position) in cells:
                continue  # C1 ran: the two steps are measured on their own
            seeds = sorted(set(a) & set(b))
            if not seeds:
                continue
            note = "C0 stands for C1 (not run)" if (first, second) == ("C0", "C2") else ""
            for metric in PAIR_METRICS:
                both = [(a[s][metric], b[s][metric]) for s in seeds if a[s][metric] is not None and b[s][metric] is not None]
                if not both:
                    continue
                diffs = [y - x for x, y in both]
                rows.append({
                    "condition": condition, "llm": label, "agent": agent, "position": position,
                    "step": f"{first} -> {second}", "metric": metric, "pairs": len(both),
                    "seeds": ",".join(str(s) for s in seeds),
                    "mean_first": compare.rounded(compare.mean([x for x, _ in both])),
                    "mean_second": compare.rounded(compare.mean([y for _, y in both])),
                    "mean_difference": compare.rounded(compare.mean(diffs)),
                    "sd_difference": compare.rounded(statistics.stdev(diffs) if len(diffs) > 1 else None),
                    "min_difference": compare.rounded(min(diffs)),
                    "max_difference": compare.rounded(max(diffs)),
                    "note": note,
                })
    return rows


def mechanism_lines(runs: list[dict[str, Any]], requests: list[dict[str, Any]]) -> list[str]:
    """The mechanism runs against the main tab's table: executions per stage and validates."""

    rows = []
    for run in sorted(runs, key=lambda r: (injection_slug(r), r["agent"], LINES.index(r["line"]), r["seed"])):
        expected = expected_mechanism(
            run["agent"], run["line"], tuple(run["injection"].values()) if run.get("injection") else None,
            (run.get("launch") or {}).get("dory_limits"),
        )
        if expected is None:
            continue
        case, stages, validates = expected
        for r in requests:
            if r["method"] != run["method"] or r["run_id"] != run["run_id"]:
                continue
            ran = r["reasoning"]
            more = [f"{s} {ran.get(s, 0)} (expected {n})" for s, n in stages.items() if ran.get(s, 0) != n]
            got = (r.get("dory") or {}).get("validates")
            same = not more and got == validates
            rows.append(
                f"| {case} | {run['agent']} | {run['line']} | {run['seed']} | {r['outcome']} "
                f"| {sum(ran.values())} / {sum(stages.values())} | {got} / {validates} "
                f"| {'yes' if same else 'no'} | {'; '.join(more)} |"
            )
    if not rows:
        return []
    return [
        "Mechanism tests (one task, one injected write): LLM executions and validates, measured / expected.",
        "",
        "| case | agent | line | seed | outcome | LLM executions | validates | as expected | stages that differ |",
        "|---|---|---|---|---|---|---|---|---|",
        *rows,
        "",
    ]


TABLES = [
    ("Latency and outcomes", [
        ("condition", "condition"), ("injection", "injected"), ("agent", "agent"), ("line", "line"),
        ("position", "a"), ("llm_label", "llm"), ("valid_runs", "valid / runs"), ("requests", "tasks"),
        ("booked", "booked"), ("rejected", "rejected"), ("agent_error", "agent errors"), ("failed", "failed"),
        ("timed_out", "timed out"), ("latency_all_mean_s", "y all s"), ("latency_all_p95_s", "p95 s"),
        ("latency_all_max_s", "max s"), ("latency_booked_mean_s", "y booked s"),
        ("latency_task1_mean_s", "task 1 s"), ("latency_task2_mean_s", "task 2 s"),
        ("consistent_share", "consistent"),
    ]),
    ("Work per task", [
        ("condition", "condition"), ("injection", "injected"), ("agent", "agent"), ("line", "line"),
        ("position", "a"), ("reasoning_per_request", "LLM executions"),
        ("reasoning_first_runs_per_request", "first runs"), ("reasoning_reruns_per_request", "reruns"),
        ("reasoning_reused_per_request", "reused"), ("reasoning_claimed_per_request", "claimed"),
        ("validates_per_request", "validates"), ("repairs_per_request", "repairs"),
        ("early_checks_per_request", "early checks"), ("early_misses_per_request", "early misses"),
        ("early_repairs_per_request", "early repairs"), ("db_outside_v_per_request", "db steps outside V"),
        ("tokens_per_request", "tokens"), ("prompt_tokens_per_request", "prompt tokens"),
        ("cached_prompt_share", "cached share"), ("model_seconds_per_call", "model s / call"),
        ("rate_limited", "429s"), ("retry_wait_s", "retry wait s"),
    ]),
    ("Exposure windows", [
        ("condition", "condition"), ("agent", "agent"), ("line", "line"), ("position", "a"),
        ("window_s", "window s"), ("window_fare_changes", "fare changes / window"),
        ("window_fare_changed_share", "windows with a change"), ("window_fare_returned", "fare returned"),
        ("window_seat_holds", "seat holds / window"), ("search_missed_commits", "commits after an early miss"),
        ("call_seconds", "s / call"), ("hot_fare_changes_per_s", "hot fare changes / s"),
        ("x_planned", "x planned"),
    ]),
]

GLOSSARY = (
    "a: the LLM calls after the search. y: a task's latency, start to end, retries, repairs and waits "
    "included, over all tasks (a timed-out task counts with its latency, about the deadline) and over "
    "booked tasks; task 1 and task 2: each worker's first and second task. LLM executions: reasoning "
    "calls made (a call Dory reused or claimed is not one), split into the first attempt's prepare (first "
    "runs) and every later run (reruns). validates, repairs, early checks, misses and repairs, db steps "
    "outside V: Dory's events per task. 429s and retry wait: the model API's rate limits and the time "
    "spent waiting to retry. Window: from the search's observation that the committing V validated to "
    "that V's commit, per completed task; fare changes and seat holds: b_oltp's commits on the task's "
    "row inside it; fare returned: windows whose fare changed and came back to the value the search saw; "
    "commits after an early miss: in C2-observe, an early check found the search changed and the V of "
    "the same run matched it. x planned: the hot row's fare changes per second times a times the "
    "seconds per call (s / call: a call's whole time). pairs.csv: per step of the stack, the two lines over the seeds both ran validly, "
    "the paired difference (second minus first) and its standard deviation."
)


def write_summary(
    runs: list[dict[str, Any]],
    requests: list[dict[str, Any]],
    calls: list[dict[str, Any]],
    output: Path,
) -> str:
    """summary.md, sweep.csv and pairs.csv over the runs given."""

    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for run in runs:
        groups.setdefault(group_key(run), []).append(run)
    rows = []
    for key in sorted(groups, key=sort_key):
        ids = {(r["method"], r["run_id"]) for r in groups[key]}
        row = metrics(
            groups[key],
            [r for r in requests if (r["method"], r["run_id"]) in ids],
            [c for c in calls if (c["method"], c["run_id"]) in ids],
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
    paired = pairs(runs, requests)
    pair_fields = ["condition", "llm", "agent", "position", "step", "metric", "pairs", "seeds", "mean_first",
                   "mean_second", "mean_difference", "sd_difference", "min_difference", "max_difference", "note"]
    with open(output / "pairs.csv", "w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=pair_fields)
        writer.writeheader()
        writer.writerows(paired)

    def cell(row: dict[str, Any], key: str) -> str:
        if key == "valid_runs":
            return f"{row['valid_runs']} / {row['runs']}"
        value = row.get(key)
        return "" if value is None else str(value)

    lines: list[str] = []
    for title, columns in TABLES:
        lines += [
            f"{title}:", "",
            "| " + " | ".join(name for _, name in columns) + " |",
            "|" + "---|" * len(columns),
            *("| " + " | ".join(cell(row, key) for key, _ in columns) + " |" for row in rows),
            "",
        ]
    shown = [p for p in paired if p["metric"] == "latency_all_mean_s"]
    if shown:
        lines += [
            "Steps of the stack (paired on the manifest; difference = second - first; y all, s):", "",
            "| condition | agent | a | step | pairs | first | second | difference | sd | min | max | note |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|",
            *(
                f"| {p['condition']} | {p['agent']} | {p['position']} | {p['step']} | {p['pairs']} "
                f"| {p['mean_first']} | {p['mean_second']} | {p['mean_difference']} "
                f"| {'' if p['sd_difference'] is None else p['sd_difference']} | {p['min_difference']} "
                f"| {p['max_difference']} | {p['note']} |"
                for p in shown
            ),
            "",
        ]
    react = [r for r in rows if r["agent"] == "react" and r["line"] in ("C0", "C1") and not r["injection"]]
    ran = {line: {(r["condition"], r["position"]) for r in react if r["line"] == line} for line in ("C0", "C1")}
    proxy = [r for r in react if (r["condition"], r["position"]) in ran["C0"] & ran["C1"]]
    missing = sorted({a for _, a in ran["C0"] - ran["C1"]})
    if proxy:
        head = "ReAct C0 against C1, lineage on an agent whose every call sees the whole history (with C1's reuses):"
        if missing:
            head = (f"ReAct C1 at a = {', '.join(map(str, missing))} is not run: C0 stands for it there. Its support, "
                    "C0 against C1 where both ran (with C1's reuses):")
        lines += [
            head, "",
            "| condition | a | line | y all s | LLM executions | reused |",
            "|---|---|---|---|---|---|",
            *(
                f"| {r['condition']} | {r['position']} | {r['line']} | {cell(r, 'latency_all_mean_s')} "
                f"| {cell(r, 'reasoning_per_request')} | {cell(r, 'reasoning_reused_per_request')} |"
                for r in proxy
            ),
            "",
        ]
    calm = [
        r for r in rows
        if "priv" in r["condition"] and "-r" not in r["condition"] and not r["injection"]
        and r["line"] in ("C1", "C2") and r["position"] in (2, 8)
    ]
    if calm:
        lines += [
            "Conflict-free cost by position (private dates, no b_oltp; C1 raw search, C2 predicate):", "",
            "| agent | line | a | y all s | prompt tokens / task |",
            "|---|---|---|---|---|",
            *(
                f"| {r['agent']} | {r['line']} | {r['position']} | {cell(r, 'latency_all_mean_s')} "
                f"| {cell(r, 'prompt_tokens_per_request')} |"
                for r in calm
            ),
            "",
        ]
    lines += mechanism_lines(runs, requests)
    invalid = [r for r in runs if not r["valid"]]
    if invalid:
        lines += ["Invalid runs:", ""]
        lines += [f"- {r['agent']} {r['run_id']}: {'; '.join(r['problems'])}" for r in invalid]
        lines.append("")
    lines.append(GLOSSARY)
    summary = "\n".join(lines) + "\n"
    (output / "summary.md").write_text(summary)
    return summary


def summarize(args: argparse.Namespace) -> None:
    runs = read_runs(args.directories)
    args.output.mkdir(parents=True, exist_ok=True)
    print(write_summary(runs, read_requests(args.directories), read_calls(args.directories), args.output))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    commands = parser.add_subparsers(dest="command", required=True)

    run_parser = commands.add_parser("run", help="run a stage")
    run_parser.add_argument("--stage", choices=sorted(STAGES), required=True)
    run_parser.add_argument("--agents", help="comma-separated: react, workflow")
    run_parser.add_argument("--lines", help="comma-separated: C0, C1, C2, C2-observe, C3")
    run_parser.add_argument("--positions", help="comma-separated a values: 2, 4, 6, 8")
    run_parser.add_argument("--seeds", help="comma-separated; the stage's seeds that are also given run")
    run_parser.add_argument("--workers", type=int, help="agent workers (the stages: 16, the mechanism tests 1)")
    run_parser.add_argument("--requests-per-worker", type=int, help="tasks per worker (the stages: 2)")
    run_parser.add_argument("--reasoning-seconds", type=float, help="d, a call's least time (default 0)")
    run_parser.add_argument("--b-oltp-think", type=float, help="b_oltp's mean think time (the stage's otherwise)")
    run_parser.add_argument("--llm", choices=common.LLM_BACKENDS, help="scripted, fake or real (default real)")
    run_parser.add_argument("--llm-model", help="the model's name (default gpt-4o with real)")
    run_parser.add_argument("--llm-base-url", help="a real model's API base URL (TASK8_LLM_BASE_URL)")
    run_parser.add_argument("--deadline", type=float, help=f"each task's deadline in seconds (default {DEADLINE:g})")
    run_parser.add_argument(
        "--output",
        type=Path,
        default=Path("results") / f"task8-ablation-{dt.datetime.now(dt.timezone.utc):%Y%m%dT%H%M%SZ}",
    )
    run_parser.add_argument("--resume", action="store_true", help="keep the complete runs already in --output")
    run_parser.add_argument(
        "--max-calls", type=int,
        help="stop before a run whose bound (its tasks x the deadline over "
             f"{SHORTEST_CALL_SECONDS} s a call) could take the calls made in --output, kept runs included, past this",
    )
    run_parser.add_argument(
        "--agent-error-rate", type=float, default=AGENT_ERROR_RATE,
        help=f"stop once the last {ERROR_WINDOW} runs' agent errors are {ERRORS_TO_STOP} or more and more than "
             f"this share of their LLM calls (default {AGENT_ERROR_RATE:g}; 1 never stops)",
    )

    summarize_parser = commands.add_parser("summarize", help="summarize earlier runs")
    summarize_parser.add_argument("directories", type=Path, nargs="+")
    summarize_parser.add_argument("--output", type=Path, required=True)

    args = parser.parse_args()
    {"run": run, "summarize": summarize}[args.command](args)


if __name__ == "__main__":
    main()
