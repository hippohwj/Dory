"""
One agent of the ablation of Dory's optimizations in this process:
task8_ablation.install() (the configuration from TASK8_ABLATION, a write
to inject from TASK8_ABLATION_INJECT), then task8_dory's unchanged module
as its command line runs it, with the agent's variant: react runs
--variant dory (every call sees the whole history), workflow --variant
dory-facts (whose view install points at the declared-input view). The
ablation's runner starts it the way task8_compare starts the method
modules. It installs before task8_dory is imported, so Dory's reasoning
step is versioned by the ablation's prompts. From tau-bench/:

    TASK8_ABLATION='{"position": 8, "line": "C3"}' \\
        PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core:../toolspec \\
        python -m premise_bench.task8_ablation_method --method workflow \\
        --manifest manifest.json --run-id RUN --out results.json
"""

from __future__ import annotations

import runpy
import sys

from premise_bench import task8_ablation as ablation

MODULE = "premise_bench.task8_dory"


def split_method(argv: list[str]) -> tuple[str, list[str]]:
    """--method NAME out of the arguments, and the arguments left for task8_dory's command line."""

    rest, method = [], None
    items = iter(argv)
    for arg in items:
        if arg == "--method":
            method = next(items, None)
        elif arg.startswith("--method="):
            method = arg.split("=", 1)[1]
        else:
            rest.append(arg)
    if method not in ablation.AGENTS:
        raise SystemExit(f"--method: one of {', '.join(ablation.AGENTS)}")
    if any(arg == "--variant" or arg.startswith("--variant=") for arg in rest):
        raise SystemExit("--variant comes from --method (react: dory, workflow: dory-facts)")
    return method, rest


def main() -> None:
    method, rest = split_method(sys.argv[1:])
    ablation.install()
    sys.argv = [MODULE, *rest, "--variant", ablation.AGENTS[method]]
    runpy.run_module(MODULE, run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
