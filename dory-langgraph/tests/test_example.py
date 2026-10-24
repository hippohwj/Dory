"""The refund agent in examples/: run as examples/README.md runs it, and with
a concurrent refund that makes validate miss and repair run.

The script runs in new Python processes at DORY_LOG_LEVEL=DEBUG, on a SQLite
file in the test's directory or on a new PostgreSQL database (with
DORY_TEST_DATABASE_URL; the role must be allowed to create databases, as
the script's tenant and workflow ID are fixed). Its model nodes call the
fake model server it starts (they need langchain-openai), with a short
latency.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import pytest
import sqlalchemy as sa

import dory
from conftest import DATABASE_URL, Business, Events, in_order
from dory import DoryRuntime

ROOT = Path(__file__).resolve().parents[1]
CORE = Path(dory.__file__).resolve().parents[1]  # where the dory package was imported from
EXAMPLES = ROOT / "examples"
SETTINGS = ("DORY_DATABASE_URL", "DORY_LLM_BASE_URL", "DORY_LLM_API_KEY", "DORY_LLM_MODEL", "OPENAI_API_KEY")
THREAD = {"configurable": {"thread_id": "refund-thread-1"}}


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
    pytest.importorskip("langchain_openai")
    env = {k: v for k, v in os.environ.items() if k not in SETTINGS}  # always the fake model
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
    assert wid.startswith("refund-thread-1/start/")
    assert f'Dory {wid} a1 PREPARE result 1:propose_refund: {{"proposal":{{"amount_cents":40000}}}}' in log
    assert f"Dory {wid} committed SUCCESS in attempt 1" in log
    assert example.query("SELECT workflow_id, amount_cents FROM refunds") == [(wid, 40000)]
    if example.backend == "postgresql":
        [status] = example.query(
            "SELECT status, attempts_used, step_executions_used FROM dory_meta.workflow_status"
        )
        assert tuple(status) == ("SUCCESS", 1, 3)
        # Run again, in a new process with an empty checkpointer: the same thread,
        # start and input give the same workflow ID, and Dory returns its outcome.
        printed, log = example.run()
        assert printed == "{'amount_cents': 40000}"
        assert taken(log) == []
        assert f"Dory {wid} is SUCCESS already: return the recorded outcome" in log
        assert example.query("SELECT workflow_id, amount_cents FROM refunds") == [(wid, 40000)]


@pytest.fixture
def refund_agent() -> Iterator[Any]:
    pytest.importorskip("langchain_openai")
    sys.path.insert(0, str(EXAMPLES))
    try:
        import refund_agent
        import refund_model

        yield refund_agent, refund_model
    finally:
        sys.path.remove(str(EXAMPLES))


def test_a_concurrent_refund_makes_repair_run(business: Business, events: Events, refund_agent: Any) -> None:
    """While the first review is asked, another workflow commits a refund of
    30000 for the same customer. validate misses at read_refund_total, repair
    claims steps 0-2 and runs from step 3 on: the review lowers the refund to
    20000, apply_cap keeps it, and adjust_refund writes it."""
    from dory_langgraph import graph
    from langchain_openai import ChatOpenAI
    from langgraph.checkpoint.memory import InMemorySaver

    agent_module, model = refund_agent
    agent_module.create_schema(business.scoped_url)
    engine = sa.create_engine(business.scoped_url)
    reviews: list[int] = []

    def answer(request: dory.ChatRequest) -> str:
        data = json.loads(request.last("user"))
        if "proposal" in data:
            reviews.append(data["refunds_total_cents"])
            if len(reviews) == 1:
                with engine.begin() as conn:
                    conn.exec_driver_sql("INSERT INTO refunds VALUES ('other', 'c-17', 30000)")
        return model.answer(request)

    server = dory.FakeLLMServer(answer, latency_seconds=(0.01, 0.02)).start()
    runtime = DoryRuntime({"database_url": business.scoped_url, "tenant_id": f"shop-{uuid.uuid4().hex[:8]}"})
    runtime.migrate()
    try:
        llm = ChatOpenAI(model="m1", base_url=server.base_url, api_key="fake", max_retries=0)
        agent = graph(agent_module.build(llm).compile(checkpointer=InMemorySaver()), runtime, name="refund_agent")
        result = agent.invoke({"customer_id": "c-17", "order_id": "o-42"}, THREAD)
    finally:
        server.stop()
        runtime.destroy()
    assert result["amount_cents"] == 20000
    assert reviews == [40000, 70000]  # the proposal was asked once, the review twice
    [wid] = events.workflows()
    with engine.connect() as conn:
        rows = conn.exec_driver_sql("SELECT workflow_id, amount_cents FROM refunds ORDER BY amount_cents")
        assert rows.all() == [(wid, 20000), ("other", 30000)]
    engine.dispose()
    story = events.of(wid)
    assert in_order(
        story,
        [
            "a1 VALIDATE miss 3:read_refund_total",
            "a1 VALIDATE deviation at step 3: roll back V",
            "a1 REPAIR claim 0:read_order",
            "a1 REPAIR claim 1:propose_refund",
            "a1 REPAIR claim 2:create_refund",
            "a1 REPAIR run outside V 3:read_refund_total",
            "a1 REPAIR execute 4:review_refund",
            "a1 REPAIR execute 5:apply_cap",
            "a1 REPAIR run outside V 6:adjust_refund",
            "a1 VALIDATE replay 6:adjust_refund",
            "a1 VALIDATE commit",
            "committed SUCCESS in attempt 1",
        ],
    ), story
