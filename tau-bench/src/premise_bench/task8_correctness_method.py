"""
One mode of Task8_correctness in this process: task8_correctness.install(),
then task8_openai_agents' command line with the mode's method and the
arguments that follow. task8_correctness_compare starts it the way
task8_compare starts the method modules. The modes, and their methods of
task8_openai_agents:

    plain     plain
    long-ssi  long-ssi
    dory      dory-c2

As in the final report's experiments, the three call the same tools, with
views and handles (TASK8_OBSERVING=c2 for plain and long-ssi), and Dory
runs with early validation; task8_correctness_compare sets both.

From tau-bench/:

    TASK8_OBSERVING=c2 PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m premise_bench.task8_correctness_method --mode dory \\
        --manifest manifest.json --run-id RUN --out results.json
"""

from __future__ import annotations

import sys

from premise_bench import task8_common as common
from premise_bench import task8_correctness
from premise_bench import task8_openai_agents as agents

# mode -> the method (--variant) of task8_openai_agents that runs it
MODES = {"plain": "plain", "long-ssi": "long-ssi", "dory": "dory-c2"}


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
    task8_correctness.install()
    # As task8_openai_agents does when it runs as the method process.
    common.consistency_check = task8_correctness.consistency_check
    sys.argv = [sys.argv[0], *rest, "--variant", MODES[mode]]
    common.method_cli("agents", agents.run, __doc__.splitlines()[1], variants=agents.VARIANTS)


if __name__ == "__main__":
    main()
