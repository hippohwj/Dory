"""P1: aod_meta.workflow_status and aod_meta.memo on PostgreSQL (design §7.3,
§8.2, §8.3, Appendix B). Each test uses a tenant of its own, so the rows of
different tests never meet."""

from __future__ import annotations

import time
import uuid
from types import SimpleNamespace

import pytest
import sqlalchemy as sa

from dbos._aod._binding import DatabaseBinding, migrate_engine
from dbos._aod._codec import Canonicalizer, Projector, TaggedJsonCodec
from dbos._aod._config import AodConfig
from dbos._aod._errors import AodError, CanonicalError, Reason
from dbos._aod._memo_store import PostgresMemoStore
from dbos._aod._status import BudgetKind, PostgresWorkflowStatusStore
from dbos._aod._types import (
    Invocation,
    Outcome,
    StepCall,
    StepKey,
    StepKind,
    StepResult,
    WorkflowExecution,
    WorkflowStatus,
)


def make(engine: sa.Engine, database_url: str, **settings: object) -> SimpleNamespace:
    config = AodConfig(
        database_url=database_url, tenant_id=f"tenant-{uuid.uuid4().hex[:8]}", **settings  # type: ignore[arg-type]
    )
    migrate_engine(engine)
    canon = Canonicalizer(
        TaggedJsonCodec(), Projector(), max_input_bytes=1 << 20, max_result_bytes=1 << 20
    )
    status = PostgresWorkflowStatusStore(engine, config, canon.digest, canon.codec.name)
    return SimpleNamespace(
        config=config,
        canon=canon,
        status=status,
        memo=PostgresMemoStore(status, canon.codec.name),
        binding=DatabaseBinding(config, engine=engine, canon=canon, status=status),
    )


def row(engine: sa.Engine, s: SimpleNamespace, workflow_id: str) -> sa.Row:
    with engine.connect() as conn:
        return conn.execute(
            sa.text(
                "SELECT * FROM aod_meta.workflow_status"
                " WHERE tenant_id = :t AND workflow_id = :w"
            ),
            {"t": s.config.tenant_id, "w": workflow_id},
        ).one()


def init(s: SimpleNamespace, workflow_id: str, execution_id: str, input_bytes: bytes = b"in") -> WorkflowExecution:
    result = s.status.init_workflow(workflow_id, "refund_agent", input_bytes, execution_id)
    assert result.status is WorkflowStatus.PENDING
    assert result.execution is not None
    return result.execution


@pytest.fixture
def s(engine: sa.Engine, database_url: str) -> SimpleNamespace:
    return make(engine, database_url)


@pytest.fixture
def table(engine: sa.Engine, schema: str) -> str:
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {schema}.refunds (id int PRIMARY KEY)")
    return f"{schema}.refunds"


def count(engine: sa.Engine, table: str) -> int:
    with engine.connect() as conn:
        return int(conn.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar_one())


def test_migrate_is_idempotent(engine: sa.Engine) -> None:
    migrate_engine(engine)
    migrate_engine(engine)
    with engine.connect() as conn:
        tables = set(
            conn.exec_driver_sql(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'aod_meta'"
            ).scalars()
        )
    assert {"workflow_status", "memo"} <= tables


def test_a_new_execution_takes_the_workflow_over(engine: sa.Engine, s: SimpleNamespace) -> None:
    first = init(s, "wf", "x1")
    second = init(s, "wf", "x2")
    assert row(engine, s, "wf").execution_id == "x2"
    with pytest.raises(AodError) as info:
        s.status.check_owner(first)
    assert info.value.reason is Reason.LOST_OWNERSHIP
    s.status.check_owner(second)


def test_the_same_workflow_id_with_another_input_or_name_is_refused(s: SimpleNamespace) -> None:
    init(s, "wf", "x1", b"input-a")
    with pytest.raises(AodError) as info:
        s.status.init_workflow("wf", "refund_agent", b"input-b", "x2")
    assert info.value.reason is Reason.INPUT_MISMATCH
    with pytest.raises(AodError) as info:
        s.status.init_workflow("wf", "another_workflow", b"input-a", "x2")
    assert info.value.reason is Reason.INPUT_MISMATCH


def test_budgets_are_counted_in_the_row(engine: sa.Engine, database_url: str) -> None:
    s = make(engine, database_url, max_attempts=2, max_step_executions=1)
    e = init(s, "wf", "x1")
    s.status.reserve(e, BudgetKind.ATTEMPT)
    s.status.reserve(e, BudgetKind.ATTEMPT)
    with pytest.raises(AodError) as info:
        s.status.reserve(e, BudgetKind.ATTEMPT)
    assert info.value.reason is Reason.BUDGET_EXHAUSTED
    s.status.reserve(e, BudgetKind.STEP_EXECUTION)
    with pytest.raises(AodError) as info:
        s.status.reserve(e, BudgetKind.STEP_EXECUTION)
    assert info.value.reason is Reason.BUDGET_EXHAUSTED
    r = row(engine, s, "wf")
    assert (r.attempts_used, r.step_executions_used) == (2, 1)
    # A new execution keeps counting from where the workflow is.
    e2 = init(s, "wf", "x2")
    with pytest.raises(AodError) as info:
        s.status.reserve(e2, BudgetKind.ATTEMPT)
    assert info.value.reason is Reason.BUDGET_EXHAUSTED


def test_the_deadline_is_checked_on_reserve(engine: sa.Engine, database_url: str) -> None:
    s = make(engine, database_url, deadline_seconds=0.0)
    e = init(s, "wf", "x1")
    time.sleep(0.01)
    with pytest.raises(AodError) as info:
        s.status.reserve(e, BudgetKind.ATTEMPT)
    assert info.value.reason is Reason.DEADLINE_EXCEEDED


def test_the_outcome_commits_with_the_workflow_writes(
    engine: sa.Engine, s: SimpleNamespace, table: str
) -> None:
    e = init(s, "wf", "x1")
    output = s.canon.result_bytes({"amount_cents": 20000})

    # Rolled back with V: neither the write nor the outcome remain.
    v = s.binding.begin()
    v.connection.exec_driver_sql(f"INSERT INTO {table} VALUES (1)")
    s.status.update_outcome_in(v, e, WorkflowStatus.SUCCESS, Outcome("output", output), None)
    s.binding.rollback(v)
    assert count(engine, table) == 0
    assert row(engine, s, "wf").status == "PENDING"

    # Committed with V: both do.
    v = s.binding.begin()
    v.connection.exec_driver_sql(f"INSERT INTO {table} VALUES (1)")
    s.binding.commit(v, e, WorkflowStatus.SUCCESS, Outcome("output", output))
    assert count(engine, table) == 1
    r = row(engine, s, "wf")
    assert (r.status, bytes(r.output_bytes), r.output_codec) == ("SUCCESS", output, s.canon.codec.name)
    assert r.completed_at is not None

    # A retry or recovery gets the recorded outcome and runs nothing.
    again = s.status.init_workflow("wf", "refund_agent", b"in", "x3")
    assert again.status is WorkflowStatus.SUCCESS and again.execution is None
    assert again.outcome == Outcome("output", output)
    assert row(engine, s, "wf").execution_id == "x1"


def test_a_replaced_execution_cannot_commit(
    engine: sa.Engine, s: SimpleNamespace, table: str
) -> None:
    old = init(s, "wf", "x1")
    init(s, "wf", "x2")
    v = s.binding.begin()
    v.connection.exec_driver_sql(f"INSERT INTO {table} VALUES (1)")
    with pytest.raises(AodError) as info:
        s.binding.commit(v, old, WorkflowStatus.SUCCESS, Outcome("output", b"{}"))
    assert info.value.reason is Reason.LOST_OWNERSHIP
    assert not v.active  # V was rolled back
    assert count(engine, table) == 0
    r = row(engine, s, "wf")
    assert (r.status, r.execution_id) == ("PENDING", "x2")


def test_a_business_error_is_committed_as_error(engine: sa.Engine, s: SimpleNamespace) -> None:
    e = init(s, "wf", "x1")
    detail = s.canon.result_bytes({"kind": "declared", "type": "RefundRejected"})
    v = s.binding.begin()
    s.binding.commit(
        v, e, WorkflowStatus.ERROR, Outcome("business_error", detail), Reason.BUSINESS_ERROR
    )
    again = s.status.init_workflow("wf", "refund_agent", b"in", "x2")
    assert again.status is WorkflowStatus.ERROR
    assert again.error_reason is Reason.BUSINESS_ERROR
    assert again.outcome == Outcome("business_error", detail)


def test_other_errors_are_recorded_without_an_outcome(engine: sa.Engine, s: SimpleNamespace) -> None:
    e = init(s, "wf", "x1")
    s.status.record_error(e, Reason.NONDETERMINISTIC_WORKFLOW)
    again = s.status.init_workflow("wf", "refund_agent", b"in", "x2")
    assert again.status is WorkflowStatus.ERROR
    assert again.error_reason is Reason.NONDETERMINISTIC_WORKFLOW
    assert again.outcome is None


def test_cancel(engine: sa.Engine, s: SimpleNamespace) -> None:
    e = init(s, "wf", "x1")
    assert s.status.cancel("wf") is WorkflowStatus.CANCELLED
    with pytest.raises(AodError) as info:
        s.status.check_owner(e)
    assert info.value.reason is Reason.CANCELLED
    assert s.status.init_workflow("wf", "refund_agent", b"in", "x2").status is WorkflowStatus.CANCELLED

    # A finished workflow stays as it is.
    done = init(s, "done", "x1")
    s.binding.commit(s.binding.begin(), done, WorkflowStatus.SUCCESS, Outcome("output", b"{}"))
    assert s.status.cancel("done") is WorkflowStatus.SUCCESS
    assert row(engine, s, "done").status == "SUCCESS"


def call(step_id: int, name: str, kind: StepKind = StepKind.DB) -> StepCall:
    version = "v1" if kind is StepKind.COMPUTE else None
    return StepCall(
        StepKey(step_id, name), kind, name, version, f"{name}-input".encode(),
        Invocation(lambda: None, (), {}),
    )


def memo_rows(engine: sa.Engine, s: SimpleNamespace, workflow_id: str) -> list[sa.Row]:
    with engine.connect() as conn:
        return list(
            conn.execute(
                sa.text(
                    "SELECT step_id, kind, function_name, contract_version, output_bytes,"
                    " error_bytes FROM aod_meta.memo WHERE tenant_id = :t AND workflow_id = :w"
                    " ORDER BY step_id"
                ),
                {"t": s.config.tenant_id, "w": workflow_id},
            )
        )


def test_memo_rows_are_overwritten_and_truncated(engine: sa.Engine, s: SimpleNamespace) -> None:
    e = init(s, "wf", "x1")
    s.memo.write(e, call(0, "read_order"), None, b"h0", StepResult(output=b"40000"))
    s.memo.write(e, call(1, "propose_refund", StepKind.COMPUTE), "v1|aod", b"h1", StepResult(output=b"p"))
    s.memo.write(e, call(2, "create_refund"), None, b"h2", StepResult(output=b"null"))
    assert [r.step_id for r in memo_rows(engine, s, "wf")] == [0, 1, 2]

    # repair(memo, 1): keep step 0, overwrite from step 1 on.
    s.memo.truncate(e, 1)
    assert [r.step_id for r in memo_rows(engine, s, "wf")] == [0]
    error = CanonicalError("ValueError", None, None, None, "model timed out")
    s.memo.write(e, call(1, "propose_refund", StepKind.COMPUTE), "v1|aod", b"h1", StepResult(error=error))
    rows = memo_rows(engine, s, "wf")
    assert [(r.step_id, r.kind) for r in rows] == [(0, "db"), (1, "compute")]
    assert rows[1].output_bytes is None and b"model timed out" in bytes(rows[1].error_bytes)

    # The same step_id again replaces the row.
    s.memo.write(e, call(1, "propose_refund", StepKind.COMPUTE), "v1|aod", b"h1", StepResult(output=b"q"))
    rows = memo_rows(engine, s, "wf")
    assert len(rows) == 2 and bytes(rows[1].output_bytes) == b"q" and rows[1].error_bytes is None


def test_a_replaced_execution_cannot_write_the_memo(engine: sa.Engine, s: SimpleNamespace) -> None:
    old = init(s, "wf", "x1")
    init(s, "wf", "x2")
    with pytest.raises(AodError) as info:
        s.memo.write(old, call(0, "read_order"), None, b"h0", StepResult(output=b"1"))
    assert info.value.reason is Reason.LOST_OWNERSHIP
    with pytest.raises(AodError):
        s.memo.truncate(old, 0)
    assert memo_rows(engine, s, "wf") == []
