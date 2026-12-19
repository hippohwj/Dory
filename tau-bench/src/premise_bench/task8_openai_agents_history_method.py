"""
One method of experiment 2(c) on the OpenAI Agents SDK in this process:
task8_openai_agents_history.install() (K from TASK8_HISTORY), then
task8_openai_agents' command line (--variant NAME, the manifest, ...), the
run recording K. task8_openai_agents_history_compare starts it the way
task8_compare starts the method modules. From tau-bench/:

    TASK8_HISTORY=7 PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m premise_bench.task8_openai_agents_history_method --variant dory-c2 \\
        --manifest manifest.json --run-id RUN --out results.json
"""

from __future__ import annotations

import sys

from premise_bench import task8_common as common
from premise_bench import task8_openai_agents as agents
from premise_bench import task8_openai_agents_history as family


def main() -> None:
    try:
        family.install()
    except ValueError as e:
        raise SystemExit(str(e))
    # What task8_openai_agents does when it runs as the method process.
    agents.EXCHANGES = agents.exchanges_beside(sys.argv[1:])
    common.consistency_check = agents.consistency_check
    common.method_cli("agents", family.run, __doc__.splitlines()[1], variants=agents.VARIANTS)


if __name__ == "__main__":
    main()
