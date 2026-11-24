"""The refund agent in examples/: run as examples/README.md runs it, and with
a concurrent refund that makes validate miss and repair run.

The script runs in new Python processes at DORY_LOG_LEVEL=DEBUG, on a SQLite
file in the test's directory or on a new PostgreSQL database (with
DORY_TEST_DATABASE_URL; the role must be allowed to create databases, as
the script's tenant and request ID are fixed). Its agent calls the fake
model server it starts, with a short latency.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import pytest
import sqlalchemy as sa

import dory
import dory_openai_agents
from conftest import DATABASE_URL, Business, Events, FakeModel, in_order

ROOT = Path(__file__).resolve().parents[1]
CORE = Path(dory.__file__).resolve().parents[1]  # where the dory package was imported from
EXAMPLES = ROOT / "examples"
SETTINGS = ("DORY_DATABASE_URL", "DORY_LLM_BASE_URL", "DORY_LLM_API_KEY", "DORY_LLM_MODEL", "OPENAI_API_KEY")


@dataclass
class Example:
    """The business database of one run of the example."""

    backend: str
    cwd: Path
    env: dict[str, str]
    url: str

    def run(self) -> tuple[str, str]:
        """What the script prints, and its log."""
        done = subprocess.run(
            [sys.executable, str(EXAMPLES / "refund_agent.py")],
            cwd=self.cwd,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=90,
        )
        assert done.returncode == 0, done.stderr
        return done.stdout.strip(), done.stderr

    def query(self, sql: str) -> list[Any]:
        engine = sa.create_engine(self.url)
        try:
            with engine.connect() as conn:
                return list(conn.exec_driver_sql(sql).all())
        finally:
            engine.dispose()


@pytest.fixture(params=["sqlite", "postgresql"])
def example(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Example]:
    env = {k: v for k, v in os.environ.items() if k not in SETTINGS}  # always the fake model
    # The packages as this process imports them, the SDK included.
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(ROOT), str(CORE), env.get("PYTHONPATH")]))
    env["DORY_LOG_LEVEL"] = "DEBUG"
    env["DORY_FAKE_LLM_LATENCY"] = "0.01,0.05"
    if request.param == "sqlite":
        url = f"sqlite:///{tmp_path / 'refund_business.sqlite'}"
        yield Example("sqlite", tmp_path, {**env, "DORY_DATABASE_URL": url}, url)
        return
    if not DATABASE_URL:
        pytest.skip("DORY_TEST_DATABASE_URL is not set")
    url = sa.make_url(DATABASE_URL)
    name = f"dory_example_{uuid.uuid4().hex[:12]}"
    admin = sa.create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            conn.exec_driver_sql(f"CREATE DATABASE {name}")
    except sa.exc.ProgrammingError as exc:
        admin.dispose()
        if getattr(exc.orig, "sqlstate", None) == "42501":
            pytest.skip("the role of DORY_TEST_DATABASE_URL may not create databases")
        raise
    business = url.set(database=name).render_as_string(hide_password=False)
    try:
        yield Example("postgresql", tmp_path, {**env, "DORY_DATABASE_URL": business}, business)
    finally:
        with admin.connect() as conn:
            conn.exec_driver_sql(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        admin.dispose()


def taken(log: str) -> list[str]:
    """The workflow IDs an execution took, in order."""
    return [line.split(" ")[1] for line in log.splitlines() if " taken by execution " in line]


def test_refund_agent(example: Example) -> None:
    printed, log = example.run()
    assert printed == "{'amount_cents': 40000}"
    [wid] = taken(log)
    assert wid == "refund-0001"  # the request's ID is the workflow's
    assert f'Dory {wid} a1 PREPARE run outside V 4:create_refund: {{"amount_cents":40000}}' in log
    assert f"Dory {wid} committed SUCCESS in attempt 1" in log
    assert example.query("SELECT request_id, amount_cents FROM refunds") == [(wid, 40000)]
    if example.backend == "postgresql":
        [status] = example.query(
            "SELECT status, attempts_used, step_executions_used FROM dory_meta.workflow_status"
        )
        assert tuple(status) == ("SUCCESS", 1, 3)
        # Run again, in a new process: the same request has the same workflow
        # ID, and Dory returns its outcome.
        printed, log = example.run()
        assert printed == "{'amount_cents': 40000}"
        assert taken(log) == []
        assert f"Dory {wid} is SUCCESS already: return the recorded outcome" in log
        assert example.query("SELECT request_id, amount_cents FROM refunds") == [(wid, 40000)]


@pytest.fixture
def refund_agent() -> Iterator[Any]:
    sys.path.insert(0, str(EXAMPLES))
    try:
        import refund_agent
        import refund_model

        yield refund_agent, refund_model
    finally:
        sys.path.remove(str(EXAMPLES))


def test_a_concurrent_refund_makes_repair_run(
    business: Business, events: Events, refund_agent: Any, fake_model: Callable[..., FakeModel]
) -> None:
    """While the model decides the amount, another workflow commits a refund
    of 30000 for the same customer. validate misses at read_refund_total,
    repair claims steps 0 and 1 and runs from step 2 on: the model lowers the
    refund to 20000, and create_refund writes it."""
    from agents import Runner

    if business.backend == "mssql":
        pytest.skip("the example makes its tables as PostgreSQL does; test_runner.py has this case on SQL Server")
    agent_module, model = refund_agent
    engine = sa.create_engine(business.scoped_url)
    agent_module.create_schema(engine)
    totals: list[int] = []

    def answer(request: dory.ChatRequest) -> Any:
        results = [str(m.get("content")) for m in request.messages if m.get("role") == "tool"]
        if len(results) == 2:
            totals.append(int(results[1]))
            if len(totals) == 1:
                with engine.begin() as conn:
                    conn.exec_driver_sql("INSERT INTO refunds VALUES ('other', 'c-17', 30000)")
        return model.answer(request)

    fake = fake_model(answer)
    # The program as its script runs it, with a tenant of this test's own.
    agent = agent_module.build(fake.model, engine)
    request = agent_module.RefundRequest(request_id="refund-0001")
    config = agent_module.dory_run(agent, engine, request, tenant_id=f"shop-{uuid.uuid4().hex[:8]}")
    try:
        result = Runner.run_sync(agent, "Refund order o-42 of customer c-17.", context=request, run_config=config)
    finally:
        dory_openai_agents.close()
        engine.dispose()
    assert result.final_output == agent_module.Refund(amount_cents=20000)
    assert totals == [0, 30000]  # the amount was decided twice
    assert len(fake.server.requests) == 5  # the first call was asked once, the two others twice
    [wid] = events.workflows()
    assert wid == "refund-0001"
    with engine.connect() as conn:
        rows = conn.exec_driver_sql("SELECT request_id, amount_cents FROM refunds ORDER BY amount_cents")
        assert rows.all() == [(wid, 20000), ("other", 30000)]
    engine.dispose()
    story = events.of(wid)
    assert in_order(
        story,
        [
            "a1 VALIDATE miss 2:read_refund_total",
            "a1 VALIDATE skip 3:model:m1: a parent is affected",
            "a1 VALIDATE deviation at step 2: roll back V",
            "a1 REPAIR claim 0:model:m1",
            "a1 REPAIR claim 1:read_order",
            "a1 REPAIR run outside V 2:read_refund_total",
            "a1 REPAIR execute 3:model:m1",
            "a1 REPAIR run outside V 4:create_refund",
            "a1 REPAIR execute 5:model:m1",
            "a1 VALIDATE replay 4:create_refund",
            "a1 VALIDATE commit",
            "committed SUCCESS in attempt 1",
        ],
    ), story
