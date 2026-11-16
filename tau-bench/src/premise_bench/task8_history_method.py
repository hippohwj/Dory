"""
One method of experiment 2(c) in this process: task8_history.install()
(K from TASK8_HISTORY), then the method's unchanged module as its command
line runs it (python -m premise_bench.task8_isos ...), with the arguments
that follow. task8_history_compare starts it the way task8_compare starts
the method modules. It installs before the method module is imported, so
task8_dory's reasoning step is versioned by the family's prompts. From
tau-bench/:

    TASK8_HISTORY=7 PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m premise_bench.task8_history_method --method dory-facts \\
        --manifest manifest.json --run-id RUN --out results.json --variant dory-facts
"""

from __future__ import annotations

import runpy
import sys

from premise_bench import task8_history

# method -> the module task8_compare runs it with
MODULES = {
    "plain": "premise_bench.task8_isos",
    "long-ssi": "premise_bench.task8_dbos_cc",
    "dory": "premise_bench.task8_dory",
    "dory-facts": "premise_bench.task8_dory",
}


def split_method(argv: list[str]) -> tuple[str, list[str]]:
    """--method NAME out of the arguments, and the arguments left for the method's command line."""

    rest, method = [], None
    items = iter(argv)
    for arg in items:
        if arg == "--method":
            method = next(items, None)
        elif arg.startswith("--method="):
            method = arg.split("=", 1)[1]
        else:
            rest.append(arg)
    if method not in MODULES:
        raise SystemExit(f"--method: one of {', '.join(MODULES)}")
    return method, rest


def main() -> None:
    method, rest = split_method(sys.argv[1:])
    task8_history.install()
    module = MODULES[method]
    sys.argv = [module, *rest]
    runpy.run_module(module, run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
