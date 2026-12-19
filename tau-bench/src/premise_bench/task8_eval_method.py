"""
One method of the Section 7 runs (task8_eval_compare) in this process:
hybrid-ol's open loop (task8_hybrid_ol.install(), from the TASK8_HYBRID_OL_*
variables, as task8_hybrid_ol_method), then task8_openai_agents' command
line with the arguments that follow (--variant NAME, the manifest, ...).
The program on the OpenAI Agents SDK is not changed: its run calls
task8_common.run_workers, which install() points at the open loop's.
From tau-bench/:

    TASK8_HYBRID_OL_RATE=0.0667 PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m premise_bench.task8_eval_method --variant dory-c2 \\
        --manifest manifest.json --run-id RUN --out results.json
"""

from __future__ import annotations

import runpy
import sys

from premise_bench import task8_hybrid_ol

MODULE = "premise_bench.task8_openai_agents"


def main() -> None:
    try:
        task8_hybrid_ol.install()
    except ValueError as e:
        raise SystemExit(str(e))
    sys.argv = [MODULE, *sys.argv[1:]]
    runpy.run_module(MODULE, run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
