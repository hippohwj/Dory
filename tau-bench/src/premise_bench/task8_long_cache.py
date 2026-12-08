"""
Task 8 as long-ssi's one long SERIALIZABLE transaction on DBOS, with a
prompt cache in front of the model and the search reduced to its facts:
long-ssi-facts. The transaction is long-ssi's (task8_dbos_cc.py, not
changed): a whole attempt, from the first read to the final response, in
one @ds.transaction() on its datasource and at its isolation level
(SERIALIZABLE; on SQL Server's memory-optimized tables from the tables'
views), the same tools and deadline, and DBOS running the whole attempt
again after a serialization failure. What differs is the reasoning calls:

- the calls after the search see facts_view's projection of it, as
  dory-facts' do (the fare, whether two seats and one seat are free), so a
  changed seat count leaves every prompt as it was, and only a changed
  fare or a flight without two free seats changes one;
- each call asks the prompt cache first (task8_prompt_cache), so an
  attempt that runs again sends the model only the calls whose prompt
  changed, and an attempt whose prompts were all answered before takes
  only as long as its SQL.

The cache holds one run's answers in this process and is emptied when a
run begins. A record adds prompt_cache: its hits and misses by stage (a
miss is a reasoning call, counted in reasoning as before; a hit is not).
Workflow IDs are task8-long-ssi-facts-<run ID>-<request ID>. --hybrid-ol
runs it as a method of hybrid-ol, task8_hybrid_ol.install() first, as
task8_hybrid_ol_method does for the other methods
(task8_long_cache_compare starts it so). The business database must exist
when this module is imported (task8_dbos_cc migrates its datasource). From
tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m premise_bench.task8_long_cache \\
        --manifest manifest.json --run-id RUN --out results.json
"""

from __future__ import annotations

import sys
from typing import Any

from dbos import DBOS, SetWorkflowID

from premise_bench import task8_common as common
from premise_bench import task8_dbos_cc as long_ssi
from premise_bench.task8_prompt_cache import PromptCache

METHOD = "long-ssi-facts"

CACHE = PromptCache()


# ============================================================
# One attempt in one transaction
# ============================================================

@long_ssi.ds.transaction(isolation_level=long_ssi.ISOLATION)  # type: ignore[arg-type]
def attempt_facts(req: dict[str, Any]) -> dict[str, Any]:
    """long-ssi's attempt (task8_dbos_cc.attempt), its calls on the facts and through the cache."""

    session = long_ssi.ds.sql_session()
    common.count_tool_attempt("attempt")
    common.enforce_deadline(session)

    def db(name: str, **args: Any) -> Any:
        common.count_tool_attempt(name)
        common.enforce_deadline(session)
        return common.TOOLS[name](session, **args)

    def reason(stage: str, inputs: list[list[Any]]) -> dict[str, Any]:
        return CACHE.reason(req["request_id"], stage, inputs, common.reasoning_call)

    return common.task8_body(req, db=db, reason=reason, view=common.facts_view)


@DBOS.workflow()
def run_request_facts(req: dict[str, Any]) -> dict[str, Any]:
    return attempt_facts(req)


def workflow_id(run_id: str, req: dict[str, Any]) -> str:
    return f"task8-{METHOD}-{run_id}-{req['request_id']}"


def execute_logical_request(req: dict[str, Any], run_id: str) -> dict[str, Any]:
    with SetWorkflowID(workflow_id(run_id, req)):
        return run_request_facts(req)


# ============================================================
# A run
# ============================================================

def run(
    manifest: dict[str, Any],
    run_id: str,
    deadline: float = common.DEADLINE_SECONDS,
    b_oltp: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One run of the manifest in this process (task8_common.run_on_dbos), the cache emptied first."""

    CACHE.clear()
    result = common.run_on_dbos(
        METHOD,
        long_ssi.ds,
        manifest,
        run_id,
        execute=lambda req: execute_logical_request(req, run_id),
        workflow_id=lambda req: workflow_id(run_id, req),
        deadline=deadline,
        record_extra=lambda req: {"prompt_cache": CACHE.counts(req["request_id"])},
        retry_units="attempts",
        b_oltp=b_oltp,
    )
    result["prompt_cache"] = {"prompts": len(CACHE)}
    return result


def main(argv: list[str]) -> None:
    """The method's command line; --hybrid-ol installs hybrid-ol in this process first."""

    if "--hybrid-ol" in argv:
        argv.remove("--hybrid-ol")
        from premise_bench import task8_hybrid_ol

        try:
            task8_hybrid_ol.install()
        except ValueError as e:
            raise SystemExit(str(e))
    sys.argv = [sys.argv[0], *argv]
    common.method_cli(METHOD, run, __doc__.splitlines()[1])


if __name__ == "__main__":
    main(sys.argv[1:])
