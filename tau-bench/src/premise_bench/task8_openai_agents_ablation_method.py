"""
One line of Figure 8's ablation on the OpenAI Agents SDK in this process:
task8_openai_agents_ablation.install() (the line and a from
TASK8_SDK_ABLATION), then task8_openai_agents' command line with the line's
variant. task8_openai_agents_ablation_compare starts it the way
task8_compare starts the method modules. From tau-bench/:

    TASK8_LLM=fake TASK8_SDK_ABLATION='{"position": 8, "line": "early"}' \\
        PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m premise_bench.task8_openai_agents_ablation_method --variant dory-c2a \\
        --manifest manifest.json --run-id RUN --out results.json
"""

from __future__ import annotations

from premise_bench import task8_common as common
from premise_bench import task8_openai_agents as agents
from premise_bench import task8_openai_agents_ablation as ablation


def main() -> None:
    try:
        ablation.install()
    except ValueError as e:
        raise SystemExit(str(e))
    common.consistency_check = ablation.consistency_check
    common.method_cli("agents", ablation.run, __doc__.splitlines()[1], variants=agents.VARIANTS)


if __name__ == "__main__":
    main()
