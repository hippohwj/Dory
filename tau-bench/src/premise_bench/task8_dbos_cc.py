"""
Task 8 as one long SERIALIZABLE transaction on DBOS (long-ssi), beside
task7_dbos_cc.py: the dory-dbos package with no Dory configuration. A whole
attempt, from the first read to the final response, runs in one
@ds.transaction() (SERIALIZABLE by default, which in PostgreSQL is SSI);
the four reasoning calls run inside it, so the transaction stays open
through them. On a serialization failure DBOS reruns the whole attempt in
a new transaction, with a fresh history: no tool result of a failed
attempt is reused.

Deadline: each attempt and each tool call start with enforce_deadline()
(DeadlineExceeded once the request's deadline has passed, else
statement_timeout set to the time left), and the reasoning calls stop at
the deadline, so neither DBOS's rerun loop nor a statement blocked on a
lock runs past it. A cancelled statement (57014) and DeadlineExceeded are
not serialization failures, so DBOS does not rerun them; the transaction
rolls back.

Each attempt is counted ("attempt" in the record's tool_attempts), as is
each tool call. Workflow IDs are task8-long-ssi-<run ID>-<request ID>.
The business database must exist when this module is imported
(build-template creates it). From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m premise_bench.task8_dbos_cc --manifest manifest.json \\
        --run-id RUN --out results.json
"""

from __future__ import annotations

from typing import Any

from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource

from premise_bench import task8_common as common


METHOD = "long-ssi"

ds = SQLAlchemyDatasource.create(
    common.database_url(common.TASK8_DATABASE),
    engine_kwargs={"pool_size": common.POOL_SIZE, "max_overflow": 0},
)


# ============================================================
# One attempt in one transaction
# ============================================================

# On SQL Server's memory-optimized tables (TASK8_MSSQL_TABLES=memory) the
# tables' views ask for SERIALIZABLE and the session must not (task8_mssql.py).
ISOLATION = "READ COMMITTED" if common.MSSQL_MEMORY else "SERIALIZABLE"


@ds.transaction(isolation_level=ISOLATION)  # type: ignore[arg-type]
def attempt(req: dict[str, Any]) -> dict[str, Any]:
    """The whole request in one SERIALIZABLE transaction; DBOS reruns it on 40001/40P01."""

    session = ds.sql_session()
    common.count_tool_attempt("attempt")
    common.enforce_deadline(session)

    def db(name: str, **args: Any) -> Any:
        common.count_tool_attempt(name)
        common.enforce_deadline(session)
        return common.TOOLS[name](session, **args)

    return common.task8_body(req, db=db, reason=common.reasoning_call)


@DBOS.workflow()
def run_request(req: dict[str, Any]) -> dict[str, Any]:
    return attempt(req)


def workflow_id(run_id: str, req: dict[str, Any]) -> str:
    return f"task8-{METHOD}-{run_id}-{req['request_id']}"


def execute_logical_request(req: dict[str, Any], run_id: str) -> dict[str, Any]:
    with SetWorkflowID(workflow_id(run_id, req)):
        return run_request(req)


# ============================================================
# A run
# ============================================================

def run(
    manifest: dict[str, Any],
    run_id: str,
    deadline: float = common.DEADLINE_SECONDS,
    b_oltp: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One run of the manifest in this process (task8_common.run_on_dbos), with b_oltp beside it when given."""

    return common.run_on_dbos(
        METHOD,
        ds,
        manifest,
        run_id,
        execute=lambda req: execute_logical_request(req, run_id),
        workflow_id=lambda req: workflow_id(run_id, req),
        deadline=deadline,
        retry_units="attempts",
        b_oltp=b_oltp,
    )


if __name__ == "__main__":
    common.method_cli(METHOD, run, __doc__.splitlines()[1])
