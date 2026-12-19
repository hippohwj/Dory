"""
Experiment 2(c) on the OpenAI Agents SDK (E6 of the Section 7 runs: Figure
7 (c)): task8_history_compare's runner, unchanged, with its methods
replaced in this process by the program on the SDK
(task8_openai_agents_history_method, which installs the family with K from
TASK8_HISTORY) and stages of its own. Outputs, keys (-k<K>), validity rules
and the summary by K are task8_history_compare's. N is the paper's, K + 3
reasoning calls a task (Figure 7 (c)'s x-axis, 4, 6, 8 and 10); a task on
the SDK makes one model call more, the first, which only asks for the
profile (as in task 8 on the SDK), and N does not count it. A completed
request of plain must make exactly N calls besides that one.

Methods, and the paper's lines they give with the database the run script
chooses (TASK8_DATABASE_URL, TASK8_MSSQL_*), as in task8_eval_compare:

    plain       Plain (PostgreSQL)
    long-ssi    Long-SSI (PostgreSQL), Long-2PL (SQL Server, the seat rows
                read under update locks), Long-OCC (memory-optimized tables)
    long-cache  Long-OCC + Cache (memory-optimized tables)
    dory-c2     Dory (PostgreSQL)
    dory        Dory with the plain tools (not one of the lines)

Every line calls dory-c2's tools, views and handles (TASK8_OBSERVING=c2 for
plain, long-ssi and long-cache, unless set); Dory validates early, with
repair. Options taken before the runner's own, as task8_eval_compare's:

    --sampled-latency FILE   each model call answered by the fake model and
                             held to a latency drawn from FILE, a calibration
                             of the family at K = 7 (its classes: stages(7));
                             without it give --reasoning-seconds, the fixed d
    --early-validation MODE  Dory's early_validation, repair by default

Stages:

    eval-complexity  E6: K = 1, 3, 5 and 7 (N = 4, 6, 8, 10), closed loop,
                     16 workers x 3 tasks, hotspot:0.9, seed 0, the fake
                     model, a 5400 s deadline (the family's own stage's)
    eval-calibration the calibration: K = 7, 10 workers x 10 tasks,
                     hotspot:0 (no contention), plain, gpt-4o (--llm real,
                     the base URL and key in TASK8_LLM_BASE_URL and
                     TASK8_LLM_API_KEY; TASK8_LLM_CALL_CAP the approved
                     count), a 300 s deadline

From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m premise_bench.task8_openai_agents_history_compare run \\
        --sampled-latency results/eval-calibration-gpt-4o/history.json \\
        --stage eval-complexity --methods plain,long-ssi,dory-c2 --output results/eval-e6-pg
"""

from __future__ import annotations

import os
import sys

from premise_bench import task8_compare as compare
from premise_bench import task8_history_compare as history_compare
from premise_bench.task8_eval_compare import take

LAUNCHER = "premise_bench.task8_openai_agents_history_method"
VARIANTS = ("plain", "long-ssi", "long-cache", "dory-c2", "dory")
METHODS: dict[str, tuple[str, list[str]]] = {v: (LAUNCHER, ["--variant", v]) for v in VARIANTS}

# N = K + 3, the paper's: pick_history and review_history_1 .. K - 1 (K calls), then search_params,
# confirm_booking and final_response. The profile's call, lookup_user, comes on top and N does not count it.
CALLS_BEYOND_K = 3
UNCOUNTED_STAGES = ("lookup_user",)

STAGES = {
    "eval-complexity": {
        "histories": [1, 3, 5, 7],
        "workers": [16],
        "policies": ["hotspot:0.9"],
        "reasoning_seconds": [0.0],
        "seeds": [0],
        "requests_per_worker": 3,
        "deadline": 5400.0,
        "llm": "fake",
    },
    "eval-calibration": {
        "histories": [7],
        "workers": [10],
        "policies": ["hotspot:0"],
        "reasoning_seconds": [0.0],
        "seeds": [0],
        "requests_per_worker": 10,
        "deadline": 300.0,
        "llm": "real",
        "llm_model": "gpt-4o",
    },
}


def install() -> None:
    """The methods, stages and call count in task8_history_compare's tables, in this process."""

    history_compare.METHODS.clear()
    history_compare.METHODS.update(METHODS)
    compare.METHODS = METHODS  # the matrix checks the methods against task8_compare's table
    history_compare.STAGES.update(STAGES)
    history_compare.EXACT_CALLS = ("plain",)
    history_compare.CALLS_BEYOND_K = CALLS_BEYOND_K
    history_compare.UNCOUNTED_STAGES = UNCOUNTED_STAGES
    compare.PROTECTED = tuple(dict.fromkeys((*compare.PROTECTED, "long-cache", "dory-c2a", "dory-c2")))


def value(argv: list[str], name: str) -> str | None:
    """The value of --name VALUE (or --name=VALUE) in argv, None without it."""

    for i, arg in enumerate(argv):
        if arg == name and i + 1 < len(argv):
            return argv[i + 1]
        if arg.startswith(name + "="):
            return arg.split("=", 1)[1]
    return None


def main() -> None:
    install()
    argv = sys.argv[1:]
    sampled, argv = take(argv, "--sampled-latency")
    early, argv = take(argv, "--early-validation")
    if argv and argv[0] == "run":
        given = {argument.split("=", 1)[0] for argument in argv[1:]}
        stage = value(argv, "--stage")
        llm = value(argv, "--llm") or history_compare.STAGES.get(stage or "", {}).get("llm")
        real = llm == "real"
        if sampled is None and not real and "--reasoning-seconds" not in given:
            raise SystemExit("run: --sampled-latency FILE, or --reasoning-seconds for a fixed d")
        if sampled is not None:
            if real:
                raise SystemExit("--sampled-latency holds the fake model's calls to drawn latencies, not a real model's")
            if not os.path.isfile(sampled):
                raise SystemExit(f"--sampled-latency {sampled}: no such file")
            os.environ["TASK8_SAMPLED_LATENCY"] = os.path.abspath(sampled)
        os.environ["TASK8_EARLY_VALIDATION"] = early or "repair"
        os.environ.setdefault("TASK8_OBSERVING", "c2")
        if "--llm" not in given and stage is None:
            argv += ["--llm", "fake"]
    sys.argv = [sys.argv[0], *argv]
    history_compare.main()


if __name__ == "__main__":
    main()
