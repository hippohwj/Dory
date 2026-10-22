"""The example scripts in examples/, run as examples/README.md runs them.

Each test runs the scripts in new Python processes at DORY_LOG_LEVEL=DEBUG,
on SQLite files in the test's directory or on two new PostgreSQL databases
(with DORY_TEST_DATABASE_URL; the role must be allowed to create databases,
as DBOS creates its system database at launch). The model steps call the
fake model server the scripts start (they need langchain-openai), with a
short latency. The tests check what the scripts print, the Dory events they
log and the refunds they commit. On PostgreSQL they also check dory_meta,
that DBOS writes no step checkpoints, and that Dory returns the recorded
outcome once DBOS's record is gone.
"""

from __future__ import annotations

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

ROOT = Path(__file__).resolve().parents[1]
CORE = Path(dory.__file__).resolve().parents[1]  # where the dory package was imported from
EXAMPLES = ROOT / "examples"
SETTINGS = (
    "DORY_DATABASE_URL",
    "DORY_SYSTEM_DATABASE_URL",
    "DORY_LLM_BASE_URL",
    "DORY_LLM_API_KEY",
    "DORY_LLM_MODEL",
    "OPENAI_API_KEY",
)


@dataclass
class Example:
    """The databases of one run of the examples."""

    backend: str
    cwd: Path
    env: dict[str, str]
    business_url: str
    system_url: str
    admin: Optional[sa.Engine]  # PostgreSQL: creates and drops the databases

    def run(self, script: str) -> tuple[str, str]:
        """What the script prints, and its log."""
        done = subprocess.run(
            [sys.executable, str(EXAMPLES / script)],
            cwd=self.cwd,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=90,
        )
        assert done.returncode == 0, done.stderr
        return done.stdout.strip(), done.stderr

    def query(self, url: str, sql: str) -> list[Any]:
        engine = sa.create_engine(url)
        try:
            with engine.connect() as conn:
                return list(conn.exec_driver_sql(sql).all())
        finally:
            engine.dispose()

    def refunds(self) -> dict[str, int]:
        return dict(self.query(self.business_url, "SELECT workflow_id, amount_cents FROM refunds"))  # type: ignore[arg-type]

    def drop_system_database(self) -> None:
        assert self.admin is not None
        with self.admin.connect() as conn:
            conn.exec_driver_sql(f"DROP DATABASE {sa.make_url(self.system_url).database} WITH (FORCE)")


@pytest.fixture(params=["sqlite", "postgresql"])
def example(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Example]:
    pytest.importorskip("langchain_openai")
    env = {k: v for k, v in os.environ.items() if k not in SETTINGS}  # always the fake model
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(ROOT), str(CORE), env.get("PYTHONPATH")]))
    env["DORY_LOG_LEVEL"] = "DEBUG"
    env["DORY_FAKE_LLM_LATENCY"] = "0.01,0.05"
    if request.param == "sqlite":
        # Without the two settings the scripts use SQLite files in their directory.
        yield Example(
            "sqlite",
            tmp_path,
            env,
            f"sqlite:///{tmp_path / 'refund_business.sqlite'}",
            f"sqlite:///{tmp_path / 'refund_sys.sqlite'}",
            None,
        )
        return
    url = sa.make_url(request.getfixturevalue("database_url"))  # skips without DORY_TEST_DATABASE_URL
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
    business, system = (
        url.set(database=n).render_as_string(hide_password=False) for n in (name, f"{name}_dbos_sys")
    )
    try:
        yield Example(
            "postgresql",
            tmp_path,
            {**env, "DORY_DATABASE_URL": business, "DORY_SYSTEM_DATABASE_URL": system},
            business,
            system,
            admin,
        )
    finally:
        with admin.connect() as conn:
            for n in (name, f"{name}_dbos_sys"):
                conn.exec_driver_sql(f"DROP DATABASE IF EXISTS {n} WITH (FORCE)")
        admin.dispose()


def test_refund_agent(example: Example) -> None:
    printed, log = example.run("refund_agent.py")
    assert printed == "{'amount_cents': 40000}"
    assert "Dory refund-0001 committed SUCCESS in attempt 1" in log
    assert example.refunds() == {"refund-0001": 40000}
    if example.backend == "postgresql":
        [status] = example.query(
            example.business_url,
            "SELECT status, attempts_used, step_executions_used, convert_from(output_bytes, 'UTF8')"
            " FROM dory_meta.workflow_status WHERE workflow_id = 'refund-0001'",
        )
        assert tuple(status) == ("SUCCESS", 1, 2, '{"amount_cents":40000}')
        [(checkpoints,)] = example.query(example.system_url, "SELECT count(*) FROM dbos.operation_outputs")
        assert checkpoints == 0

    # A second run returns DBOS's record and refunds nothing more.
    printed, log = example.run("refund_agent.py")
    assert printed == "{'amount_cents': 40000}"
    assert "Workflow refund-0001 already run with status SUCCESS" in log
    assert example.refunds() == {"refund-0001": 40000}

    if example.backend == "postgresql":
        # Without DBOS's record, Dory's row in dory_meta returns the outcome.
        example.drop_system_database()
        printed, log = example.run("refund_agent.py")
        assert printed == "{'amount_cents': 40000}"
        assert "Dory refund-0001 is SUCCESS already: return the recorded outcome" in log
        assert example.refunds() == {"refund-0001": 40000}


def test_refund_agent_from_langgraph(example: Example) -> None:
    """After refund_agent.py, the graph's refund is the customer's second:
    the review lowers it to 10000, within the 50000 cap."""
    pytest.importorskip("langgraph")
    example.run("refund_agent.py")
    printed, log = example.run("refund_agent_langgraph.py")
    assert printed == "{'customer_id': 'c-17', 'order_id': 'o-42', 'decision': {'amount_cents': 10000}}"
    wid = "refund-thread-1/refund/o-42"
    assert f'Dory {wid} a1 PREPARE result 4:review_refund: {{"amount_cents":10000}}' in log
    assert f"Dory {wid} committed SUCCESS in attempt 1" in log
    assert example.refunds() == {"refund-0001": 40000, wid: 10000}
