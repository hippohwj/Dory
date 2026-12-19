"""
Task 8's comparison with the methods on the OpenAI Agents SDK.

task8_compare, unchanged, with its methods replaced in this process by
task8_openai_agents' (plain, long-ssi and dory, under the same names): the same
matrix, stages, manifests, validity rules and outputs (config.json,
manifests/, runs/, logs/, runs.jsonl, requests.jsonl, model_calls.jsonl,
summary.md, sweep.csv). A request there is an agent run of five model calls:
task8_body's four reasoning calls and, before them, the call in which the
model asks for the profile, which is not held to d (TASK8_LOOKUP_SECONDS).
So a request takes about as long as a DBOS request and counts one model
call more; in the result sets made before 2026-11-30 that call took d too.
The three-call variant (--calls 3) has no counterpart, and neither has
dory-facts: the model is sent what the tools returned. Two methods with
views and handles, dory-c2a and dory-c2: dory whose tools declare their
results (@observed), the model reading only the facts its decision needs
(c2a: the fare and the seat facts; c2: three conditions, the fare kept as a
handle that the charge and the reply use); their consistency check is on
what the calls read.
TASK8_OBSERVING=c2a or c2 has plain and long-ssi call the tools so too.

Two defaults differ: the model is the fake one (--llm fake: the agents
always call a model over HTTP), and the output directory is
results/task8-openai-agents-<UTC time>. From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-dbos:../dory-core:../toolspec \\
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
    compare.PROTECTED = (*compare.PROTECTED, "long-cache", "dory-c2a", "dory-c2")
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
