"""
Task 8's comparison with the methods on the OpenAI Agents SDK.

task8_compare, unchanged, with its methods replaced in this process by
task8_openai_agents' (plain, long-ssi and dory, under the same names): the same
matrix, stages, manifests, validity rules and outputs (config.json,
manifests/, runs/, logs/, runs.jsonl, requests.jsonl, model_calls.jsonl,
summary.md, sweep.csv). A request there is an agent run of task8_body's
four reasoning calls, after the program has read the profile as task8_body
does; the three-call variant (--calls 3) has no counterpart. In the result
sets made before 2026-11-30 the model asked for the profile in a fifth call
(lookup_user in their records' reasoning), so their times and call counts
are not to be read against a DBOS result set's without that in mind.
dory-facts has no counterpart either: the model is sent what the tools
returned.

Two defaults differ: the model is the fake one (--llm fake: the agents
always call a model over HTTP), and the output directory is
results/task8-openai-agents-<UTC time>. From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-dbos:../dory-core \\
        python -m premise_bench.task8_openai_agents_compare run --workers 4 \\
        --policies hotspot:1 --reasoning-seconds 0.2 --requests-per-worker 2

    python -m premise_bench.task8_openai_agents_compare summarize DIRECTORY... --output OUT
"""

from __future__ import annotations

import datetime as dt
import sys

from premise_bench import task8_openai_agents
from premise_bench import task8_compare as compare

# method -> (module, its command-line arguments), as task8_compare.METHODS.
METHODS: dict[str, tuple[str, list[str]]] = {
    variant: ("premise_bench.task8_openai_agents", ["--variant", variant]) for variant in task8_openai_agents.VARIANTS
}


def main() -> None:
    compare.METHODS = METHODS
    if len(sys.argv) > 1 and sys.argv[1] == "run":
        given = {argument.split("=", 1)[0] for argument in sys.argv[2:]}
        if "--llm" not in given:
            sys.argv += ["--llm", "fake"]
        if "--output" not in given:
            now = dt.datetime.now(dt.timezone.utc)
            sys.argv += ["--output", f"results/task8-openai-agents-{now:%Y%m%dT%H%M%SZ}"]
    compare.main()


if __name__ == "__main__":
    main()
