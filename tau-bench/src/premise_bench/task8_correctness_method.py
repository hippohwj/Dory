"""
One mode of Task8_correctness in this process: task8_correctness.install(),
then the method's unchanged module as its command line runs it (python -m
premise_bench.task8_isos ...), with the arguments that follow.
task8_correctness_compare starts it the way task8_compare starts the
method modules. The modes:

    plain     task8_isos
    long-ssi  task8_dbos_cc
    dory      task8_dory's dory-facts

From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m premise_bench.task8_correctness_method --mode dory \\
        --manifest manifest.json --run-id RUN --out results.json
"""

from __future__ import annotations

import runpy
import sys

from premise_bench import task8_correctness

# mode -> the module that runs it and the arguments it adds
MODES = {
    "plain": ("premise_bench.task8_isos", []),
    "long-ssi": ("premise_bench.task8_dbos_cc", []),
    "dory": ("premise_bench.task8_dory", ["--variant", "dory-facts"]),
}


def split_mode(argv: list[str]) -> tuple[str, list[str]]:
    """--mode NAME out of the arguments, and the arguments left for the method's command line."""

    rest, mode = [], None
    items = iter(argv)
    for arg in items:
        if arg == "--mode":
            mode = next(items, None)
        elif arg.startswith("--mode="):
            mode = arg.split("=", 1)[1]
        else:
            rest.append(arg)
    if mode not in MODES:
        raise SystemExit(f"--mode: one of {', '.join(MODES)}")
    return mode, rest


def main() -> None:
    mode, rest = split_mode(sys.argv[1:])
    module, extra = MODES[mode]
    task8_correctness.install()
    sys.argv = [module, *rest, *extra]
    runpy.run_module(module, run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
