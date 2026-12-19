"""
The Section 7 runs of task 8 (E1: Figure 6 and Table 3; E8: Figure 9) on
the OpenAI Agents SDK: hybrid-ol's runner (task8_hybrid_ol_compare),
unchanged, with its methods replaced in this process by the program on the
SDK (task8_openai_agents, each started through task8_eval_method, which
installs hybrid-ol's open loop) and three stages of its own. The runner's
outputs, keys, validity rules and measured window are hybrid-ol's.

Methods, and the paper's lines they give with the database the run
script chooses (TASK8_DATABASE_URL, TASK8_MSSQL_*):

    plain       Plain (PostgreSQL)
    long-ssi    Long-SSI (PostgreSQL), Long-2PL (SQL Server, the seat rows
                read under update locks), Long-OCC (SQL Server's
                memory-optimized tables)
    long-cache  Long-OCC + Cache (memory-optimized tables)
    dory-c2     Dory (PostgreSQL)

Every line calls dory-c2's tools, views and handles: plain, long-ssi and
long-cache with TASK8_OBSERVING=c2. Dory validates early, with repair
(TASK8_EARLY_VALIDATION).

Options taken before the runner's own (run):

    --sampled-latency FILE   each model call answered by the fake model and
                             held to a latency drawn from FILE, a calibration
                             (premise_bench.sampled_model;
                             TASK8_SAMPLED_LATENCY); without it give
                             --reasoning-seconds, the fixed d
    --early-validation MODE  Dory's early_validation, repair by default

Stages (one invocation a point where the manifest's size goes with the
rate: --workers W gives 5 W requests):

    eval-rate    E1 (a)(b): the requests alone, open loop, hotspot:0.9, 5 a
                 worker, a 100 s deadline from the arrival, no warm-up, 300
                 s measured; give --arrival-rate R/60 and --workers R for R
                 requests a minute (R = 64: --workers 32, the 160 fixtures,
                 --measure 150)
    eval-skew    E1 (c)(d): the same at hotspot:0 to 1 and one rate (8 a
                 minute unless --arrival-rate and --workers say otherwise)
    eval-cross   E8: hybrid-ol's cross with no price change (seat_hold 50,
                 ops_retime 50), hotspot:0.8, 4 requests a minute beside
                 500, 700 and 900 OLTP transactions a second (--oltp-streams
                 50,70,90); the T-line's points with --workers 2 or 6,
                 --arrival-rate 2/60 or 6/60 and --oltp-streams 70.
                 Long-OCC's lines add --oltp-procedures.

The model is the fake one (--llm fake). From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m premise_bench.task8_eval_compare run --sampled-latency CALIBRATION.json \\
        --stage eval-rate --arrival-rate 0.0666667 --workers 4 --output results/eval-e1-pg
"""

from __future__ import annotations

import os
import sys

from premise_bench import task8_compare as compare
from premise_bench import task8_hybrid_ol_compare as hybrid_ol_compare

LAUNCHER = "premise_bench.task8_eval_method"
VARIANTS = ("plain", "long-ssi", "long-cache", "dory-c2")
METHODS: dict[str, tuple[str, list[str]]] = {v: (LAUNCHER, ["--variant", v]) for v in VARIANTS}

# E1: the requests alone, open loop. The x axis is the arrival rate; no OLTP transaction.
OPEN = {
    "workers": [4], "policies": ["hotspot:0.9"], "requests_per_worker": 5, "arrival_rates": [4 / 60],
    "reasoning_seconds": [0.0], "seeds": [0], "deadline": 100.0, "oltp_streams": [0],
    "warmup": 0.0, "measure": 300.0, "methods": ["plain", "long-ssi", "dory-c2"],
}
STAGES = {
    "eval-rate": OPEN,
    "eval-skew": {
        **OPEN, "workers": [8], "arrival_rates": [8 / 60],
        "policies": ["hotspot:0", "hotspot:0.25", "hotspot:0.5", "hotspot:0.75", "hotspot:0.9", "hotspot:1"],
    },
    # E8: hybrid-ol's cross (CROSS), no price change, the calls sampled.
    "eval-cross": {
        **hybrid_ol_compare.CROSS, "reasoning_seconds": [0.0], "oltp_mix": "seat_hold:50,ops_retime:50",
        "methods": ["plain", "long-ssi", "dory-c2"],
    },
}


def take(argv: list[str], name: str) -> tuple[str | None, list[str]]:
    """--name VALUE (or --name=VALUE) out of argv, and the arguments left."""

    value, rest = None, []
    items = iter(argv)
    for arg in items:
        if arg == name:
            value = next(items, None)
            if value is None:
                raise SystemExit(f"{name} needs a value")
        elif arg.startswith(name + "="):
            value = arg.split("=", 1)[1]
        else:
            rest.append(arg)
    return value, rest


def install() -> None:
    """The methods and stages in the runner's tables, in this process."""

    hybrid_ol_compare.METHODS.clear()
    hybrid_ol_compare.METHODS.update(METHODS)
    hybrid_ol_compare.STAGES.update(STAGES)
    compare.PROTECTED = tuple(dict.fromkeys((*compare.PROTECTED, "long-cache", "dory-c2")))


def main() -> None:
    install()
    argv = sys.argv[1:]
    sampled, argv = take(argv, "--sampled-latency")
    early, argv = take(argv, "--early-validation")
    if argv and argv[0] == "run":
        given = {argument.split("=", 1)[0] for argument in argv[1:]}
        if sampled is None and "--reasoning-seconds" not in given:
            raise SystemExit("run: --sampled-latency FILE, or --reasoning-seconds for a fixed d")
        if sampled is not None:
            if not os.path.isfile(sampled):
                raise SystemExit(f"--sampled-latency {sampled}: no such file")
            os.environ["TASK8_SAMPLED_LATENCY"] = os.path.abspath(sampled)
        os.environ["TASK8_EARLY_VALIDATION"] = early or "repair"
        os.environ.setdefault("TASK8_OBSERVING", "c2")
        if "--llm" not in given:
            argv += ["--llm", "fake"]
    sys.argv = [sys.argv[0], *argv]
    hybrid_ol_compare.main()


if __name__ == "__main__":
    main()
